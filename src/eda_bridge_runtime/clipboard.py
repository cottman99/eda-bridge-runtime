"""Lightweight, fail-open local clipboard writer for explicit selection handle copies."""

from __future__ import annotations

import ctypes
import html as _html
import os
import re
import subprocess
import sys
import threading
import time
import urllib.parse

_DEFAULT_MCP_SERVER_NAME = "eda-bridge-runtime"
_MCP_RESOURCE_LINK_RE = re.compile(
    r"^\[([^\]\n]+)\]\((mcp-resource://([^/\s)]+)/([^\s)?]+)(?:\?[^\s)]*)?)\)$"
)
_EDA_LINK_RE = re.compile(r"^\[([^\]\n]+)\]\((eda://(?:c/[a-z0-9]{6,16}|live/[A-Za-z0-9._-]+))\)$")
_FALSE_VALUES = frozenset({"0", "false", "no", "off"})


def copy_html_enabled() -> bool:
    """Return True unless ``EDA_COPY_HTML`` explicitly opts out of companion HTML."""
    raw = os.environ.get("EDA_COPY_HTML", "").strip().lower()
    return raw not in _FALSE_VALUES


def build_codex_mention_html(
    text: str,
    *,
    server_name: str | None = None,
) -> str | None:
    """Build a fallback-preserving Codex ``resourceMention`` HTML span for an EDA link.

    In Codex Desktop App and Codex VS Code, ``pastePreferredHtml`` matches
    ``span[resource-mention-resource-uri][resource-mention-server][resource-mention-title]``
    and collapses the paste directly into a clickable native card while discarding
    the leaf node's inner text. In other rich-text editors, unknown attributes are
    stripped and the inner Markdown link is preserved verbatim (zero ID loss).
    Plain-text clients (DSH, ZCode, CLIs) read ``text/plain`` only.
    """
    raw = str(text or "").strip()
    if not raw:
        return None
    fallback_server = (
        server_name or os.environ.get("EDA_MCP_SERVER_NAME") or _DEFAULT_MCP_SERVER_NAME
    ).strip() or _DEFAULT_MCP_SERVER_NAME
    title = ""
    server = fallback_server
    resource_uri = ""

    mcp_match = _MCP_RESOURCE_LINK_RE.fullmatch(raw)
    if mcp_match is not None:
        title = mcp_match.group(1).strip()
        server = urllib.parse.unquote(mcp_match.group(3)).strip() or fallback_server
        resource_uri = urllib.parse.unquote(mcp_match.group(4)).strip()
    else:
        eda_match = _EDA_LINK_RE.fullmatch(raw)
        if eda_match is None:
            return None
        title = eda_match.group(1).strip()
        resource_uri = eda_match.group(2).strip()

    if not (title and server and resource_uri.startswith("eda://")):
        return None
    return (
        "<span"
        f' resource-mention-resource-uri="{_html.escape(resource_uri, quote=True)}"'
        f' resource-mention-server="{_html.escape(server, quote=True)}"'
        f' resource-mention-title="{_html.escape(title, quote=True)}"'
        ">"
        f"{_html.escape(raw, quote=False)}"
        "</span>"
    )


def build_windows_cf_html(html_fragment: str) -> bytes:
    """Encode an HTML fragment into Microsoft's UTF-8 ``CF_HTML`` clipboard format."""
    prefix = b"<html><body><!--StartFragment-->"
    frag = html_fragment.encode("utf-8")
    suffix = b"<!--EndFragment--></body></html>"
    header_tpl = (
        "Version:0.9\r\n"
        "StartHTML:{start_html:010d}\r\n"
        "EndHTML:{end_html:010d}\r\n"
        "StartFragment:{start_frag:010d}\r\n"
        "EndFragment:{end_frag:010d}\r\n"
    )
    dummy = header_tpl.format(start_html=0, end_html=0, start_frag=0, end_frag=0).encode("ascii")
    start_html = len(dummy)
    start_frag = start_html + len(prefix)
    end_frag = start_frag + len(frag)
    end_html = end_frag + len(suffix)
    header = header_tpl.format(
        start_html=start_html,
        end_html=end_html,
        start_frag=start_frag,
        end_frag=end_frag,
    ).encode("ascii")
    return header + prefix + frag + suffix + b"\x00"


