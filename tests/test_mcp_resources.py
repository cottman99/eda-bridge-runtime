"""Tests for the unified 5-tool MCP server + MCP Resources + Prompts (stdio & handler)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from eda_bridge_runtime.connections import ConnectionRegistry, ConnectionSpec
from eda_bridge_runtime.control_plane import ControlPlane
from eda_bridge_runtime.mcp import MCPHandler
from eda_bridge_runtime.protocol import RequestEnvelope, ResponseEnvelope

SAMPLE_CTX: dict[str, Any] = {
    "schema": "eda.context-ref/v1",
    "id": "7f3a9c",
    "uri": "eda://c/7f3a9c",
    "label": "ADS · LNA_Stage1 · R1,C2",
    "markdown": "[ADS · LNA_Stage1 · R1,C2](eda://c/7f3a9c)",
    "eda": "ads",
    "eda_version": "2026.20",
    "hostname": "local-win",
    "captured_at": "2026-12-05T08:00:00Z",
    "scope": "selection",
    "workspace_or_project": "/work/rf_demo_wrk",
    "design_or_cellview": "rf_demo_lib:LNA_Stage1:schematic",
    "editor": "schematic",
    "session": {"pid": 1001, "port": 51001, "display": None, "session_id": "ads-1001"},
    "selection": [{"name": "R1", "kind": "instance", "component": "ads_rflib:R:symbol"}],
    "branch_items": [],
    "bbox_uu": None,
    "revision": {
        "kind": "cellview_fingerprint",
        "value": "sha256:0001",
        "stat_mtime_ns": 1764921600000000000,
    },
}


class _FakeBridgeTransport:
    def __init__(self) -> None:
        self.ops: list[tuple[str, dict[str, Any], dict[str, Any]]] = []

    def request(
        self, envelope: RequestEnvelope, *, timeout_seconds: float | None = None
    ) -> ResponseEnvelope:
        del timeout_seconds
        self.ops.append((envelope.operation, dict(envelope.target), dict(envelope.payload)))
        op = envelope.operation
        if op == "bridge.info":
            data: dict[str, Any] = {
                "bridge": "ads",
                "bridge_version": "0.5.0a1",
                "eda": "ads",
                "eda_versions": ["2026.20"],
                "hostname": "local-win",
                "sessions": [{"pid": 1001}],
                "capabilities": ["live_patch", "copy_solve"],
                "prompt_hint": "Use db_uu.Transaction",
            }
            if envelope.payload.get("include_manifest"):
                data["manifest"] = {"designs": ["rf_demo_lib:LNA_Stage1:schematic"]}
            return ResponseEnvelope(request_id=envelope.request_id, status="completed", data=data)
        if op == "context.list":
            return ResponseEnvelope(
                request_id=envelope.request_id,
                status="completed",
                data={"contexts": [SAMPLE_CTX], "latest_id": "7f3a9c"},
            )
        if op == "context.get":
            ids = envelope.payload.get("ids") or []
            found = {cid: SAMPLE_CTX for cid in ids if cid == "7f3a9c"}
            missing = [cid for cid in ids if cid != "7f3a9c"]
            return ResponseEnvelope(
                request_id=envelope.request_id,
                status="completed",
                data={"contexts": found, "missing": missing},
            )
        if op == "docs.query":
            return ResponseEnvelope(
                request_id=envelope.request_id,
                status="completed",
                data={"hits": [{"path": "de/open_design.md", "title": "open_design"}]},
            )
        if op == "eda.inspect":
            return ResponseEnvelope(
                request_id=envelope.request_id,
                status="completed",
                data={"stdout": "ok", "stderr": "", "result": {"instances": 2}},
            )
        if op == "eda.live_patch":
            return ResponseEnvelope(
                request_id=envelope.request_id,
                status="completed",
                data={
                    "patch_id": "patch_01",
                    "rollback_mode": "revert_unsaved",
                    "rollback_scope": "patch_only",
                    "stdout": "",
                    "result": {"R1": "75 Ohm"},
                },
            )
        if op == "eda.rollback":
            return ResponseEnvelope(
                request_id=envelope.request_id,
                status="completed",
                data={
                    "patch_id": envelope.payload["patch_id"],
                    "rolled_back": True,
                    "rollback_mode": "revert_unsaved",
                    "detail": "reverted",
                },
            )
        raise AssertionError(f"unexpected op: {op}")

    def close(self) -> None:
        return None


def test_mcp_initialize_tools_resources_and_all_five_tools(tmp_path: Path) -> None:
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
    fake = _FakeBridgeTransport()
    control = ControlPlane(reg, state_dir=tmp_path, transport_factory=lambda _s: fake)
    handler = MCPHandler(control)
    try:
        # 1. initialize capabilities
        init = handler.handle(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2025-11-25"},
            }
        )
        assert init is not None
        assert init["result"]["capabilities"] == {
            "tools": {"listChanged": False},
            "resources": {"listChanged": True},
            "prompts": {"listChanged": False},
        }
        assert init["result"]["serverInfo"]["name"] == "eda-bridge-runtime"

        # 2. notifications return None
        assert handler.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None

        # 3. tools/list -> exact 5 tools
        tlist = handler.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        tool_names = [t["name"] for t in tlist["result"]["tools"]]
        assert tool_names == ["eda.context", "eda.docs", "eda.inspect", "eda.run", "eda.job"]

        # 4. resources/templates/list
        tpls = handler.handle(
            {"jsonrpc": "2.0", "id": 3, "method": "resources/templates/list", "params": {}}
        )
        assert tpls["result"]["resourceTemplates"][0]["uriTemplate"] == "eda://c/{id}"
        assert tpls["result"]["resourceTemplates"][0]["mimeType"] == "application/json"

        # 5. resources/list includes eda://recent, eda://connections, and eda://c/7f3a9c
        rlist = handler.handle(
            {"jsonrpc": "2.0", "id": 4, "method": "resources/list", "params": {}}
        )
        uris = [r["uri"] for r in rlist["result"]["resources"]]
        assert "eda://recent" in uris
        assert "eda://connections" in uris
        assert "eda://c/7f3a9c" in uris

        # 6. resources/read for eda://c/7f3a9c, eda://recent, eda://connections
        read_ctx = handler.handle(
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "resources/read",
                "params": {"uri": "eda://c/7f3a9c"},
            }
        )
        parsed = json.loads(read_ctx["result"]["contents"][0]["text"])
        assert parsed["id"] == "7f3a9c"
        assert parsed["design_or_cellview"] == "rf_demo_lib:LNA_Stage1:schematic"

        read_recent = handler.handle(
            {
                "jsonrpc": "2.0",
                "id": 6,
                "method": "resources/read",
                "params": {"uri": "eda://recent"},
            }
        )
        assert (
            json.loads(read_recent["result"]["contents"][0]["text"])["contexts"][0]["id"]
            == "7f3a9c"
        )

        read_conns = handler.handle(
            {
                "jsonrpc": "2.0",
                "id": 7,
                "method": "resources/read",
                "params": {"uri": "eda://connections"},
            }
        )
        assert (
            json.loads(read_conns["result"]["contents"][0]["text"])["connections"][0]["reachable"]
            is True
        )

        # Missing resource -> -32002 error
        read_missing = handler.handle(
            {
                "jsonrpc": "2.0",
                "id": 8,
                "method": "resources/read",
                "params": {"uri": "eda://c/ffffff"},
            }
        )
        assert read_missing["error"]["code"] == -32002

        # 7. Tool calls: eda.context(refs=markdown, include_manifest=True)
        c_call = handler.handle(
            {
                "jsonrpc": "2.0",
                "id": 9,
                "method": "tools/call",
                "params": {
                    "name": "eda.context",
                    "arguments": {
                        "action": "resolve",
                        "refs": ["[ADS · LNA_Stage1 · R1,C2](eda://c/7f3a9c)"],
                        "include_manifest": True,
                    },
                },
            }
        )
        sc = c_call["result"]["structuredContent"]
        assert sc["contexts"][0]["id"] == "7f3a9c"
        assert sc["manifests"]["local-ads"]["designs"] == ["rf_demo_lib:LNA_Stage1:schematic"]

        # 8. eda.docs auto-routed from ref
        d_call = handler.handle(
            {
                "jsonrpc": "2.0",
                "id": 10,
                "method": "tools/call",
                "params": {
                    "name": "eda.docs",
                    "arguments": {
                        "action": "query",
                        "query": "open_design",
                        "ref": "eda://c/7f3a9c",
                    },
                },
            }
        )
        assert d_call["result"]["structuredContent"]["hits"][0]["title"] == "open_design"

        # 9. eda.inspect routed from ref
        i_call = handler.handle(
            {
                "jsonrpc": "2.0",
                "id": 11,
                "method": "tools/call",
                "params": {
                    "name": "eda.inspect",
                    "arguments": {"code": "result = {'instances': 2}", "ref": "7f3a9c"},
                },
            }
        )
        assert i_call["result"]["structuredContent"]["result"] == {"instances": 2}

        # 10. eda.run(mode="live_patch") + eda.job(action="rollback")
        r_call = handler.handle(
            {
                "jsonrpc": "2.0",
                "id": 12,
                "method": "tools/call",
                "params": {
                    "name": "eda.run",
                    "arguments": {
                        "mode": "live_patch",
                        "code": "result = {'R1': '75 Ohm'}",
                        "ref": "eda://c/7f3a9c",
                    },
                },
            }
        )
        patch_id = r_call["result"]["structuredContent"]["patch_id"]
        assert patch_id == "patch_01"

        rb_call = handler.handle(
            {
                "jsonrpc": "2.0",
                "id": 13,
                "method": "tools/call",
                "params": {
                    "name": "eda.job",
                    "arguments": {"action": "rollback", "patch_id": patch_id},
                },
            }
        )
        assert rb_call["result"]["structuredContent"]["rolled_back"] is True

        # 11. prompts/list & prompts/get
        plist = handler.handle({"jsonrpc": "2.0", "id": 14, "method": "prompts/list", "params": {}})
        assert sorted(p["name"] for p in plist["result"]["prompts"]) == [
            "ads-minimal",
            "ansysem-minimal",
        ]
        pget = handler.handle(
            {"jsonrpc": "2.0", "id": 15, "method": "prompts/get", "params": {"name": "ads-minimal"}}
        )
        assert "eda://c/<id>" in pget["result"]["messages"][0]["content"]["text"]
    finally:
        control.close()


def test_mcp_stdio_cli_roundtrip_without_surface_flag(tmp_path: Path) -> None:
    reg_path = tmp_path / "connections.json"
    reg_path.write_text(json.dumps({"schema_version": 2, "connections": []}), encoding="utf-8")
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "eda_bridge_runtime.cli",
            "mcp",
            "serve",
            "--registry",
            str(reg_path),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )
    assert proc.stdin is not None and proc.stdout is not None
    try:

        def rpc(req_id: int, method: str, params: dict[str, Any]) -> dict[str, Any]:
            proc.stdin.write(
                json.dumps({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
                + "\n"
            )
            proc.stdin.flush()
            return json.loads(proc.stdout.readline())

        init = rpc(1, "initialize", {"protocolVersion": "2025-11-25"})
        assert init["result"]["serverInfo"]["name"] == "eda-bridge-runtime"
        tools = rpc(2, "tools/list", {})
        assert [t["name"] for t in tools["result"]["tools"]] == [
            "eda.context",
            "eda.docs",
            "eda.inspect",
            "eda.run",
            "eda.job",
        ]
        tpls = rpc(3, "resources/templates/list", {})
        assert tpls["result"]["resourceTemplates"][0]["uriTemplate"] == "eda://c/{id}"
    finally:
        proc.stdin.close()
        proc.wait(timeout=5)
