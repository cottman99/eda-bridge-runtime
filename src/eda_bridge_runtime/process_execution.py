"""Bounded, cross-platform supervision of a process created by this task."""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from .cancellation import check_cancellation
from .errors import ExecutionError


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
    """Return shallow (total_bytes, max_mtime) across watched directories to detect silent solver work."""
    if not watch_paths:
        return (0, 0.0)
    total_bytes = 0
    max_mtime = 0.0
    seen = 0
    max_entries = 200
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
                            elif entry.is_dir(follow_symlinks=False) and depth < 3:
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
    options = (
        {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
        if os.name == "nt"
        else {"start_new_session": True}
    )
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        process = subprocess.Popen(
            list(command),
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=err,
            cwd=cwd,
            env=env,
            **options,
        )
        started = time.monotonic()
        deadline = started + timeout
        last_activity = started
        last_io_bytes = 0
        last_watch_sig = _sample_watch_activity(watch_paths) if stall_timeout else (0, 0.0)
        last_watch_check = started
        last_progress_emit = started - float(progress_interval_seconds)
        try:
            while process.poll() is None:
                now = time.monotonic()
                try:
                    check_cancellation()
                except ExecutionError as exc:
                    if exc.code == "cancellation_requested":
                        verified_stopped = _terminate_process_tree(
                            process, kill_tree=kill_tree, grace_seconds=grace_seconds
                        )
                        if isolated_copy and kill_tree and verified_stopped:
                            raise ExecutionError(
                                "cancelled",
                                "Isolated solve cancelled and worker process tree verified stopped",
                                phase="execution",
                                uncertain=False,
                                evidence={"pid": process.pid, "verified_stopped": True},
                            ) from exc
                    raise
                if now >= deadline:
                    verified_stopped = _terminate_process_tree(
                        process, kill_tree=kill_tree, grace_seconds=grace_seconds
                    )
                    if isolated_copy and kill_tree and verified_stopped:
                        raise ExecutionError(
                            "timed_out",
                            f"Solver budget ({timeout:.0f}s) elapsed; isolated worker stopped cleanly",
                            phase="execution",
                            uncertain=False,
                            evidence={
                                "pid": process.pid,
                                "verified_stopped": True,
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
                        watch_sig = _sample_watch_activity(watch_paths)
                        if watch_sig != last_watch_sig:
                            last_watch_sig = watch_sig
                            last_activity = now
                    if now - last_activity >= stall_timeout:
                        verified_stopped = _terminate_process_tree(
                            process, kill_tree=kill_tree, grace_seconds=grace_seconds
                        )
                        raise ExecutionError(
                            "stall_timeout",
                            f"No solver progress for {stall_timeout:.0f}s; worker stopped",
                            phase="execution",
                            uncertain=not (isolated_copy and kill_tree and verified_stopped),
                            evidence={
                                "pid": process.pid,
                                "verified_stopped": verified_stopped,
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
            if process.poll() is None:
                _terminate_process_tree(process, kill_tree=kill_tree, grace_seconds=0.0)
            raise
        finally:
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
