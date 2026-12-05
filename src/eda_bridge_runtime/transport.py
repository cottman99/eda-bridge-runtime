"""Protocol v2 JSON-lines transports and dual-lane fast/exec orchestration."""

from __future__ import annotations

import contextlib
import json
import os
import queue
import shlex
import signal
import subprocess
import threading
import time
from abc import ABC, abstractmethod
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from typing import Any, TextIO

from ._version import __version__
from .errors import ExecutionError
from .protocol import (
    FAST_OPS,
    FAST_OPS_LIST,
    HANDSHAKE_PROTOCOL,
    PROTOCOL_VERSION,
    HandshakeRequest,
    HandshakeResponse,
    RequestEnvelope,
    ResponseEnvelope,
    format_v2_error,
    new_id,
)


class Transport(ABC):
    @abstractmethod
    def request(
        self, request: RequestEnvelope, *, timeout_seconds: float | None = None
    ) -> ResponseEnvelope:
        pass

    @abstractmethod
    def close(self) -> None:
        pass


class LocalTransport(Transport):
    def __init__(self, handler: Callable[[RequestEnvelope], ResponseEnvelope]):
        self.handler = handler

    def request(
        self, request: RequestEnvelope, *, timeout_seconds: float | None = None
    ) -> ResponseEnvelope:
        del timeout_seconds
        return self.handler(request)

    def close(self) -> None:
        return None


