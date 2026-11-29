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


class ProvisionError(RuntimeError):
    """Structured provisioning failure carrying copy-ready Agent diagnostics."""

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


def _build_agent_prompt(
    *,
    stage: str,
    host: str,
    error_code: str,
    summary: str,
    stderr: str = "",
    probed: dict[str, Any] | None = None,
) -> str:
    lines = [
        "请帮我排查并完成 EDA Bridge 远程连接配置：",
        f"- 目标主机: {host}",
        f"- 失败阶段: {stage} ({error_code})",
        f"- 摘要: {summary}",
    ]
    if stderr:
        lines.append(f"- SSH/远程输出: {stderr[:500]}")
    if probed:
        lines.append(
            f"- 远程探测结果: python={probed.get('python')} ({probed.get('python_version')}), "
            f"ads={len(probed.get('ads') or [])}, ansysem={len(probed.get('ansysem') or [])}, "
            f"displays={probed.get('displays')}"
        )
    lines.append(
        "请检查免密 SSH、远程 ADS/AEDT 真实安装目录或 Python>=3.10 路径，并给出或直接执行修复命令。"
    )
    return "\n".join(lines)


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
  echo '{"ok":false,"error_code":"python_missing","error":"No Python >= 3.10 found on remote host"}'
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
            ver_label = f"20{m.group(1)[:2]}.{m.group(1)[2:]}" if m else p.parent.name
            found.append({
                "root": real,
                "name": f"AEDT {ver_label}",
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
    # 1. Exact same install_root on same node -> reuse existing connection_id idempotently
    for spec in same_node_eda:
        if spec.install_root and _norm_root(spec.install_root) == norm_new:
            return spec.connection_id

    # 2. Multiple selected in one call OR another different install_root already exists on this node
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

    # 3. Single install on a clean node -> keep crisp default slug
    return f"{prefix}-{default_suffix}"[:64]


def _locate_package_root(
    package_name: str, extra_search_dirs: list[Path] | None = None
) -> Path | None:
    """Locate a pure-Python package directory either from current sys.path or sibling repos."""
    spec = importlib.util.find_spec(package_name)
    if spec is not None and spec.submodule_search_locations:
        cand = Path(next(iter(spec.submodule_search_locations))).resolve()
        if cand.is_dir():
            return cand

    runtime_pkg = Path(__file__).resolve().parent
    repo_root = runtime_pkg.parent.parent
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
        raise ProvisionError(
            "eda_bridge_runtime package not found for bundle build",
            error_code="bundle_missing",
        )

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
                    "agent_prompt": _build_agent_prompt(
                        stage="ssh",
                        host=host,
                        error_code="ssh_timeout",
                        summary=f"连接 {host} 超时（>{timeout_seconds}s）",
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
                "agent_prompt": _build_agent_prompt(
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
                "agent_prompt": _build_agent_prompt(
                    stage="probe",
                    host=host,
                    error_code="probe_invalid",
                    summary="远程探测未返回 JSON",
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
                "agent_prompt": _build_agent_prompt(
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

    return {
        "python": sys.executable,
        "ads": ads_roots,
        "ansysem": ansys_roots,
        "ads_installed": [x["root"] for x in ads_roots],
        "ansysem_installed": ansys_roots,
        "ads_bridge_available": ads_bridge_ok,
        "ansysem_bridge_available": ansys_bridge_ok,
    }


def connect_local_targets(
    registry: ConnectionRegistry,
    *,
    python_executable: str | None = None,
    ads_roots: list[str] | None = None,
    ansysem_roots: list[str] | None = None,
    verify: bool = True,
) -> dict[str, Any]:
    """Register detected or manually specified local ADS/AnsysEM adapters without launching GUI."""
    info = discover_local_targets()
    py = python_executable or sys.executable
    utf8_flag = ("-X", "utf8") if sys.platform == "win32" else ()
    registered_specs: list[ConnectionSpec] = []
    sel_ads = [r.strip() for r in (ads_roots or []) if r.strip()] or (
        [info["ads_installed"][0]] if info["ads_installed"] else []
    )
    sel_ansys = [r.strip() for r in (ansysem_roots or []) if r.strip()] or (
        [info["ansysem_installed"][0]["root"]] if info["ansysem_installed"] else []
    )
    ads_meta_by_root = {_norm_root(x["root"]): x for x in info.get("ads", [])}
    ansys_meta_by_root = {_norm_root(x["root"]): x for x in info.get("ansysem", [])}
    if info["ads_bridge_available"] and sel_ads:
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
            launch_py = (
                f"import os,runpy,sys; os.environ['HPEESOF_DIR']={root!r}; "
                "sys.argv=['ads_agent_bridge','runtime','serve']; "
                "runpy.run_module('ads_agent_bridge', run_name='__main__')"
            )
            spec = ConnectionSpec(
                connection_id=cid,
                eda="keysight-ads",
                kind="local",
                command=(py, *utf8_flag, "-c", launch_py),
                timeout_seconds=120.0,
                node_id="local",
                label=label,
                version=label,
                install_root=root,
            )
            registry.upsert(spec)
            registered_specs.append(spec)
    if info["ansysem_bridge_available"] and sel_ansys:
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
            launch_py = (
                f"import os,runpy,sys; os.environ['ANSYSEM_AGENT_ROOT']={root!r}; "
                f"os.environ[{env_var!r}]={root!r}; "
                "sys.argv=['ansysem_agent_bridge','runtime','serve']; "
                "runpy.run_module('ansysem_agent_bridge', run_name='__main__')"
            )
            spec = ConnectionSpec(
                connection_id=cid,
                eda="ansys-electronics-desktop",
                kind="local",
                command=(py, *utf8_flag, "-c", launch_py),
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
            "No local ADS/AEDT installation detected",
            error_code="no_local_eda",
            diagnostics={
                "host": "localhost",
                "stage": "local_discover",
                "probed": info,
                "agent_prompt": _build_agent_prompt(
                    stage="local_discover",
                    host="localhost",
                    error_code="no_local_eda",
                    summary="本机未检测到 ADS 或 AnsysEM 安装目录",
                ),
            },
        )

    verification: list[dict[str, Any]] = []
    if verify:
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
        "status": "connected",
        "discovered": info,
        "registered": [spec.to_dict() for spec in registered_specs],
        "verification": verification,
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
    ads_roots: list[str] | None = None,
    ansysem_roots: list[str] | None = None,
    remote_python: str | None = None,
    display: str | None = None,
) -> dict[str, Any]:
    """One-click zero-dep SSH provisioning with multi-version and manual path override support."""
    probe = probe_ssh_host(host, ssh_options=ssh_options)
    remote_home = str(probe["home"]).rstrip("/")
    resolved_remote_dir = (
        remote_dir.replace("~", remote_home, 1) if remote_dir.startswith("~") else remote_dir
    ).rstrip("/")
    remote_lib = f"{resolved_remote_dir}/lib"

    explicit_ads = [r.strip() for r in (ads_roots or []) if r and r.strip()]
    explicit_ansys = [r.strip() for r in (ansysem_roots or []) if r and r.strip()]

    # Build final ADS list: explicit user choices override auto-detected default [0]
    ads_by_root = {item["root"]: item for item in (probe.get("ads") or [])}
    chosen_ads: list[dict[str, Any]] = []
    if explicit_ads:
        for root in explicit_ads:
            chosen_ads.append(
                ads_by_root.get(
                    root,
                    {
                        "root": root,
                        "name": Path(root).name,
                        "bundled_python": None,
                    },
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

    if not chosen_ads and not chosen_ansys:
        raise ProvisionError(
            f"No ADS/AEDT found on {host}",
            error_code="no_eda_found",
            diagnostics={
                "host": host,
                "stage": "discover",
                "probed": probe,
                "agent_prompt": _build_agent_prompt(
                    stage="discover",
                    host=host,
                    error_code="no_eda_found",
                    summary=f"已登录 {host}，但在默认路径未发现 ADS 或 AnsysEM 安装目录",
                    probed=probe,
                ),
            },
        )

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
        raise ProvisionError(
            f"Remote deploy failed on {host}",
            error_code="deploy_failed",
            diagnostics={
                "host": host,
                "stage": "deploy",
                "exit_code": deploy_proc.returncode,
                "stderr": err,
                "agent_prompt": _build_agent_prompt(
                    stage="deploy",
                    host=host,
                    error_code="deploy_failed",
                    summary=f"向 {remote_lib} 部署纯标准库包失败",
                    stderr=err,
                ),
            },
        )

    prefix = _safe_slug(connection_prefix or host.split("@")[-1])
    node_id = _safe_slug(connection_prefix or host.split("@")[-1])
    remote_py = (remote_python or "").strip() or str(probe["python"])
    clean_display = display.strip() if display and display.strip() else None
    display_env = [f"DISPLAY={clean_display}"] if clean_display else []
    registered_specs: list[ConnectionSpec] = []

    if "ads_agent_bridge" in bundle_meta["packages"]:
        for idx, ads_info in enumerate(chosen_ads):
            ads_py = (
                (remote_python or "").strip()
                or str(ads_info.get("bundled_python") or remote_py)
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
            env_args = [
                "/usr/bin/env",
                "PYTHONNOUSERSITE=1",
                f"PYTHONPATH={remote_lib}",
                f"HPEESOF_DIR={ads_info['root']}",
                *display_env,
            ]
            spec = ConnectionSpec(
                connection_id=cid,
                eda="keysight-ads",
                kind="ssh",
                host=host,
                ssh_options=tuple(ssh_options),
                timeout_seconds=180.0,
                command=(*env_args, ads_py, "-m", "ads_agent_bridge", "runtime", "serve"),
                node_id=node_id,
                label=ver_name,
                version=ver_name,
                install_root=str(ads_info["root"]),
                display=clean_display,
            )
            registry.upsert(spec)
            registered_specs.append(spec)

    if "ansysem_agent_bridge" in bundle_meta["packages"]:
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
            env_args = [
                "/usr/bin/env",
                "PYTHONNOUSERSITE=1",
                f"PYTHONPATH={remote_lib}",
                f"ANSYSEM_AGENT_ROOT={ansys_info['root']}",
                f"{env_var}={ansys_info['root']}",
                *display_env,
            ]
            spec = ConnectionSpec(
                connection_id=cid,
                eda="ansys-electronics-desktop",
                kind="ssh",
                host=host,
                ssh_options=tuple(ssh_options),
                timeout_seconds=180.0,
                command=(*env_args, remote_py, "-m", "ansysem_agent_bridge", "runtime", "serve"),
                node_id=node_id,
                label=ver_name,
                version=ver_name,
                install_root=str(ansys_info["root"]),
                display=clean_display,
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
