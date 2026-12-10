"""Regression coverage for compact context views and explicit payload retrieval."""

import copy
import json
from pathlib import Path

import pytest

from eda_bridge_runtime.connections import ConnectionRegistry, ConnectionSpec
from eda_bridge_runtime.context_store import project_context
from eda_bridge_runtime.control_plane import ControlPlane
from eda_bridge_runtime.mcp import MCP_TOOLS, MCPHandler
from eda_bridge_runtime.protocol import ResponseEnvelope


@pytest.fixture
def large_context():
    return {
        "schema": "eda.context-ref/v1",
        "id": "abcdef",
        "uri": "eda://c/abcdef",
        "label": "JLCEDA board",
        "markdown": "[JLCEDA board](eda://c/abcdef)",
        "eda": "jlceda",
        "hostname": "test-host",
        "host": "test-host",
        "captured_at": "2026-12-10T00:00:00Z",
        "scope": "design",
        "workspace_or_project": "demo",
        "design_or_cellview": "board",
        "session": {"session_id": "test-session"},
        "target": {"document_id": "board"},
        "selection": [{"id": "R1"}],
        "summary": "One board",
        "revision": {"value": "1"},
        "save_policy": "explicit",
        "details": {
            "sch": {"tree": "x" * (500 * 1024)},
            "pcb": [{"image_png_base64": "A" * (500 * 1024), "layer": 1}],
            "library": {"preview_base64": "BBBB"},
        },
        "image_png_base64": "CCCC",
    }


@pytest.mark.parametrize("include_details", [False, True])
@pytest.mark.parametrize("include_images", [False, True])
def test_projection_flags_and_routing(large_context, include_details, include_images):
    original = copy.deepcopy(large_context)
    view = project_context(
        large_context, include_details=include_details, include_images=include_images
    )
    for key in original.keys() - {"details", "image_png_base64"}:
        assert view[key] == original[key]
    assert view["has_details"] is True
    assert view["has_image"] is True
    assert view["details_bytes"] == len(
        json.dumps(original["details"], ensure_ascii=False).encode()
    )
    assert ("details" in view) == include_details
    assert ("image_png_base64" in view) == include_images
    if include_details:
        assert view["details"]["sch"] == original["details"]["sch"]
        assert ("image_png_base64" in view["details"]["pcb"][0]) == include_images
        if include_images:
            assert view["details"] == original["details"]
            assert "image_omitted_bytes" not in view
        else:
            assert view["image_omitted_bytes"] == 500 * 1024 + 8
    else:
        assert len(json.dumps(view)) * 100 < len(json.dumps(original))
        assert "eda.context" in view["read_hint"]
    assert large_context == original


@pytest.mark.parametrize("kind", ["local", "ssh"])
def test_context_reads_keep_full_storage_and_single_live_view(
    tmp_path: Path, monkeypatch, large_context, kind
):
    registry = ConnectionRegistry(tmp_path / "connections.json")
    registry.upsert(
        ConnectionSpec(
            connection_id="test-jlc",
            eda="jlceda",
            kind=kind,
            host="test-host" if kind == "ssh" else None,
            command=("test-bridge",),
        )
    )
    control = ControlPlane(registry, state_dir=tmp_path, local_context_dirs=[])
    monkeypatch.setattr(
        control,
        "test_connection",
        lambda *a, **kw: {
            "reachable": True,
            "sessions": [{"session_id": "test-session"}],
        },
    )
    monkeypatch.setattr(
        control,
        "_send",
        lambda *a, **kw: ResponseEnvelope(
            request_id="test",
            status="completed",
            data={"contexts": [large_context]},
        ),
    )
    handler = MCPHandler(control)
    try:
        stored = control.contexts.upsert(large_context, connection_id="test-jlc")
        result = control.resolve_contexts(["abcdef", "eda://c/abcdef"])
        assert "contexts_by_id" not in result
        assert len(result["contexts"]) == 1
        assert "details" not in result["contexts"][0]
        for details, images in [(False, False), (True, False), (True, True), (False, False)]:
            recent = control.list_recent_contexts(include_details=details, include_images=images)[0]
            resolved = control.resolve_contexts(
                ["abcdef"], include_details=details, include_images=images
            )["contexts"][0]
            assert recent["has_details"] and recent["has_image"]
            assert ("details" in recent) == details
            assert ("image_png_base64" in recent) == images
            assert recent.get("details") == resolved.get("details")
        for action in ["resolve", "recent"]:
            response = handler.handle(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {
                        "name": "eda.context",
                        "arguments": {
                            "action": action,
                            "refs": ["abcdef"],
                            "include_details": True,
                            "include_images": True,
                        },
                    },
                }
            )
            payload = response["result"]["structuredContent"]["contexts"][0]
            assert payload["details"] == large_context["details"]
            assert payload["image_png_base64"] == "CCCC"
        for uri in ["eda://live/test-jlc", "eda://c/abcdef", "eda://recent"]:
            response = handler.handle(
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "resources/read",
                    "params": {"uri": uri},
                }
            )
            payload = json.loads(response["result"]["contents"][0]["text"])
            assert len(json.dumps(payload)) * 100 < len(json.dumps(large_context))
            if "live" in uri:
                assert "latest_context" not in payload
                assert "sessions" not in payload["info"]
                assert payload["sessions"] == [{"session_id": "test-session"}]
                assert payload["recent_contexts"][0]["has_details"]
        live = control.resolve_contexts(
            ["eda://live/test-jlc"], include_details=True, include_images=True
        )
        assert live["live_sessions"][0]["recent_contexts"][0]["details"] == large_context["details"]
        assert control.contexts.get("abcdef") == stored
    finally:
        control.close()


def test_context_schema_defaults():
    schema = next(tool for tool in MCP_TOOLS if tool["name"] == "eda.context")["inputSchema"]
    for name in ["include_details", "include_images"]:
        assert schema["properties"][name]["type"] == "boolean"
        assert schema["properties"][name]["default"] is False
