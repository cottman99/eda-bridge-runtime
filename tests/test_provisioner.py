from __future__ import annotations

import io
import json
import subprocess
import sys
import tarfile
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

import pytest

from eda_bridge_runtime.connections import ConnectionRegistry, ConnectionSpec
from eda_bridge_runtime.local_api import VNextHTTPServer
from eda_bridge_runtime.provisioner import (
    ProvisionError,
    build_stdlib_bundle,
    discover_local_targets,
    provision_ssh_host,
)
from eda_bridge_runtime.vnext_core import VNextControlPlane


def _no_proxy_opener():
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def test_build_stdlib_bundle_contains_pure_python_packages() -> None:
    tar_bytes, meta = build_stdlib_bundle()
    assert "eda_bridge_runtime" in meta["packages"]
    assert meta["file_count"] > 10
    assert meta["size_bytes"] == len(tar_bytes)
    with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:gz") as tf:
        names = tf.getnames()
    assert any(n.endswith("eda_bridge_runtime/cli.py") for n in names)
    assert not any("__pycache__" in n or n.endswith(".pyc") for n in names)


def test_discover_local_targets_is_read_only() -> None:
    info = discover_local_targets()
    assert "python" in info
    assert isinstance(info["ads_installed"], list)
    assert isinstance(info["ansysem_installed"], list)


def test_targets_http_endpoints_list_probe_error_and_delete(tmp_path: Path) -> None:
    reg = ConnectionRegistry(tmp_path / "connections.json")
    reg.upsert(
        ConnectionSpec(
            connection_id="demo-ads",
            eda="keysight-ads",
            kind="local",
            command=("python", "-m", "ads_agent_bridge", "runtime", "serve"),
        )
    )
    control = VNextControlPlane(registry=reg, state_dir=tmp_path)
    srv = VNextHTTPServer(control, port=0, state_path=tmp_path / "srv.json")
    info = srv.start(write_state=False)
    opener = _no_proxy_opener()
    try:
        # 1. GET /v1/targets
        req = urllib.request.Request(
            f"{info['api_url']}/v1/targets",
            headers={"Authorization": f"Bearer {info['token']}"},
        )
        with opener.open(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        assert len(data["targets"]) == 1
        assert data["targets"][0]["connection_id"] == "demo-ads"

        # 2. POST /v1/targets/probe (local)
        probe_local = urllib.request.Request(
            f"{info['api_url']}/v1/targets/probe",
            method="POST",
            data=json.dumps({"kind": "local"}).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {info['token']}",
                "Content-Type": "application/json",
            },
        )
        with opener.open(probe_local, timeout=5) as resp:
            pdata = json.loads(resp.read().decode("utf-8"))
        assert pdata["kind"] == "local"
        assert "python" in pdata["probe"]

        # 3. POST /v1/targets/probe (structured ProvisionError -> HTTP 422 + agent_prompt)
        fake_err = ProvisionError(
            "SSH auth failed: lab-01",
            error_code="ssh_auth_failed",
            diagnostics={
                "host": "lab-01",
                "stderr": "Permission denied (publickey)",
                "agent_prompt": "请帮我配置 lab-01 的免密 SSH",
            },
        )
        with patch("eda_bridge_runtime.local_api.probe_ssh_host", side_effect=fake_err):
            probe_err = urllib.request.Request(
                f"{info['api_url']}/v1/targets/probe",
                method="POST",
                data=json.dumps({"kind": "ssh", "host": "lab-01"}).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {info['token']}",
                    "Content-Type": "application/json",
                },
            )
            with pytest.raises(urllib.error.HTTPError) as exc_info:
                opener.open(probe_err, timeout=5)
            assert exc_info.value.code == 422
            err_body = json.loads(exc_info.value.read().decode("utf-8"))
            assert err_body["error_code"] == "ssh_auth_failed"
            assert "lab-01" in err_body["diagnostics"]["agent_prompt"]

        # 4. DELETE /v1/targets/demo-ads
        del_req = urllib.request.Request(
            f"{info['api_url']}/v1/targets/demo-ads",
            method="DELETE",
            headers={"Authorization": f"Bearer {info['token']}"},
        )
        with opener.open(del_req, timeout=5) as resp:
            del_data = json.loads(resp.read().decode("utf-8"))
        assert del_data["removed"] is True
        assert reg.list() == []
    finally:
        srv.stop()
        control.close()


def test_cors_allows_dsh_app_and_rejects_untrusted_origin(tmp_path: Path) -> None:
    reg = ConnectionRegistry(tmp_path / "connections.json")
    control = VNextControlPlane(registry=reg, state_dir=tmp_path)
    srv = VNextHTTPServer(control, port=0, state_path=tmp_path / "srv.json")
    info = srv.start(write_state=False)
    opener = _no_proxy_opener()
    try:
        # Allowed Electron Desktop scheme dsh-app://
        req_ok = urllib.request.Request(
            f"{info['api_url']}/v1/targets",
            method="OPTIONS",
            headers={"Origin": "dsh-app://desktop"},
        )
        with opener.open(req_ok, timeout=5) as resp:
            assert resp.status == 204
            assert resp.headers.get("Access-Control-Allow-Origin") == "dsh-app://desktop"

        # Rejected untrusted external origin
        req_bad = urllib.request.Request(
            f"{info['api_url']}/v1/targets",
            method="OPTIONS",
            headers={"Origin": "https://untrusted.example.com"},
        )
        with opener.open(req_bad, timeout=5) as resp:
            assert resp.status == 204
            assert resp.headers.get("Access-Control-Allow-Origin") is None
    finally:
        srv.stop()
        control.close()


