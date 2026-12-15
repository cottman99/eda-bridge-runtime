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


def test_mirror_disconnect_and_same_id_reconfiguration(tmp_path, monkeypatch):
    from dataclasses import replace

    import eda_bridge_runtime.control_plane as cp

    reg = ConnectionRegistry(tmp_path / "config.json")
    spec = ConnectionSpec(
        connection_id="hf", eda="hfss", kind="ssh", host="linux", command=("old",)
    )
    reg.upsert(spec)
    copied, expired, closed = [], [], []
    old = _StubTransport(["", "abc123"])
    new = _StubTransport(["123456", "789abc"])
    old.close = lambda: closed.append(True)
    monkeypatch.setattr(
        cp, "expire_mirrored_clipboard", lambda text: expired.append(text) or True, raising=False
    )
    control = ControlPlane(
        reg,
        state_dir=tmp_path,
        transport_factory=lambda s: old if s.command == ("old",) else new,
        clipboard_writer=lambda text: copied.append(text) or True,
    )
    try:
        tick = control.mirror_remote_clipboard_once
        assert tick() == []
        assert tick()[0]["id"] == "abc123"

        def offline(*args, **kwargs):
            raise TimeoutError()

        old.request = offline
        assert tick() == []
        assert expired == copied
        reg.upsert(replace(spec, command=("new",)))
        assert tick() == [] and closed == [True]
        assert tick()[0]["id"] == "789abc"
        assert len(copied) == 2
    finally:
        control.close()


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
        assert health["version"] == "0.6.0a7.post1"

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
        with pytest.raises(urllib.error.HTTPError) as error:
            opener.open(rb_req, timeout=15)
        assert error.value.code == 409
        assert json.loads(error.value.read())["error"]["code"] == "unsupported_operation"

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

        init_req = urllib.request.Request(
            f"{info['api_url']}/mcp",
            method="POST",
            data=json.dumps({"jsonrpc": "2.0", "id": 2, "method": "initialize"}).encode(),
            headers=headers,
        )
        with opener.open(init_req, timeout=15) as resp:
            initialized = json.loads(resp.read())
        assert initialized["result"]["capabilities"]["resources"] == {"listChanged": False}

        # 7. GET /ui is minimal and free of legacy focus/lock/staging/edit_policy chrome
        with opener.open(f"{info['api_url']}/ui?token={info['token']}", timeout=15) as resp:
            html = resp.read().decode("utf-8")
        assert "CONNECTIONS" in html
        assert "ACTIVE JOBS" not in html
        assert "/v1/jobs" not in html
        assert "patch.rolled_back" not in html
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


def test_opt_in_remote_clipboard_mirror_retries_after_clipboard_write_failure(
    tmp_path: Path,
) -> None:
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
    attempts: list[str] = []
    outcomes = iter([False, True])

    def _flaky_writer(text: str) -> bool:
        attempts.append(text)
        return next(outcomes)

    stub = _StubTransport(["", "abc123", "abc123", "abc123"])
    control = ControlPlane(
        reg,
        state_dir=tmp_path,
        transport_factory=lambda _s: stub,
        clipboard_writer=_flaky_writer,
    )
    try:
        # Tick 1 seeds empty baseline on a fresh remote host.
        assert control.mirror_remote_clipboard_once() == []

        # Tick 2 sees abc123, clipboard is locked -> fails without consuming abc123.
        first = control.mirror_remote_clipboard_once()
        assert len(first) == 1
        assert first[0]["id"] == "abc123"
        assert first[0]["clipboard_written"] is False
        assert len(attempts) == 1

        # Tick 3 retries abc123, succeeds, and advances _seen_latest_ids.
        second = control.mirror_remote_clipboard_once()
        assert len(second) == 1
        assert second[0]["id"] == "abc123"
        assert second[0]["clipboard_written"] is True
        assert len(attempts) == 2

        # Tick 4 sees the already-mirrored abc123 and skips it.
        assert control.mirror_remote_clipboard_once() == []
        assert len(attempts) == 2
    finally:
        control.close()


def test_local_context_dir_ingestion_refreshes_replaced_same_id_file(tmp_path: Path) -> None:
    import os

    ctx_dir = tmp_path / "local-contexts"
    ctx_dir.mkdir()
    reg = ConnectionRegistry(tmp_path / "connections.json")
    control = ControlPlane(reg, state_dir=tmp_path / "state", local_context_dirs=[ctx_dir])
    try:
        first = _ctx("abc123", host="local-win")
        first["label"] = "HFSS · PatchAnt · Port1"
        first["branch_items"] = ["Port1"]
        target = ctx_dir / "abc123.json"
        tmp1 = ctx_dir / ".abc123.1.tmp"
        tmp1.write_text(json.dumps(first), encoding="utf-8")
        os.replace(tmp1, target)

        assert control._ingest_local_context_dirs() == 1
        cached1 = control.contexts.get("abc123")
        assert cached1 is not None
        assert cached1["branch_items"] == ["Port1"]

        # Atomically replace the same <id>.json with updated details (even same byte size).
        updated = _ctx("abc123", host="local-win")
        updated["label"] = "HFSS · PatchAnt · Port2"
        updated["branch_items"] = ["Port2"]
        tmp2 = ctx_dir / ".abc123.2.tmp"
        tmp2.write_text(json.dumps(updated), encoding="utf-8")
        os.replace(tmp2, target)

        assert control._ingest_local_context_dirs() == 1
        cached2 = control.contexts.get("abc123")
        assert cached2 is not None
        assert cached2["branch_items"] == ["Port2"]
        assert cached2["label"] == "HFSS · PatchAnt · Port2"

        # No-op when unchanged.
        assert control._ingest_local_context_dirs() == 0
    finally:
        control.close()