class PersistentStdioTransport(Transport):
    """One persistent child process for many requests, avoiding per-call startup."""

    def __init__(
        self,
        command: Sequence[str],
        *,
        env: Mapping[str, str] | None = None,
        timeout_seconds: float = 30,
    ):
        self.command = list(command)
        self.env: dict[str, str] = {str(k): str(v) for k, v in (env or {}).items()}
        self.timeout_seconds = timeout_seconds
        self.handshake: HandshakeResponse | None = None
        self._lock = threading.Lock()
        self._process: subprocess.Popen[str] | None = None
        self._stdout_queue: queue.Queue[str | None] = queue.Queue()
        self._stderr_tail: deque[str] = deque(maxlen=40)

    def _start(self, *, timeout_override: float | None = None) -> None:
        if self._process and self._process.poll() is None:
            return
        process_group: dict[str, Any]
        if os.name == "nt":
            process_group = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
        else:
            process_group = {"start_new_session": True}
        child_env = {**os.environ, **self.env} if self.env else None
        self._process = subprocess.Popen(  # noqa: S603
            self.command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            bufsize=1,
            env=child_env,
            **process_group,
        )
        self._stdout_queue = queue.Queue()
        self._stderr_tail = deque(maxlen=40)
        threading.Thread(target=self._read_stdout, daemon=True).start()
        threading.Thread(target=self._read_stderr, daemon=True).start()
        try:
            raw_reply = self._exchange(
                HandshakeRequest().to_dict(),
                timeout_override=timeout_override,
            )
            self.handshake = HandshakeResponse.from_dict(raw_reply)
        except Exception as exc:
            self.close()
            if isinstance(exc, TimeoutError | ConnectionError):
                raise
            raise RuntimeError(f"runtime handshake failed: {exc}") from exc

    def _read_stdout(self) -> None:
        assert self._process and self._process.stdout
        for line in self._process.stdout:
            self._stdout_queue.put(line)
        self._stdout_queue.put(None)

    def _read_stderr(self) -> None:
        assert self._process and self._process.stderr
        for line in self._process.stderr:
            self._stderr_tail.append(line.rstrip())

    def _exchange(
        self, payload: dict[str, Any], *, timeout_override: float | None = None
    ) -> dict[str, Any]:
        assert self._process and self._process.stdin
        timeout = float(timeout_override) if timeout_override is not None else self.timeout_seconds
        self._process.stdin.write(json.dumps(payload, separators=(",", ":")) + "\n")
        self._process.stdin.flush()
        try:
            line = self._stdout_queue.get(timeout=timeout)
        except queue.Empty as exc:
            # Close poisoned subprocess so a delayed reply can never desync the next call.
            self.close()
            raise TimeoutError(f"runtime stdio timed out after {timeout:g} seconds") from exc
        if not line:
            error = "\n".join(self._stderr_tail)
            self.close()
            raise ConnectionError(f"runtime stdio closed: {error[-1000:]}")
        try:
            parsed = json.loads(line)
        except json.JSONDecodeError as exc:
            self.close()
            raise ConnectionError(f"runtime stdio emitted invalid JSON: {line[:200]!r}") from exc
        if not isinstance(parsed, dict):
            self.close()
            raise ConnectionError("runtime stdio emitted non-object JSON frame")
        return parsed

    def request(
        self, request: RequestEnvelope, *, timeout_seconds: float | None = None
    ) -> ResponseEnvelope:
        effective_timeout = (
            float(timeout_seconds)
            if timeout_seconds is not None
            else float(request.timeout_seconds or self.timeout_seconds)
        )
        with self._lock:
            self._start(timeout_override=effective_timeout)
            try:
                data = self._exchange(request.to_dict(), timeout_override=effective_timeout)
            except TimeoutError:
                raise
            except (BrokenPipeError, ConnectionError, OSError) as exc:
                self.close()
                if request.is_mutating:
                    raise ConnectionError(
                        "connection was lost during a mutating request; query with the same "
                        "idempotency key instead of blindly replaying it"
                    ) from exc
                self._start(timeout_override=effective_timeout)
                data = self._exchange(request.to_dict(), timeout_override=effective_timeout)
            resp = ResponseEnvelope.from_dict(data)
            if resp.request_id and request.request_id and resp.request_id != request.request_id:
                self.close()
                raise ConnectionError(
                    f"runtime response request_id mismatch "
                    f"(expected {request.request_id}, got {resp.request_id}); transport reset"
                )
            return resp

    def close(self) -> None:
        process = self._process
        self._process = None
        self.handshake = None
        if process is None or process.poll() is not None:
            return
        if process.stdin is not None:
            with contextlib.suppress(OSError):
                process.stdin.close()
        if self._wait(process, timeout=0.75):
            return
        self._terminate_process_tree(process)

    @staticmethod
    def _wait(process: subprocess.Popen[str], *, timeout: float) -> bool:
        try:
            process.wait(timeout=timeout)
            return True
        except subprocess.TimeoutExpired:
            return False

    @classmethod
    def _terminate_process_tree(cls, process: subprocess.Popen[str]) -> None:
        if process.poll() is not None:
            return
        if os.name == "nt":
            descendants = _windows_descendant_pids(process.pid)
            try:
                completed = subprocess.run(  # noqa: S603
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=2,
                    check=False,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                if completed.returncode != 0:
                    process.kill()
            except (OSError, subprocess.TimeoutExpired):
                with contextlib.suppress(OSError):
                    process.kill()
            deadline = time.monotonic() + 0.9
            cls._wait(process, timeout=min(0.25, max(0.0, deadline - time.monotonic())))
            _terminate_and_wait_for_windows_processes(descendants, deadline=deadline)
            return

        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            return
        if cls._wait(process, timeout=0.75):
            return
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            return
        cls._wait(process, timeout=0.75)


def _windows_descendant_pids(root_pid: int) -> set[int]:
    """Snapshot descendants before taskkill can orphan them from their parent."""
    if os.name != "nt":
        return set()
    try:
        import ctypes
        from ctypes import wintypes

        class ProcessEntry(ctypes.Structure):
            _fields_ = [
                ("dwSize", wintypes.DWORD),
                ("cntUsage", wintypes.DWORD),
                ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t),
                ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", wintypes.LONG),
                ("dwFlags", wintypes.DWORD),
                ("szExeFile", wintypes.WCHAR * 260),
            ]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
        kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]
        kernel32.Process32FirstW.restype = wintypes.BOOL
        kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]
        kernel32.Process32NextW.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        snapshot = kernel32.CreateToolhelp32Snapshot(0x00000002, 0)
        if snapshot == wintypes.HANDLE(-1).value:
            return set()
        parents: dict[int, int] = {}
        try:
            entry = ProcessEntry()
            entry.dwSize = ctypes.sizeof(entry)
            available = bool(kernel32.Process32FirstW(snapshot, ctypes.byref(entry)))
            while available:
                parents[int(entry.th32ProcessID)] = int(entry.th32ParentProcessID)
                available = bool(kernel32.Process32NextW(snapshot, ctypes.byref(entry)))
        finally:
            kernel32.CloseHandle(snapshot)
    except (AttributeError, OSError):
        return set()

    descendants: set[int] = set()
    frontier = {root_pid}
    while frontier:
        children = {pid for pid, parent in parents.items() if parent in frontier}
        children -= descendants
        descendants.update(children)
        frontier = children
    return descendants


def _terminate_and_wait_for_windows_processes(process_ids: set[int], *, deadline: float) -> None:
    if os.name != "nt" or not process_ids:
        return
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
        kernel32.TerminateProcess.restype = wintypes.BOOL
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        while process_ids and time.monotonic() < deadline:
            running: set[int] = set()
            for process_id in process_ids:
                handle = kernel32.OpenProcess(0x00100001, False, process_id)
                if not handle:
                    continue
                try:
                    if kernel32.WaitForSingleObject(handle, 0) == 0x00000102:
                        kernel32.TerminateProcess(handle, 1)
                        running.add(process_id)
                finally:
                    kernel32.CloseHandle(handle)
            process_ids = running
            if process_ids:
                time.sleep(min(0.02, max(0.0, deadline - time.monotonic())))
    except (AttributeError, OSError):
        return


