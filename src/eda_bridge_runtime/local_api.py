"""Loopback HTTP + SSE + Streamable HTTP MCP server for EDA Bridge Runtime (Protocol v2)."""

from __future__ import annotations

import contextlib
import json
import os
import queue
import re
import secrets
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from ._version import __version__
from .clipboard import write_local_clipboard
from .connections import ConnectionRegistry
from .context_store import (
    CONTEXT_REF_SCHEMA,
    default_copy_link_format,
    default_mcp_server_name,
    format_copy_link,
    format_live_copy_link,
)
from .control_plane import ControlPlane, _eda_display_prefix
from .mcp import MCPHandler
from .protocol import PROTOCOL_VERSION, new_id, utc_now
from .provisioner import (
    ProvisionError,
    connect_local_targets,
    discover_local_targets,
    probe_ssh_host,
    provision_ssh_host,
)
from .resources import runtime_home
from .web_ui import render_console_ui

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 18765
MAX_BODY_BYTES = 4 * 1024 * 1024
MIN_MIRROR_INTERVAL_SECONDS = 1.5


def _read_chunked_body(stream: Any) -> bytes:
    """Read a bounded HTTP/1.1 chunked upload from desktop clients."""
    body = bytearray()
    overhead = 0

    def line() -> bytes:
        nonlocal overhead
        raw = stream.readline(4097)
        overhead += len(raw)
        if len(raw) > 4096 or overhead > 65536 or not raw.endswith(b"\r\n"):
            raise ValueError("invalid chunk framing")
        return raw[:-2]

    while True:
        size = line().split(b";", 1)[0]
        if not re.fullmatch(rb"[0-9a-fA-F]{1,16}", size):
            raise ValueError("invalid chunk size")
        n = int(size, 16)
        if not n:
            while line():
                pass  # Trailers have no bearing on authorization or framing.
            return bytes(body)
        if n > MAX_BODY_BYTES - len(body):
            raise ValueError("request body too large")
        chunk = stream.read(n)
        if len(chunk) != n or stream.read(2) != b"\r\n":
            raise ValueError("truncated chunk")
        body.extend(chunk)


def default_server_state_path() -> Path:
    return runtime_home() / "vnext-server.json"


def _allowed_origin(origin: str | None) -> str | None:
    if not origin:
        return None
    if origin == "null":
        return "null"
    parsed = urllib.parse.urlparse(origin)
    if parsed.scheme in {"dsh-app", "app"}:
        return origin
    if parsed.scheme in {"http", "https"} and parsed.hostname in {
        "127.0.0.1",
        "localhost",
        "pro.lceda.cn",
        "lceda.cn",
        "pro.easyeda.com",
        "easyeda.com",
    }:
        return origin
    return None


