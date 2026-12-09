"""Targeted verification for Cadence Virtuoso / Maestro / ViVA adaptation in eda-bridge-runtime."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from eda_bridge_runtime import cli
from eda_bridge_runtime.connections import ConnectionRegistry, ConnectionSpec, normalize_eda_name
from eda_bridge_runtime.control_plane import (
    ControlPlane,
    _default_local_bridge_context_dirs,
    _eda_display_prefix,
)
from eda_bridge_runtime.local_api import LocalAPIServer
from eda_bridge_runtime.mcp import OPENAI_MENTIONS_CAPABILITY, MCPHandler
from eda_bridge_runtime.protocol import RequestEnvelope, ResponseEnvelope
from eda_bridge_runtime.provisioner import (
    _REMOTE_PROBE_SH,
    _locate_package_root,
    build_stdlib_bundle,
    connect_local_targets,
    discover_local_targets,
    provision_ssh_host,
)


def _virt_ctx(
    cid: str,
    *,
    eda: str = "virtuoso",
    label_prefix: str = "Virtuoso",
    host: str = "eda-cluster",
    design: str = "work_lib:ota_top:schematic",
) -> dict[str, Any]:
    label = f"{label_prefix}@{host} · ota_top · M0"
    return {
        "schema": "eda.context-ref/v1",
        "id": cid,
        "uri": f"eda://c/{cid}",
        "label": label,
        "markdown": f"[{label}](eda://c/{cid})",
        "eda": eda,
        "eda_version": "IC6.1.8",
        "hostname": host,
        "captured_at": "2026-12-06T08:00:00Z",
        "scope": "selection",
        "workspace_or_project": "/work/ota_lib",
        "design_or_cellview": design,
        "editor": "schematic",
        "session": {"pid": 48210, "sock": "/tmp/48210.sock", "display": ":12.0"},
        "selection": [{"name": "M0", "kind": "instance"}],
        "branch_items": [],
        "bbox_uu": [-0.5, -0.25, 0.5, 0.25],
        "revision": {"kind": "mtime_fingerprint", "value": "1733472700:modified=false"},
    }


def test_normalize_eda_name_unifies_virtuoso_aliases_and_registry_resolve(tmp_path: Path) -> None:
    aliases = (
        "cadence-virtuoso",
        "cadence_virtuoso",
        "cadence virtuoso",
        "virtuoso",
        "virtuoso-ic",
        "ic",
        "maestro",
        "adexl",
        "ade-xl",
        "ade-assembler",
        "ade-explorer",
        "viva",
        "spectre",
        "ocean",
    )
    for alias in aliases:
        assert normalize_eda_name(alias) == "virtuoso"
        assert normalize_eda_name(f"  {alias.upper()}  ") == "virtuoso"

    reg = ConnectionRegistry(tmp_path / "connections.json")
    reg.upsert(
        ConnectionSpec(
            connection_id="local-virtuoso",
            eda="cadence-virtuoso",
            kind="local",
            command=("python3", "-m", "virtuoso_agent_bridge", "runtime", "serve"),
        )
    )
    for req_eda in ("cadence-virtuoso", "virtuoso", "maestro", "adexl", "viva", "spectre", "ocean"):
        assert reg.resolve(eda=req_eda).connection_id == "local-virtuoso"


def test_eda_display_prefix_distinguishes_virtuoso_maestro_viva_and_host() -> None:
    assert _eda_display_prefix("virtuoso") == "Virtuoso"
    assert _eda_display_prefix("cadence-virtuoso") == "Virtuoso"
    assert _eda_display_prefix("ic") == "Virtuoso"
    assert _eda_display_prefix("virtuoso-ic") == "Virtuoso"
    assert _eda_display_prefix("spectre") == "Virtuoso"
    assert _eda_display_prefix("ocean") == "Virtuoso"

    for mae in ("maestro", "Maestro", "adexl", "ade-xl", "ade-explorer", "ade-assembler"):
        assert _eda_display_prefix(mae) == "Maestro"
        assert _eda_display_prefix(mae, host="u@eda-node.lab.local") == "Maestro@eda-node"

    assert _eda_display_prefix("viva") == "ViVA"
    assert _eda_display_prefix("ViVA", host="eda-node.lab.local") == "ViVA@eda-node"
    assert _eda_display_prefix("cadence-virtuoso", host="user@sim-01") == "Virtuoso@sim-01"


def test_default_context_dirs_zero_rpc_ingest_and_local_connection_routing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("VIRTUOSO_AGENT_DATA_DIR", raising=False)
    monkeypatch.delenv("VIRTUOSO_AGENT_HOME", raising=False)
    dirs_default = _default_local_bridge_context_dirs()
    assert Path.home() / ".virtuoso-agent" / "contexts" in dirs_default

    home_dir = tmp_path / "virt_home"
    monkeypatch.setenv("VIRTUOSO_AGENT_HOME", str(home_dir))
    assert home_dir / "contexts" in _default_local_bridge_context_dirs()

    data_dir = tmp_path / "virt_data"
    monkeypatch.setenv("VIRTUOSO_AGENT_DATA_DIR", str(data_dir))
    assert data_dir / "contexts" in _default_local_bridge_context_dirs()

    ctx_dir = data_dir / "contexts"
    ctx_dir.mkdir(parents=True)
    ctx_v = _virt_ctx("v11111", eda="virtuoso", label_prefix="Virtuoso")
    ctx_m = _virt_ctx("m22222", eda="maestro", label_prefix="Maestro", design="amp:tb:maestro")
    ctx_w = _virt_ctx("w33333", eda="viva", label_prefix="ViVA", design="amp:tb:tran")
    for item in (ctx_v, ctx_m, ctx_w):
        (ctx_dir / f"{item['id']}.json").write_text(json.dumps(item), encoding="utf-8")

    reg = ConnectionRegistry(tmp_path / "connections.json")
    reg.upsert(
        ConnectionSpec(
            connection_id="local-virtuoso",
            eda="cadence-virtuoso",
            kind="local",
            command=("python3", "-m", "virtuoso_agent_bridge", "runtime", "serve"),
        )
    )

    seen_ops: list[tuple[str, str]] = []

    class _Transport:
        def request(
            self, envelope: RequestEnvelope, *, timeout_seconds: float | None = None
        ) -> ResponseEnvelope:
            del timeout_seconds
            seen_ops.append((envelope.operation, str(envelope.target.get("eda") or "")))
            return ResponseEnvelope(
                request_id=envelope.request_id,
                ok=True,
                status="completed",
                data={"result": {"ok": True}},
            )

        def close(self) -> None:
            return None

    control = ControlPlane(
        reg,
        state_dir=tmp_path / "state",
        local_context_dirs=[ctx_dir],
        transport_factory=lambda _spec: _Transport(),
    )
    try:
        for eda_name in ("virtuoso", "cadence-virtuoso", "maestro", "adexl", "viva"):
            assert control._infer_local_connection_id(eda_name) == "local-virtuoso"

        ingested = control._ingest_local_context_dirs()
        assert ingested == 3
        assert seen_ops == []

        resolved = control.resolve_contexts(["eda://c/v11111", "eda://c/m22222", "eda://c/w33333"])
        assert [c["id"] for c in resolved["contexts"]] == ["v11111", "m22222", "w33333"]
        assert all(c["connection_id"] == "local-virtuoso" for c in resolved["contexts"])
        assert seen_ops == []

        for cid in ("v11111", "m22222", "w33333"):
            insp = control.inspect("VabGetActiveWindow()", ref=f"eda://c/{cid}")
            assert insp["ok"] is True
            assert insp["connection_id"] == "local-virtuoso"
        assert len(seen_ops) == 3
    finally:
        control.close()


def test_mcp_mentions_and_virtuoso_minimal_prompt(tmp_path: Path) -> None:
    assert (
        OPENAI_MENTIONS_CAPABILITY["searchHint"]
        == "Search live ADS / AnsysEM / Virtuoso sessions & captures"
    )

    reg = ConnectionRegistry(tmp_path / "connections.json")
    reg.upsert(
        ConnectionSpec(
            connection_id="ssh-virtuoso",
            eda="cadence-virtuoso",
            kind="ssh",
            host="eda@sim-01.cluster",
            command=("python3", "-m", "virtuoso_agent_bridge", "runtime", "serve"),
            version="IC6.1.8",
        )
    )
    ctx_dir = tmp_path / "virt_contexts"
    ctx_dir.mkdir()
    (ctx_dir / "m22222.json").write_text(
        json.dumps(_virt_ctx("m22222", eda="maestro", label_prefix="Maestro", host="sim-01")),
        encoding="utf-8",
    )

    class _NoopTransport:
        def request(
            self, envelope: RequestEnvelope, *, timeout_seconds: float | None = None
        ) -> ResponseEnvelope:
            del timeout_seconds
            return ResponseEnvelope(
                request_id=envelope.request_id,
                ok=True,
                status="completed",
                data={"contexts": []},
            )

        def close(self) -> None:
            return None

    control = ControlPlane(
        reg,
        state_dir=tmp_path / "state",
        local_context_dirs=[ctx_dir],
        transport_factory=lambda _spec: _NoopTransport(),
    )
    handler = MCPHandler(control)
    try:
        init = handler.handle(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2025-11-25"},
            }
        )
        assert init is not None
        assert (
            init["result"]["capabilities"]["extensions"]["openai/mentions"]["searchHint"]
            == "Search live ADS / AnsysEM / Virtuoso sessions & captures"
        )

        search = handler.handle(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "eda.context", "arguments": {"query": "maestro"}},
            }
        )
        items = search["result"]["structuredContent"]["items"]
        assert [i["resourceUri"] for i in items] == ["eda://c/m22222"]
        assert items[0]["title"].startswith("Maestro@sim-01")

        live_search = handler.handle(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "eda.context", "arguments": {"query": "virtuoso"}},
            }
        )
        live_items = live_search["result"]["structuredContent"]["items"]
        assert any(i["resourceUri"] == "eda://live/ssh-virtuoso" for i in live_items)
        live_entry = next(i for i in live_items if i["resourceUri"] == "eda://live/ssh-virtuoso")
        assert live_entry["title"] == "Virtuoso@sim-01 · Live (ssh-virtuoso)"

        plist = handler.handle({"jsonrpc": "2.0", "id": 4, "method": "prompts/list", "params": {}})
        assert sorted(p["name"] for p in plist["result"]["prompts"]) == [
            "ads-minimal",
            "ansysem-minimal",
            "jlceda-minimal",
            "virtuoso-minimal",
        ]
        pget = handler.handle(
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "prompts/get",
                "params": {"name": "virtuoso-minimal"},
            }
        )
        text = pget["result"]["messages"][0]["content"]["text"]
        assert "eda://c/<id>" in text
        assert "eda.inspect" in text
        assert "eda.docs" in text
        assert "eda.run" in text
        assert "eda.job" in text
    finally:
        control.close()


def test_remote_probe_sh_detect_virtuoso_and_no_shell_sourcing(tmp_path: Path) -> None:
    assert "detect_virtuoso()" in _REMOTE_PROBE_SH
    assert ".cshrc" not in _REMOTE_PROBE_SH
    assert ".bashrc" not in _REMOTE_PROBE_SH
    assert "source " not in _REMOTE_PROBE_SH

    marker = "\"$PY_BIN\" - <<'PYEOF'\n"
    start = _REMOTE_PROBE_SH.index(marker) + len(marker)
    end = _REMOTE_PROBE_SH.index("\nPYEOF", start)
    probe_py = _REMOTE_PROBE_SH[start:end]

    # Replace final print(...) + detect_displays() invocation with detect_virtuoso() inspection.
    ic_root = tmp_path / "IC618"
    dfii_bin = ic_root / "tools" / "dfII" / "bin"
    dfii_bin.mkdir(parents=True)
    for tool_name in ("virtuoso", "ocean"):
        tpath = dfii_bin / tool_name
        tpath.write_text("#!/bin/sh\n", encoding="utf-8")
        tpath.chmod(0o755)
        if sys.platform == "win32":
            (dfii_bin / f"{tool_name}.bat").write_text("@echo off\r\n", encoding="utf-8")
    (ic_root / "doc" / "finder" / "SKILL").mkdir(parents=True)

    spectre_bin_dir = tmp_path / "SPECTRE" / "bin"
    spectre_bin_dir.mkdir(parents=True)
    spectre_bin = spectre_bin_dir / "spectre"
    spectre_bin.write_text("#!/bin/sh\n", encoding="utf-8")
    spectre_bin.chmod(0o755)
    if sys.platform == "win32":
        (spectre_bin_dir / "spectre.bat").write_text("@echo off\r\n", encoding="utf-8")

    virt_data = tmp_path / "virt_data"
    sess_dir = virt_data / "sessions"
    sess_dir.mkdir(parents=True)
    live_sock = sess_dir / f"{os.getpid()}.sock"
    live_sock.write_text("", encoding="utf-8")
    (sess_dir / f"{os.getpid()}.json").write_text(
        json.dumps(
            {
                "pid": os.getpid(),
                "sock": str(live_sock),
                "cds_inst_dir": str(ic_root),
                "display": ":12.0",
                "virtuoso_version": "IC6.1.8-64b",
            }
        ),
        encoding="utf-8",
    )
    (sess_dir / "99999999.json").write_text(
        json.dumps({"pid": 99999999, "sock": "/tmp/dead.sock", "cds_inst_dir": "/tmp/dead"}),
        encoding="utf-8",
    )

    body_without_main = probe_py[: probe_py.index("\nvirtuoso_info = detect_virtuoso()")]
    harness = body_without_main + "\nprint(json.dumps(detect_virtuoso(), ensure_ascii=False))\n"
    env = {
        **os.environ,
        "VIRTUOSO_AGENT_DATA_DIR": str(virt_data),
        "CDS_INST_DIR": str(ic_root),
        "PATH": os.pathsep.join([str(dfii_bin), str(spectre_bin_dir), os.environ.get("PATH", "")]),
    }
    proc = subprocess.run(
        [sys.executable, "-c", harness],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout.strip())
    assert len(result["sessions"]) == 1
    assert result["sessions"][0]["pid"] == os.getpid()
    assert result["sessions"][0]["display"] == ":12.0"
    assert result["sessions"][0]["cds_inst_dir"] == str(ic_root)
    assert any(Path(item["root"]).resolve() == ic_root.resolve() for item in result["installs"])
    assert result["tools"]["virtuoso"] is not None
    assert result["tools"]["spectre"] is not None
    assert result["tools"]["ocean"] is not None


def test_build_stdlib_bundle_locates_and_packs_virtuoso_static_assets(
    tmp_path: Path, monkeypatch
) -> None:
    # Exercise fallback discovery independently of locally installed vendor packages.
    import importlib.util

    original_find_spec = importlib.util.find_spec
    monkeypatch.setattr(
        importlib.util,
        "find_spec",
        lambda name: None if name == "virtuoso_agent_bridge" else original_find_spec(name),
    )
    pkg_src = tmp_path / "virtuoso-agent-bridge" / "src"
    pkg_root = pkg_src / "virtuoso_agent_bridge"
    (pkg_root / "skill_assets").mkdir(parents=True)
    (pkg_root / "domains" / "maestro").mkdir(parents=True)
    (pkg_root / "__pycache__").mkdir(parents=True)

    (pkg_root / "__init__.py").write_text('__version__ = "0.6.0a1"\n', encoding="utf-8")
    (pkg_root / "skill_assets" / "vab_init.il").write_text(
        '(printf "Copy for AI")\n', encoding="utf-8"
    )
    (pkg_root / "domains" / "maestro" / "snapshot_filter.json").write_text(
        '{"drop": ["history"]}\n', encoding="utf-8"
    )
    (pkg_root / "__pycache__" / "junk.cpython-311.pyc").write_bytes(b"pyc")
    (pkg_root / "skill_assets" / "scratch.tmp.il").write_text("ignore\n", encoding="utf-8")

    located = _locate_package_root("virtuoso_agent_bridge", extra_search_dirs=[pkg_src])
    assert located == pkg_root.resolve()

    tar_bytes, meta = build_stdlib_bundle(
        packages=("eda_bridge_runtime", "virtuoso_agent_bridge"),
        extra_search_dirs=[pkg_src],
    )
    assert meta["packages"] == ["eda_bridge_runtime", "virtuoso_agent_bridge"]
    with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:gz") as tf:
        names = set(tf.getnames())

    assert "eda_bridge_runtime/kernel.py" in names
    assert "eda_bridge_runtime/cli.py" not in names
    assert "virtuoso_agent_bridge/__init__.py" in names
    assert "virtuoso_agent_bridge/skill_assets/vab_init.il" in names
    assert "virtuoso_agent_bridge/domains/maestro/snapshot_filter.json" in names
    assert not any("__pycache__" in n or n.endswith(".pyc") for n in names)
    assert "virtuoso_agent_bridge/skill_assets/scratch.tmp.il" not in names


def test_provisioner_local_and_ssh_virtuoso_planning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ic618 = tmp_path / "IC618"
    ic251 = tmp_path / "IC251"
    ic618.mkdir()
    ic251.mkdir()
    monkeypatch.setenv("CDS_INST_DIR", str(ic618))
    discovered = discover_local_targets()
    assert any(Path(x["root"]).resolve() == ic618.resolve() for x in discovered["virtuoso"])
    assert str(ic618.resolve()) in discovered["virtuoso_installed"]
    assert isinstance(discovered["virtuoso_bridge_available"], bool)

    reg = ConnectionRegistry(tmp_path / "connections.json")
    local_res = connect_local_targets(
        reg,
        python_executable="/usr/bin/python3",
        virtuoso_roots=[str(ic618)],
        verify=False,
    )
    assert local_res["status"] == "connected"
    spec = reg.get("local-virtuoso")
    assert spec is not None
    assert spec.eda == "cadence-virtuoso"
    assert spec.command == (
        "/usr/bin/python3",
        *(() if sys.platform != "win32" else ("-X", "utf8")),
        "-m",
        "virtuoso_agent_bridge",
        "runtime",
        "serve",
    )
    assert spec.env == {"CDS_INST_DIR": str(ic618)}

    # Multi-root local registration creates collision-free IDs.
    local_multi = connect_local_targets(
        reg,
        python_executable="/usr/bin/python3",
        virtuoso_roots=[str(ic618), str(ic251)],
        verify=False,
    )
    virt_registered = [s for s in local_multi["registered"] if s["eda"] == "cadence-virtuoso"]
    assert len(virt_registered) == 2
    assert {s["connection_id"] for s in virt_registered} == {
        "local-virtuoso",
        "local-virtuoso-ic251",
    }

    # SSH provisioning with probed Virtuoso + explicit display
    ssh_reg = ConnectionRegistry(tmp_path / "ssh_connections.json")
    fake_probe = {
        "ok": True,
        "hostname": "ic-node",
        "home": "/home/eda",
        "python": "/usr/bin/python3.11",
        "python_version": "3.11.9",
        "ads": [],
        "ansysem": [],
        "virtuoso": [{"root": "/opt/cadence/IC251", "name": "IC251", "docs_root": ""}],
        "virtuoso_sessions": [],
        "virtuoso_tools": {"virtuoso": "/opt/cadence/IC251/tools/dfII/bin/virtuoso"},
        "displays": [":12"],
    }
    ok_proc = subprocess.CompletedProcess(args=["ssh"], returncode=0, stdout=b"", stderr=b"")
    with (
        patch("eda_bridge_runtime.provisioner.probe_ssh_host", return_value=fake_probe),
        patch("eda_bridge_runtime.provisioner._run_ssh", return_value=ok_proc),
        patch(
            "eda_bridge_runtime.provisioner.build_stdlib_bundle",
            return_value=(b"stub", {"packages": ["eda_bridge_runtime", "virtuoso_agent_bridge"]}),
        ),
    ):
        ssh_res = provision_ssh_host(
            "eda@ic-node",
            registry=ssh_reg,
            verify=False,
            display=":12",
        )
    assert ssh_res["status"] == "connected"
    ssh_spec = ssh_reg.get("ic-node-virtuoso")
    assert ssh_spec is not None
    assert ssh_spec.eda == "cadence-virtuoso"
    assert ssh_spec.command == (
        "/usr/bin/python3.11",
        "-m",
        "virtuoso_agent_bridge",
        "runtime",
        "serve",
    )
    assert ssh_spec.env == {
        "PYTHONNOUSERSITE": "1",
        "PYTHONPATH": "/home/eda/.eda-bridge-worker/lib",
        "CDS_INST_DIR": "/opt/cadence/IC251",
        "DISPLAY": ":12",
    }

    # Session-only SSH fallback when CDS_INST_DIR is absent from login shell env
    session_probe = {
        **fake_probe,
        "virtuoso": [],
        "virtuoso_sessions": [
            {
                "pid": 48210,
                "sock": "/tmp/48210.sock",
                "cds_inst_dir": "",
                "virtuoso_version": "IC6.1.8",
            }
        ],
    }
    sess_reg = ConnectionRegistry(tmp_path / "sess_connections.json")
    with (
        patch("eda_bridge_runtime.provisioner.probe_ssh_host", return_value=session_probe),
        patch("eda_bridge_runtime.provisioner._run_ssh", return_value=ok_proc),
        patch(
            "eda_bridge_runtime.provisioner.build_stdlib_bundle",
            return_value=(b"stub", {"packages": ["eda_bridge_runtime", "virtuoso_agent_bridge"]}),
        ),
    ):
        sess_res = provision_ssh_host("eda@ic-node", registry=sess_reg, verify=False)
    assert sess_res["status"] == "connected"
    sess_spec = sess_reg.get("ic-node-virtuoso")
    assert sess_spec is not None
    assert "CDS_INST_DIR" not in sess_spec.env


def test_cli_virtuoso_root_doctor_and_local_api_connect(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    reg_path = tmp_path / "connections.json"
    ic_dir = tmp_path / "IC251"
    ic_dir.mkdir()

    assert cli.main(["doctor", "--registry", str(reg_path)]) == 0
    doc_out = json.loads(capsys.readouterr().out)
    assert "virtuoso_agent_bridge" in doc_out["bridges"]

    assert (
        cli.main(
            [
                "connect",
                "--local",
                "--no-verify",
                "--registry",
                str(reg_path),
                "--virtuoso-root",
                str(ic_dir),
            ]
        )
        == 0
    )
    conn_out = json.loads(capsys.readouterr().out)
    assert conn_out["status"] == "connected"
    virt_cli = [s for s in conn_out["registered"] if s["eda"] == "cadence-virtuoso"]
    assert len(virt_cli) == 1
    assert virt_cli[0]["env"]["CDS_INST_DIR"] == str(ic_dir)

    with patch(
        "eda_bridge_runtime.provisioner.provision_ssh_host",
        return_value={"status": "connected", "registered": []},
    ) as mock_ssh:
        assert (
            cli.main(
                [
                    "connect",
                    "--ssh",
                    "eda@ic-node",
                    "--no-verify",
                    "--registry",
                    str(reg_path),
                    "--virtuoso-root",
                    "/opt/cadence/IC251",
                ]
            )
            == 0
        )
        capsys.readouterr()
        assert mock_ssh.call_args.kwargs["virtuoso_roots"] == ["/opt/cadence/IC251"]

    api_reg = ConnectionRegistry(tmp_path / "api_connections.json")
    control = ControlPlane(api_reg, state_dir=tmp_path / "api_state")
    srv = LocalAPIServer(control, port=0, token="virt-tok", state_path=tmp_path / "srv.json")
    info = srv.start(write_state=False)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    headers = {"Authorization": "Bearer virt-tok", "Content-Type": "application/json"}
    try:
        req_local = urllib.request.Request(
            f"{info['api_url']}/v1/connections/connect",
            method="POST",
            data=json.dumps(
                {"kind": "local", "virtuoso_roots": [str(ic_dir)], "verify": False}
            ).encode("utf-8"),
            headers=headers,
        )
        with opener.open(req_local, timeout=15) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        assert payload["status"] == "connected"
        assert api_reg.get("local-virtuoso") is not None

        with patch(
            "eda_bridge_runtime.local_api.provision_ssh_host",
            return_value={"status": "connected", "registered": []},
        ) as mock_api_ssh:
            req_ssh = urllib.request.Request(
                f"{info['api_url']}/v1/connections/connect",
                method="POST",
                data=json.dumps(
                    {
                        "kind": "ssh",
                        "host": "eda@ic-node",
                        "virtuoso_roots": ["/opt/cadence/IC618"],
                        "verify": False,
                    }
                ).encode("utf-8"),
                headers=headers,
            )
            with opener.open(req_ssh, timeout=15) as resp:
                assert json.loads(resp.read().decode("utf-8"))["status"] == "connected"
            assert mock_api_ssh.call_args.kwargs["virtuoso_roots"] == ["/opt/cadence/IC618"]
    finally:
        srv.stop()
        control.close()
