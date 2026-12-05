"""Chaos reliability, FTS5 symbol index, VerifiedMemory, and stress-loop tests."""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Any

import pytest

from eda_bridge_runtime.connections import ConnectionRegistry, ConnectionSpec
from eda_bridge_runtime.protocol import RequestEnvelope, ResponseEnvelope
from eda_bridge_runtime.source_symbols import describe_symbols, ensure_symbol_index
from eda_bridge_runtime.transport import PersistentStdioTransport, SSHStdioTransport
from eda_bridge_runtime.vnext_core import VNextControlPlane


def test_ssh_transport_injects_keepalive_and_respects_user_overrides() -> None:
    t_default = SSHStdioTransport("eda-server", ["python3", "-m", "ads_agent_bridge"])
    assert "BatchMode=yes" in t_default.command
    assert "ConnectTimeout=10" in t_default.command
    assert "ServerAliveInterval=15" in t_default.command
    assert "ServerAliveCountMax=3" in t_default.command

    t_custom = SSHStdioTransport(
        "eda-server",
        ["python3", "-m", "ads_agent_bridge"],
        ssh_options=("-o", "ConnectTimeout=5", "-J", "bastion"),
    )
    assert "ConnectTimeout=5" in t_custom.command
    assert "ConnectTimeout=10" not in t_custom.command
    assert "-J" in t_custom.command


def test_stdio_timeout_resets_poisoned_process_preventing_desync(tmp_path: Path) -> None:
    # First request sleeps 0.6s (> 0.18s timeout); subsequent process replies immediately.
    marker = tmp_path / "started.txt"
    script = tmp_path / "flaky_worker.py"
    script.write_text(
        f"""
import json, pathlib, sys, time
marker = pathlib.Path({str(marker)!r})
count = len(marker.read_text().splitlines()) if marker.exists() else 0
with marker.open("a") as f:
    f.write("start\\n")
for line in sys.stdin:
    req = json.loads(line)
    if req.get("protocol") == "eda-runtime.handshake/v1":
        print(json.dumps({{"protocol": "eda-runtime.handshake/v1", "selected": 1}}), flush=True)
        continue
    if count == 0:
        time.sleep(0.6)
    print(json.dumps({{
        "request_id": req["request_id"],
        "run_id": "run-ok",
        "status": "passed",
        "result": {{"data": {{"attempt": count}}}}
    }}), flush=True)
""",
        encoding="utf-8",
    )
    transport = PersistentStdioTransport([sys.executable, "-u", str(script)], timeout_seconds=1.5)
    try:
        req1 = RequestEnvelope(
            purpose="slow first probe",
            target={"eda": "keysight-ads"},
            operation="vnext.context",
            payload={"mutating": False},
        )
        with pytest.raises(TimeoutError):
            transport.request(req1, timeout_seconds=0.18)

        # Next request must cleanly spawn a fresh process and return matching request_id!
        req2 = RequestEnvelope(
            purpose="second probe after reset",
            target={"eda": "keysight-ads"},
            operation="vnext.context",
            payload={"mutating": False},
        )
        resp2 = transport.request(req2, timeout_seconds=2.0)
        assert resp2.status == "passed"
        assert resp2.request_id == req2.request_id
        assert resp2.result["data"]["attempt"] >= 1
    finally:
        transport.close()


