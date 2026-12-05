from __future__ import annotations

import sys
from pathlib import Path

import pytest

from eda_bridge_runtime import (
    Adapter,
    AdapterContext,
    AdapterResult,
    ConnectionRegistry,
    ConnectionSpec,
    ControlPlane,
    EventBus,
    ExecutionLedger,
    RequestEnvelope,
    ResponseEnvelope,
    Runtime,
    pid_is_alive,
    validate_native_program,
)
from eda_bridge_runtime.cancellation import cancellation_scope
from eda_bridge_runtime.errors import ExecutionError
from eda_bridge_runtime.lease import Lease
from eda_bridge_runtime.process_execution import run_owned_process


def test_isolated_copy_clean_cancel_timeout_and_stall(tmp_path: Path) -> None:
    pid_cancel = tmp_path / "cancel.pid"
    cancel_flag = {"hit": False}
    script = tmp_path / "sleeper.py"
    script.write_text(
        "import os, pathlib, sys, time\n"
        "pathlib.Path(sys.argv[1]).write_text(str(os.getpid()), encoding='utf-8')\n"
        "print('Adaptive Pass 1 (DeltaS=0.12)', flush=True)\n"
        "time.sleep(30)\n",
        encoding="utf-8",
    )

    progress_samples: list[dict] = []

    def _on_prog(info: dict) -> None:
        progress_samples.append(info)
        if info["elapsed_seconds"] >= 0.15:
            cancel_flag["hit"] = True

    with (
        cancellation_scope(lambda: cancel_flag["hit"]),
        pytest.raises(ExecutionError) as exc_cancel,
    ):
        run_owned_process(
            [sys.executable, str(script), str(pid_cancel)],
            timeout=20,
            stall_timeout=15,
            isolated_copy=True,
            progress_callback=_on_prog,
            progress_interval_seconds=0.1,
        )
    assert exc_cancel.value.code == "cancelled"
    assert exc_cancel.value.uncertain is False
    assert not pid_is_alive(int(pid_cancel.read_text(encoding="utf-8")))
    assert any("Adaptive Pass 1" in s.get("stdout_tail", "") for s in progress_samples)

    pid_timeout = tmp_path / "timeout.pid"
    with pytest.raises(ExecutionError) as exc_to:
        run_owned_process(
            [sys.executable, str(script), str(pid_timeout)],
            timeout=0.35,
            stall_timeout=10,
            isolated_copy=True,
        )
    assert exc_to.value.code == "timed_out"
    assert exc_to.value.uncertain is False
    assert not pid_is_alive(int(pid_timeout.read_text(encoding="utf-8")))

    pid_stall = tmp_path / "stall.pid"
    with pytest.raises(ExecutionError) as exc_stall:
        run_owned_process(
            [sys.executable, str(script), str(pid_stall)],
            timeout=15,
            stall_timeout=0.4,
            isolated_copy=True,
        )
    assert exc_stall.value.code == "stall_timeout"
    assert exc_stall.value.uncertain is False
    assert not pid_is_alive(int(pid_stall.read_text(encoding="utf-8")))


def test_native_program_preserves_optional_stall_timeout() -> None:
    base = {
        "schema_version": "eda.native-program/v1",
        "runtime": "ads.python.de",
        "mode": "background",
        "effect": "observe",
        "program": {"language": "python", "source": "def run(api, context):\n    return {}\n"},
        "scope": {
            "resource_kind": "ads-workspace",
            "selectors": {"version": "2027", "profile": "de"},
            "read_paths": ["/tmp/ws"],
            "write_paths": [],
            "artifacts": [],
        },
        "transaction": {
            "strategy": "none",
            "source_fingerprints": {},
            "fresh_reopen": False,
            "promotion": "none",
        },
        "validation": {"program": None, "required_artifacts": []},
        "limits": {
            "timeout_seconds": 3600,
            "max_output_bytes": 1048576,
            "stall_timeout_seconds": 900,
        },
    }
    norm = validate_native_program(base)
    assert norm["limits"]["timeout_seconds"] == 3600
    assert norm["limits"]["stall_timeout_seconds"] == 900


def test_runtime_lease_heartbeat_renew_keeps_active_lease_fresh(
    tmp_path: Path, monkeypatch
) -> None:
    ledger = ExecutionLedger(tmp_path / "ledger.sqlite3")
    rt = Runtime(ledger, resource_path=tmp_path / "resources.sqlite3")
    renewed_tokens: list[int] = []
    orig_renew = rt.resources.renew

    def _spy_renew(lease: Lease, ttl_seconds: float = 60) -> Lease:
        renewed_tokens.append(lease.fencing_token)
        return orig_renew(lease, ttl_seconds=ttl_seconds)

    monkeypatch.setattr(rt.resources, "renew", _spy_renew)

    class _SlowAdapter(Adapter):
        name = "slow"
        version = "1.0"

        def capabilities(self, target=None):
            del target
            return {}

        def execute(self, request: RequestEnvelope, context: AdapterContext) -> AdapterResult:
            del request
            assert context.admission and context.admission["leases"]
            rt.resources.renew(Lease(**context.admission["leases"][0]), ttl_seconds=90)
            context.assert_current()
            return AdapterResult(status="completed", result={"ok": True})

    rt.register("test-eda", _SlowAdapter())
    req = RequestEnvelope(
        target={"eda": "test-eda", "workspace": str(tmp_path / "ws")},
        operation="native.execute",
        payload={},
        idempotency_key="hb-test-1",
    )
    resp = rt.execute(req)
    assert resp.status == "completed"
    assert renewed_tokens == [1]
    assert rt.resources.status() == []


