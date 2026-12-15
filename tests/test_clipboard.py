"""Unit tests for dual-format clipboard (text/plain + Codex-mention CF_HTML) and /ui copy."""

from __future__ import annotations

from eda_bridge_runtime import clipboard
from eda_bridge_runtime.web_ui import render_console_ui


def test_expire_only_unchanged_windows_mirror(monkeypatch):
    from types import SimpleNamespace

    ops = []
    user32 = SimpleNamespace(
        CreateWindowExW=lambda *_: 123,
        DestroyWindow=lambda _: True,
        OpenClipboard=lambda _: True,
        CloseClipboard=lambda: ops.append("close"),
        GetClipboardSequenceNumber=lambda: 100,
        EmptyClipboard=lambda: ops.append("clear") or True,
    )
    monkeypatch.setattr(clipboard.ctypes, "windll", SimpleNamespace(user32=user32), raising=False)
    monkeypatch.setattr(clipboard, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(clipboard, "_matches_windows_text", lambda text: text == "ref")
    monkeypatch.setattr(clipboard._clipboard_owner, "stamp", ("ref", 99), raising=False)
    assert not clipboard.expire_mirrored_clipboard("ref")
    assert ops == ["close"]
    clipboard._clipboard_owner.stamp = ("ref", 100)
    assert not clipboard.expire_mirrored_clipboard("other")
    clipboard._clipboard_owner.stamp = ("old", 100)
    assert not clipboard.expire_mirrored_clipboard("old")
    clipboard._clipboard_owner.stamp = ("ref", 100)
    assert clipboard.expire_mirrored_clipboard("ref")
    assert ops == ["close", "close", "clear", "close"]


def test_build_codex_mention_html_handles_mcp_resource_eda_live_and_escaping(monkeypatch) -> None:
    monkeypatch.delenv("EDA_MCP_SERVER_NAME", raising=False)
    mcp_link = (
        "[HFSS 3D@eda-server · SSLO_Seed · poly__13]"
        "(mcp-resource://eda-bridge-runtime/eda%3A%2F%2Fc%2Fd05d2c)"
    )
    html = clipboard.build_codex_mention_html(mcp_link)
    assert html is not None
    assert 'resource-mention-resource-uri="eda://c/d05d2c"' in html
    assert 'resource-mention-server="eda-bridge-runtime"' in html
    assert 'resource-mention-title="HFSS 3D@eda-server · SSLO_Seed · poly__13"' in html
    assert f">{mcp_link}</span>" in html

    live_link = (
        "[ADS@lab · Live (ads-display4)]"
        "(mcp-resource://eda-bridge-runtime/eda%3A%2F%2Flive%2Fads-display4)"
    )
    live_html = clipboard.build_codex_mention_html(live_link)
    assert live_html is not None
    assert 'resource-mention-resource-uri="eda://live/ads-display4"' in live_html

    short_link = '[ADS · A<B>&"C" · R1](eda://c/abcdef)'
    short_html = clipboard.build_codex_mention_html(short_link)
    assert short_html is not None
    assert 'resource-mention-title="ADS · A&lt;B&gt;&amp;&quot;C&quot; · R1"' in short_html
    assert 'resource-mention-resource-uri="eda://c/abcdef"' in short_html
    assert '[ADS · A&lt;B&gt;&amp;"C" · R1](eda://c/abcdef)</span>' in short_html

    # @server:uri format and arbitrary plain text must remain plain text only.
    assert clipboard.build_codex_mention_html("@eda-bridge-runtime:eda://c/d05d2c") is None
    assert clipboard.build_codex_mention_html("plain text") is None


def test_build_windows_cf_html_utf8_byte_offsets() -> None:
    link = "[ADS · 功放匹配 · R1,C2](mcp-resource://eda-bridge-runtime/eda%3A%2F%2Fc%2F7f3a9c)"
    frag = clipboard.build_codex_mention_html(link)
    assert frag is not None
    raw = clipboard.build_windows_cf_html(frag)
    assert raw.endswith(b"\x00")
    payload = raw[:-1]
    meta: dict[str, int] = {}
    for line in payload.split(b"\r\n"):
        if line.startswith((b"Start", b"End")):
            key, val = line.decode("ascii").split(":", 1)
            meta[key] = int(val)
    assert payload[meta["StartFragment"] : meta["EndFragment"]].decode("utf-8") == frag
    html_doc = payload[meta["StartHTML"] : meta["EndHTML"]].decode("utf-8")
    assert html_doc.startswith("<html><body><!--StartFragment-->")
    assert html_doc.endswith("<!--EndFragment--></body></html>")
    assert frag in html_doc


def test_write_local_clipboard_honors_eda_copy_html_opt_out(monkeypatch) -> None:
    seen: list[tuple[str, str | None]] = []

    def fake_win_write(value: str, *, html: str | None = None) -> bool:
        seen.append((value, html))
        return True

    monkeypatch.setattr(clipboard.os, "name", "nt")
    monkeypatch.setattr(clipboard, "_write_windows_clipboard", fake_win_write)

    link = "[ADS · LNA · R1](mcp-resource://eda-bridge-runtime/eda%3A%2F%2Fc%2F7f3a9c)"
    monkeypatch.delenv("EDA_COPY_HTML", raising=False)
    assert clipboard.write_local_clipboard(link) is True
    assert seen[-1][0] == link
    assert (
        seen[-1][1] is not None and 'resource-mention-resource-uri="eda://c/7f3a9c"' in seen[-1][1]
    )

    monkeypatch.setenv("EDA_COPY_HTML", "0")
    assert clipboard.write_local_clipboard(link) is True
    assert seen[-1] == (link, None)


def test_console_ui_includes_dual_clipboard_helper(monkeypatch) -> None:
    monkeypatch.delenv("EDA_COPY_HTML", raising=False)
    html = render_console_ui(api_url="http://127.0.0.1:18100", token="tok")
    assert "buildMentionHtml" in html
    assert "copyEdaLink" in html
    assert "resource-mention-resource-uri" in html
    assert "ClipboardItem" in html
    assert '"copy_html": true' in html
    assert r"/^\[([^\]\n]+)\]\(mcp-resource:\/\/" in html
    assert r"/^\[([^\]\n]+)\]\((eda:\/\/(?:c\/[a-z0-9]{6,16}|live\/[A-Za-z0-9._-]+))\)$/" in html

    monkeypatch.setenv("EDA_COPY_HTML", "0")
    html_off = render_console_ui(api_url="http://127.0.0.1:18100", token="tok")
    assert '"copy_html": false' in html_off


def test_write_local_clipboard_supports_macos_x11_and_wayland(monkeypatch) -> None:
    calls: list[tuple[list[str], str]] = []

    def fake_run(cmd: list[str], value: str) -> bool:
        calls.append((cmd, value))
        return True

    monkeypatch.setattr(clipboard.os, "name", "posix")
    monkeypatch.setattr(clipboard, "_run_clipboard_cmd", fake_run)

    monkeypatch.setattr(clipboard.sys, "platform", "darwin")
    assert clipboard.write_local_clipboard("hello") is True
    assert calls[-1] == (["pbcopy"], "hello")

    monkeypatch.setattr(clipboard.sys, "platform", "linux")
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    assert clipboard.write_local_clipboard("hello-wl") is True
    assert calls[-1] == (["wl-copy"], "hello-wl")

    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    assert clipboard.write_local_clipboard("hello-x11") is True
    assert calls[-1] == (["xclip", "-selection", "clipboard"], "hello-x11")


def test_open_clipboard_with_retry_backs_off_across_transient_locks(monkeypatch) -> None:
    sleeps: list[float] = []
    attempts = {"n": 0}

    def fake_open(_hwnd) -> int:
        attempts["n"] += 1
        return 1 if attempts["n"] == 4 else 0

    monkeypatch.setattr(clipboard.time, "sleep", lambda dt: sleeps.append(dt))
    assert clipboard._open_clipboard_with_retry(fake_open, attempts=8, retry_delay_seconds=0.015)
    assert attempts["n"] == 4
    assert sleeps == [0.015, 0.015, 0.015]

    sleeps.clear()
    attempts["n"] = 0
    assert not clipboard._open_clipboard_with_retry(
        lambda _hwnd: 0, attempts=3, retry_delay_seconds=0.01
    )
    assert sleeps == [0.01, 0.01]


def test_echo_repair_only_once_for_exact_recent_plain_text(monkeypatch):
    from types import SimpleNamespace

    calls = []
    user = SimpleNamespace(
        GetClipboardSequenceNumber=lambda: 12,
        RegisterClipboardFormatW=lambda _: 100,
        IsClipboardFormatAvailable=lambda _: False,
    )
    monkeypatch.setattr(clipboard, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(clipboard, "copy_html_enabled", lambda: True)
    monkeypatch.setattr(clipboard, "_open_windows", lambda *a, **k: True)
    monkeypatch.setattr(clipboard, "_close_windows", lambda _: None)
    monkeypatch.setattr(clipboard, "_matches_windows_text", lambda t: t == "original")
    monkeypatch.setattr(clipboard.time, "monotonic", lambda: 20)
    monkeypatch.setattr(
        clipboard.ctypes, "windll", SimpleNamespace(user32=user, kernel32=None), raising=False
    )
    monkeypatch.setattr(clipboard, "_append_windows_html", lambda *a: calls.append(a[-1]) or True)
    owner = clipboard._clipboard_owner
    monkeypatch.setattr(owner, "recent", ("original", 19, 11, "old"), raising=False)
    assert not clipboard.repair_mirrored_html("original")
    owner.recent = ("different", 21, 11, "different")
    assert not clipboard.repair_mirrored_html("different")
    owner.recent = ("original", 21, 12, "same sequence")
    assert not clipboard.repair_mirrored_html("original")
    owner.recent = ("original", 21, 11, "rich")
    assert clipboard.repair_mirrored_html("original")
    assert not clipboard.repair_mirrored_html("original")
    assert calls == ["rich"]


def test_failed_rich_write_is_not_success(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    user, kernel = Mock(), Mock()
    monkeypatch.setattr(
        clipboard.ctypes, "windll", SimpleNamespace(user32=user, kernel32=kernel), raising=False
    )
    monkeypatch.setattr(clipboard, "_open_windows", lambda _: True)
    monkeypatch.setattr(clipboard, "_close_windows", lambda _: None)
    monkeypatch.setattr(clipboard, "_alloc_bytes", lambda *_: 11)
    user.RegisterClipboardFormatW.return_value = 33
    user.SetClipboardData.return_value = 0
    assert not clipboard._write_windows_clipboard("link", html="span")
    user.SetClipboardData.assert_called_once_with(33, 11)
    assert kernel.GlobalFree.call_count == 2
