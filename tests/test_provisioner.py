from __future__ import annotations

import io
import json
import tarfile
import urllib.request
from pathlib import Path

from eda_bridge_runtime.connections import ConnectionRegistry, ConnectionSpec
from eda_bridge_runtime.local_api import VNextHTTPServer
from eda_bridge_runtime.provisioner import build_stdlib_bundle, discover_local_targets
from eda_bridge_runtime.vnext_core import VNextControlPlane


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


def test_targets_http_endpoints_list_and_delete(tmp_path: Path) -> None:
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
    try:
        req = urllib.request.Request(
            f"{info['api_url']}/v1/targets",
            headers={"Authorization": f"Bearer {info['token']}"},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        assert len(data["targets"]) == 1
        assert data["targets"][0]["connection_id"] == "demo-ads"

        del_req = urllib.request.Request(
            f"{info['api_url']}/v1/targets/demo-ads",
            method="DELETE",
            headers={"Authorization": f"Bearer {info['token']}"},
        )
        with urllib.request.urlopen(del_req, timeout=5) as resp:
            del_data = json.loads(resp.read().decode("utf-8"))
        assert del_data["removed"] is True
        assert reg.list() == []
    finally:
        srv.stop()
        control.close()