_DEFAULT_SSH_OPTIONS: tuple[tuple[str, str], ...] = (
    ("BatchMode", "yes"),
    ("ConnectTimeout", "10"),
    ("ServerAliveInterval", "15"),
    ("ServerAliveCountMax", "3"),
)


def _merge_ssh_options(user_options: Sequence[str]) -> list[str]:
    """Inject resilient non-interactive keepalive defaults without overriding user flags."""
    opts = list(user_options)
    joined_low = " ".join(opts).casefold()
    injected: list[str] = []
    for key, val in _DEFAULT_SSH_OPTIONS:
        if f"{key.casefold()}=" not in joined_low:
            injected.extend(["-o", f"{key}={val}"])
    return [*injected, *opts]


class SSHStdioTransport(PersistentStdioTransport):
    def __init__(
        self,
        host: str,
        remote_command: Sequence[str],
        *,
        env: Mapping[str, str] | None = None,
        ssh_binary: str = "ssh",
        ssh_options: Sequence[str] = (),
        timeout_seconds: float = 30,
    ):
        if not host or host.startswith("-"):
            raise ValueError("invalid SSH host")
        merged_opts = _merge_ssh_options(ssh_options)
        full_remote: list[str] = []
        if env:
            full_remote.append("/usr/bin/env")
            for key, value in env.items():
                full_remote.append(f"{key}={value}")
        full_remote.extend(remote_command)
        command = [ssh_binary, *merged_opts, host, shlex.join(full_remote)]
        super().__init__(command, timeout_seconds=timeout_seconds)


class DualLaneTransport(Transport):
    """Separate lazy fast control lane and exec lane so slow EDA ops never block fast ops."""

    def __init__(
        self,
        factory: Callable[[], Transport],
        *,
        fast_ops: frozenset[str] = FAST_OPS,
    ) -> None:
        self._factory = factory
        self._fast_ops = frozenset(fast_ops)
        self._init_lock = threading.Lock()
        self._fast_lane: Transport | None = None
        self._exec_lane: Transport | None = None

    def _lane_name(self, request: RequestEnvelope) -> str:
        if request.operation == "bridge.info" and bool(request.payload.get("include_manifest")):
            return "exec"
        if request.operation in self._fast_ops:
            return "fast"
        return "exec"

    def _get_lane(self, lane: str) -> Transport:
        with self._init_lock:
            if lane == "fast":
                if self._fast_lane is None:
                    self._fast_lane = self._factory()
                return self._fast_lane
            if self._exec_lane is None:
                self._exec_lane = self._factory()
            return self._exec_lane

    def request(
        self, request: RequestEnvelope, *, timeout_seconds: float | None = None
    ) -> ResponseEnvelope:
        transport = self._get_lane(self._lane_name(request))
        return transport.request(request, timeout_seconds=timeout_seconds)

    def close(self) -> None:
        with self._init_lock:
            fast, exec_lane = self._fast_lane, self._exec_lane
            self._fast_lane = None
            self._exec_lane = None
        for lane in (fast, exec_lane):
            if lane is not None:
                with contextlib.suppress(Exception):
                    lane.close()


def serve_json_lines(
    input_stream: TextIO,
    output_stream: TextIO,
    handler: Callable[[RequestEnvelope], ResponseEnvelope],
    *,
    bridge: str = "runtime",
    bridge_version: str = __version__,
    fast_ops: Sequence[str] = FAST_OPS_LIST,
) -> None:
    for line in input_stream:
        if not line.strip():
            continue
        data: dict[str, Any] = {}
        started = time.monotonic()
        try:
            loaded = json.loads(line)
            if not isinstance(loaded, dict):
                raise ValueError("runtime frame must be a JSON object")
            data = loaded
            if data.get("protocol") == HANDSHAKE_PROTOCOL:
                if data.get("version") == PROTOCOL_VERSION:
                    response: dict[str, Any] = HandshakeResponse(
                        bridge=bridge,
                        bridge_version=bridge_version,
                        fast_ops=tuple(fast_ops),
                    ).to_dict()
                else:
                    response = {
                        "protocol": HANDSHAKE_PROTOCOL,
                        "version": None,
                        "error": f"unsupported protocol version: {data.get('version')}",
                    }
            else:
                response = handler(RequestEnvelope.from_dict(data)).to_dict()
        except Exception as exc:
            facts = (
                exc.to_dict()
                if isinstance(exc, ExecutionError)
                else {"code": type(exc).__name__, "message": str(exc)[:500]}
            )
            response = ResponseEnvelope(
                request_id=str(data.get("request_id") or new_id("req")),
                status="failed",
                error=format_v2_error(facts),
                duration_ms=int(round((time.monotonic() - started) * 1000)),
            ).to_dict()
        output_stream.write(json.dumps(response, separators=(",", ":")) + "\n")
        output_stream.flush()
