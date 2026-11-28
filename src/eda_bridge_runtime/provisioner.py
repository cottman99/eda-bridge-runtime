"""Zero-manual-SSH target discovery and offline-safe stdlib bundle auto-provisioner."""

from __future__ import annotations

import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import time
from pathlib import Path
from typing import Any

from .connections import ConnectionRegistry, ConnectionSpec

_REMOTE_PROBE_SH = r"""
set -u
HOME_DIR="${HOME:-}"
HOST_NAME="$(hostname 2>/dev/null || echo unknown)"
USER_NAME="$(id -un 2>/dev/null || echo "${USER:-unknown}")"

# Find Python >= 3.10
PY_BIN=""
for cand in \
  "${EDA_REMOTE_PYTHON:-}" \
  "$(command -v python3 2>/dev/null || true)" \
  "$(command -v python3.12 2>/dev/null || true)" \
  "$(command -v python3.11 2>/dev/null || true)" \
  "$(command -v python3.10 2>/dev/null || true)" \
  "$HOME_DIR"/eda/keysight/ADS*/tools/python/bin/python \
  /opt/keysight/ADS*/tools/python/bin/python \
  "$HOME_DIR"/eda/bridge-runtime/versions/*/bin/python
do
  [ -n "$cand" ] && [ -x "$cand" ] || continue
  if "$cand" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' \
    >/dev/null 2>&1; then
    PY_BIN="$cand"
    break
  fi
done

if [ -z "$PY_BIN" ]; then
  echo '{"ok":false,"error":"No Python >= 3.10 found on remote host"}'
  exit 0
fi

"$PY_BIN" - <<'PYEOF'
import glob, json, os, re, socket, sys
from pathlib import Path

home = Path.home()

def detect_ads():
    candidates = []
    if os.environ.get("HPEESOF_DIR"):
        candidates.append(os.environ["HPEESOF_DIR"])
    for pat in (
        str(home / "eda" / "keysight" / "ADS*"),
        str(home / "keysight" / "ADS*"),
        "/opt/keysight/ADS*",
        "/usr/local/keysight/ADS*",
        "/opt/ADS*",
    ):
        candidates.extend(sorted(glob.glob(pat), reverse=True))
    found = []
    seen = set()
    for c in candidates:
        p = Path(c)
        if not p.is_dir():
            continue
        real = str(p.resolve())
        if real in seen:
            continue
        if (p / "bin" / "ads").exists() or (p / "tools" / "python").is_dir():
            seen.add(real)
            py = p / "tools" / "python" / "bin" / "python"
            found.append({
                "root": real,
                "name": p.name,
                "bundled_python": str(py) if py.is_file() else None,
            })
    return found

def detect_ansysem():
    candidates = []
    for k, v in sorted(os.environ.items(), reverse=True):
        if k.startswith("ANSYSEM_ROOT") and v:
            candidates.append(v)
    for pat in (
        str(home / "eda" / "ansys" / "*" / "v*" / "AnsysEM"),
        str(home / "ansys*" / "v*" / "AnsysEM"),
        "/opt/AnsysEM/v*/AnsysEM",
        "/usr/ansys_inc/v*/AnsysEM",
        "/opt/ansys_inc/v*/AnsysEM",
    ):
        candidates.extend(sorted(glob.glob(pat), reverse=True))
    found = []
    seen = set()
    for c in candidates:
        p = Path(c)
        if not p.is_dir():
            continue
        real = str(p.resolve())
        if real in seen:
            continue
        if (p / "ansysedt").exists() or (p / "Linux64").is_dir():
            seen.add(real)
            m = re.search(r"/v(\d{3})(?:/|$)", real)
            env_var = f"ANSYSEM_ROOT{m.group(1)}" if m else "ANSYSEM_ROOT"
            found.append({
                "root": real,
                "env_var": env_var,
                "version_code": m.group(1) if m else "",
            })
    return found

def detect_displays():
    uid = os.getuid()
    displays = []
    xdir = Path("/tmp/.X11-unix")
    if xdir.is_dir():
        for item in sorted(xdir.iterdir()):
            if item.name.startswith("X") and item.name[1:].isdigit():
                try:
                    if item.stat().st_uid == uid:
                        displays.append(f":{item.name[1:]}")
                except OSError:
                    continue
    return displays

def detect_live_ads_sessions():
    rdir = home / ".ads-agent" / "runtime"
    sessions = []
    if rdir.is_dir():
        for f in sorted(rdir.glob("session-*.json")):
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
                pid = int(data.get("pid") or 0)
                if pid > 0:
                    os.kill(pid, 0)
                sessions.append({
                    "slot": data.get("slot"),
                    "profile": data.get("profile"),
                    "pid": pid,
                    "display": data.get("display"),
                })
            except Exception:
                continue
    return sessions

print(json.dumps({
    "ok": True,
    "hostname": socket.gethostname(),
    "home": str(home),
    "python": sys.executable,
    "python_version": sys.version.split()[0],
    "ads": detect_ads(),
    "ansysem": detect_ansysem(),
    "displays": detect_displays(),
    "live_ads_sessions": detect_live_ads_sessions(),
}, ensure_ascii=False))
PYEOF
"""


