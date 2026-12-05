"""Chaos reliability, stdio timeout/pipe-drop safety, and FTS5 symbol index tests."""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Any

import pytest

from eda_bridge_runtime.connections import ConnectionRegistry, ConnectionSpec
from eda_bridge_runtime.control_plane import ControlPlane
from eda_bridge_runtime.protocol import RequestEnvelope, ResponseEnvelope
from eda_bridge_runtime.source_symbols import describe_symbols, ensure_symbol_index
from eda_bridge_runtime.transport import PersistentStdioTransport, SSHStdioTransport


def test_ssh_transport_injects_keepalive_and_respects_user_overrides() -> None:
    t_default = SSHStdioTransport("eda-host", ["python3", "-m", "ads_agent_bridge"])
    assert "BatchMode=yes" in t_default.command
    assert "ConnectTimeout=10" in t_default.command
    assert "ServerAliveInterval=15" in t_default.command
    assert "ServerAliveCountMax=3" in t_default.command

    t_custom = SSHStdioTransport(
        "eda-host",
        ["python3", "-m", "ads_agent_bridge"],
        ssh_options=("-o", "ConnectTimeout=5", "-J", "bastion"),
    )
    assert "ConnectTimeout=5" in t_custom.command
    assert "ConnectTimeout=10" not in t_custom.command
    assert "-J" in t_custom.command


def test_stdio_timeout_resets_poisoned_process_preventing_desync(tmp_path: Path) -> None:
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
    if req.get("protocol") == "eda-runtime.handshake/v2":
        print(json.dumps({{
            "protocol": "eda-runtime.handshake/v2",
            "version": 2,
            "bridge": "ads",
            "bridge_version": "0.5.0a1",
            "fast_ops": ["context.list"],
        }}), flush=True)
        continue
    if count == 0:
        time.sleep(0.6)
    print(json.dumps({{
        "protocol": "eda-runtime.response/v2",
        "request_id": req["request_id"],
        "ok": True,
        "status": "completed",
        "job_id": None,
        "data": {{"attempt": count}},
        "error": None,
        "duration_ms": 1,
    }}), flush=True)
""",
        encoding="utf-8",
    )
    transport = PersistentStdioTransport([sys.executable, "-u", str(script)], timeout_seconds=1.5)
    try:
        req1 = RequestEnvelope(operation="context.list", payload={"limit": 5})
        with pytest.raises(TimeoutError):
            transport.request(req1, timeout_seconds=0.18)

        req2 = RequestEnvelope(operation="context.list", payload={"limit": 5})
        resp2 = transport.request(req2, timeout_seconds=2.0)
        assert resp2.status == "completed"
        assert resp2.request_id == req2.request_id
        assert resp2.data["attempt"] >= 1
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
    if req.get("protocol") == "eda-runtime.handshake/v2":
        print(json.dumps({{
            "protocol": "eda-runtime.handshake/v2",
            "version": 2,
            "bridge": "ads",
            "bridge_version": "0.5.0a1",
            "fast_ops": ["context.list"],
        }}), flush=True)
        continue
    prev = len(marker.read_text().splitlines()) if marker.exists() else 0
    with marker.open("a") as f:
        f.write(req["operation"] + "\\n")
    if prev in (0, 2):
        sys.exit(1)
    print(json.dumps({{
        "protocol": "eda-runtime.response/v2",
        "request_id": req["request_id"],
        "ok": True,
        "status": "completed",
        "job_id": None,
        "data": {{"ok": True}},
        "error": None,
        "duration_ms": 1,
    }}), flush=True)
""",
        encoding="utf-8",
    )
    transport = PersistentStdioTransport([sys.executable, "-u", str(script)], timeout_seconds=5.0)
    try:
        r_read = transport.request(RequestEnvelope(operation="context.list", payload={"limit": 5}))
        assert r_read.status == "completed"

        with pytest.raises(ConnectionError, match="idempotency"):
            transport.request(
                RequestEnvelope(
                    operation="eda.live_patch",
                    payload={"code": "result = {}"},
                    idempotency_key="idem-drop-1",
                )
            )
    finally:
        transport.close()


def test_parallel_probe_does_not_block_healthy_connection(tmp_path: Path) -> None:
    registry = ConnectionRegistry(tmp_path / "connections.json")
    registry.upsert(
        ConnectionSpec(
            connection_id="healthy-ads",
            eda="keysight-ads",
            kind="local",
            command=("echo", "ok"),
        )
    )
    registry.upsert(
        ConnectionSpec(
            connection_id="offline-ads",
            eda="keysight-ads",
            kind="ssh",
            host="dead-host",
            command=("echo", "dead"),
        )
    )

    class _MixedTransport:
        def __init__(self, spec: ConnectionSpec) -> None:
            self.spec = spec

        def request(self, envelope: RequestEnvelope, **_kw: Any) -> ResponseEnvelope:
            if self.spec.connection_id == "offline-ads":
                time.sleep(0.25)
                raise ConnectionError("host unreachable")
            time.sleep(0.05)
            return ResponseEnvelope(
                request_id=envelope.request_id,
                status="completed",
                data={"bridge": "ads", "bridge_version": "0.5.0a1", "sessions": []},
            )

        def close(self) -> None:
            return None

    control = ControlPlane(
        registry=registry,
        state_dir=tmp_path,
        transport_factory=lambda s: _MixedTransport(s),
    )
    try:
        t0 = time.monotonic()
        views = control.list_connections(probe=True)
        elapsed = time.monotonic() - t0
        by_id = {v["connection_id"]: v for v in views}
        assert by_id["healthy-ads"]["reachable"] is True
        assert by_id["offline-ads"]["reachable"] is False
        assert elapsed < 0.45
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

    warm = ensure_symbol_index([sdk_dir], version="ADS 2026 Update 2.1", cache_dir=cache_dir)
    assert warm["cache_hit"] is True
