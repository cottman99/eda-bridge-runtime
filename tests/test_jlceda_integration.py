"""Tests for JLCEDA Pro / EasyEDA Pro integration in eda-bridge-runtime."""

from __future__ import annotations

import io
import json
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from eda_bridge_runtime.connections import ConnectionRegistry, normalize_eda_name
from eda_bridge_runtime.control_plane import (
    ControlPlane,
    _default_local_bridge_context_dirs,
    _eda_display_prefix,
)
from eda_bridge_runtime.local_api import LocalAPIServer, _allowed_origin, _read_chunked_body


def test_jlceda_aliases_and_display_prefixes() -> None:
    for alias in (
        "jlceda",
        "jlceda-pro",
        "easyeda",
        "easyeda-pro",
        "lceda-pro",
        "jlceda-sch",
        "jlceda-pcb",
        "jlceda-lib",
    ):
        assert normalize_eda_name(alias) == "jlceda"

    assert _eda_display_prefix("jlceda") == "JLCEDA"
    assert _eda_display_prefix("jlceda-sch") == "JLCEDA SCH"
    assert _eda_display_prefix("jlceda-pcb") == "JLCEDA PCB"
    assert _eda_display_prefix("jlceda-lib") == "JLCEDA LIB"
    assert _eda_display_prefix("easyeda-pro") == "JLCEDA"


def test_jlceda_context_dir_and_cors_origins(monkeypatch: Any, tmp_path: Path) -> None:
    monkeypatch.setenv("JLCEDA_AGENT_HOME", str(tmp_path / "jlc_home"))
    dirs = _default_local_bridge_context_dirs()
    assert (tmp_path / "jlc_home" / "contexts") in dirs

    assert _allowed_origin("https://pro.lceda.cn") == "https://pro.lceda.cn"
    assert _allowed_origin("https://pro.easyeda.com") == "https://pro.easyeda.com"
    assert _allowed_origin("https://evil.example.com") is None


@pytest.mark.parametrize("chunked", [False, True])
def test_post_contexts_with_copy_to_clipboard(
    monkeypatch: Any, tmp_path: Path, chunked: bool
) -> None:
    copied_values: list[str] = []
    monkeypatch.setattr(
        "eda_bridge_runtime.local_api.write_local_clipboard",
        lambda text, **kw: copied_values.append(text) or True,
    )
    reg = ConnectionRegistry(tmp_path / "connections.json")
    ctrl = ControlPlane(
        registry=reg,
        state_dir=tmp_path,
        local_context_dirs=(),
    )
    srv = LocalAPIServer(
        ctrl,
        port=0,
        token="tok-test-jlc",
        state_path=tmp_path / "server.json",
    )
    srv.start(write_state=False)
    try:
        payload = {
            "schema": "eda.context-ref/v1",
            "id": "a1b2c3",
            "uri": "eda://c/a1b2c3",
            "eda": "jlceda-pcb",
            "eda_version": "4.1.126",
            "hostname": "localhost",
            "scope": "selection",
            "workspace_or_project": "MainProject",
            "design_or_cellview": "MainBoard",
            "editor": "pcb",
            "label": "JLCEDA PCB · MainBoard · USB_DP,USB_DM",
            "markdown": "[JLCEDA PCB · MainBoard · USB_DP,USB_DM](eda://c/a1b2c3)",
            "captured_at": "2026-12-09T08:00:00Z",
            "session": {"document_uuid": "doc-pcb-1", "tab_id": "tab-1"},
            "selection": [{"kind": "track", "id": "t1", "name": "USB_DP"}],
            "branch_items": [],
            "bbox_uu": None,
            "revision": {"document_uuid": "doc-pcb-1"},
            "summary": "[JLCEDA:PCB] USB_DP/USB_DM 34.2mm",
            "details": {"diff_pair": "USB_90R", "delta_mm": 0.37},
            "copy_to_clipboard": True,
        }
        raw = json.dumps(payload, ensure_ascii=False).encode()
        split = raw.index("·".encode()) + 1
        req = urllib.request.Request(
            f"{srv.base_url}/v1/contexts",
            data=iter([raw[:split], raw[split:]]) if chunked else raw,
            headers={
                "Authorization": "Bearer tok-test-jlc",
                "Content-Type": "application/json",
                "Origin": "https://pro.lceda.cn",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            assert resp.status == 200
            assert resp.headers.get("Access-Control-Allow-Origin") == "https://pro.lceda.cn"
            body = json.loads(resp.read().decode("utf-8"))
        assert body["id"] == "a1b2c3"
        assert body["clipboard_copied"] is True
        assert body["summary"] == "[JLCEDA:PCB] USB_DP/USB_DM 34.2mm"
        assert body["details"]["diff_pair"] == "USB_90R"
        assert "mcp-resource://eda-bridge-runtime/eda%3A%2F%2Fc%2Fa1b2c3" in body["copy_link"]
        assert copied_values == [body["copy_link"]]
    finally:
        srv.stop()
        ctrl.close()


@pytest.mark.parametrize(
    "raw",
    [b"-1\r\n", b"400001\r\n", b"2\r\nx", b"1\r\nx..\r\n", b"0\r\n", b"0;" + b"x" * 4096],
)
def test_chunk_limits(raw: bytes) -> None:
    with pytest.raises(ValueError):
        _read_chunked_body(io.BytesIO(raw))


def test_chunk_trailers() -> None:
    data = b"2;x\r\n{}\r\n0\r\nX-Test: ignored\r\n\r\nnext"
    stream = io.BytesIO(data)
    assert _read_chunked_body(stream) == b"{}"
    assert stream.read() == b"next"
