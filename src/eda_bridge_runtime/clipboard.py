"""Lightweight, fail-open local clipboard writer for explicit selection handle copies."""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys


def write_local_clipboard(text: str) -> bool:
    """Copy plain UTF-8 text to the host OS clipboard without side effects."""
    value = str(text or "")
    if not value:
        return False
    if os.name == "nt":
        return _write_windows_clipboard(value)
    if sys.platform == "darwin":
        return _run_clipboard_cmd(["pbcopy"], value)
    for cmd in (["xclip", "-selection", "clipboard"], ["xsel", "--clipboard", "--input"]):
        if _run_clipboard_cmd(cmd, value):
            return True
    return False


def _run_clipboard_cmd(cmd: list[str], value: str) -> bool:
    try:
        proc = subprocess.run(
            cmd,
            input=value.encode("utf-8"),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=2.0,
            check=False,
        )
        return proc.returncode == 0
    except OSError:
        return False
    except subprocess.TimeoutExpired:
        return False


def _write_windows_clipboard(value: str) -> bool:
    CF_UNICODETEXT = 13
    GMEM_MOVEABLE = 0x0002

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
    user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    user32.SetClipboardData.restype = ctypes.c_void_p
    user32.OpenClipboard.argtypes = [ctypes.c_void_p]

    raw = value.encode("utf-16-le") + b"\x00\x00"
    handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(raw))
    if not handle:
        return False
    ptr = kernel32.GlobalLock(handle)
    if not ptr:
        kernel32.GlobalFree(handle)
        return False
    try:
        ctypes.memmove(ptr, raw, len(raw))
    finally:
        kernel32.GlobalUnlock(handle)

    opened = False
    for _ in range(3):
        if user32.OpenClipboard(None):
            opened = True
            break
    if not opened:
        kernel32.GlobalFree(handle)
        return False
    try:
        user32.EmptyClipboard()
        if not user32.SetClipboardData(CF_UNICODETEXT, handle):
            kernel32.GlobalFree(handle)
            return False
        # Clipboard now owns handle; do not free on success.
        return True
    finally:
        user32.CloseClipboard()