def test_copy_solve_submit_wait_and_sse_completed(tmp_path: Path) -> None:
    poll_states = iter(
        [
            {
                "job_id": "job_em_1",
                "status": "running",
                "progress": "Adaptive Pass 2",
                "percent": 45,
                "stage": "solving",
                "elapsed_seconds": 12.0,
            },
            {
                "job_id": "job_em_1",
                "status": "completed",
                "progress": "Done",
                "percent": 100,
                "stage": "postprocess",
                "elapsed_seconds": 28.4,
                "result": {"s21_db": -0.8},
                "artifacts": [{"name": "sparams.json"}],
            },
        ]
    )
    captured_payloads: list[dict] = []

    class _Transport:
        def request(self, envelope: RequestEnvelope, timeout_seconds=None) -> ResponseEnvelope:
            del timeout_seconds
            if envelope.operation == "eda.copy_solve":
                captured_payloads.append(dict(envelope.payload))
                return ResponseEnvelope(
                    request_id=envelope.request_id,
                    status="accepted",
                    job_id="job_em_1",
                    data={
                        "patch_id": "patch_em_1",
                        "job_id": "job_em_1",
                        "stage_dir": "/tmp/stage_em_1",
                    },
                )
            if envelope.operation == "job.status":
                return ResponseEnvelope(
                    request_id=envelope.request_id,
                    status="completed",
                    job_id="job_em_1",
                    data=next(poll_states),
                )
            raise AssertionError(envelope.operation)

        def close(self) -> None:
            return None

    reg = ConnectionRegistry(tmp_path / "conns.json")
    reg.upsert(
        ConnectionSpec(
            connection_id="ans-em-test",
            eda="ansys-electronics-desktop",
            kind="local",
            command=("echo",),
            version="2026.1",
        )
    )
    bus = EventBus()
    ctrl = ControlPlane(
        reg, state_dir=tmp_path, event_bus=bus, transport_factory=lambda _s: _Transport()
    )
    try:
        res = ctrl.run(
            mode="copy_solve",
            code="def run(api, ctx):\n    return {'ok': True}\n",
            connection="ans-em-test",
            target={"workspace_or_project": "/sim/Demo.aedt"},
            max_runtime_seconds=7200,
            stall_timeout_seconds=1200,
        )
        assert res["status"] == "accepted"
        assert res["job_id"] == "job_em_1"
        assert res["stage_dir"] == "/tmp/stage_em_1"
        assert captured_payloads[0]["max_runtime_seconds"] == 7200
        assert captured_payloads[0]["stall_timeout_seconds"] == 1200

        st1 = ctrl.job(action="status", job_id="job_em_1")
        assert st1["status"] == "running"
        assert st1["stage"] == "solving"

        st2 = ctrl.job(action="wait", job_id="job_em_1", timeout_seconds=5)
        assert st2["status"] == "completed"
        assert st2["result"]["s21_db"] == -0.8
        assert st2["artifacts"] == [{"name": "sparams.json"}]

        completed_evs = [e for e in bus.recent(limit=50) if e["event"] == "job.completed"]
        assert len(completed_evs) == 1
        assert completed_evs[0]["data"]["job_id"] == "job_em_1"
    finally:
        ctrl.close()


def test_systemd_scope_helpers_cpu_activity(tmp_path: Path, monkeypatch) -> None:
    from eda_bridge_runtime import process_execution as pe

    cpu_stat = tmp_path / "cpu.stat"
    cpu_stat.write_text("usage_usec 420000\nuser_usec 300000\n", encoding="utf-8")
    assert pe._read_cgroup_cpu_usec(cpu_stat) == 420000

    monkeypatch.setenv("EDA_BRIDGE_JOB_MEMORY_MAX", "16G")
    monkeypatch.setenv("EDA_BRIDGE_JOB_CPU_QUOTA", "400%")
    cmd = pe._build_scope_command(["python", "-c", "pass"], "eda-bridge-test.scope")
    assert cmd[:6] == [
        "systemd-run",
        "--user",
        "--scope",
        "--quiet",
        "--collect",
        "--unit=eda-bridge-test.scope",
    ]
    assert "MemoryMax=16G" in cmd
    assert "CPUQuota=400%" in cmd
    assert cmd[-3:] == ["python", "-c", "pass"]
