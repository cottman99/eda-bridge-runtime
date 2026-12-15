"""Zero-dependency local/SSH EDA target discovery and Worker Kernel auto-provisioner."""

from __future__ import annotations

import importlib.util
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import time
from contextlib import suppress
from pathlib import Path
from typing import Any

from .connections import ConnectionRegistry, ConnectionSpec
from .kernel import KERNEL_MODULES

_KERNEL_INIT_PY = (
    '"""Worker Kernel runtime package (deployed subset)."""\n\n'
    "from ._version import __version__\n"
    "from .kernel import *  # noqa: F403\n"
)


class ProvisionError(RuntimeError):
    """Structured provisioning failure carrying copy-ready diagnostics."""

    def __init__(
        self,
        message: str,
        *,
        error_code: str = "provision_failed",
        diagnostics: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.diagnostics = diagnostics or {}

    def to_dict(self) -> dict[str, Any]:
        return {
            "error": str(self),
            "error_code": self.error_code,
            "diagnostics": self.diagnostics,
        }


def _build_diagnostic_prompt(
    *,
    stage: str,
    host: str,
    error_code: str,
    summary: str,
    stderr: str = "",
    probed: dict[str, Any] | None = None,
) -> str:
    lines = [
        "Troubleshoot EDA Bridge remote connection setup:",
        f"- Host: {host}",
        f"- Stage: {stage} ({error_code})",
        f"- Summary: {summary}",
    ]
    if stderr:
        lines.append(f"- Output: {stderr[:500]}")
    if probed:
        lines.append(
            f"- Probe: python={probed.get('python')} ({probed.get('python_version')}), "
            f"ads={len(probed.get('ads') or [])}, ansysem={len(probed.get('ansysem') or [])}, "
            f"virtuoso={len(probed.get('virtuoso') or [])}, displays={probed.get('displays')}"
        )
    lines.append(
        "Verify passwordless SSH, remote ADS/AEDT/Virtuoso install paths, "
        "or a Python >= 3.10 interpreter."
    )
    return "\n".join(lines)


_REMOTE_PROBE_SH = r"""
set -u
HOME_DIR="${HOME:-}"

# Find Python >= 3.10
PY_BIN=""
for cand in \
  "${EDA_REMOTE_PYTHON:-}" \
  "$(command -v python3 2>/dev/null || true)" \
  "$(command -v python3.12 2>/dev/null || true)" \
  "$(command -v python3.11 2>/dev/null || true)" \
  "$(command -v python3.10 2>/dev/null || true)" \
  "$HOME_DIR"/eda/keysight/ADS*/tools/python/bin/python \
  /opt/keysight/ADS*/tools/python/bin/python
do
  [ -n "$cand" ] && [ -x "$cand" ] || continue
  if "$cand" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' \
    >/dev/null 2>&1; then
    PY_BIN="$cand"
    break
  fi
done

if [ -z "$PY_BIN" ]; then
  echo '{"ok":false,"error_code":"python_missing","error":"No Python >= 3.10 found on remote host"}'
  exit 0
fi

"$PY_BIN" - <<'PYEOF'
import glob, json, os, re, shutil, socket, sys
from pathlib import Path

home = Path.home()

def detect_pyaedt_python():
    # pipx links the entry point, but the interpreter must keep its venv path.
    import subprocess
    candidates = []
    roots = [os.environ.get("PIPX_HOME"),
             Path(os.environ.get("XDG_DATA_HOME") or home/".local/share")/"pipx",
             home/".local/pipx"]
    candidates.extend(Path(p)/"venvs/ansysem-agent-bridge/bin/python" for p in roots if p)
    launcher = shutil.which("ansysem-agent")
    if launcher:
        candidates.append(Path(launcher).resolve().with_name("python"))
    candidates.append(Path(sys.executable))
    check = ("import sys,importlib.metadata as m; d=m.distribution('pyaedt'); "
             "sys.exit(0 if sys.version_info >= (3,10) and "
             "d.locate_file('ansys/aedt/core/__init__.py').is_file() else 1)")
    for candidate in dict.fromkeys(candidates):
        try:
            if candidate.is_file() and subprocess.run(
                [str(candidate), "-I", "-c", check], cwd="/", timeout=3,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            ).returncode == 0:
                return str(candidate)
        except (OSError, subprocess.TimeoutExpired):
            continue
    return None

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
    aedt_dir = "AnsysEM"
    for pat in (
        str(home / "eda" / "ansys" / "*" / "v*" / aedt_dir),
        str(home / "ansys*" / "v*" / aedt_dir),
        str(Path("/opt") / "ansys_inc" / "v*" / aedt_dir),
        str(Path("/usr") / "ansys_inc" / "v*" / aedt_dir),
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
            ver_label = f"20{m.group(1)[:2]}.{m.group(1)[2:]}" if m else p.parent.name
            found.append({
                "root": real,
                "name": f"AEDT {ver_label}",
                "env_var": env_var,
                "version_code": m.group(1) if m else "",
            })
    return found

def _pid_alive(pid):
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return ctypes.get_last_error() == 5
        try:
            exit_code = wintypes.DWORD()
            return (
                bool(kernel.GetExitCodeProcess(handle, ctypes.byref(exit_code)))
                and exit_code.value == 259
            )
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    stat_path = Path(f"/proc/{pid}/stat")
    if stat_path.is_file():
        try:
            text = stat_path.read_text(encoding="utf-8", errors="replace")
            rp = text.rfind(")")
            if rp != -1:
                rest = text[rp + 1 :].lstrip()
                if rest and rest[0] == "Z":
                    return False
        except OSError:
            pass
    return True

def _virtuoso_root_from_bin(bin_path):
    if not bin_path:
        return None
    try:
        p = Path(bin_path).resolve()
    except OSError:
        p = Path(bin_path)
    for anc in (p.parent, *p.parents):
        if (
            (anc / "tools" / "dfII" / "bin" / "virtuoso").exists()
            or (anc / "tools.lnx86" / "dfII" / "bin" / "virtuoso").exists()
            or (anc / "bin" / "virtuoso").exists()
        ):
            return str(anc)
    return None

def _ic_release(path):
    # IC618 means 6.1.8, ICADVM20.1 and IC25.1 use year-based numbering.
    name = Path(path).name.upper()
    match = re.match(r"IC(?:ADVM)?(\d+)(?:\.(\d+))?(?:\.(\d+))?", name)
    if not match:
        return (0, 0, 0)
    major, minor, patch = match.groups()
    if len(major) == 3 and major[0] in "456" and not minor:
        return tuple(map(int, major))
    return int(major), int(minor or 0), int(patch or 0)

def detect_virtuoso():
    virt_env = (
        os.environ.get("VIRTUOSO_AGENT_DATA_DIR", "").strip()
        or os.environ.get("VIRTUOSO_AGENT_HOME", "").strip()
    )
    virt_home = Path(virt_env).expanduser() if virt_env else (home / ".virtuoso-agent")
    sess_dir = virt_home / "sessions"
    live_sessions = []
    candidates = []
    if sess_dir.is_dir():
        for spath in sorted(sess_dir.glob("*.json")):
            try:
                sdata = json.loads(spath.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(sdata, dict):
                continue
            pid = sdata.get("pid")
            if not _pid_alive(pid):
                continue
            sock = str(sdata.get("sock") or "").strip()
            cds_dir = str(sdata.get("cds_inst_dir") or "").strip()
            live_sessions.append({
                "pid": pid,
                "sock": sock,
                "sock_exists": bool(sock and os.path.lexists(sock)),
                "cds_inst_dir": cds_dir,
                "display": sdata.get("display"),
                "virtuoso_version": sdata.get("virtuoso_version"),
            })
            if cds_dir:
                candidates.append(cds_dir)

    for env_key in ("CDS_INST_DIR", "CDSHOME", "CDS_HOME", "CADENCE_HOME", "CDS_ROOT"):
        val = os.environ.get(env_key, "").strip()
        if val:
            candidates.append(val)

    tools = {name: shutil.which(name) for name in ("virtuoso", "spectre", "ocean")}
    for tool_name in ("virtuoso", "ocean"):
        inferred = _virtuoso_root_from_bin(tools.get(tool_name))
        if inferred:
            candidates.append(inferred)

    for pat in (
        str(home / "eda" / "cadence" / "IC*"),
        str(home / "cadence" / "IC*"),
        "/opt/cadence/IC*",
        "/tools/cadence/IC*",
        "/usr/local/cadence/IC*",
    ):
        candidates.extend(sorted(glob.glob(pat), key=_ic_release, reverse=True))

    found = []
    seen = set()
    session_roots = {s["cds_inst_dir"] for s in live_sessions if s.get("cds_inst_dir")}
    for c in candidates:
        p = Path(c)
        if not p.is_dir():
            continue
        real = str(p.resolve())
        if real in seen:
            continue
        has_virt = (
            (p / "tools" / "dfII" / "bin" / "virtuoso").exists()
            or (p / "tools.lnx86" / "dfII" / "bin" / "virtuoso").exists()
            or (p / "bin" / "virtuoso").exists()
        )
        if has_virt or c in session_roots or real in session_roots:
            seen.add(real)
            docs_finder = p / "doc" / "finder" / "SKILL"
            found.append({
                "root": real,
                "name": p.name,
                "docs_root": str(docs_finder) if docs_finder.is_dir() else "",
            })
    return {
        "installs": found,
        "sessions": live_sessions,
        "tools": tools,
    }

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

virtuoso_info = detect_virtuoso()
print(json.dumps({
    "ok": True,
    "hostname": socket.gethostname(),
    "home": str(home),
    "python": sys.executable,
    "pyaedt_python": detect_pyaedt_python(),
    "python_version": sys.version.split()[0],
    "ads": detect_ads(),
    "ansysem": detect_ansysem(),
    "virtuoso": virtuoso_info["installs"],
    "virtuoso_sessions": virtuoso_info["sessions"],
    "virtuoso_tools": virtuoso_info["tools"],
    "displays": detect_displays(),
}, ensure_ascii=False))
PYEOF
"""


def _safe_slug(text: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", text.strip()).strip("-._").lower()
    return (cleaned or "remote")[:40]


def _ansysem_env_var(root: str) -> str:
    m = re.search(r"[/\\]v(\d{3})(?:[/\\]|$)", root)
    return f"ANSYSEM_ROOT{m.group(1)}" if m else "ANSYSEM_ROOT"


def _norm_root(root: str | None) -> str:
    if not root:
        return ""
    return os.path.normcase(root.strip().rstrip("/\\"))


def _resolve_provision_connection_id(
    registry: ConnectionRegistry,
    *,
    prefix: str,
    node_id: str,
    vendor_eda: str,
    default_suffix: str,
    version_suffix: str,
    install_root: str,
    multi_in_call: bool,
) -> str:
    """Choose a stable, collision-free connection_id across repeated multi-version adds."""
    existing = registry.list()
    norm_new = _norm_root(install_root)
    same_node_eda = [
        spec
        for spec in existing
        if spec.effective_node_id().lower() == node_id.lower() and spec.eda == vendor_eda
    ]
    for spec in same_node_eda:
        if spec.install_root and _norm_root(spec.install_root) == norm_new:
            return spec.connection_id

    has_other_root = any(
        spec.install_root and _norm_root(spec.install_root) != norm_new for spec in same_node_eda
    )
    if multi_in_call or has_other_root:
        cand = f"{prefix}-{_safe_slug(version_suffix)}"[:64]
        existing_ids = {spec.connection_id for spec in existing}
        if cand not in existing_ids:
            return cand
        for idx in range(2, 50):
            alt = f"{cand[:58]}-{idx}"
            if alt not in existing_ids:
                return alt
        return cand

    return f"{prefix}-{default_suffix}"[:64]


_BRIDGE_REPO_PACKAGES: tuple[tuple[str, str], ...] = (
    ("ads_agent_bridge", "ads-agent-bridge"),
    ("ansysem_agent_bridge", "ansysem-agent-bridge"),
    ("virtuoso_agent_bridge", "virtuoso-agent-bridge"),
    ("jlceda_agent_bridge", "jlceda-agent-bridge"),
)


def _locate_package_root(
    package_name: str, extra_search_dirs: list[Path] | None = None
) -> Path | None:
    """Locate a pure-Python package directory from sys.path or sibling package directories."""
    spec = importlib.util.find_spec(package_name)
    if spec is not None and spec.submodule_search_locations:
        cand = Path(next(iter(spec.submodule_search_locations))).resolve()
        if cand.is_dir():
            return cand

    runtime_pkg = Path(__file__).resolve().parent
    repo_root = runtime_pkg.parent.parent
    search_roots = list(extra_search_dirs or [])
    search_roots.append(repo_root / "src")
    for _, repo_dir_name in _BRIDGE_REPO_PACKAGES:
        search_roots.append(repo_root.parent / repo_dir_name / "src")
    for root in search_roots:
        cand = root / package_name
        if cand.is_dir() and (cand / "__init__.py").is_file():
            return cand.resolve()
    return None


def build_stdlib_bundle(
    *,
    packages: tuple[str, ...] = (
        "eda_bridge_runtime",
        "ads_agent_bridge",
        "ansysem_agent_bridge",
        "virtuoso_agent_bridge",
        "jlceda_agent_bridge",
    ),
    extra_search_dirs: list[Path] | None = None,
) -> tuple[bytes, dict[str, Any]]:
    """Build an in-memory .tar.gz containing ONLY the Worker Kernel subset + bridge packages."""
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

            if pkg == "eda_bridge_runtime":
                # Ship strictly the Contract §3.2 Worker Kernel subset + minimal __init__.py.
                init_bytes = _KERNEL_INIT_PY.encode("utf-8")
                init_info = tarfile.TarInfo(name="eda_bridge_runtime/__init__.py")
                init_info.size = len(init_bytes)
                init_info.mode = 0o644
                tf.addfile(init_info, io.BytesIO(init_bytes))
                file_count += 1
                for module_file in KERNEL_MODULES:
                    src_file = pkg_dir / module_file
                    if not src_file.is_file():
                        raise ProvisionError(
                            f"Missing Worker Kernel module: {module_file}",
                            error_code="kernel_module_missing",
                        )
                    tf.add(src_file, arcname=f"eda_bridge_runtime/{module_file}")
                    file_count += 1
                continue

            parent = pkg_dir.parent
            for item in sorted(pkg_dir.rglob("*")):
                if any(
                    part in {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".git"}
                    for part in item.parts
                ):
                    continue
                if item.suffix in {".pyc", ".pyo", ".swp", ".tmp"} or ".tmp." in item.name:
                    continue
                if item.is_file():
                    rel = item.relative_to(parent).as_posix()
                    tf.add(item, arcname=rel)
                    file_count += 1

    if "eda_bridge_runtime" not in included:
        raise ProvisionError(
            "eda_bridge_runtime package not found for bundle build",
            error_code="bundle_missing",
        )

    tar_bytes = buf.getvalue()
    return tar_bytes, {
        "packages": included,
        "missing_packages": missing,
        "kernel_only": True,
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
        "ConnectTimeout=10",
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
        try:
            proc = subprocess.run(
                cmd,
                input=input_bytes,
                capture_output=True,
                timeout=timeout_seconds,
            )
        except subprocess.TimeoutExpired as exc:
            raise ProvisionError(
                f"SSH timed out: {host}",
                error_code="ssh_timeout",
                diagnostics={
                    "host": host,
                    "stage": "ssh",
                    "stderr": "Connection timed out",
                    "agent_prompt": _build_diagnostic_prompt(
                        stage="ssh",
                        host=host,
                        error_code="ssh_timeout",
                        summary=f"SSH connection to {host} timed out after {timeout_seconds:g}s",
                    ),
                },
            ) from exc
        last_proc = proc
        if proc.returncode != 255:
            return proc
        if attempt + 1 < retries:
            time.sleep(0.8)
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
        lowered = err.lower()
        if "permission denied" in lowered or "publickey" in lowered:
            code = "ssh_auth_failed"
            title = f"SSH auth failed: {host}"
        elif "could not resolve" in lowered or "no such host" in lowered:
            code = "ssh_dns_failed"
            title = f"Host not found: {host}"
        else:
            code = "ssh_unreachable"
            title = f"SSH unreachable: {host}"
        raise ProvisionError(
            title,
            error_code=code,
            diagnostics={
                "host": host,
                "stage": "probe",
                "exit_code": proc.returncode,
                "stderr": err,
                "agent_prompt": _build_diagnostic_prompt(
                    stage="probe",
                    host=host,
                    error_code=code,
                    summary=title,
                    stderr=err,
                ),
            },
        )
    out = proc.stdout.decode("utf-8", errors="replace").strip()
    lines = [line for line in out.splitlines() if line.strip().startswith("{")]
    if not lines:
        raise ProvisionError(
            f"Remote probe returned invalid output: {host}",
            error_code="probe_invalid",
            diagnostics={
                "host": host,
                "stage": "probe",
                "stderr": out[:400],
                "agent_prompt": _build_diagnostic_prompt(
                    stage="probe",
                    host=host,
                    error_code="probe_invalid",
                    summary="Remote probe did not emit JSON output",
                    stderr=out[:400],
                ),
            },
        )
    data = json.loads(lines[-1])
    if not data.get("ok"):
        code = str(data.get("error_code") or "probe_failed")
        msg = str(data.get("error") or "Remote host probe failed")
        raise ProvisionError(
            msg,
            error_code=code,
            diagnostics={
                "host": host,
                "stage": "probe",
                "stderr": msg,
                "agent_prompt": _build_diagnostic_prompt(
                    stage="probe",
                    host=host,
                    error_code=code,
                    summary=msg,
                ),
            },
        )
    return data


def discover_local_targets() -> dict[str, Any]:
    """Read-only discovery of local ADS/AEDT installations (never launches any EDA process)."""
    ads_roots: list[dict[str, str]] = []
    seen_ads: set[str] = set()

    def _add_ads(root_path: Path, name: str) -> None:
        try:
            resolved = root_path.resolve()
        except OSError:
            return
        key = os.path.normcase(str(resolved))
        if resolved.is_dir() and key not in seen_ads:
            seen_ads.add(key)
            ads_roots.append({"root": str(resolved), "name": name})

    if os.environ.get("HPEESOF_DIR"):
        p = Path(os.environ["HPEESOF_DIR"])
        _add_ads(p, p.name)

    ads_bridge_ok = _locate_package_root("ads_agent_bridge") is not None
    if ads_bridge_ok:
        try:
            from ads_agent_bridge.discovery import discover as discover_ads

            for inst in discover_ads():
                _add_ads(
                    Path(inst.install_root),
                    inst.product_version or Path(inst.install_root).name,
                )
        except Exception:
            pass

    ansys_roots: list[dict[str, str]] = []
    seen_ansys: set[str] = set()

    def _add_ansys(root_path: Path, env_var: str, name: str) -> None:
        try:
            resolved = root_path.resolve()
        except OSError:
            return
        key = os.path.normcase(str(resolved))
        if resolved.is_dir() and key not in seen_ansys:
            seen_ansys.add(key)
            ansys_roots.append({"env_var": env_var, "root": str(resolved), "name": name})

    for k, v in sorted(os.environ.items(), reverse=True):
        if k.startswith("ANSYSEM_ROOT") and v:
            p = Path(v)
            if p.is_dir():
                m = re.search(r"[/\\]v(\d{3})(?:[/\\]|$)", str(p))
                label = f"AEDT 20{m.group(1)[:2]}.{m.group(1)[2:]}" if m else k
                _add_ansys(p, _ansysem_env_var(str(p)), label)

    ansys_bridge_ok = _locate_package_root("ansysem_agent_bridge") is not None
    if ansys_bridge_ok:
        try:
            from ansysem_agent_bridge.discovery import discover_installations as discover_ansys

            for inst in discover_ansys():
                if not getattr(inst, "executable", None):
                    continue
                p = Path(inst.root)
                label = f"AEDT {inst.version}" if getattr(inst, "version", None) else p.name
                _add_ansys(p, _ansysem_env_var(str(p)), label)
        except Exception:
            pass

    virtuoso_roots: list[dict[str, str]] = []
    seen_virt: set[str] = set()

    def _add_virtuoso(root_path: Path, name: str) -> None:
        try:
            resolved = root_path.resolve()
        except OSError:
            return
        key = os.path.normcase(str(resolved))
        if resolved.is_dir() and key not in seen_virt:
            seen_virt.add(key)
            virtuoso_roots.append({"root": str(resolved), "name": name})

    for env_key in ("CDS_INST_DIR", "CDSHOME", "CDS_HOME", "CADENCE_HOME", "CDS_ROOT"):
        val = os.environ.get(env_key, "").strip()
        if val:
            p = Path(val).expanduser()
            _add_virtuoso(p, p.name)

    virt_env = (
        os.environ.get("VIRTUOSO_AGENT_DATA_DIR", "").strip()
        or os.environ.get("VIRTUOSO_AGENT_HOME", "").strip()
    )
    virt_sess_dir = (
        Path(virt_env).expanduser() if virt_env else (Path.home() / ".virtuoso-agent")
    ) / "sessions"
    if virt_sess_dir.is_dir():
        for spath in sorted(virt_sess_dir.glob("*.json")):
            with suppress(OSError, ValueError):
                sdata = json.loads(spath.read_text(encoding="utf-8"))
                if isinstance(sdata, dict):
                    cds_dir = str(sdata.get("cds_inst_dir") or "").strip()
                    if cds_dir:
                        p = Path(cds_dir).expanduser()
                        _add_virtuoso(p, str(sdata.get("virtuoso_version") or p.name))

    virt_bin = shutil.which("virtuoso") or shutil.which("ocean")
    if virt_bin:
        bp = Path(virt_bin)
        with suppress(OSError):
            bp = bp.resolve()
        for anc in (bp.parent, *bp.parents):
            if (
                (anc / "tools" / "dfII" / "bin" / "virtuoso").exists()
                or (anc / "tools.lnx86" / "dfII" / "bin" / "virtuoso").exists()
                or (anc / "bin" / "virtuoso").exists()
            ):
                _add_virtuoso(anc, anc.name)
                break

    virtuoso_bridge_ok = _locate_package_root("virtuoso_agent_bridge") is not None
    if virtuoso_bridge_ok:
        discover_virt = None
        try:
            from virtuoso_agent_bridge.discovery import (
                discover_cadence_installations as discover_virt,
            )
        except Exception:
            try:
                from virtuoso_agent_bridge.runtime_server import (
                    discover_cadence_installations as discover_virt,
                )
            except Exception:
                discover_virt = None
        if discover_virt is not None:
            try:
                for inst in discover_virt():
                    root_str = str(inst.get("root") or "").strip()
                    if not root_str:
                        continue
                    p = Path(root_str)
                    _add_virtuoso(p, str(inst.get("version") or p.name))
            except Exception:
                pass

    jlceda_roots: list[dict[str, str]] = []
    seen_jlc: set[str] = set()

    def _add_jlceda(root_path: Path, name: str) -> None:
        try:
            resolved = root_path.resolve()
        except OSError:
            return
        key = os.path.normcase(str(resolved))
        if resolved.is_dir() and key not in seen_jlc:
            seen_jlc.add(key)
            jlceda_roots.append({"root": str(resolved), "name": name})

    for env_key in ("JLCEDA_PRO_ROOT", "EASYEDA_PRO_ROOT", "LCEDA_PRO_ROOT"):
        val = os.environ.get(env_key, "").strip()
        if val:
            p = Path(val).expanduser()
            _add_jlceda(p, p.name)
    for env_key in ("JLCEDA_PRO_EXE", "EASYEDA_PRO_EXE", "LCEDA_PRO_EXE"):
        val = os.environ.get(env_key, "").strip()
        if val:
            p = Path(val).expanduser()
            if p.is_file():
                _add_jlceda(p.parent, p.parent.name)

    jlceda_bridge_ok = _locate_package_root("jlceda_agent_bridge") is not None
    if jlceda_bridge_ok:
        try:
            from jlceda_agent_bridge.discovery import (
                discover_jlceda_installations as discover_jlc,
            )

            for inst in discover_jlc():
                p = Path(inst.root)
                label = (
                    f"{inst.edition} {inst.version}"
                    if getattr(inst, "version", None) and inst.version != "unknown"
                    else p.name
                )
                _add_jlceda(p, label)
        except Exception:
            pass
    if not jlceda_roots:
        for cand_bin in ("lceda-pro", "easyeda-pro"):
            found_bin = shutil.which(cand_bin)
            if found_bin:
                bp = Path(found_bin).resolve()
                _add_jlceda(bp.parent, bp.parent.name)

    return {
        "python": sys.executable,
        "ads": ads_roots,
        "ansysem": ansys_roots,
        "virtuoso": virtuoso_roots,
        "jlceda": jlceda_roots,
        "ads_installed": [x["root"] for x in ads_roots],
        "ansysem_installed": ansys_roots,
        "virtuoso_installed": [x["root"] for x in virtuoso_roots],
        "jlceda_installed": [x["root"] for x in jlceda_roots],
        "ads_bridge_available": ads_bridge_ok,
        "ansysem_bridge_available": ansys_bridge_ok,
        "virtuoso_bridge_available": virtuoso_bridge_ok,
        "jlceda_bridge_available": jlceda_bridge_ok,
    }


def _verify_specs(
    registry: ConnectionRegistry, specs: list[ConnectionSpec]
) -> list[dict[str, Any]]:
    from .control_plane import ControlPlane

    control = ControlPlane(registry=registry)
    verification: list[dict[str, Any]] = []
    try:
        for spec in specs:
            res = control.test_connection(spec.connection_id)
            verification.append(
                {
                    "connection_id": spec.connection_id,
                    "eda": spec.eda,
                    "reachable": bool(res.get("reachable")),
                    "bridge": res.get("bridge"),
                    "bridge_version": res.get("bridge_version"),
                    "pyaedt": res.get("pyaedt"),
                    "sessions": res.get("sessions"),
                    "error": res.get("error"),
                }
            )
    finally:
        control.close()
    return verification


def connect_local_targets(
    registry: ConnectionRegistry,
    *,
    python_executable: str | None = None,
    ads_roots: list[str] | None = None,
    ansysem_roots: list[str] | None = None,
    virtuoso_roots: list[str] | None = None,
    jlceda_roots: list[str] | None = None,
    verify: bool = True,
) -> dict[str, Any]:
    """Register local ADS, AnsysEM, Virtuoso, and JLCEDA connections."""
    info = discover_local_targets()
    py = python_executable or sys.executable
    utf8_flag = ("-X", "utf8") if sys.platform == "win32" else ()
    registered_specs: list[ConnectionSpec] = []
    sel_ads = [r.strip() for r in (ads_roots or []) if r and r.strip()] or (
        [info["ads_installed"][0]] if info["ads_installed"] else []
    )
    sel_ansys = [r.strip() for r in (ansysem_roots or []) if r and r.strip()] or (
        [info["ansysem_installed"][0]["root"]] if info["ansysem_installed"] else []
    )
    sel_virtuoso = [r.strip() for r in (virtuoso_roots or []) if r and r.strip()] or (
        [info["virtuoso_installed"][0]] if info["virtuoso_installed"] else []
    )
    sel_jlceda = [r.strip() for r in (jlceda_roots or []) if r and r.strip()] or (
        [info["jlceda_installed"][0]] if info.get("jlceda_installed") else []
    )
    ads_meta_by_root = {_norm_root(x["root"]): x for x in info.get("ads", [])}
    ansys_meta_by_root = {_norm_root(x["root"]): x for x in info.get("ansysem", [])}
    virt_meta_by_root = {_norm_root(x["root"]): x for x in info.get("virtuoso", [])}
    jlc_meta_by_root = {_norm_root(x["root"]): x for x in info.get("jlceda", [])}

    if (info["ads_bridge_available"] or ads_roots) and sel_ads:
        for root in sel_ads:
            meta = ads_meta_by_root.get(_norm_root(root), {})
            label = str(meta.get("name") or Path(root).name)
            cid = _resolve_provision_connection_id(
                registry,
                prefix="local",
                node_id="local",
                vendor_eda="keysight-ads",
                default_suffix="ads",
                version_suffix=Path(root).name,
                install_root=root,
                multi_in_call=len(sel_ads) > 1,
            )
            spec = ConnectionSpec(
                connection_id=cid,
                eda="keysight-ads",
                kind="local",
                command=(py, *utf8_flag, "-m", "ads_agent_bridge", "runtime", "serve"),
                env={"HPEESOF_DIR": root},
                timeout_seconds=120.0,
                node_id="local",
                label=label,
                version=label,
                install_root=root,
            )
            registry.upsert(spec)
            registered_specs.append(spec)

    if (info["ansysem_bridge_available"] or ansysem_roots) and sel_ansys:
        for idx, root in enumerate(sel_ansys):
            meta = ansys_meta_by_root.get(_norm_root(root), {})
            env_var = _ansysem_env_var(root)
            m = re.search(r"[/\\]v(\d{3})(?:[/\\]|$)", root)
            ver_code = m.group(1) if m else str(idx + 1)
            default_lbl = f"AEDT 20{ver_code[:2]}.{ver_code[2:]}" if m else Path(root).name
            label = str(meta.get("name") or default_lbl)
            cid = _resolve_provision_connection_id(
                registry,
                prefix="local",
                node_id="local",
                vendor_eda="ansys-electronics-desktop",
                default_suffix="ansysem",
                version_suffix=f"ansysem-{ver_code}",
                install_root=root,
                multi_in_call=len(sel_ansys) > 1,
            )
            spec = ConnectionSpec(
                connection_id=cid,
                eda="ansys-electronics-desktop",
                kind="local",
                command=(py, *utf8_flag, "-m", "ansysem_agent_bridge", "runtime", "serve"),
                env={"ANSYSEM_AGENT_ROOT": root, env_var: root},
                timeout_seconds=120.0,
                node_id="local",
                label=label,
                version=label,
                install_root=root,
            )
            registry.upsert(spec)
            registered_specs.append(spec)

    if (info["virtuoso_bridge_available"] or virtuoso_roots) and sel_virtuoso:
        for root in sel_virtuoso:
            meta = virt_meta_by_root.get(_norm_root(root), {})
            label = str(meta.get("name") or Path(root).name)
            ver_slug = (
                Path(root).name
                if Path(root).name.lower().startswith("virtuoso")
                else f"virtuoso-{Path(root).name}"
            )
            cid = _resolve_provision_connection_id(
                registry,
                prefix="local",
                node_id="local",
                vendor_eda="cadence-virtuoso",
                default_suffix="virtuoso",
                version_suffix=ver_slug,
                install_root=root,
                multi_in_call=len(sel_virtuoso) > 1,
            )
            spec = ConnectionSpec(
                connection_id=cid,
                eda="cadence-virtuoso",
                kind="local",
                command=(py, *utf8_flag, "-m", "virtuoso_agent_bridge", "runtime", "serve"),
                env={"CDS_INST_DIR": root},
                timeout_seconds=120.0,
                node_id="local",
                label=label,
                version=label,
                install_root=root,
            )
            registry.upsert(spec)
            registered_specs.append(spec)

    if (info.get("jlceda_bridge_available") or jlceda_roots) and sel_jlceda:
        for root in sel_jlceda:
            meta = jlc_meta_by_root.get(_norm_root(root), {})
            label = str(meta.get("name") or Path(root).name)
            cid = _resolve_provision_connection_id(
                registry,
                prefix="local",
                node_id="local",
                vendor_eda="jlceda-pro",
                default_suffix="jlceda",
                version_suffix=f"jlceda-{Path(root).name}",
                install_root=root,
                multi_in_call=len(sel_jlceda) > 1,
            )
            spec = ConnectionSpec(
                connection_id=cid,
                eda="jlceda-pro",
                kind="local",
                command=(py, *utf8_flag, "-m", "jlceda_agent_bridge", "runtime", "serve"),
                env={"JLCEDA_PRO_ROOT": root},
                timeout_seconds=120.0,
                node_id="local",
                label=label,
                version=label,
                install_root=root,
            )
            registry.upsert(spec)
            registered_specs.append(spec)

    if not registered_specs:
        raise ProvisionError(
            "No local ADS/AEDT/Virtuoso/JLCEDA installation detected",
            error_code="no_local_eda",
            diagnostics={
                "host": "localhost",
                "stage": "local_discover",
                "probed": info,
                "agent_prompt": _build_diagnostic_prompt(
                    stage="local_discover",
                    host="localhost",
                    error_code="no_local_eda",
                    summary=(
                        "No local Keysight ADS, Ansys AEDT, Cadence Virtuoso, or JLCEDA Pro "
                        "installation found"
                    ),
                ),
            },
        )

    verification = _verify_specs(registry, registered_specs) if verify else []
    return {
        "status": "connected",
        "discovered": info,
        "registered": [spec.to_dict() for spec in registered_specs],
        "verification": verification,
    }


def provision_ssh_host(
    host: str,
    *,
    registry: ConnectionRegistry,
    remote_dir: str = "~/.eda-bridge-worker",
    ssh_options: tuple[str, ...] = (),
    verify: bool = True,
    connection_prefix: str | None = None,
    extra_search_dirs: list[Path] | None = None,
    ads_roots: list[str] | None = None,
    ansysem_roots: list[str] | None = None,
    virtuoso_roots: list[str] | None = None,
    remote_python: str | None = None,
    display: str | None = None,
) -> dict[str, Any]:
    """One-click zero-dep SSH provisioning shipping only the Worker Kernel subset."""
    probe = probe_ssh_host(host, ssh_options=ssh_options)
    remote_home = str(probe["home"]).rstrip("/")
    resolved_remote_dir = (
        remote_dir.replace("~", remote_home, 1) if remote_dir.startswith("~") else remote_dir
    ).rstrip("/")
    remote_lib = f"{resolved_remote_dir}/lib"

    explicit_ads = [r.strip() for r in (ads_roots or []) if r and r.strip()]
    explicit_ansys = [r.strip() for r in (ansysem_roots or []) if r and r.strip()]
    explicit_virtuoso = [r.strip() for r in (virtuoso_roots or []) if r and r.strip()]

    ads_by_root = {item["root"]: item for item in (probe.get("ads") or [])}
    chosen_ads: list[dict[str, Any]] = []
    if explicit_ads:
        for root in explicit_ads:
            chosen_ads.append(
                ads_by_root.get(
                    root,
                    {"root": root, "name": Path(root).name, "bundled_python": None},
                )
            )
    elif probe.get("ads"):
        chosen_ads = [probe["ads"][0]]

    ansys_by_root = {item["root"]: item for item in (probe.get("ansysem") or [])}
    chosen_ansys: list[dict[str, Any]] = []
    if explicit_ansys:
        for root in explicit_ansys:
            chosen_ansys.append(
                ansys_by_root.get(
                    root,
                    {
                        "root": root,
                        "name": Path(root).parent.name,
                        "env_var": _ansysem_env_var(root),
                    },
                )
            )
    elif probe.get("ansysem"):
        chosen_ansys = [probe["ansysem"][0]]

    virt_by_root = {
        item["root"]: item for item in (probe.get("virtuoso") or []) if item.get("root")
    }
    chosen_virtuoso: list[dict[str, Any]] = []
    if explicit_virtuoso:
        for root in explicit_virtuoso:
            chosen_virtuoso.append(
                virt_by_root.get(
                    root,
                    {"root": root, "name": Path(root).name},
                )
            )
    elif probe.get("virtuoso"):
        chosen_virtuoso = [probe["virtuoso"][0]]
    elif probe.get("virtuoso_sessions"):
        sess = probe["virtuoso_sessions"][0]
        sess_root = str(sess.get("cds_inst_dir") or "").strip()
        chosen_virtuoso = [
            {
                "root": sess_root,
                "name": str(
                    sess.get("virtuoso_version") or (Path(sess_root).name if sess_root else "")
                )
                or "Virtuoso",
            }
        ]

    if not chosen_ads and not chosen_ansys and not chosen_virtuoso:
        raise ProvisionError(
            f"No ADS/AEDT/Virtuoso found on {host}",
            error_code="no_eda_found",
            diagnostics={
                "host": host,
                "stage": "discover",
                "probed": probe,
                "agent_prompt": _build_diagnostic_prompt(
                    stage="discover",
                    host=host,
                    error_code="no_eda_found",
                    summary=(
                        f"Connected to {host} but found no ADS, AEDT, or Virtuoso install roots"
                    ),
                    probed=probe,
                ),
            },
        )

    if not remote_lib or remote_lib.strip() in {"/", "~"}:
        raise ProvisionError(
            f"Refusing unsafe remote deploy directory: {remote_lib!r}",
            error_code="invalid_remote_dir",
        )
    quoted_lib = shlex.quote(remote_lib)
    tar_bytes, bundle_meta = build_stdlib_bundle(extra_search_dirs=extra_search_dirs)
    deploy_cmd = f"rm -rf -- {quoted_lib} && mkdir -p -- {quoted_lib} && tar -xzf - -C {quoted_lib}"
    deploy_proc = _run_ssh(
        host,
        deploy_cmd,
        input_bytes=tar_bytes,
        ssh_options=ssh_options,
        timeout_seconds=60.0,
    )
    if deploy_proc.returncode != 0:
        err = deploy_proc.stderr.decode("utf-8", errors="replace").strip()
        raise ProvisionError(
            f"Remote deploy failed on {host}",
            error_code="deploy_failed",
            diagnostics={
                "host": host,
                "stage": "deploy",
                "exit_code": deploy_proc.returncode,
                "stderr": err,
                "agent_prompt": _build_diagnostic_prompt(
                    stage="deploy",
                    host=host,
                    error_code="deploy_failed",
                    summary=f"Failed deploying Worker Kernel bundle to {remote_lib}",
                    stderr=err,
                ),
            },
        )

    prefix = _safe_slug(connection_prefix or host.split("@")[-1])
    node_id = _safe_slug(connection_prefix or host.split("@")[-1])
    remote_py = (remote_python or "").strip() or str(probe["python"])
    clean_display = display.strip() if display and display.strip() else None
    registered_specs: list[ConnectionSpec] = []

    if "ads_agent_bridge" in bundle_meta["packages"]:
        for idx, ads_info in enumerate(chosen_ads):
            ads_py = (remote_python or "").strip() or str(
                ads_info.get("bundled_python") or remote_py
            )
            ver_name = str(ads_info.get("name") or f"ads-{idx + 1}")
            cid = _resolve_provision_connection_id(
                registry,
                prefix=prefix,
                node_id=node_id,
                vendor_eda="keysight-ads",
                default_suffix="ads",
                version_suffix=ver_name,
                install_root=str(ads_info["root"]),
                multi_in_call=len(chosen_ads) > 1,
            )
            env_map = {
                "PYTHONNOUSERSITE": "1",
                "PYTHONPATH": remote_lib,
                "HPEESOF_DIR": str(ads_info["root"]),
            }
            if clean_display:
                env_map["DISPLAY"] = clean_display
            spec = ConnectionSpec(
                connection_id=cid,
                eda="keysight-ads",
                kind="ssh",
                host=host,
                ssh_options=tuple(ssh_options),
                timeout_seconds=180.0,
                command=(ads_py, "-m", "ads_agent_bridge", "runtime", "serve"),
                env=env_map,
                node_id=node_id,
                label=ver_name,
                version=ver_name,
                install_root=str(ads_info["root"]),
                display=clean_display,
            )
            registry.upsert(spec)
            registered_specs.append(spec)

    if "ansysem_agent_bridge" in bundle_meta["packages"]:
        ansys_py = (remote_python or "").strip() or probe.get("pyaedt_python") or remote_py
        for idx, ansys_info in enumerate(chosen_ansys):
            env_var = str(ansys_info.get("env_var") or _ansysem_env_var(ansys_info["root"]))
            ver_code = str(ansys_info.get("version_code") or idx + 1)
            ver_name = str(ansys_info.get("name") or f"AEDT {ver_code}")
            cid = _resolve_provision_connection_id(
                registry,
                prefix=prefix,
                node_id=node_id,
                vendor_eda="ansys-electronics-desktop",
                default_suffix="ansysem",
                version_suffix=f"ansysem-{ver_code}",
                install_root=str(ansys_info["root"]),
                multi_in_call=len(chosen_ansys) > 1,
            )
            env_map = {
                "PYTHONNOUSERSITE": "1",
                "PYTHONPATH": remote_lib,
                "ANSYSEM_AGENT_ROOT": str(ansys_info["root"]),
                env_var: str(ansys_info["root"]),
            }
            if clean_display:
                env_map["DISPLAY"] = clean_display
            spec = ConnectionSpec(
                connection_id=cid,
                eda="ansys-electronics-desktop",
                kind="ssh",
                host=host,
                ssh_options=tuple(ssh_options),
                timeout_seconds=180.0,
                command=(ansys_py, "-m", "ansysem_agent_bridge", "runtime", "serve"),
                env=env_map,
                node_id=node_id,
                label=ver_name,
                version=ver_name,
                install_root=str(ansys_info["root"]),
                display=clean_display,
            )
            registry.upsert(spec)
            registered_specs.append(spec)

    if "virtuoso_agent_bridge" in bundle_meta["packages"]:
        for idx, virt_info in enumerate(chosen_virtuoso):
            virt_root = str(virt_info.get("root") or "").strip()
            ver_name = str(
                virt_info.get("name")
                or (Path(virt_root).name if virt_root else f"virtuoso-{idx + 1}")
            )
            if virt_root:
                rname = Path(virt_root).name
                ver_slug = rname if rname.lower().startswith("virtuoso") else f"virtuoso-{rname}"
            else:
                ver_slug = f"virtuoso-{idx + 1}"
            cid = _resolve_provision_connection_id(
                registry,
                prefix=prefix,
                node_id=node_id,
                vendor_eda="cadence-virtuoso",
                default_suffix="virtuoso",
                version_suffix=ver_slug,
                install_root=virt_root,
                multi_in_call=len(chosen_virtuoso) > 1,
            )
            env_map = {
                "PYTHONNOUSERSITE": "1",
                "PYTHONPATH": remote_lib,
            }
            if virt_root:
                env_map["CDS_INST_DIR"] = virt_root
            if clean_display:
                env_map["DISPLAY"] = clean_display
            spec = ConnectionSpec(
                connection_id=cid,
                eda="cadence-virtuoso",
                kind="ssh",
                host=host,
                ssh_options=tuple(ssh_options),
                timeout_seconds=180.0,
                command=(remote_py, "-m", "virtuoso_agent_bridge", "runtime", "serve"),
                env=env_map,
                node_id=node_id,
                label=ver_name,
                version=ver_name,
                install_root=virt_root or None,
                display=clean_display,
            )
            registry.upsert(spec)
            registered_specs.append(spec)

    verification = (
        _verify_specs(registry, registered_specs) if (verify and registered_specs) else []
    )
    return {
        "status": "connected" if registered_specs else "no_eda_detected",
        "host": host,
        "remote_lib": remote_lib,
        "bundle": bundle_meta,
        "probe": probe,
        "registered": [spec.to_dict() for spec in registered_specs],
        "verification": verification,
    }
