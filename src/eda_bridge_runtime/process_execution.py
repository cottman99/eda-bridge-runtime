"""Bounded, cross-platform supervision of a process created by this task."""

from __future__ import annotations

import contextlib
import os
import shutil
import signal
import subprocess
import tempfile
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from .cancellation import check_cancellation
from .errors import ExecutionError

_SYSTEMD_PROBE_CACHE: bool | None = None


def _systemd_user_env(base_env: Mapping[str, str] | None = None) -> dict[str, str]:
    """Ensure Linux systemd --user / D-Bus env vars are preserved or derived from uid."""
    env = dict(os.environ if base_env is None else base_env)
    if os.name == "posix" and hasattr(os, "getuid"):
        uid = os.getuid()
        runtime_dir = env.get("XDG_RUNTIME_DIR") or f"/run/user/{uid}"
        if Path(runtime_dir).is_dir():
            env.setdefault("XDG_RUNTIME_DIR", runtime_dir)
            bus = Path(runtime_dir) / "bus"
            if bus.exists():
                env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path={bus}")
    return env


def _systemd_user_scope_available() -> bool:
    """Return True when systemd-run --user --scope can isolate worker process trees."""
    global _SYSTEMD_PROBE_CACHE
    if os.name == "nt" or os.environ.get("EDA_BRIDGE_USE_SYSTEMD_SCOPE") == "0":
        return False
    if _SYSTEMD_PROBE_CACHE is not None:
        return _SYSTEMD_PROBE_CACHE
    if not shutil.which("systemd-run") or not shutil.which("systemctl"):
        _SYSTEMD_PROBE_CACHE = False
        return False
    try:
        res = subprocess.run(
            ["systemd-run", "--user", "--scope", "--quiet", "--collect", "--", "true"],
            env=_systemd_user_env(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
            check=False,
        )
        _SYSTEMD_PROBE_CACHE = res.returncode == 0
    except Exception:
        _SYSTEMD_PROBE_CACHE = False
    return _SYSTEMD_PROBE_CACHE


def _resolve_scope_cgroup_cpu_stat(unit: str, env: Mapping[str, str]) -> Path | None:
    """Return the cgroup v2 cpu.stat path for an active transient systemd user scope."""
    try:
        res = subprocess.run(
            ["systemctl", "--user", "show", "-p", "ControlGroup", "--value", unit],
            env=dict(env),
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        cg_path = res.stdout.strip()
        if not cg_path:
            return None
        stat_path = Path("/sys/fs/cgroup") / cg_path.lstrip("/") / "cpu.stat"
        return stat_path if stat_path.is_file() else None
    except Exception:
        return None


def _read_cgroup_cpu_usec(cpu_stat_path: Path | None) -> int | None:
    """Read cumulative usage_usec from a cgroup v2 cpu.stat file."""
    if cpu_stat_path is None:
        return None
    try:
        text = cpu_stat_path.read_text(encoding="utf-8", errors="ignore")
        for line in text.splitlines():
            if line.startswith("usage_usec "):
                return int(line.split()[1])
    except Exception:
        return None
    return None


def _scope_is_active(unit: str, env: Mapping[str, str]) -> bool:
    try:
        res = subprocess.run(
            ["systemctl", "--user", "is-active", "--quiet", unit],
            env=dict(env),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=2,
            check=False,
        )
        return res.returncode == 0
    except Exception:
        return False


def _kill_by_env_token(token: str, *, grace_seconds: float) -> None:
    """Linux non-systemd fallback: kill any setsid/daemonized child sharing EDA_BRIDGE_JOB_TOKEN."""
    if os.name == "nt" or not token:
        return
    proc_root = Path("/proc")
    if not proc_root.is_dir():
        return
    needle = f"EDA_BRIDGE_JOB_TOKEN={token}".encode("utf-8")
    self_pid = os.getpid()
    matched: list[int] = []
    for entry in proc_root.iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        if pid <= 1 or pid == self_pid:
            continue
        with contextlib.suppress(OSError, PermissionError):
            raw = (entry / "environ").read_bytes()
            if needle in raw.split(b"\x00"):
                matched.append(pid)
    if not matched:
        return
    for pid in matched:
        with contextlib.suppress(ProcessLookupError, OSError):
            os.kill(pid, signal.SIGTERM)
    if grace_seconds > 0:
        deadline = time.monotonic() + grace_seconds
        while time.monotonic() < deadline:
            alive = []
            for pid in matched:
                try:
                    os.kill(pid, 0)
                    alive.append(pid)
                except OSError:
                    pass
            if not alive:
                return
            time.sleep(0.05)
    for pid in matched:
        with contextlib.suppress(ProcessLookupError, OSError):
            os.kill(pid, signal.SIGKILL)


def _terminate_systemd_scope(
    unit: str,
    process: subprocess.Popen[bytes],
    *,
    grace_seconds: float,
    env: Mapping[str, str],
) -> bool:
    """Atomically stop all processes inside a transient systemd user scope (no orphan grpcsrv)."""
    with contextlib.suppress(Exception):
        subprocess.run(
            ["systemctl", "--user", "kill", "--kill-who=all", "--signal=SIGTERM", unit],
            env=dict(env),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
            check=False,
        )
    with contextlib.suppress(ProcessLookupError, OSError):
        os.killpg(process.pid, signal.SIGTERM)
    if grace_seconds > 0 and process.poll() is None:
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.wait(timeout=grace_seconds)
    if process.poll() is None or _scope_is_active(unit, env):
        with contextlib.suppress(Exception):
            subprocess.run(
                ["systemctl", "--user", "kill", "--kill-who=all", "--signal=SIGKILL", unit],
                env=dict(env),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                check=False,
            )
        with contextlib.suppress(ProcessLookupError, OSError):
            os.killpg(process.pid, signal.SIGKILL)
    with contextlib.suppress(subprocess.TimeoutExpired):
        process.wait(timeout=10)
    scope_dead = not _scope_is_active(unit, env)
    if not scope_dead:
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            if not _scope_is_active(unit, env):
                scope_dead = True
                break
            time.sleep(0.1)
    return process.poll() is not None and scope_dead


def _terminate_process_tree(
    process: subprocess.Popen[bytes], *, kill_tree: bool, grace_seconds: float
) -> bool:
    """Stop the owned process (and process group on POSIX / tree on Windows) gracefully, then force."""
    if process.poll() is not None:
        return True
    if os.name == "nt":
        if kill_tree:
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
                check=False,
            )
        else:
            process.terminate()
            if grace_seconds > 0:
                with contextlib.suppress(subprocess.TimeoutExpired):
                    process.wait(timeout=grace_seconds)
            if process.poll() is None:
                process.kill()
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.wait(timeout=10)
        return process.poll() is not None

    if kill_tree:
        with contextlib.suppress(ProcessLookupError, OSError):
            os.killpg(process.pid, signal.SIGTERM)
        if grace_seconds > 0:
            with contextlib.suppress(subprocess.TimeoutExpired):
                process.wait(timeout=grace_seconds)
        if process.poll() is None:
            with contextlib.suppress(ProcessLookupError, OSError):
                os.killpg(process.pid, signal.SIGKILL)
    else:
        process.terminate()
        if grace_seconds > 0:
            with contextlib.suppress(subprocess.TimeoutExpired):
                process.wait(timeout=grace_seconds)
        if process.poll() is None:
            process.kill()
    with contextlib.suppress(subprocess.TimeoutExpired):
        process.wait(timeout=10)
    return process.poll() is not None


def _sample_watch_activity(watch_paths: Sequence[str | Path] | None) -> tuple[int, float]:
    """Return bounded (total_bytes, max_mtime) across watched directories to detect silent solver work."""
    if not watch_paths:
        return (0, 0.0)
    total_bytes = 0
    max_mtime = 0.0
    seen = 0
    max_entries = 2000
    for raw in watch_paths:
        root = Path(raw)
        if not root.exists():
            continue
        if root.is_file():
            with contextlib.suppress(OSError):
                st = root.stat()
                total_bytes += int(st.st_size)
                max_mtime = max(max_mtime, float(st.st_mtime))
            continue
        stack: list[tuple[Path, int]] = [(root, 0)]
        while stack and seen < max_entries:
            cur, depth = stack.pop()
            try:
                with os.scandir(cur) as it:
                    for entry in it:
                        seen += 1
                        with contextlib.suppress(OSError):
                            st = entry.stat(follow_symlinks=False)
                            max_mtime = max(max_mtime, float(st.st_mtime))
                            if entry.is_file(follow_symlinks=False):
                                total_bytes += int(st.st_size)
                            elif entry.is_dir(follow_symlinks=False) and depth < 6:
                                stack.append((Path(entry.path), depth + 1))
                        if seen >= max_entries:
                            break
            except OSError:
                continue
    return (total_bytes, round(max_mtime, 3))


def _tail_text(stream, limit: int = 4096) -> str:
    try:
        pos = stream.tell()
        start = max(0, pos - limit)
        stream.seek(start)
        data = stream.read(pos - start)
        return data.decode("utf-8", errors="replace")
    except OSError:
        return ""


def _build_scope_command(
    command: Sequence[str], scope_unit: str
) -> list[str]:
    """Wrap command in a transient systemd user scope with optional cgroup resource caps."""
    wrapped = [
        "systemd-run",
        "--user",
        "--scope",
        "--quiet",
        "--collect",
        f"--unit={scope_unit}",
    ]
    mem_max = str(os.environ.get("EDA_BRIDGE_JOB_MEMORY_MAX") or "").strip()
    cpu_quota = str(os.environ.get("EDA_BRIDGE_JOB_CPU_QUOTA") or "").strip()
    if mem_max:
        wrapped.extend(["-p", f"MemoryMax={mem_max}"])
    if cpu_quota:
        wrapped.extend(["-p", f"CPUQuota={cpu_quota}"])
    wrapped.append("--")
    wrapped.extend(command)
    return wrapped


def run_owned_process(
    command: Sequence[str],
    *,
    timeout: float,
    stall_timeout: float | None = None,
    grace_seconds: float = 5.0,
    isolated_copy: bool = False,
    progress_callback: Callable[[dict[str, Any]], None] | None = None,
    progress_interval_seconds: float = 3.0,
    watch_paths: Sequence[str | Path] | None = None,
    cwd: str | None = None,
    env: Mapping[str, str] | None = None,
    max_output_bytes: int = 1048576,
    kill_tree: bool = True,
    log_path: str | None = None,
) -> subprocess.CompletedProcess:
    job_token = f"eda-{uuid.uuid4().hex[:16]}"
    child_env = _systemd_user_env(env)
    child_env["EDA_BRIDGE_JOB_TOKEN"] = job_token

    use_systemd_scope = (
        os.name != "nt"
        and isolated_copy
        and kill_tree
        and _systemd_user_scope_available()
    )
    scope_unit = f"eda-bridge-{uuid.uuid4().hex[:16]}.scope" if use_systemd_scope else None
    launch_cmd = (
        _build_scope_command(command, scope_unit)
        if scope_unit
        else list(command)
    )

    options = (
        {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
        if os.name == "nt"
        else {"start_new_session": True}
    )

    def _stop_worker(process: subprocess.Popen[bytes], *, grace: float) -> bool:
        if scope_unit:
            stopped = _terminate_systemd_scope(
                scope_unit, process, grace_seconds=grace, env=child_env
            )
        else:
            stopped = _terminate_process_tree(
                process, kill_tree=kill_tree, grace_seconds=grace
            )
        if kill_tree:
            _kill_by_env_token(job_token, grace_seconds=min(2.0, grace))
        return stopped

    def _evidence_base(process: subprocess.Popen[bytes], verified_stopped: bool) -> dict[str, Any]:
        ev: dict[str, Any] = {"pid": process.pid, "verified_stopped": verified_stopped}
        if scope_unit:
            ev["systemd_scope"] = scope_unit
        return ev

    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        process = subprocess.Popen(
            launch_cmd,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=err,
            cwd=cwd,
            env=child_env,
            **options,
        )
        started = time.monotonic()
        deadline = started + timeout
        last_activity = started
        last_io_bytes = 0
        last_watch_sig = _sample_watch_activity(watch_paths) if stall_timeout else (0, 0.0)
        cpu_stat_path: Path | None = (
            _resolve_scope_cgroup_cpu_stat(scope_unit, child_env) if scope_unit else None
        )
        last_cpu_usec: int | None = _read_cgroup_cpu_usec(cpu_stat_path)
        last_watch_check = started
        last_progress_emit = started - float(progress_interval_seconds)
        try:
            while process.poll() is None:
                now = time.monotonic()
                try:
                    check_cancellation()
                except ExecutionError as exc:
                    if exc.code == "cancellation_requested":
                        verified_stopped = _stop_worker(process, grace=grace_seconds)
                        if isolated_copy and kill_tree and verified_stopped:
                            raise ExecutionError(
                                "cancelled",
                                "Isolated solve cancelled and worker process tree verified stopped",
                                phase="execution",
                                uncertain=False,
                                evidence=_evidence_base(process, True),
                            ) from exc
                    raise
                if now >= deadline:
                    verified_stopped = _stop_worker(process, grace=grace_seconds)
                    if isolated_copy and kill_tree and verified_stopped:
                        raise ExecutionError(
                            "timed_out",
                            f"Solver budget ({timeout:.0f}s) elapsed; isolated worker stopped cleanly",
                            phase="execution",
                            uncertain=False,
                            evidence={
                                **_evidence_base(process, True),
                                "timeout_seconds": timeout,
                            },
                        )
                    raise ExecutionError(
                        "execution_uncertain",
                        "Execution deadline elapsed; reconcile the target before another write",
                        uncertain=True,
                    )
                cur_io_bytes = os.fstat(out.fileno()).st_size + os.fstat(err.fileno()).st_size
                if cur_io_bytes > max_output_bytes:
                    raise ExecutionError(
                        "output_limit",
                        "Worker output exceeded the configured bound",
                        uncertain=True,
                    )
                if cur_io_bytes != last_io_bytes:
                    last_io_bytes = cur_io_bytes
                    last_activity = now
                if stall_timeout is not None and stall_timeout > 0:
                    if now - last_watch_check >= 2.0:
                        last_watch_check = now
                        if scope_unit and cpu_stat_path is None:
                            cpu_stat_path = _resolve_scope_cgroup_cpu_stat(scope_unit, child_env)
                        cur_cpu_usec = _read_cgroup_cpu_usec(cpu_stat_path)
                        if cur_cpu_usec is not None:
                            if last_cpu_usec is None:
                                last_cpu_usec = cur_cpu_usec
                            elif cur_cpu_usec - last_cpu_usec >= 10_000:
                                last_cpu_usec = cur_cpu_usec
                                last_activity = now
                        watch_sig = _sample_watch_activity(watch_paths)
                        if watch_sig != last_watch_sig:
                            last_watch_sig = watch_sig
                            last_activity = now
                    if now - last_activity >= stall_timeout:
                        verified_stopped = _stop_worker(process, grace=grace_seconds)
                        raise ExecutionError(
                            "stall_timeout",
                            f"No solver progress for {stall_timeout:.0f}s; worker stopped",
                            phase="execution",
                            uncertain=not (isolated_copy and kill_tree and verified_stopped),
                            evidence={
                                **_evidence_base(process, verified_stopped),
                                "stall_timeout_seconds": stall_timeout,
                            },
                        )
                if (
                    progress_callback is not None
                    and progress_interval_seconds > 0
                    and now - last_progress_emit >= progress_interval_seconds
                ):
                    last_progress_emit = now
                    with contextlib.suppress(Exception):
                        progress_callback(
                            {
                                "elapsed_seconds": round(now - started, 1),
                                "idle_seconds": round(now - last_activity, 1),
                                "stdout_tail": _tail_text(out),
                                "stderr_tail": _tail_text(err),
                            }
                        )
                time.sleep(0.05)
        except BaseException:
            if process.poll() is None or scope_unit:
                with contextlib.suppress(Exception):
                    if process.poll() is None:
                        _stop_worker(process, grace=0.0)
                    elif scope_unit and _scope_is_active(scope_unit, child_env):
                        _terminate_systemd_scope(scope_unit, process, grace_seconds=0.0, env=child_env)
            raise
        finally:
            if scope_unit and _scope_is_active(scope_unit, child_env):
                with contextlib.suppress(Exception):
                    _terminate_systemd_scope(scope_unit, process, grace_seconds=0.5, env=child_env)
            if log_path:
                destination = Path(log_path)
                destination.parent.mkdir(parents=True, exist_ok=True)
                out.seek(0)
                err.seek(0)
                destination.write_bytes(
                    out.read(max_output_bytes) + b"\n" + err.read(max_output_bytes)
                )
        out.seek(0)
        err.seek(0)
        stdout, stderr = out.read(max_output_bytes + 1), err.read(max_output_bytes + 1)
        if len(stdout) + len(stderr) > max_output_bytes:
            raise ExecutionError(
                "output_limit", "Worker output exceeded the configured bound", uncertain=True
            )
        return subprocess.CompletedProcess(
            list(command),
            process.returncode,
            stdout.decode("utf-8", errors="replace"),
            stderr.decode("utf-8", errors="replace"),
        )