def _safe_slug(text: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", text.strip()).strip("-._").lower()
    return (cleaned or "remote")[:40]


def _locate_package_root(
    package_name: str, extra_search_dirs: list[Path] | None = None
) -> Path | None:
    """Locate a pure-Python package directory either from current sys.path or sibling repos."""
    spec = importlib.util.find_spec(package_name)
    if spec is not None and spec.submodule_search_locations:
        cand = Path(next(iter(spec.submodule_search_locations))).resolve()
        if cand.is_dir():
            return cand

    # Check common sibling source-tree layouts relative to eda_bridge_runtime
    runtime_pkg = Path(__file__).resolve().parent
    repo_root = runtime_pkg.parent.parent  # .../eda-bridge-runtime
    search_roots = list(extra_search_dirs or [])
    search_roots.extend(
        [
            repo_root / "src",
            repo_root.parent / "ads-agent-bridge" / "src",
            repo_root.parent / "ansysem-agent-bridge" / "src",
            repo_root.parent.parent / "ADS_code" / "ads-agent-bridge" / "src",
            repo_root.parent.parent / "AnsysEM" / "ansysem-agent-bridge" / "src",
        ]
    )
    for root in search_roots:
        cand = root / package_name
        if cand.is_dir() and (cand / "__init__.py").is_file():
            return cand.resolve()
    return None


def build_stdlib_bundle(
    *,
    packages: tuple[str, ...] = ("eda_bridge_runtime", "ads_agent_bridge", "ansysem_agent_bridge"),
    extra_search_dirs: list[Path] | None = None,
) -> tuple[bytes, dict[str, Any]]:
    """Build an in-memory .tar.gz containing only pure-Python stdlib-compatible bridge packages."""
    buf = io.BytesIO()
    included: list[str] = []
    missing: list[str] = []
    file_count = 0

    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for pkg in packages:
            pkg_dir = _locate_package_root(pkg, extra_search_dirs=extra_search_dirs)
            if pkg_dir is None:
                missing.append(pkg)
                continue
            included.append(pkg)
            parent = pkg_dir.parent
            for item in sorted(pkg_dir.rglob("*")):
                if "__pycache__" in item.parts or item.suffix in {".pyc", ".pyo"}:
                    continue
                if item.is_file():
                    rel = item.relative_to(parent).as_posix()
                    tf.add(item, arcname=rel)
                    file_count += 1

    if "eda_bridge_runtime" not in included:
        raise RuntimeError("Cannot build zero-dep bundle: eda_bridge_runtime package not found")

    tar_bytes = buf.getvalue()
    return tar_bytes, {
        "packages": included,
        "missing_packages": missing,
        "file_count": file_count,
        "size_bytes": len(tar_bytes),
    }


def _run_ssh(
    host: str,
    remote_command: str,
    *,
    input_bytes: bytes | None = None,
    ssh_options: tuple[str, ...] = (),
    timeout_seconds: float = 45.0,
    retries: int = 2,
) -> subprocess.CompletedProcess[bytes]:
    cmd = [
        "ssh",
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=15",
        "-o",
        "ServerAliveInterval=10",
        "-o",
        "ServerAliveCountMax=3",
        *ssh_options,
        host,
        remote_command,
    ]
    last_proc: subprocess.CompletedProcess[bytes] | None = None
    for attempt in range(max(1, retries)):
        proc = subprocess.run(
            cmd,
            input=input_bytes,
            capture_output=True,
            timeout=timeout_seconds,
        )
        last_proc = proc
        if proc.returncode != 255:
            return proc
        if attempt + 1 < retries:
            time.sleep(1.2)
    assert last_proc is not None
    return last_proc


def probe_ssh_host(
    host: str,
    *,
    ssh_options: tuple[str, ...] = (),
    timeout_seconds: float = 30.0,
) -> dict[str, Any]:
    """Probe an SSH Linux host for Python >= 3.10, ADS/AEDT installs, and X11 displays."""
    proc = _run_ssh(
        host,
        "sh -s",
        input_bytes=_REMOTE_PROBE_SH.encode("utf-8"),
        ssh_options=ssh_options,
        timeout_seconds=timeout_seconds,
    )
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        hint = (
            f"SSH 连接 {host} 失败。请确认主机可达并已配置免密登录 (ssh-copy-id {host})。"
            if proc.returncode == 255
            else f"远程探测失败 (exit {proc.returncode})"
        )
        raise RuntimeError(f"{hint} 详情: {err or 'no stderr'}")
    out = proc.stdout.decode("utf-8", errors="replace").strip()
    lines = [line for line in out.splitlines() if line.strip().startswith("{")]
    if not lines:
        raise RuntimeError(f"远程探测未返回有效 JSON: {out[:200]}")
    data = json.loads(lines[-1])
    if not data.get("ok"):
        raise RuntimeError(str(data.get("error") or "Remote host probe failed"))
    return data


def discover_local_targets() -> dict[str, Any]:
    """Read-only discovery of local ADS/AEDT installations (never launches any EDA process)."""
    ads_roots: list[str] = []
    if os.environ.get("HPEESOF_DIR"):
        p = Path(os.environ["HPEESOF_DIR"])
        if p.is_dir():
            ads_roots.append(str(p.resolve()))
    ansys_roots: list[dict[str, str]] = []
    for k, v in sorted(os.environ.items(), reverse=True):
        if k.startswith("ANSYSEM_ROOT") and v and Path(v).is_dir():
            ansys_roots.append({"env_var": k, "root": str(Path(v).resolve())})

    return {
        "python": sys.executable,
        "ads_installed": ads_roots,
        "ansysem_installed": ansys_roots,
        "ads_bridge_available": _locate_package_root("ads_agent_bridge") is not None,
        "ansysem_bridge_available": _locate_package_root("ansysem_agent_bridge") is not None,
    }


def connect_local_targets(
    registry: ConnectionRegistry,
    *,
    python_executable: str | None = None,
) -> dict[str, Any]:
    """Register detected local ADS/AnsysEM adapters without launching any EDA GUI."""
    info = discover_local_targets()
    py = python_executable or sys.executable
    registered: list[dict[str, Any]] = []
    if info["ads_bridge_available"] and info["ads_installed"]:
        spec = ConnectionSpec(
            connection_id="local-ads",
            eda="keysight-ads",
            kind="local",
            command=(py, "-m", "ads_agent_bridge", "runtime", "serve"),
            timeout_seconds=120.0,
        )
        registry.upsert(spec)
        registered.append(spec.to_dict())
    if info["ansysem_bridge_available"] and info["ansysem_installed"]:
        spec = ConnectionSpec(
            connection_id="local-ansysem",
            eda="ansys-electronics-desktop",
            kind="local",
            command=(py, "-m", "ansysem_agent_bridge", "runtime", "serve"),
            timeout_seconds=120.0,
        )
        registry.upsert(spec)
        registered.append(spec.to_dict())
    return {
        "status": "connected" if registered else "no_local_eda_found",
        "discovered": info,
        "registered": registered,
    }


def provision_ssh_host(
    host: str,
    *,
    registry: ConnectionRegistry,
    remote_dir: str = "~/.eda-bridge-vnext",
    ssh_options: tuple[str, ...] = (),
    verify: bool = True,
    connection_prefix: str | None = None,
    extra_search_dirs: list[Path] | None = None,
) -> dict[str, Any]:
    """One-click zero-dep SSH provisioning: probe -> stream stdlib bundle -> register -> verify."""
    probe = probe_ssh_host(host, ssh_options=ssh_options)
    remote_home = str(probe["home"]).rstrip("/")
    resolved_remote_dir = (
        remote_dir.replace("~", remote_home, 1) if remote_dir.startswith("~") else remote_dir
    ).rstrip("/")
    remote_lib = f"{resolved_remote_dir}/lib"

    tar_bytes, bundle_meta = build_stdlib_bundle(extra_search_dirs=extra_search_dirs)
    deploy_cmd = (
        f"rm -rf '{remote_lib}' && mkdir -p '{remote_lib}' && tar -xzf - -C '{remote_lib}'"
    )
    deploy_proc = _run_ssh(
        host,
        deploy_cmd,
        input_bytes=tar_bytes,
        ssh_options=ssh_options,
        timeout_seconds=60.0,
    )
    if deploy_proc.returncode != 0:
        err = deploy_proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"远程部署零依赖包失败 (exit {deploy_proc.returncode}): {err}")

    prefix = _safe_slug(connection_prefix or host.split("@")[-1])
    remote_py = str(probe["python"])
    registered_specs: list[ConnectionSpec] = []

    if probe.get("ads") and "ads_agent_bridge" in bundle_meta["packages"]:
        ads_info = probe["ads"][0]
        ads_py = str(ads_info.get("bundled_python") or remote_py)
        env_args = [
            "/usr/bin/env",
            "PYTHONNOUSERSITE=1",
            f"PYTHONPATH={remote_lib}",
            f"HPEESOF_DIR={ads_info['root']}",
        ]
        spec = ConnectionSpec(
            connection_id=f"{prefix}-ads",
            eda="keysight-ads",
            kind="ssh",
            host=host,
            ssh_options=tuple(ssh_options),
            timeout_seconds=180.0,
            command=(*env_args, ads_py, "-m", "ads_agent_bridge", "runtime", "serve"),
        )
        registry.upsert(spec)
        registered_specs.append(spec)

    if probe.get("ansysem") and "ansysem_agent_bridge" in bundle_meta["packages"]:
        ansys_info = probe["ansysem"][0]
        env_var = str(ansys_info.get("env_var") or "ANSYSEM_ROOT")
        env_args = [
            "/usr/bin/env",
            "PYTHONNOUSERSITE=1",
            f"PYTHONPATH={remote_lib}",
            f"{env_var}={ansys_info['root']}",
        ]
        spec = ConnectionSpec(
            connection_id=f"{prefix}-ansysem",
            eda="ansys-electronics-desktop",
            kind="ssh",
            host=host,
            ssh_options=tuple(ssh_options),
            timeout_seconds=180.0,
            command=(*env_args, remote_py, "-m", "ansysem_agent_bridge", "runtime", "serve"),
        )
        registry.upsert(spec)
        registered_specs.append(spec)

    verification: list[dict[str, Any]] = []
    if verify and registered_specs:
        from .vnext_core import VNextControlPlane

        control = VNextControlPlane(registry=registry)
        try:
            for spec in registered_specs:
                ctx_result = control.context(connection=spec.connection_id)
                conn_summary = (ctx_result.get("connections") or [{}])[0]
                verification.append(
                    {
                        "connection_id": spec.connection_id,
                        "eda": spec.eda,
                        "reachable": bool(conn_summary.get("reachable")),
                        "version": conn_summary.get("version"),
                        "live_sessions": conn_summary.get("live_sessions"),
                        "error": conn_summary.get("error"),
                    }
                )
        finally:
            control.close()

    return {
        "status": "connected" if registered_specs else "no_eda_detected",
        "host": host,
        "remote_lib": remote_lib,
        "bundle": bundle_meta,
        "probe": probe,
        "registered": [spec.to_dict() for spec in registered_specs],
        "verification": verification,
    }