def test_read_pipe_drop_auto_reconnects_but_mutation_never_blind_replays(tmp_path: Path) -> None:
    marker = tmp_path / "calls.txt"
    script = tmp_path / "drop_worker.py"
    script.write_text(
        f"""
import json, pathlib, sys
marker = pathlib.Path({str(marker)!r})
for line in sys.stdin:
    req = json.loads(line)
    if req.get("protocol") == "eda-runtime.handshake/v1":
        print(json.dumps({{"protocol": "eda-runtime.handshake/v1", "selected": 1}}), flush=True)
        continue
    prev = len(marker.read_text().splitlines()) if marker.exists() else 0
    with marker.open("a") as f:
        f.write(req["operation"] + "\\n")
    if prev in (0, 2):
        sys.exit(1)  # Drop pipe abruptly!
    print(json.dumps({{
        "request_id": req["request_id"],
        "run_id": "run-ok",
        "status": "passed",
        "result": {{"data": {{"ok": True}}}}
    }}), flush=True)
""",
        encoding="utf-8",
    )
    transport = PersistentStdioTransport([sys.executable, "-u", str(script)], timeout_seconds=5.0)
    try:
        # Read-only drop on call 0 -> auto-reconnects transparently and succeeds on call 1!
        r_read = transport.request(
            RequestEnvelope(
                purpose="read drop recovery",
                target={"eda": "keysight-ads"},
                operation="vnext.context",
                payload={"mutating": False},
            )
        )
        assert r_read.status == "passed"

        # Mutating drop on call 2 -> MUST raise ConnectionError and NOT replay!
        with pytest.raises(ConnectionError, match="idempotency"):
            transport.request(
                RequestEnvelope(
                    purpose="mutating drop must not replay",
                    target={"eda": "keysight-ads"},
                    operation="vnext.run",
                    payload={"mutating": True},
                )
            )
    finally:
        transport.close()


def test_parallel_sync_does_not_block_healthy_node_and_applies_backoff(tmp_path: Path) -> None:
    registry = ConnectionRegistry(tmp_path / "connections.json")
    registry.upsert(
        ConnectionSpec(
            connection_id="healthy-ads",
            eda="keysight-ads",
            kind="local",
            command=("echo", "ok"),
            node_id="local",
        )
    )
    registry.upsert(
        ConnectionSpec(
            connection_id="offline-ads",
            eda="keysight-ads",
            kind="ssh",
            host="dead-host",
            command=("echo", "dead"),
            node_id="dead-host",
        )
    )

    calls: dict[str, int] = {"healthy-ads": 0, "offline-ads": 0}

    class _MixedTransport:
        def __init__(self, spec: ConnectionSpec) -> None:
            self.spec = spec

        def request(self, envelope: RequestEnvelope, **_kw: Any) -> ResponseEnvelope:
            calls[self.spec.connection_id] += 1
            if self.spec.connection_id == "offline-ads":
                time.sleep(0.25)
                raise ConnectionError("host unreachable")
            time.sleep(0.05)
            return ResponseEnvelope(
                request_id=envelope.request_id,
                run_id="run-1",
                status="passed",
                result={"data": {"version": "ADS 2026 Update 2.1", "fingerprints": {}}},
            )

        def close(self) -> None:
            return None

    control = VNextControlPlane(
        registry=registry,
        state_dir=tmp_path,
        transport_factory=lambda s: _MixedTransport(s),
    )
    try:
        t0 = time.monotonic()
        views, _ = control.sync_remote_staging(respect_backoff=True)
        elapsed = time.monotonic() - t0
        by_id = {v["connection_id"]: v for v in views}
        assert by_id["healthy-ads"]["reachable"] is True
        assert by_id["offline-ads"]["reachable"] is False
        assert elapsed < 0.45  # parallel, not serial

        # Immediate second sync with respect_backoff=True skips offline-ads completely!
        t1 = time.monotonic()
        control.sync_remote_staging(respect_backoff=True)
        assert time.monotonic() - t1 < 0.2
        assert calls["healthy-ads"] == 2
        assert calls["offline-ads"] == 1
    finally:
        control.close()


def test_fts5_symbol_index_multiword_qualname_and_cache(tmp_path: Path) -> None:
    sdk_dir = tmp_path / "keysight"
    (sdk_dir / "ads" / "de").mkdir(parents=True)
    (sdk_dir / "ads" / "de" / "db_uu.py").write_text(
        '''
class Transaction:
    """Atomic design transaction context manager for schematic edits."""
    def commit(self) -> None:
        """Commit pending parameter changes."""
        pass

def open_design(cellview: str, mode: str = "a"):
    """Open an ADS schematic or layout design cellview."""
    pass
''',
        encoding="utf-8",
    )
    cache_dir = tmp_path / "symcache"

    # Multi-word natural language query hits exact symbols with Class.method qualname!
    res = describe_symbols(
        [sdk_dir],
        "open design schematic",
        version="ADS 2026 Update 2.1",
        cache_dir=cache_dir,
    )
    assert res["status"] == "ready"
    assert res["indexed"] is True
    assert res["results"][0]["name"] == "open_design"

    res_method = describe_symbols(
        [sdk_dir],
        "transaction commit parameter",
        version="ADS 2026 Update 2.1",
        cache_dir=cache_dir,
    )
    assert res_method["results"][0]["qualname"] == "Transaction.commit"

    # Second ensure_symbol_index must be a fast cache hit
    warm = ensure_symbol_index([sdk_dir], version="ADS 2026 Update 2.1", cache_dir=cache_dir)
    assert warm["cache_hit"] is True