def write_local_clipboard(text: str, *, html: str | None = None) -> bool:
    """Copy UTF-8 text (plus optional companion Codex-mention HTML on Windows) to clipboard."""
    value = str(text or "")
    if not value:
        return False
    companion_html = (
        html
        if html is not None
        else (build_codex_mention_html(value) if copy_html_enabled() else None)
    )
    if os.name == "nt":
        return _write_windows_clipboard(value, html=companion_html)
    if sys.platform == "darwin":
        return _run_clipboard_cmd(["pbcopy"], value)
    cmds: list[list[str]] = []
    if os.environ.get("WAYLAND_DISPLAY"):
        cmds.append(["wl-copy"])
    cmds.extend([["xclip", "-selection", "clipboard"], ["xsel", "--clipboard", "--input"]])
    if not os.environ.get("WAYLAND_DISPLAY"):
        cmds.append(["wl-copy"])
    return any(_run_clipboard_cmd(cmd, value) for cmd in cmds)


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


def _open_clipboard_with_retry(
    open_clipboard,
    *,
    attempts: int = 8,
    retry_delay_seconds: float = 0.015,
) -> bool:
    """Retry Win32 OpenClipboard with brief backoff to survive transient clipboard locks."""
    total = max(1, int(attempts))
    for attempt in range(total):
        if open_clipboard(None):
            return True
        if attempt + 1 < total and retry_delay_seconds > 0:
            time.sleep(retry_delay_seconds)
    return False


_clipboard_owner = threading.local()


def _open_windows(user32, *, attempts: int = 8) -> bool:
    # A NULL owner lets another NULL opener interfere between EmptyClipboard
    # and SetClipboardData. Use a private message-only HWND for this operation.
    create = user32.CreateWindowExW
    create.restype = ctypes.c_void_p
    hwnd = create(0, "STATIC", "", 0, 0, 0, 0, 0, ctypes.c_void_p(-3), None, None, None)
    if not hwnd:
        return False
    user32.OpenClipboard.argtypes = [ctypes.c_void_p]
    if not _open_clipboard_with_retry(lambda _: user32.OpenClipboard(hwnd), attempts=attempts):
        user32.DestroyWindow(ctypes.c_void_p(hwnd))
        return False
    _clipboard_owner.hwnd = hwnd
    return True


def _close_windows(user32) -> None:
    user32.CloseClipboard()
    user32.DestroyWindow(ctypes.c_void_p(_clipboard_owner.hwnd))
    _clipboard_owner.hwnd = None


def expire_mirrored_clipboard(expected: str) -> bool:
    """Invalidate only this mirror thread's last unmodified Windows write."""
    if os.name != "nt":
        return False
    stamp = getattr(_clipboard_owner, "stamp", None)
    if not stamp or stamp[0] != expected or not stamp[1]:
        return False
    user32 = ctypes.windll.user32
    if not _open_windows(user32):
        return False
    try:
        if user32.GetClipboardSequenceNumber() != stamp[1]:
            _clipboard_owner.stamp = None
            return False
        if not _matches_windows_text(expected):
            return False
        if not user32.EmptyClipboard():
            return False
        _clipboard_owner.stamp = None
        return True
    finally:
        _close_windows(user32)