def test_provision_ssh_host_multi_version_and_manual_overrides(tmp_path: Path) -> None:
    reg = ConnectionRegistry(tmp_path / "connections.json")
    fake_probe = {
        "ok": True,
        "hostname": "rf-cluster",
        "home": "/home/rf",
        "python": "/usr/bin/python3.11",
        "python_version": "3.11.9",
        "ads": [
            {
                "root": "/opt/keysight/ADS2026_Update2.1",
                "name": "ADS2026_Update2.1",
                "bundled_python": "/opt/keysight/ADS2026_Update2.1/tools/python/bin/python",
            },
            {
                "root": "/opt/keysight/ADS2027",
                "name": "ADS2027",
                "bundled_python": "/opt/keysight/ADS2027/tools/python/bin/python",
            },
        ],
        "ansysem": [
            {
                "root": "/opt/AnsysEM/v261/AnsysEM",
                "name": "AEDT 2026.1",
                "env_var": "ANSYSEM_ROOT261",
                "version_code": "261",
            }
        ],
        "displays": [":3", ":4"],
        "live_ads_sessions": [],
    }
    ok_proc = subprocess.CompletedProcess(args=["ssh"], returncode=0, stdout=b"", stderr=b"")
    with (
        patch("eda_bridge_runtime.provisioner.probe_ssh_host", return_value=fake_probe),
        patch("eda_bridge_runtime.provisioner._run_ssh", return_value=ok_proc),
        patch(
            "eda_bridge_runtime.provisioner.build_stdlib_bundle",
            return_value=(
                b"stub",
                {"packages": ["eda_bridge_runtime", "ads_agent_bridge", "ansysem_agent_bridge"]},
            ),
        ),
    ):
        res = provision_ssh_host(
            "rf@rf-cluster",
            registry=reg,
            verify=False,
            ads_roots=["/opt/keysight/ADS2026_Update2.1", "/opt/keysight/ADS2027"],
            ansysem_roots=["/custom/ansys/v252/AnsysEM"],
            remote_python="/opt/py312/bin/python",
            display=":4",
        )
    assert res["status"] == "connected"
    conns = {c.connection_id: c for c in reg.list()}
    assert "rf-cluster-ads2026_update2.1" in conns
    assert "rf-cluster-ads2027" in conns
    assert "rf-cluster-ansysem" in conns
    assert "DISPLAY=:4" in conns["rf-cluster-ads2027"].command
    assert "/opt/py312/bin/python" in conns["rf-cluster-ads2027"].command
    assert "ANSYSEM_ROOT252=/custom/ansys/v252/AnsysEM" in conns["rf-cluster-ansysem"].command


def test_provision_ssh_host_no_eda_raises_structured_error(tmp_path: Path) -> None:
    reg = ConnectionRegistry(tmp_path / "connections.json")
    empty_probe = {
        "ok": True,
        "hostname": "bare-box",
        "home": "/home/u",
        "python": "/usr/bin/python3.11",
        "python_version": "3.11.4",
        "ads": [],
        "ansysem": [],
        "displays": [],
        "live_ads_sessions": [],
    }
    with (
        patch("eda_bridge_runtime.provisioner.probe_ssh_host", return_value=empty_probe),
        pytest.raises(ProvisionError) as exc_info,
    ):
        provision_ssh_host("u@bare-box", registry=reg, verify=False)
    assert exc_info.value.error_code == "no_eda_found"
    assert "bare-box" in exc_info.value.diagnostics["agent_prompt"]


def test_vnext_stdio_mcp_subprocess_roundtrip(tmp_path: Path) -> None:
    reg_path = tmp_path / "connections.json"
    reg_path.write_text(json.dumps({"schema_version": 1, "connections": []}), encoding="utf-8")
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "eda_bridge_runtime.cli",
            "mcp",
            "serve",
            "--surface",
            "vnext",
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

        def rpc(req_id: int, method: str, params: dict) -> dict:
            proc.stdin.write(
                json.dumps({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
                + "\n"
            )
            proc.stdin.flush()
            line = proc.stdout.readline()
            return json.loads(line)

        init = rpc(1, "initialize", {"protocolVersion": "2025-11-25"})
        assert init["result"]["serverInfo"]["name"] == "eda-bridge-vnext"

        tools = rpc(2, "tools/list", {})
        names = sorted(t["name"] for t in tools["result"]["tools"])
        assert names == ["eda.context", "eda.docs", "eda.inspect", "eda.job", "eda.run"]

        prompts = rpc(3, "prompts/list", {})
        pnames = sorted(p["name"] for p in prompts["result"]["prompts"])
        assert pnames == ["ads-minimal", "ansysem-minimal"]

        ctx_call = rpc(4, "tools/call", {"name": "eda.context", "arguments": {}})
        assert ctx_call["result"]["structuredContent"]["connections"] == []
    finally:
        proc.stdin.close()
        proc.wait(timeout=5)
