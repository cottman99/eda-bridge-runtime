"""Tests for Worker Kernel-only SSH tarball bundling and structured ConnectionSpec.env."""

from __future__ import annotations

import io
import os
import subprocess
import sys
import tarfile
from pathlib import Path
from unittest.mock import patch

import pytest

from eda_bridge_runtime.connections import ConnectionRegistry
from eda_bridge_runtime.kernel import KERNEL_MODULES
from eda_bridge_runtime.provisioner import (
    ProvisionError,
    build_stdlib_bundle,
    connect_local_targets,
    provision_ssh_host,
)


def test_build_stdlib_bundle_ships_only_worker_kernel_and_imports_cleanly(tmp_path: Path) -> None:
    tar_bytes, meta = build_stdlib_bundle(packages=("eda_bridge_runtime",))
    assert meta["packages"] == ["eda_bridge_runtime"]
    assert meta["kernel_only"] is True
    assert meta["size_bytes"] == len(tar_bytes)

    with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:gz") as tf:
        names = sorted(tf.getnames())
        tf.extractall(tmp_path)

    expected = sorted(
        ["eda_bridge_runtime/__init__.py", *(f"eda_bridge_runtime/{m}" for m in KERNEL_MODULES)]
    )
    assert names == expected
    # Confirm control-plane files are NOT shipped to remote workers
    for forbidden in ("cli.py", "mcp.py", "web_ui.py", "local_api.py", "control_plane.py"):
        assert f"eda_bridge_runtime/{forbidden}" not in names

    # Actually import the extracted kernel-only tarball in an isolated Python subprocess!
    env = {**os.environ, "PYTHONPATH": str(tmp_path)}
    proc = subprocess.run(
        [
            sys.executable,
            "-I",
            "-c",
            (
                "import sys; sys.path.insert(0, sys.argv[1]); "
                "import eda_bridge_runtime as r, eda_bridge_runtime.kernel as k; "
                "assert r.__version__ == '0.6.0a7.post1'; "
                "assert k.pid_is_alive(0) is False; "
                "assert 'context.get' in k.FAST_OPS"
            ),
            str(tmp_path),
        ],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def test_connect_local_targets_uses_structured_env_without_inline_runpy(tmp_path: Path) -> None:
    reg = ConnectionRegistry(tmp_path / "connections.json")
    ads_dir = tmp_path / "ADS2026"
    aedt_dir = tmp_path / "v261" / "aedt_root"
    ads_dir.mkdir(parents=True)
    aedt_dir.mkdir(parents=True)

    res = connect_local_targets(
        reg,
        python_executable="/usr/bin/python3",
        ads_roots=[str(ads_dir)],
        ansysem_roots=[str(aedt_dir)],
        verify=False,
    )
    assert res["status"] == "connected"
    specs = {s.connection_id: s for s in reg.list()}
    ads_spec = specs["local-ads"]
    ans_spec = specs["local-ansysem"]

    assert ads_spec.command == (
        "/usr/bin/python3",
        *(() if sys.platform != "win32" else ("-X", "utf8")),
        "-m",
        "ads_agent_bridge",
        "runtime",
        "serve",
    )
    assert ads_spec.env == {"HPEESOF_DIR": str(ads_dir)}
    assert "runpy" not in " ".join(ads_spec.command)

    assert ans_spec.env["ANSYSEM_AGENT_ROOT"] == str(aedt_dir)
    assert ans_spec.env["ANSYSEM_ROOT261"] == str(aedt_dir)
    assert "runpy" not in " ".join(ans_spec.command)


def test_provision_ssh_host_uses_structured_env_and_english_diagnostics(tmp_path: Path) -> None:
    reg = ConnectionRegistry(tmp_path / "connections.json")
    fake_probe = {
        "ok": True,
        "hostname": "rf-cluster",
        "home": "/home/rf",
        "python": "/usr/bin/python3.11",
        "python_version": "3.11.9",
        "ads": [
            {
                "root": "/opt/keysight/ADS2026",
                "name": "ADS2026",
                "bundled_python": "/opt/keysight/ADS2026/tools/python/bin/python",
            },
            {
                "root": "/opt/keysight/ADS2027",
                "name": "ADS2027",
                "bundled_python": "/opt/keysight/ADS2027/tools/python/bin/python",
            },
        ],
        "ansysem": [],
        "displays": [":4"],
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
            ads_roots=["/opt/keysight/ADS2026", "/opt/keysight/ADS2027"],
            ansysem_roots=["/custom/ansys/v252/aedt"],
            remote_python="/opt/py312/bin/python",
            display=":4",
        )
    assert res["status"] == "connected"
    conns = {c.connection_id: c for c in reg.list()}
    assert conns["rf-cluster-ads2027"].command == (
        "/opt/py312/bin/python",
        "-m",
        "ads_agent_bridge",
        "runtime",
        "serve",
    )
    assert conns["rf-cluster-ads2027"].env["DISPLAY"] == ":4"
    assert conns["rf-cluster-ads2027"].env["HPEESOF_DIR"] == "/opt/keysight/ADS2027"
    assert conns["rf-cluster-ansysem"].env["ANSYSEM_ROOT252"] == "/custom/ansys/v252/aedt"
    assert conns["rf-cluster-ansysem"].command[0] == "/opt/py312/bin/python"

    fake_probe["pyaedt_python"] = "/opt/pipx/venvs/ansysem-agent-bridge/bin/python"
    with (
        patch("eda_bridge_runtime.provisioner.probe_ssh_host", return_value=fake_probe),
        patch("eda_bridge_runtime.provisioner._run_ssh", return_value=ok_proc),
        patch(
            "eda_bridge_runtime.provisioner.build_stdlib_bundle",
            return_value=(b"stub", {"packages": ["ads_agent_bridge", "ansysem_agent_bridge"]}),
        ),
    ):
        reg2 = ConnectionRegistry(tmp_path / "autoselect.json")
        provision_ssh_host(
            "rf@rf-cluster", registry=reg2, verify=False, ansysem_roots=["/custom/ansys/v252/aedt"]
        )
        by_eda = {s.eda: s.command[0] for s in reg2.list()}
        assert by_eda["ansys-electronics-desktop"] == fake_probe["pyaedt_python"]
        assert by_eda["keysight-ads"].endswith("/tools/python/bin/python")

    # Error diagnostics must be English (no Chinese prompts)
    empty_probe = {**fake_probe, "ads": [], "ansysem": []}
    with (
        patch("eda_bridge_runtime.provisioner.probe_ssh_host", return_value=empty_probe),
        pytest.raises(ProvisionError) as exc_info,
    ):
        provision_ssh_host("rf@rf-cluster", registry=reg, verify=False)
    prompt = exc_info.value.diagnostics["agent_prompt"]
    assert "rf@rf-cluster" in prompt
    assert all(ord(ch) < 0x4E00 for ch in prompt)


def test_discovery_prefers_current_ic_and_pipx_over_legacy_launcher(tmp_path, monkeypatch):
    from eda_bridge_runtime.provisioner import _REMOTE_PROBE_SH

    code = _REMOTE_PROBE_SH.split("<<'PYEOF'\n", 1)[1].split("virtuoso_info =")[0]
    ns = {}
    exec(code, ns)
    releases = ["IC618_legacy", "IC25.1", "IC6.1.8", "ICADVM20.1"]
    assert max(releases, key=ns["_ic_release"]) == "IC25.1"
    pipx = tmp_path / "chosen"
    python = pipx / "venvs/ansysem-agent-bridge/bin/python"
    legacy = tmp_path / "old/bin/python"
    for path in (python, legacy):
        path.parent.mkdir(parents=True)
        path.touch()
    monkeypatch.setenv("PIPX_HOME", str(pipx))
    with (
        patch("shutil.which", return_value=str(legacy.with_name("ansysem-agent"))),
        patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0)),
    ):
        assert ns["detect_pyaedt_python"]() == str(python)