def test_verified_memory_remember_and_10x_patch_rollback_stress(tmp_path: Path) -> None:
    registry = ConnectionRegistry(tmp_path / "connections.json")
    registry.upsert(
        ConnectionSpec(
            connection_id="eda-server-ads",
            eda="keysight-ads",
            kind="ssh",
            host="eda-server",
            command=("echo", "ads"),
            node_id="eda-server",
            version="ADS 2026 Update 2.1",
        )
    )

    class _StressTransport:
        def __init__(self, spec: ConnectionSpec) -> None:
            self.spec = spec
            self.last_ws: str | None = None

        def request(self, envelope: RequestEnvelope, **_kw: Any) -> ResponseEnvelope:
            def _ok(data: dict[str, Any]) -> ResponseEnvelope:
                return ResponseEnvelope(
                    request_id=envelope.request_id,
                    run_id="run-stress",
                    status="passed",
                    result={"data": data},
                )

            if envelope.operation == "vnext.context":
                return _ok(
                    {
                        "version": "ADS 2026 Update 2.1",
                        "active_session": {"display": ":3", "workspace": "/work/pa_demo_wrk"},
                        "fingerprints": {},
                    }
                )
            if envelope.operation == "docs.query":
                return _ok({"version": "ADS 2026 Update 2.1", "results": []})
            if envelope.operation == "docs.symbol":
                return _ok({"version": "ADS 2026 Update 2.1", "results": []})
            if envelope.operation == "vnext.run":
                self.last_ws = envelope.payload.get("workspace")
                return _ok(
                    {
                        "diff_summary": envelope.payload.get("summary"),
                        "rollback_mode": "revert_unsaved",
                        "rollback_ready": True,
                        "workspace": self.last_ws,
                    }
                )
            if envelope.operation == "vnext.rollback":
                return _ok({"rolled_back": True, "elapsed_ms": 0.6})
            return _ok({})

        def close(self) -> None:
            return None

    transport_ref: dict[str, _StressTransport] = {}

    def _factory(spec: ConnectionSpec) -> _StressTransport:
        t = _StressTransport(spec)
        transport_ref[spec.connection_id] = t
        return t

    control = VNextControlPlane(
        registry=registry,
        state_dir=tmp_path,
        transport_factory=_factory,
    )
    try:
        # 10x live_patch -> rollback stress loop
        last_job_id = ""
        for i in range(10):
            res = control.run(
                eda="ads",
                code=f"def run(api, context):\n    return {{'iter': {i}}}\n",
                mode="live_patch",
                summary=f"Set R1 resistor iteration {i}",
            )
            assert res["status"] == "passed"
            assert transport_ref["eda-server-ads"].last_ws == "/work/pa_demo_wrk"
            last_job_id = res["job_id"]
            if i < 9:
                rb = control.job(job_id=last_job_id, action="rollback")
                assert rb["rolled_back"] is True

        # Accept final job and promote verified lesson via eda.job(action='remember')
        acc = control.job(job_id=last_job_id, action="accept")
        assert acc["accepted"] is True

        rem = control.job(
            job_id=last_job_id,
            action="remember",
            title="ADS 2026 resistor live patch uses Transaction",
            note=(
                "Always wrap schematic parameter edits inside Transaction(design) "
                "for 0.6ms revert."
            ),
        )
        assert rem["memory"]["verified_by_job_id"] == last_job_id
        assert rem["memory"]["source_kind"] == "verified_memory"

        # Recall inside eda.docs automatically includes version-matched verified_memory!
        docs = control.docs(eda="ads", query="resistor Transaction revert")
        assert docs["status"] == "ok"
        assert len(docs["verified_memory"]) >= 1
        assert docs["verified_memory"][0]["memory_id"] == rem["memory"]["memory_id"]
    finally:
        control.close()
