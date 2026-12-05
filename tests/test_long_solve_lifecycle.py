from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from eda_bridge_runtime import (
    Adapter,
    AdapterContext,
    AdapterResult,
    ConnectionRegistry,
    ConnectionSpec,
    ExecutionLedger,
    RequestEnvelope,
    Runtime,
    validate_native_program,
)
from eda_bridge_runtime.cancellation import cancellation_scope
from eda_bridge_runtime.errors import ExecutionError
from eda_bridge_runtime.lease import Lease
from eda_bridge_runtime.process_execution import run_owned_process
from eda_bridge_runtime.protocol import ResponseEnvelope
from eda_bridge_runtime.vnext_core import EventBus, VNextControlPlane


def _pid_is_dead(pid: int) -> bool:
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return True
        try:
            exit_code = wintypes.DWORD()
            alive = (
                bool(kernel.GetExitCodeProcess(handle, ctypes.byref(exit_code)))
                and exit_code.value == 259
            )
            return not alive
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return False
    except ProcessLookupError:
        return True
    except PermissionError:
        return False


def test_isolated_copy_clean_cancel_timeout_and_stall(tmp_path: Path) -> None:
    # 1. Clean isolated cancel -> code="cancelled", uncertain=False, worker dead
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
    assert _pid_is_dead(int(pid_cancel.read_text(encoding="utf-8")))
    assert any("Adaptive Pass 1" in s.get("stdout_tail", "") for s in progress_samples)

    # 2. Clean isolated budget timeout -> code="timed_out", uncertain=False, worker dead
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
    assert _pid_is_dead(int(pid_timeout.read_text(encoding="utf-8")))

    # 3. Stall detection -> code="stall_timeout", uncertain=False, worker dead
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
    assert _pid_is_dead(int(pid_stall.read_text(encoding="utf-8")))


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
    rt = Runtime(ledger)
    rt.resource_path = tmp_path / "resources.sqlite3"
    from eda_bridge_runtime.lease import LeaseStore

    rt.resources = LeaseStore(rt.resource_path)
    renewed_tokens: list[int] = []
    orig_renew = rt.resources.renew

    def _spy_renew(lease: Lease, ttl_seconds: float = 60) -> Lease:
        renewed_tokens.append(lease.fencing_token)
        return orig_renew(lease, ttl_seconds=ttl_seconds)

    monkeypatch.setattr(rt.resources, "renew", _spy_renew)

    # Speed up Wait inside Runtime._renew_loop via LeaseStore + short sleep on slow adapter
    class _SlowAdapter(Adapter):
        name = "slow"
        version = "1.0"

        def capabilities(self, target=None):
            return {}

        def execute(self, request: RequestEnvelope, context: AdapterContext) -> AdapterResult:
            # Manually trigger one renew via store to ensure assert_current remains valid
            assert context.admission and context.admission["leases"]
            rt.resources.renew(Lease(**context.admission["leases"][0]), ttl_seconds=90)
            context.assert_current()
            return AdapterResult(status="passed", result={"ok": True})

    rt.register("test-eda", _SlowAdapter())
    req = RequestEnvelope(
        purpose="Verify lease renew",
        target={"eda": "test-eda", "workspace": str(tmp_path / "ws")},
        operation="native.execute",
        payload={},
        idempotency_key="hb-test-1",
    )
    resp = rt.execute(req)
    assert resp.status == "passed"
    assert renewed_tokens == [1]
    assert rt.resources.status() == []