class LocalAPIServer:
    """Stdlib-only loopback server hosting /v1/* REST/SSE API, /mcp, and minimal /ui."""

    def __init__(
        self,
        control: ControlPlane,
        *,
        host: str = DEFAULT_HOST,
        port: int = DEFAULT_PORT,
        token: str | None = None,
        state_path: str | Path | None = None,
        mirror_remote_clipboard: bool = False,
        mirror_interval_seconds: float = 2.0,
    ) -> None:
        if host != "127.0.0.1":
            raise ValueError("local API must bind strictly to 127.0.0.1")
        self.control = control
        self.mirror_remote_clipboard = bool(mirror_remote_clipboard)
        self.mirror_interval_seconds = max(
            MIN_MIRROR_INTERVAL_SECONDS, float(mirror_interval_seconds)
        )
        if self.mirror_remote_clipboard and self.control._clipboard_writer is None:
            self.control._clipboard_writer = write_local_clipboard
        self.mcp = MCPHandler(control, resources_list_changed=False)
        self.host = host
        self.token = token or os.environ.get("EDA_RUNTIME_TOKEN") or secrets.token_hex(24)
        self.state_path = (
            Path(state_path) if state_path is not None else default_server_state_path()
        )
        self._mcp_sessions: dict[str, dict[str, Any]] = {}
        self._sessions_lock = threading.RLock()
        self._stop_event = threading.Event()
        self._mirror_thread: threading.Thread | None = None
        self._server_thread: threading.Thread | None = None
        self._started_at: str | None = None
        self._httpd = ThreadingHTTPServer((host, int(port)), self._make_handler())
        self._httpd.daemon_threads = True
        self.port: int = int(self._httpd.server_address[1])

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    @property
    def mcp_url(self) -> str:
        return f"{self.base_url}/mcp"

    @property
    def sse_url(self) -> str:
        return f"{self.base_url}/v1/events"

    @property
    def ui_url(self) -> str:
        return f"{self.base_url}/ui?token={self.token}"

    def start(self, *, write_state: bool = True) -> dict[str, Any]:
        self._started_at = utc_now()
        self._stop_event.clear()
        self._server_thread = threading.Thread(
            target=self._httpd.serve_forever,
            kwargs={"poll_interval": 0.2},
            name="eda-runtime-http",
            daemon=True,
        )
        self._server_thread.start()
        if self.mirror_remote_clipboard:
            self._mirror_thread = threading.Thread(
                target=self._mirror_loop,
                name="eda-remote-clipboard-mirror",
                daemon=True,
            )
            self._mirror_thread.start()
        info = self.connection_info()
        if write_state:
            self._write_state(info)
        return info

    def serve_forever(self, *, write_state: bool = True) -> None:
        info = self.start(write_state=write_state)
        print(json.dumps(info, ensure_ascii=False), flush=True)
        try:
            while not self._stop_event.is_set():
                time.sleep(0.25)
        except KeyboardInterrupt:
            pass
        finally:
            self.stop()

    def stop(self) -> None:
        self._stop_event.set()
        self.control.events.publish("server.stopping", {"stopped_at": utc_now()})
        with contextlib.suppress(Exception):
            self._httpd.shutdown()
        with contextlib.suppress(Exception):
            self._httpd.server_close()
        self._remove_owned_state()

    def connection_info(self) -> dict[str, Any]:
        return {
            "schema_version": PROTOCOL_VERSION,
            "protocol": PROTOCOL_VERSION,
            "pid": os.getpid(),
            "host": self.host,
            "port": self.port,
            "token": self.token,
            "api_url": self.base_url,
            "mcp_url": self.mcp_url,
            "sse_url": self.sse_url,
            "ui_url": self.ui_url,
            "version": __version__,
            "mirror_remote_clipboard": self.mirror_remote_clipboard,
            "started_at": self._started_at,
        }

    def _mirror_loop(self) -> None:
        while not self._stop_event.is_set():
            with contextlib.suppress(Exception):
                self.control.mirror_remote_clipboard_once()
            self._stop_event.wait(self.mirror_interval_seconds)

    def _write_state(self, info: dict[str, Any]) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        if os.name != "nt":
            with contextlib.suppress(OSError):
                self.state_path.parent.chmod(0o700)
        tmp = self.state_path.with_suffix(self.state_path.suffix + f".{os.getpid()}.tmp")
        with contextlib.suppress(OSError):
            tmp.unlink()
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        fd = os.open(str(tmp), flags, 0o600)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(json.dumps(info, ensure_ascii=False, indent=2) + "\n")
        except BaseException:
            with contextlib.suppress(OSError):
                tmp.unlink()
            raise
        if os.name != "nt":
            with contextlib.suppress(OSError):
                tmp.chmod(0o600)
        os.replace(tmp, self.state_path)

    def _remove_owned_state(self) -> None:
        try:
            payload = json.loads(self.state_path.read_text(encoding="utf-8"))
            if payload.get("pid") == os.getpid() and payload.get("token") == self.token:
                self.state_path.unlink()
        except (OSError, ValueError):
            pass

    def _make_handler(self):
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return None

            def _add_cors(self) -> None:
                origin = _allowed_origin(self.headers.get("Origin"))
                if origin:
                    self.send_header("Access-Control-Allow-Origin", origin)
                    self.send_header("Vary", "Origin")
                    self.send_header(
                        "Access-Control-Allow-Headers",
                        "Authorization, Content-Type, Mcp-Session-Id, Last-Event-ID",
                    )
                    self.send_header("Access-Control-Expose-Headers", "Mcp-Session-Id")
                    self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")

            def _send_json(
                self,
                status: int,
                payload: Any,
                *,
                extra_headers: dict[str, str] | None = None,
            ) -> None:
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                try:
                    self.send_response(status)
                    self._add_cors()
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    for key, val in (extra_headers or {}).items():
                        self.send_header(key, val)
                    self.end_headers()
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                    return

            def _send_empty(
                self, status: int, *, extra_headers: dict[str, str] | None = None
            ) -> None:
                try:
                    self.send_response(status)
                    self._add_cors()
                    self.send_header("Content-Length", "0")
                    for key, val in (extra_headers or {}).items():
                        self.send_header(key, val)
                    self.end_headers()
                except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                    return

            def _send_html(self, status: int, html: str) -> None:
                body = html.encode("utf-8")
                try:
                    self.send_response(status)
                    self._add_cors()
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                    return

            def _is_authorized(self, query: dict[str, list[str]]) -> bool:
                auth = self.headers.get("Authorization") or ""
                if auth.startswith("Bearer ") and secrets.compare_digest(
                    auth[7:].strip(), outer.token
                ):
                    return True
                qtoken = (query.get("token") or [""])[0]
                return bool(qtoken and secrets.compare_digest(qtoken, outer.token))

            def _read_json_body(self) -> dict[str, Any]:
                encodings = self.headers.get_all("Transfer-Encoding", [])
                lengths = self.headers.get_all("Content-Length", [])
                try:
                    if encodings:
                        if lengths or [v.strip().lower() for v in encodings] != ["chunked"]:
                            raise ValueError("invalid transfer encoding")
                        raw = _read_chunked_body(self.rfile)
                    else:
                        size = lengths[0].strip() if lengths else "0"
                        if len(lengths) > 1 or not re.fullmatch(r"[0-9]{1,16}", size):
                            raise ValueError("invalid content length")
                        length = int(size)
                        if length > MAX_BODY_BYTES:
                            raise ValueError("request body too large")
                        raw = self.rfile.read(length)
                        if len(raw) != length:
                            raise ValueError("truncated body")
                except ValueError:
                    self.close_connection = True
                    raise
                if not raw:
                    return {}
                data = json.loads(raw.decode("utf-8"))
                if not isinstance(data, dict):
                    raise ValueError("JSON body must be an object")
                return data

            def do_OPTIONS(self) -> None:  # noqa: N802
                self._send_empty(204)

            def do_GET(self) -> None:  # noqa: N802
                parsed = urllib.parse.urlparse(self.path)
                path = parsed.path
                query = urllib.parse.parse_qs(parsed.query)

                if path == "/v1/health":
                    self._send_json(
                        200,
                        {"ok": True, "version": __version__, "protocol": PROTOCOL_VERSION},
                    )
                    return

                if not self._is_authorized(query):
                    self._send_json(401, {"error": "unauthorized"})
                    return

                try:
                    if path == "/mcp":
                        self._send_json(
                            405,
                            {
                                "error": "method_not_allowed",
                                "message": "Use POST /mcp for JSON-RPC requests.",
                            },
                            extra_headers={"Allow": "POST, DELETE, OPTIONS"},
                        )
                        return
                    if path in {"/ui", "/ui/"}:
                        self._send_html(
                            200,
                            render_console_ui(api_url=outer.base_url, token=outer.token),
                        )
                        return
                    if path == "/v1/events":
                        self._serve_sse(query)
                        return
                    if path == "/v1/contexts":
                        limit = int((query.get("limit") or ["20"])[0])
                        refresh = (query.get("refresh") or ["0"])[0] in {"1", "true", "yes"}
                        raw_items = outer.control.list_recent_contexts(limit=limit, refresh=refresh)
                        items = [
                            {
                                **item,
                                "copy_link": format_copy_link(
                                    str(item.get("id") or ""),
                                    str(item.get("label") or item.get("uri") or "EDA"),
                                )
                                if item.get("id")
                                else str(item.get("markdown") or ""),
                            }
                            for item in raw_items
                        ]
                        self._send_json(200, {"contexts": items})
                        return
                    if path == "/v1/mentions":
                        q = (query.get("query") or [""])[0]
                        limit = int((query.get("limit") or ["15"])[0])
                        refresh = (query.get("refresh") or ["0"])[0] in {"1", "true", "yes"}
                        items = outer.control.list_mention_entries(
                            query=q, limit=limit, refresh=refresh
                        )
                        self._send_json(
                            200,
                            {
                                "items": items,
                                "copy_format": default_copy_link_format(),
                                "server_name": default_mcp_server_name(),
                            },
                        )
                        return
                    if path.startswith("/v1/contexts/"):
                        cid = urllib.parse.unquote(path[len("/v1/contexts/") :]).strip("/")
                        res = outer.control.resolve_contexts([cid])
                        if not res["contexts"]:
                            self._send_json(404, {"error": f"context not found: {cid}"})
                            return
                        ctx_item = dict(res["contexts"][0])
                        if ctx_item.get("id"):
                            ctx_item["copy_link"] = format_copy_link(
                                str(ctx_item["id"]),
                                str(ctx_item.get("label") or ctx_item.get("uri") or "EDA"),
                            )
                        self._send_json(200, ctx_item)
                        return
                    if path == "/v1/config":
                        self._send_json(200, outer.control.config.get())
                        return
                    if path == "/v1/connections":
                        probe = (query.get("probe") or ["0"])[0] in {"1", "true", "yes"}
                        conns = []
                        for conn in outer.control.list_connections(probe=probe):
                            conn_id = str(conn.get("connection_id") or "")
                            prefix = _eda_display_prefix(
                                str(conn.get("eda") or ""),
                                host=conn.get("host") if conn.get("kind") == "ssh" else None,
                            )
                            live_label = f"{prefix} · Live ({conn_id})"
                            conns.append(
                                {
                                    **conn,
                                    "live_uri": f"eda://live/{conn_id}",
                                    "live_copy_link": format_live_copy_link(conn_id, live_label)
                                    if conn_id
                                    else "",
                                }
                            )
                        self._send_json(200, {"connections": conns})
                        return
                    if path == "/v1/jobs":
                        limit = int((query.get("limit") or ["30"])[0])
                        self._send_json(
                            200,
                            {"jobs": outer.control.jobs.list_recent(limit=limit)},
                        )
                        return
                    if path.startswith("/v1/jobs/"):
                        jid = urllib.parse.unquote(path[len("/v1/jobs/") :]).strip("/")
                        refresh = (query.get("refresh") or ["0"])[0] in {"1", "true", "yes"}
                        rec = outer.control.jobs.get_job(jid)
                        if rec is None:
                            self._send_json(404, {"error": f"job not found: {jid}"})
                            return
                        if refresh:
                            status_view = outer.control.job(action="status", job_id=jid)
                            self._send_json(200, status_view)
                            return
                        self._send_json(200, rec)
                        return
                    self._send_json(404, {"error": f"not found: {path}"})
                except ProvisionError as exc:
                    self._send_json(422, exc.to_dict())
                except KeyError as exc:
                    self._send_json(404, {"error": str(exc)})
                except Exception as exc:
                    self._send_json(400, {"error": str(exc)})

            def do_POST(self) -> None:  # noqa: N802
                parsed = urllib.parse.urlparse(self.path)
                path = parsed.path
                query = urllib.parse.parse_qs(parsed.query)
                if not self._is_authorized(query):
                    self._send_json(401, {"error": "unauthorized"})
                    return

                try:
                    body = self._read_json_body()
                    if path == "/v1/config":
                        self._send_json(
                            200, outer.control.config.set_save_policy(body["save_policy"])
                        )
                        return
                    if path.startswith("/v1/connections/") and path.endswith("/policy"):
                        cid = urllib.parse.unquote(path[len("/v1/connections/") : -len("/policy")])
                        spec = outer.control.registry.set_save_policy(cid, body["save_policy"])
                        self._send_json(
                            200, {"connection_id": cid, **outer.control.config.resolve(spec)}
                        )
                        return
                    if path == "/mcp":
                        self._handle_mcp_post(body)
                        return
                    if path == "/v1/contexts":
                        if body.get("schema") == CONTEXT_REF_SCHEMA:
                            copy_to_clipboard = bool(body.get("copy_to_clipboard", False))
                            ctx_payload = {
                                k: v for k, v in body.items() if k != "copy_to_clipboard"
                            }
                            stored = outer.control.contexts.upsert(
                                ctx_payload, connection_id=ctx_payload.get("connection_id")
                            )
                            copy_link = (
                                format_copy_link(
                                    str(stored.get("id") or ""),
                                    str(stored.get("label") or stored.get("uri") or "EDA"),
                                )
                                if stored.get("id")
                                else str(stored.get("markdown") or "")
                            )
                            copied = False
                            if copy_to_clipboard and copy_link:
                                copied = write_local_clipboard(copy_link)
                            response_payload = {
                                **stored,
                                "copy_link": copy_link,
                                "clipboard_copied": copied,
                            }
                            outer.control.events.publish("context.captured", response_payload)
                            self._send_json(200, response_payload)
                            return
                        refs = body.get("refs")
                        if refs is None:
                            raise ValueError(
                                "POST /v1/contexts requires an eda.context-ref/v1 object or 'refs'"
                            )
                        res = outer.control.resolve_contexts(
                            refs,
                            connection=body.get("connection"),
                            include_manifest=bool(body.get("include_manifest", False)),
                        )
                        self._send_json(200, res)
                        return
                    if path == "/v1/connections/test":
                        cid = str(body.get("connection_id") or "").strip()
                        if cid:
                            self._send_json(200, outer.control.test_connection(cid))
                            return
                        kind = str(body.get("kind") or ("ssh" if body.get("host") else "local"))
                        if kind == "local":
                            self._send_json(
                                200, {"kind": "local", "probe": discover_local_targets()}
                            )
                            return
                        if kind == "ssh":
                            host = str(body.get("host") or "").strip()
                            if not host:
                                raise ValueError("host is required for kind='ssh'")
                            probe = probe_ssh_host(
                                host, ssh_options=tuple(body.get("ssh_options") or ())
                            )
                            self._send_json(200, {"kind": "ssh", "host": host, "probe": probe})
                            return
                        raise ValueError(f"unsupported connection kind: {kind!r}")
                    if path == "/v1/connections/connect":
                        kind = str(body.get("kind") or ("ssh" if body.get("host") else "local"))
                        if kind == "local":
                            result = connect_local_targets(
                                outer.control.registry,
                                ads_roots=list(body.get("ads_roots") or ()),
                                ansysem_roots=list(body.get("ansysem_roots") or ()),
                                virtuoso_roots=list(body.get("virtuoso_roots") or ()),
                                jlceda_roots=list(body.get("jlceda_roots") or ()),
                                verify=bool(body.get("verify", True)),
                            )
                        elif kind == "ssh":
                            host = str(body.get("host") or "").strip()
                            if not host:
                                raise ValueError("host is required for kind='ssh'")
                            result = provision_ssh_host(
                                host,
                                registry=outer.control.registry,
                                remote_dir=str(body.get("remote_dir") or "~/.eda-bridge-worker"),
                                ssh_options=tuple(body.get("ssh_options") or ()),
                                verify=bool(body.get("verify", True)),
                                connection_prefix=body.get("connection_prefix"),
                                ads_roots=list(body.get("ads_roots") or ()),
                                ansysem_roots=list(body.get("ansysem_roots") or ()),
                                virtuoso_roots=list(body.get("virtuoso_roots") or ()),
                                remote_python=body.get("remote_python"),
                                display=body.get("display"),
                            )
                        else:
                            raise ValueError(f"unsupported connection kind: {kind!r}")
                        outer.control.events.publish(
                            "connections.updated",
                            {"connections": outer.control.list_connections(probe=False)},
                        )
                        self._send_json(200, result)
                        return
                    if path.startswith("/v1/jobs/") and path.endswith("/cancel"):
                        jid = urllib.parse.unquote(path[len("/v1/jobs/") : -len("/cancel")]).strip(
                            "/"
                        )
                        res = outer.control.job(
                            action="cancel",
                            job_id=jid,
                            connection=body.get("connection"),
                        )
                        self._send_json(200 if res.get("ok") else 409, res)
                        return
                    if path.startswith("/v1/patches/") and path.endswith("/rollback"):
                        pid = urllib.parse.unquote(
                            path[len("/v1/patches/") : -len("/rollback")]
                        ).strip("/")
                        res = outer.control.job(
                            action="rollback",
                            patch_id=pid,
                            connection=body.get("connection"),
                        )
                        self._send_json(200 if res.get("ok") else 409, res)
                        return
                    self._send_json(404, {"error": f"not found: {path}"})
                except ProvisionError as exc:
                    self._send_json(422, exc.to_dict())
                except KeyError as exc:
                    self._send_json(404, {"error": str(exc)})
                except Exception as exc:
                    self._send_json(400, {"error": str(exc)})

            def do_DELETE(self) -> None:  # noqa: N802
                parsed = urllib.parse.urlparse(self.path)
                path = parsed.path
                query = urllib.parse.parse_qs(parsed.query)
                if not self._is_authorized(query):
                    self._send_json(401, {"error": "unauthorized"})
                    return
                try:
                    if path == "/mcp":
                        sid = self.headers.get("Mcp-Session-Id")
                        if sid:
                            with outer._sessions_lock:
                                outer._mcp_sessions.pop(sid, None)
                        self._send_empty(204)
                        return
                    if path.startswith("/v1/connections/"):
                        conn_id = urllib.parse.unquote(path[len("/v1/connections/") :]).strip("/")
                        removed = outer.control.registry.remove(conn_id)
                        if removed:
                            outer.control.drop_transport(conn_id)
                            outer.control.events.publish(
                                "connections.updated",
                                {"connections": outer.control.list_connections(probe=False)},
                            )
                        self._send_json(
                            200 if removed else 404,
                            {"removed": removed, "connection_id": conn_id},
                        )
                        return
                    self._send_json(404, {"error": f"not found: {path}"})
                except Exception as exc:
                    self._send_json(400, {"error": str(exc)})

            def _handle_mcp_post(self, message: dict[str, Any]) -> None:
                method = message.get("method")
                session_id = self.headers.get("Mcp-Session-Id")
                extra_headers: dict[str, str] = {}
                if method == "initialize":
                    session_id = session_id or new_id("mcpsess")
                    with outer._sessions_lock:
                        outer._mcp_sessions[session_id] = {"created_at": utc_now()}
                    extra_headers["Mcp-Session-Id"] = session_id
                elif session_id:
                    with outer._sessions_lock:
                        if session_id not in outer._mcp_sessions:
                            outer._mcp_sessions[session_id] = {"created_at": utc_now()}
                    extra_headers["Mcp-Session-Id"] = session_id

                reply = outer.mcp.handle(message)
                if reply is None:
                    self._send_empty(202, extra_headers=extra_headers)
                    return
                self._send_json(200, reply, extra_headers=extra_headers)

            def _serve_sse(self, query: dict[str, list[str]]) -> None:
                raw_last = (
                    self.headers.get("Last-Event-ID") or (query.get("last_event_id") or [""])[0]
                )
                last_id = int(raw_last) if raw_last.isdigit() else None
                sub = outer.control.events.subscribe(last_event_id=last_id)
                self.send_response(200)
                self._add_cors()
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "keep-alive")
                self.end_headers()
                try:
                    init_payload = json.dumps(
                        {
                            "connections": outer.control.list_connections(probe=False),
                            "jobs": outer.control.jobs.list_recent(limit=20),
                            "contexts": outer.control.contexts.list_recent(limit=20),
                        },
                        ensure_ascii=False,
                    )
                    self.wfile.write(f"event: snapshot\ndata: {init_payload}\n\n".encode())
                    self.wfile.flush()
                    while not outer._stop_event.is_set():
                        try:
                            event = sub.get(timeout=1.0)
                        except queue.Empty:
                            self.wfile.write(b": keepalive\n\n")
                            self.wfile.flush()
                            continue
                        if event.get("event") == "server.stopping":
                            break
                        encoded = json.dumps(event["data"], ensure_ascii=False)
                        frame = f"id: {event['id']}\nevent: {event['event']}\ndata: {encoded}\n\n"
                        self.wfile.write(frame.encode("utf-8"))
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass
                finally:
                    outer.control.events.unsubscribe(sub)

        return Handler


def run_local_server(
    *,
    registry: ConnectionRegistry | None = None,
    port: int = DEFAULT_PORT,
    token: str | None = None,
    mirror_remote_clipboard: bool = False,
    mirror_interval_seconds: float = 2.0,
) -> None:
    control = ControlPlane(
        registry=registry,
        clipboard_writer=write_local_clipboard if mirror_remote_clipboard else None,
    )
    server = LocalAPIServer(
        control,
        port=port,
        token=token,
        mirror_remote_clipboard=mirror_remote_clipboard,
        mirror_interval_seconds=mirror_interval_seconds,
    )
    try:
        server.serve_forever(write_state=True)
    finally:
        control.close()