def _matches_windows_text(expected: str) -> bool:
    """Compare only the expected bytes while holding the clipboard open."""
    get_data = ctypes.windll.user32.GetClipboardData
    get_data.argtypes = [ctypes.c_uint]
    get_data.restype = ctypes.c_void_p
    handle = get_data(13)
    kernel = ctypes.windll.kernel32
    kernel.GlobalSize.argtypes = [ctypes.c_void_p]
    kernel.GlobalSize.restype = ctypes.c_size_t
    raw = expected.encode("utf-16-le") + b"\x00\x00"
    if not handle or kernel.GlobalSize(handle) < len(raw):
        return False
    ptr = kernel.GlobalLock(handle)
    if not ptr:
        return False
    try:
        return ctypes.string_at(ptr, len(raw)) == raw
    finally:
        kernel.GlobalUnlock(handle)


def repair_mirrored_html(expected: str) -> bool:
    """Restore a single plain-text echo from remote desktop clipboard sync."""
    if os.name != "nt" or not copy_html_enabled():
        return False
    recent = getattr(_clipboard_owner, "recent", None)
    if not recent or recent[0] != expected or time.monotonic() > recent[1]:
        return False
    user32 = ctypes.windll.user32
    if not _open_windows(user32, attempts=1):
        return False
    try:
        if user32.GetClipboardSequenceNumber() == recent[2]:
            return False
        _clipboard_owner.recent = None
        if not _matches_windows_text(expected):
            return False
        fmt = user32.RegisterClipboardFormatW("HTML Format")
        if not fmt or user32.IsClipboardFormatAvailable(fmt):
            return False
        # Append the missing format under the same lock. Never empty a newer copy
        # or claim its sequence number for disconnect cleanup.
        return _append_windows_html(user32, ctypes.windll.kernel32, fmt, recent[3])
    finally:
        _close_windows(user32)


def _alloc_bytes(kernel32, raw: bytes) -> int:
    handle = kernel32.GlobalAlloc(0x0002, len(raw))  # GMEM_MOVEABLE
    if not handle:
        return 0
    ptr = kernel32.GlobalLock(handle)
    if not ptr:
        kernel32.GlobalFree(handle)
        return 0
    try:
        ctypes.memmove(ptr, raw, len(raw))
    finally:
        kernel32.GlobalUnlock(handle)
    return int(handle)


def _append_windows_html(user32, kernel32, fmt: int, fragment: str) -> bool:
    handle = _alloc_bytes(kernel32, build_windows_cf_html(fragment))
    if not handle:
        return False
    if not user32.SetClipboardData(fmt, handle):
        kernel32.GlobalFree(handle)
        return False
    return True


def _write_windows_clipboard(value: str, *, html: str | None = None) -> bool:
    CF_UNICODETEXT = 13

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
    user32.RegisterClipboardFormatW.argtypes = [ctypes.c_wchar_p]
    user32.RegisterClipboardFormatW.restype = ctypes.c_uint

    cf_html = int(user32.RegisterClipboardFormatW("HTML Format")) if html else 0
    if html and not cf_html:
        return False
    handle = _alloc_bytes(kernel32, value.encode("utf-16-le") + b"\x00\x00")
    if not handle:
        return False

    opened = _open_windows(user32)
    if not opened:
        kernel32.GlobalFree(handle)
        return False
    success = False
    try:
        if not user32.EmptyClipboard():
            kernel32.GlobalFree(handle)
            return False
        _clipboard_owner.recent = _clipboard_owner.stamp = None
        if html and not _append_windows_html(user32, kernel32, cf_html, html):
            kernel32.GlobalFree(handle)
            return False
        if not user32.SetClipboardData(CF_UNICODETEXT, handle):
            kernel32.GlobalFree(handle)
            user32.EmptyClipboard()
            return False
        success = True
        return True
    finally:
        _close_windows(user32)
        # Windows synthesizes additional formats on close, advancing the sequence.
        if success:
            seq = user32.GetClipboardSequenceNumber()
            _clipboard_owner.stamp = (value, seq)
            if html:
                _clipboard_owner.recent = (value, time.monotonic() + 4.0, seq, html)