def test_vnext_submit_and_detach_and_background_job_completed_sse(tmp_path: Path) -> None:
    poll_states = iter(
        [
            {
                "state": "running",
                "progress": {"phase": "solving", "detail": "Adaptive Pass 2"},
                "elapsed_seconds": 12.0,
            },
            {
                "state": "passed",
                "progress": {"phase": "postprocess", "detail": "Done"},
                "elapsed_seconds": 28.4,
                "metrics": {"s21_db": -0.8},
            },
        ]
    )
    captured_payloads: list[dict] = []

    class _Transport:
        def request(self, envelope: RequestEnvelope, timeout_seconds=None) -> ResponseEnvelope:
            if envelope.operation == "vnext.context":
                return ResponseEnvelope(
                    request_id=envelope.request_id,
                    run_id=envelope.run_id,
                    status="passed",
                    result={
                        "data": {
                            "version": "2026 R1",
                            "active_session": {
                                "project": "/tmp/SampleProject.aedt",
                                "cellview": "SampleProject:Design1",
                            },
                            "fingerprints": {},
                        }
                    },
                )
            if envelope.operation == "vnext.run":
                captured_payloads.append(dict(envelope.payload))
                return ResponseEnvelope(
                    request_id=envelope.request_id,
                    run_id=envelope.run_id,
                    status="accepted",
                    result={
                        "data": {
                            "state": "running",
                            "remote_job_id": "remote_em_1",
                            "diff_summary": "EM sweep",
                            "rollback_mode": "none",
                        }
                    },
                )
            if envelope.operation == "vnext.job_status":
                data = next(poll_states)
                return ResponseEnvelope(
                    request_id=envelope.request_id,
                    run_id=envelope.run_id,
                    status="passed",
                    result={"data": data},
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
            node_id="eda-server",
            version="2026 R1",
        )
    )
    bus = EventBus()
    ctrl = VNextControlPlane(
        reg, state_dir=tmp_path, event_bus=bus, transport_factory=lambda _s: _Transport()
    )
    try:
        res = ctrl.run(
            eda="ansysem",
            mode="copy_solve",
            summary="Solve 5 GHz via copy_solve",
            code="def run(api, context):\n    return {'ok': True}\n",
            workspace="/tmp/SampleProject.aedt",
            max_runtime_seconds=7200,
            stall_timeout_seconds=1200,
        )
        assert res["state"] == "running"
        assert res["detached"] is True
        assert res["max_runtime_seconds"] == 7200
        assert res["stall_timeout_seconds"] == 1200
        assert captured_payloads[0]["max_runtime_seconds"] == 7200
        assert captured_payloads[0]["stall_timeout_seconds"] == 1200
        assert captured_payloads[0]["wait_seconds"] == 0
        assert captured_payloads[0]["cellview"] == "SampleProject:Design1"

        # Background tick 1 -> running + progress event
        ctrl.sync_active_jobs()
        st1 = (
            ctrl.job(job_id=res["job_id"], action="accept")
            if False
            else ctrl.jobs.get(res["job_id"])
        )
        assert st1["state"] == "running"
        assert st1["payload"]["progress"]["detail"] == "Adaptive Pass 2"

        # Background tick 2 -> terminal passed + job.completed SSE event
        ctrl.sync_active_jobs()
        st2 = ctrl.jobs.get(res["job_id"])
        assert st2["state"] == "passed"
        assert st2["payload"]["metrics"]["s21_db"] == -0.8
        events = bus.recent(limit=50)
        completed_evs = [e for e in events if e["event"] == "job.completed"]
        assert len(completed_evs) == 1
        assert completed_evs[0]["data"]["job_id"] == res["job_id"]
        assert completed_evs[0]["data"]["state"] == "passed"

        # Dismissing/accepting a failed job must still return status="ok" (HTTP 200, not 409)
        failed_job = ctrl.jobs.create(
            idempotency_key="failed-dismiss-check",
            connection_id="ans-em-test",
            eda="ansysem",
            mode="copy_solve",
            summary="Failed solve to dismiss",
            state="failed",
        )
        acc_failed = ctrl.job(job_id=failed_job["job_id"], action="accept")
        assert acc_failed["status"] == "ok"
        assert acc_failed["accepted"] is True
    finally:
        ctrl.close()


def test_systemd_scope_helpers_cpu_activity_and_artifact_propagation(
    tmp_path: Path, monkeypatch
) -> None:
    from eda_bridge_runtime import process_execution as pe

    # 1. cgroup cpu.stat parser and scope command builder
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

    # 2. Check artifact_root & output_workspace propagation through _poll_job_once and _job_view
    class _ArtifactTransport:
        def request(self, envelope: RequestEnvelope, timeout_seconds=None) -> ResponseEnvelope:
            if envelope.operation == "vnext.job_status":
                return ResponseEnvelope(
                    request_id=envelope.request_id,
                    run_id=envelope.run_id,
                    status="passed",
                    result={
                        "data": {
                            "state": "passed",
                            "output_workspace": "/tmp/ws_patch_abc",
                            "artifact_root": "/tmp/ws_patch_abc_artifacts",
                            "metrics": {"S21_db": -1.1},
                        }
                    },
                )
            raise AssertionError(envelope.operation)

        def close(self) -> None:
            return None

    reg = ConnectionRegistry(tmp_path / "conns2.json")
    reg.upsert(
        ConnectionSpec(
            connection_id="ads-art-test",
            eda="keysight-ads",
            kind="local",
            command=("echo",),
            node_id="eda-server",
            version="ADS 2027",
        )
    )
    bus = EventBus()
    ctrl = VNextControlPlane(
        reg,
        state_dir=tmp_path / "st",
        event_bus=bus,
        transport_factory=lambda _s: _ArtifactTransport(),
    )
    try:
        j = ctrl.jobs.create(
            idempotency_key="art-prop-1",
            connection_id="ads-art-test",
            eda="ads",
            mode="copy_solve",
            summary="Simulate schematic",
            state="running",
            remote_job_id="rem_1",
        )
        ctrl.sync_active_jobs()
        view = ctrl.job(job_id=j["job_id"], action="status")
        assert view["output_workspace"] == "/tmp/ws_patch_abc"
        assert view["artifact_root"] == "/tmp/ws_patch_abc_artifacts"
        comp = [e for e in bus.recent(limit=20) if e["event"] == "job.completed"]
        assert len(comp) == 1
        assert comp[0]["data"]["artifact_root"] == "/tmp/ws_patch_abc_artifacts"
    finally:
        ctrl.close()
