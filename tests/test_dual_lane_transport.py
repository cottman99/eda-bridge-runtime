"""Proof that DualLaneTransport isolates slow exec operations from fast control ops."""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

from eda_bridge_runtime.protocol import RequestEnvelope, ResponseEnvelope
from eda_bridge_runtime.transport import DualLaneTransport, PersistentStdioTransport


def test_dual_lane_fast_ops_never_block_behind_slow_exec_lane(tmp_path: Path) -> None:
    worker_script = tmp_path / "dual_worker.py"
    worker_script.write_text(
        """
import json, os, sys, time

pid = os.getpid()
for line in sys.stdin:
    req = json.loads(line)
    if req.get("protocol") == "eda-runtime.handshake/v2":
        print(json.dumps({
            "protocol": "eda-runtime.handshake/v2",
            "version": 2,
            "bridge": "test",
            "bridge_version": "0.5.0a1",
            "fast_ops": [
                "bridge.info", "context.list", "context.get",
                "docs.status", "docs.query", "docs.get", "docs.symbol",
                "job.status", "job.cancel"
            ]
        }), flush=True)
        continue
    op = req["operation"]
    is_manifest = op == "bridge.info" and req.get("payload", {}).get("include_manifest")
    if op == "eda.inspect" or is_manifest:
        time.sleep(0.8)
    print(json.dumps({
        "protocol": "eda-runtime.response/v2",
        "request_id": req["request_id"],
        "ok": True,
        "status": "completed",
        "job_id": None,
        "data": {"op": op, "pid": pid},
        "error": None,
        "duration_ms": 1,
    }), flush=True)
""",
        encoding="utf-8",
    )

    transport = DualLaneTransport(
        lambda: PersistentStdioTransport(
            [sys.executable, "-u", str(worker_script)], timeout_seconds=10
        )
    )
    try:
        # Warm up both lanes lazily: initially neither subprocess exists.
        assert transport._fast_lane is None
        assert transport._exec_lane is None

        exec_result: list[ResponseEnvelope] = []
        exec_started = threading.Event()

        def _run_slow_exec() -> None:
            exec_started.set()
            resp = transport.request(
                RequestEnvelope(operation="eda.inspect", payload={"code": "result = 1"})
            )
            exec_result.append(resp)

        t = threading.Thread(target=_run_slow_exec)
        t.start()
        assert exec_started.wait(2.0)
        time.sleep(0.1)  # Ensure slow exec request is actively sleeping inside exec lane

        t0 = time.monotonic()
        fast_resp = transport.request(
            RequestEnvelope(operation="context.list", payload={"limit": 5})
        )
        fast_elapsed = time.monotonic() - t0

        t.join(timeout=5.0)
        assert not t.is_alive()
        assert len(exec_result) == 1

        # Fast op must finish well before the 0.8s exec sleep finishes, and on a distinct PID!
        assert fast_resp.ok is True
        assert fast_elapsed < 0.45
        assert fast_resp.data["pid"] != exec_result[0].data["pid"]

        # Verify bridge.info(include_manifest=True) uses exec PID vs fast PID for bridge.info().
        info_fast = transport.request(
            RequestEnvelope(operation="bridge.info", payload={"include_manifest": False})
        )
        info_manifest = transport.request(
            RequestEnvelope(operation="bridge.info", payload={"include_manifest": True})
        )
        assert info_fast.data["pid"] == fast_resp.data["pid"]
        assert info_manifest.data["pid"] == exec_result[0].data["pid"]
    finally:
        transport.close()
