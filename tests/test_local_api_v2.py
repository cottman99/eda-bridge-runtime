"""Tests for LocalAPIServer HTTP routes, SSE, opt-in clipboard mirroring, and minimal /ui."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from eda_bridge_runtime.connections import ConnectionRegistry, ConnectionSpec
from eda_bridge_runtime.control_plane import ControlPlane
from eda_bridge_runtime.local_api import LocalAPIServer
from eda_bridge_runtime.protocol import RequestEnvelope, ResponseEnvelope


def _no_proxy_opener():
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _ctx(cid: str, *, host: str = "lab-gpu") -> dict[str, Any]:
    label = f"HFSS@{host} · PatchAnt · Port1"
    return {
        "schema": "eda.context-ref/v1",
        "id": cid,
        "uri": f"eda://c/{cid}",
        "label": label,
        "markdown": f"[{label}](eda://c/{cid})",
        "eda": "hfss",
        "eda_version": "2026.1",
        "hostname": host,
        "captured_at": "2026-12-05T08:05:00Z",
        "scope": "branch",
        "workspace_or_project": "/sim/PatchAnt.aedt",
        "design_or_cellview": "HFSSDesign1",
        "editor": "3D Modeler",
        "session": {"pid": 2002, "port": 50051, "display": ":10", "session_id": "aedt-2002"},
        "selection": [],
        "branch_items": ["Port1"],
        "bbox_uu": None,
        "revision": {"kind": "stat_revision", "value": "mtime:1", "stat_mtime_ns": 1},
    }


class _StubTransport:
    def __init__(self, latest_seq: list[str]) -> None:
        self.latest_seq = list(latest_seq)
        self.idx = 0

    def request(
        self, envelope: RequestEnvelope, *, timeout_seconds: float | None = None
    ) -> ResponseEnvelope:
        del timeout_seconds
        op = envelope.operation
        if op == "bridge.info":
            return ResponseEnvelope(
                request_id=envelope.request_id,
                status="completed",
                data={"bridge": "ansysem", "bridge_version": "0.5.0a1", "sessions": []},
            )
        if op == "context.list":
            cid = self.latest_seq[min(self.idx, len(self.latest_seq) - 1)]
            self.idx += 1
            return ResponseEnvelope(
                request_id=envelope.request_id,
                status="completed",
                data={"contexts": [_ctx(cid)] if cid else [], "latest_id": cid},
            )
        if op == "context.get":
            ids = envelope.payload.get("ids") or []
            return ResponseEnvelope(
                request_id=envelope.request_id,
                status="completed",
                data={"contexts": {cid: _ctx(cid) for cid in ids}, "missing": []},
            )
        if op == "eda.live_patch":
            return ResponseEnvelope(
                request_id=envelope.request_id,
                status="completed",
                data={
                    "patch_id": "patch_99",
                    "rollback_mode": "delete_branch",
                    "rollback_scope": "patch_only",
                    "stdout": "",
                    "result": {"ok": True},
                },
            )
        if op == "eda.copy_solve":
            return ResponseEnvelope(
                request_id=envelope.request_id,
                status="accepted",
                job_id="job_77",
                data={"patch_id": "patch_77", "job_id": "job_77", "stage_dir": "/tmp/stage_77"},
            )
        if op == "job.cancel":
            return ResponseEnvelope(
                request_id=envelope.request_id,
                status="completed",
                job_id=envelope.payload["job_id"],
                data={
                    "job_id": envelope.payload["job_id"],
                    "status": "cancelled",
                    "cancelled": True,
                },
            )
        if op == "eda.rollback":
            return ResponseEnvelope(
                request_id=envelope.request_id,
                status="completed",
                data={
                    "patch_id": envelope.payload["patch_id"],
                    "rolled_back": True,
                    "rollback_mode": "delete_branch",
                    "detail": "branch removed",
                },
            )
        raise AssertionError(op)

    def close(self) -> None:
        return None


def test_local_api_routes_no_default_polling_and_minimal_ui(tmp_path: Path) -> None:
    reg = ConnectionRegistry(tmp_path / "connections.json")
    reg.upsert(
        ConnectionSpec(
            connection_id="ssh-hfss",
            eda="ansys-electronics-desktop",
            kind="ssh",
            host="lab-gpu",
            command=("python3", "-m", "ansysem_agent_bridge", "runtime", "serve"),
        )
    )
    stub = _StubTransport(["9b4e10"])
    control = ControlPlane(reg, state_dir=tmp_path, transport_factory=lambda _s: stub)
    srv = LocalAPIServer(control, port=0, state_path=tmp_path / "server.json")
    info = srv.start(write_state=False)
    opener = _no_proxy_opener()
    headers = {"Authorization": f"Bearer {info['token']}", "Content-Type": "application/json"}

    try:
        # 0. Zero default background polling thread when mirror_remote_clipboard=False!
        assert srv._mirror_thread is None

        # 1. GET /v1/health (no auth required)
        with opener.open(f"{info['api_url']}/v1/health", timeout=15) as resp:
            health = json.loads(resp.read().decode("utf-8"))
        assert health["ok"] is True
        assert health["protocol"] == 2
        assert health["version"] == "0.6.0a1"

        # 2. Unauthorized check
        with pytest.raises(urllib.error.HTTPError) as exc:
            opener.open(f"{info['api_url']}/v1/connections", timeout=15)
        assert exc.value.code == 401

        # 3. GET /v1/connections & POST /v1/connections/test
        req = urllib.request.Request(f"{info['api_url']}/v1/connections", headers=headers)
        with opener.open(req, timeout=15) as resp:
            conns = json.loads(resp.read().decode("utf-8"))
        assert conns["connections"][0]["connection_id"] == "ssh-hfss"

        test_req = urllib.request.Request(
            f"{info['api_url']}/v1/connections/test",
            method="POST",
            data=json.dumps({"connection_id": "ssh-hfss"}).encode("utf-8"),
            headers=headers,
        )
        with opener.open(test_req, timeout=15) as resp:
            tested = json.loads(resp.read().decode("utf-8"))
        assert tested["reachable"] is True

        # 4. POST /v1/contexts (cache one) + GET /v1/contexts + GET /v1/contexts/<id>
        post_ctx = urllib.request.Request(
            f"{info['api_url']}/v1/contexts",
            method="POST",
            data=json.dumps(_ctx("7f3a9c")).encode("utf-8"),
            headers=headers,
        )
        with opener.open(post_ctx, timeout=15) as resp:
            assert json.loads(resp.read().decode("utf-8"))["id"] == "7f3a9c"

        get_one = urllib.request.Request(f"{info['api_url']}/v1/contexts/7f3a9c", headers=headers)
        with opener.open(get_one, timeout=15) as resp:
            assert json.loads(resp.read().decode("utf-8"))["uri"] == "eda://c/7f3a9c"

        # 5. Jobs + cancel + patch rollback routes
        patch_res = control.run(mode="live_patch", code="result = {}", connection="ssh-hfss")
        solve_res = control.run(mode="copy_solve", code="result = {}", connection="ssh-hfss")
        assert patch_res["patch_id"] == "patch_99"
        assert solve_res["job_id"] == "job_77"

        get_jobs = urllib.request.Request(f"{info['api_url']}/v1/jobs", headers=headers)
        with opener.open(get_jobs, timeout=15) as resp:
            jobs_list = json.loads(resp.read().decode("utf-8"))["jobs"]
        assert len(jobs_list) == 2

        cancel_req = urllib.request.Request(
            f"{info['api_url']}/v1/jobs/job_77/cancel",
            method="POST",
            data=b"{}",
            headers=headers,
        )
        with opener.open(cancel_req, timeout=15) as resp:
            assert json.loads(resp.read().decode("utf-8"))["cancelled"] is True

        rb_req = urllib.request.Request(
            f"{info['api_url']}/v1/patches/patch_99/rollback",
            method="POST",
            data=b"{}",
            headers=headers,
        )
        with opener.open(rb_req, timeout=15) as resp:
            assert json.loads(resp.read().decode("utf-8"))["rolled_back"] is True

        # 6. POST /mcp Streamable HTTP
        mcp_req = urllib.request.Request(
            f"{info['api_url']}/mcp",
            method="POST",
            data=json.dumps(
                {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
            ).encode("utf-8"),
            headers=headers,
        )
        with opener.open(mcp_req, timeout=15) as resp:
            mcp_data = json.loads(resp.read().decode("utf-8"))
        assert len(mcp_data["result"]["tools"]) == 5

        # 7. GET /ui is minimal and free of legacy focus/lock/staging/edit_policy chrome
        with opener.open(f"{info['api_url']}/ui?token={info['token']}", timeout=15) as resp:
            html = resp.read().decode("utf-8")
        assert "CONNECTIONS" in html
        assert "ACTIVE JOBS" in html
        assert "RECENT COPIES" in html
        for forbidden in ("edit_policy", "SOFT FOCUS", "LOCK TARGET", "/v1/staging", "/v1/focus"):
            assert forbidden not in html

        # 8. DELETE /v1/connections/ssh-hfss
        del_req = urllib.request.Request(
            f"{info['api_url']}/v1/connections/ssh-hfss", method="DELETE", headers=headers
        )
        with opener.open(del_req, timeout=15) as resp:
            assert json.loads(resp.read().decode("utf-8"))["removed"] is True
        assert reg.list() == []
    finally:
        srv.stop()
        control.close()


def test_opt_in_remote_clipboard_mirror_never_clobbers_on_first_tick(tmp_path: Path) -> None:
    reg = ConnectionRegistry(tmp_path / "connections.json")
    reg.upsert(
        ConnectionSpec(
            connection_id="ssh-hfss",
            eda="ansys-electronics-desktop",
            kind="ssh",
            host="lab-gpu",
            command=("python3", "-m", "ansysem_agent_bridge", "runtime", "serve"),
        )
    )
    copied: list[str] = []
    stub = _StubTransport(["aa1111", "bb2222"])
    control = ControlPlane(
        reg,
        state_dir=tmp_path,
        transport_factory=lambda _s: stub,
        clipboard_writer=lambda text: copied.append(text) or True,
    )
    try:
        # Tick 1 seeds latest_id without overwriting user clipboard
        assert control.mirror_remote_clipboard_once() == []
        assert copied == []

        # Tick 2 sees a newly captured context and mirrors its capsule-ready copy link!
        mirrored = control.mirror_remote_clipboard_once()
        assert len(mirrored) == 1
        assert mirrored[0]["id"] == "bb2222"
        assert copied == [
            "[HFSS@lab-gpu · PatchAnt · Port1](mcp-resource://eda-bridge-runtime/eda%3A%2F%2Fc%2Fbb2222)"
        ]
        assert mirrored[0]["copy_link"] == copied[0]
    finally:
        control.close()


def test_opt_in_remote_clipboard_mirror_captures_first_copy_on_fresh_remote_host(
    tmp_path: Path,
) -> None:
    reg = ConnectionRegistry(tmp_path / "connections.json")
    reg.upsert(
        ConnectionSpec(
            connection_id="ssh-virtuoso",
            eda="cadence-virtuoso",
            kind="ssh",
            host="eda-linux",
            command=("python3", "-m", "virtuoso_agent_bridge", "runtime", "serve"),
        )
    )
    copied: list[str] = []
    # Tick 1 sees an empty fresh server (""), Tick 2 sees the user's very first capture ("cc3333").
    stub = _StubTransport(["", "cc3333"])
    control = ControlPlane(
        reg,
        state_dir=tmp_path,
        transport_factory=lambda _s: stub,
        clipboard_writer=lambda text: copied.append(text) or True,
    )
    try:
        assert control.mirror_remote_clipboard_once() == []
        assert copied == []

        mirrored = control.mirror_remote_clipboard_once()
        assert len(mirrored) == 1
        assert mirrored[0]["id"] == "cc3333"
        assert copied == [
            "[HFSS@lab-gpu · PatchAnt · Port1](mcp-resource://eda-bridge-runtime/eda%3A%2F%2Fc%2Fcc3333)"
        ]
    finally:
        control.close()


def test_local_api_mentions_endpoint_returns_captures_and_live_connections(tmp_path: Path) -> None:
    reg = ConnectionRegistry(tmp_path / "connections.json")
    reg.upsert(
        ConnectionSpec(
            connection_id="local-ads",
            eda="keysight-ads",
            kind="local",
            command=("python", "-m", "ads_agent_bridge", "runtime", "serve"),
            version="2026.20",
        )
    )
    stub = _StubTransport(["cc3333"])
    control = ControlPlane(reg, state_dir=tmp_path, transport_factory=lambda _s: stub)
    server = LocalAPIServer(control, port=0, token="tok-mentions", state_path=tmp_path / "srv.json")
    info = server.start(write_state=False)
    try:
        req = urllib.request.Request(
            f"{info['api_url']}/v1/mentions?query=",
            headers={"Authorization": "Bearer tok-mentions"},
        )
        with _no_proxy_opener().open(req, timeout=15) as resp:
            status = resp.status
            data = json.loads(resp.read().decode("utf-8"))
        assert status == 200
        uris = [item["resourceUri"] for item in data["items"]]
        assert "eda://c/cc3333" in uris
        assert "eda://live/local-ads" in uris
        capture = next(item for item in data["items"] if item["resourceUri"] == "eda://c/cc3333")
        assert capture["copy_link"].startswith("[HFSS@lab-gpu · PatchAnt · Port1](mcp-resource://")
    finally:
        server.stop()
        control.close()
