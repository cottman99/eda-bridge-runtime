"""Loopback HTTP + SSE + Stateful Streamable HTTP MCP server for EDA Bridge vNext."""

from __future__ import annotations

import contextlib
import json
import os
import queue
import secrets
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from ._version import __version__
from .clipboard import write_local_clipboard
from .connections import ConnectionRegistry, runtime_home
from .protocol import new_id, utc_now
from .provisioner import (
    ProvisionError,
    connect_local_targets,
    discover_local_targets,
    probe_ssh_host,
    provision_ssh_host,
)
from .vnext_core import VNextControlPlane, VNextMCPHandler

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 18765
MAX_BODY_BYTES = 4 * 1024 * 1024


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
    if parsed.scheme in {"http", "https"} and parsed.hostname in {"127.0.0.1", "localhost"}:
        return origin
    return None


class VNextHTTPServer:
    """Stdlib-only loopback server hosting /v1/* Staging/SSE API and /mcp Streamable HTTP."""

    def __init__(
        self,
        control: VNextControlPlane,
        *,
        host: str = DEFAULT_HOST,
        port: int = DEFAULT_PORT,
        token: str | None = None,
        state_path: str | Path | None = None,
        sync_interval_seconds: float = 0.0,
        auto_clipboard: bool = False,
    ) -> None:
        if host != "127.0.0.1":
            raise ValueError("vNext local API must bind strictly to 127.0.0.1")
        self.control = control
        if auto_clipboard and self.control._clipboard_writer is None:
            self.control._clipboard_writer = write_local_clipboard
        self.mcp = VNextMCPHandler(control)
        self.host = host
        self.token = token or os.environ.get("EDA_VNEXT_TOKEN") or secrets.token_hex(24)
        self.state_path = (
            Path(state_path) if state_path is not None else default_server_state_path()
        )
        self.sync_interval_seconds = max(0.0, float(sync_interval_seconds))
        self._mcp_sessions: dict[str, dict[str, Any]] = {}
        self._sessions_lock = threading.RLock()
        self._stop_event = threading.Event()
        self._sync_thread: threading.Thread | None = None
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

    def start(self, *, write_state: bool = True) -> dict[str, Any]:
        self._started_at = utc_now()
        self._stop_event.clear()
        self._server_thread = threading.Thread(
            target=self._httpd.serve_forever,
            kwargs={"poll_interval": 0.2},
            name="eda-vnext-http",
            daemon=True,
        )
        self._server_thread.start()
        if self.sync_interval_seconds > 0:
            self._sync_thread = threading.Thread(
                target=self._sync_loop,
                name="eda-vnext-sync",
                daemon=True,
            )
            self._sync_thread.start()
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
        # Wake any waiting SSE streams cleanly.
        self.control.events.publish("server.stopping", {"stopped_at": utc_now()})
        with contextlib.suppress(Exception):
            self._httpd.shutdown()
        with contextlib.suppress(Exception):
            self._httpd.server_close()
        self._remove_owned_state()

    def connection_info(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "pid": os.getpid(),
            "host": self.host,
            "port": self.port,
            "token": self.token,
            "api_url": self.base_url,
            "mcp_url": self.mcp_url,
            "sse_url": self.sse_url,
            "version": __version__,
            "started_at": self._started_at,
        }

    def _sync_loop(self) -> None:
        last_job_sync = 0.0
        while not self._stop_event.wait(self.sync_interval_seconds):
            try:
                self.control.sync_remote_staging(
                    respect_backoff=True, probe_timeout_seconds=8.0
                )
            except Exception:
                pass
            now = time.monotonic()
            if now - last_job_sync >= max(2.5, self.sync_interval_seconds):
                last_job_sync = now
                with contextlib.suppress(Exception):
                    self.control.sync_active_jobs(probe_timeout_seconds=8.0)

    def _write_state(self, info: dict[str, Any]) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix(self.state_path.suffix + f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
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
                    self.send_header(
                        "Access-Control-Allow-Methods", "GET, POST, PATCH, DELETE, OPTIONS"
                    )

            def _send_json(
                self,
                status: int,
                payload: Any,
                *,
                extra_headers: dict[str, str] | None = None,
            ) -> None:
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self._add_cors()
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                for key, val in (extra_headers or {}).items():
                    self.send_header(key, val)
                self.end_headers()
                self.wfile.write(body)

            def _send_empty(
                self, status: int, *, extra_headers: dict[str, str] | None = None
            ) -> None:
                self.send_response(status)
                self._add_cors()
                self.send_header("Content-Length", "0")
                for key, val in (extra_headers or {}).items():
                    self.send_header(key, val)
                self.end_headers()

            def _send_html(self, status: int, html: str) -> None:
                body = html.encode("utf-8")
                self.send_response(status)
                self._add_cors()
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _is_authorized(self, query: dict[str, list[str]]) -> bool:
                auth = self.headers.get("Authorization") or ""
                if auth.startswith("Bearer ") and secrets.compare_digest(
                    auth[7:].strip(), outer.token
                ):
                    return True
                qtoken = (query.get("token") or [""])[0]
                return bool(qtoken and secrets.compare_digest(qtoken, outer.token))

            def _read_json_body(self) -> dict[str, Any]:
                length = int(self.headers.get("Content-Length") or "0")
                if length > MAX_BODY_BYTES:
                    raise ValueError("request body too large")
                if length <= 0:
                    return {}
                raw = self.rfile.read(length)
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
                    self._send_json(200, {"ok": True, "version": __version__})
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
                        from .web_ui import render_environment_ui

                        self._send_html(
                            200,
                            render_environment_ui(api_url=outer.base_url, token=outer.token),
                        )
                        return
                    if path == "/v1/events":
                        self._serve_sse(query)
                        return
                    if path == "/v1/topology":
                        do_refresh = (query.get("refresh") or ["0"])[0] in {"1", "true", "yes"}
                        topo = outer.control.topology(refresh=do_refresh)
                        if do_refresh:
                            outer.control.events.publish("topology.updated", topo)
                        self._send_json(200, topo)
                        return
                    if path == "/v1/nodes":
                        self._send_json(
                            200,
                            {
                                "nodes": outer.control.registry.list_nodes(),
                                "focus": outer.control.focus.get(),
                                "local": discover_local_targets(),
                            },
                        )
                        return
                    if path == "/v1/focus":
                        self._send_json(200, {"focus": outer.control.focus.get()})
                        return
                    if path == "/v1/memory":
                        eda_f = (query.get("eda") or [None])[0]
                        q = (query.get("query") or [None])[0]
                        limit = int((query.get("limit") or ["20"])[0])
                        items = (
                            outer.control.memory.search(q, eda=eda_f, limit=limit)
                            if q
                            else outer.control.memory.list_recent(eda=eda_f, limit=limit)
                        )
                        self._send_json(200, {"memories": items})
                        return
                    if path == "/v1/targets":
                        self._send_json(
                            200,
                            {
                                "targets": [
                                    item.to_dict() for item in outer.control.registry.list()
                                ],
                                "nodes": outer.control.registry.list_nodes(),
                                "focus": outer.control.focus.get(),
                                "local": discover_local_targets(),
                            },
                        )
                        return
                    if path == "/v1/context":
                        eda = (query.get("eda") or [None])[0]
                        conn = (query.get("connection") or [None])[0]
                        node = (query.get("node") or [None])[0]
                        raw_refs = (query.get("refs") or [None])[0]
                        refs = (
                            [r.strip() for r in raw_refs.split(",") if r.strip()]
                            if raw_refs
                            else None
                        )
                        self._send_json(
                            200,
                            outer.control.context(
                                eda=eda, connection=conn, node=node, refs=refs
                            ),
                        )
                        return
                    if path == "/v1/staging":
                        if (query.get("sync") or ["0"])[0] in {"1", "true", "yes"}:
                            outer.control.sync_remote_staging()
                        self._send_json(200, outer.control.staging.snapshot())
                        return
                    if path == "/v1/jobs":
                        limit = int((query.get("limit") or ["30"])[0])
                        self._send_json(200, {"jobs": outer.control.jobs.list_recent(limit=limit)})
                        return
                    if path.startswith("/v1/jobs/"):
                        job_id = urllib.parse.unquote(path[len("/v1/jobs/") :]).strip("/")
                        self._send_json(200, outer.control.jobs.get(job_id))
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
                    if path == "/mcp":
                        self._handle_mcp_post(body)
                        return
                    if path == "/v1/targets/probe":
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
                                host,
                                ssh_options=tuple(body.get("ssh_options") or ()),
                            )
                            self._send_json(200, {"kind": "ssh", "host": host, "probe": probe})
                            return
                        raise ValueError(f"Unsupported target kind: {kind!r}")
                    if path == "/v1/targets/connect":
                        kind = str(body.get("kind") or ("ssh" if body.get("host") else "local"))
                        if kind == "local":
                            result = connect_local_targets(
                                outer.control.registry,
                                ads_roots=list(body.get("ads_roots") or ()),
                                ansysem_roots=list(body.get("ansysem_roots") or ()),
                                verify=bool(body.get("verify", True)),
                            )
                        elif kind == "ssh":
                            host = str(body.get("host") or "").strip()
                            if not host:
                                raise ValueError("host is required for kind='ssh'")
                            result = provision_ssh_host(
                                host,
                                registry=outer.control.registry,
                                remote_dir=str(body.get("remote_dir") or "~/.eda-bridge-vnext"),
                                ssh_options=tuple(body.get("ssh_options") or ()),
                                verify=bool(body.get("verify", True)),
                                connection_prefix=body.get("connection_prefix"),
                                ads_roots=list(body.get("ads_roots") or ()),
                                ansysem_roots=list(body.get("ansysem_roots") or ()),
                                remote_python=body.get("remote_python"),
                                display=body.get("display"),
                            )
                        else:
                            raise ValueError(f"Unsupported target kind: {kind!r}")
                        topo = outer.control.topology(refresh=False)
                        outer.control.events.publish(
                            "targets.updated",
                            {
                                "targets": [
                                    item.to_dict() for item in outer.control.registry.list()
                                ],
                                "nodes": topo["nodes"],
                                "focus": topo["focus"],
                            },
                        )
                        outer.control.events.publish("topology.updated", topo)
                        # Non-blocking background pre-warm of version-locked docs & symbol FTS5.
                        reg_list = list(result.get("registered") or [])
                        if reg_list:
                            def _prewarm(items: list[dict[str, Any]]) -> None:
                                for item in items:
                                    cid = item.get("connection_id")
                                    eda_raw = str(item.get("eda") or "")
                                    eda_s = "ads" if "ads" in eda_raw.lower() else "ansysem"
                                    if cid:
                                        with contextlib.suppress(Exception):
                                            outer.control.docs(
                                                eda=eda_s,
                                                query="open",
                                                scope="all",
                                                limit=1,
                                                connection=str(cid),
                                            )

                            threading.Thread(
                                target=_prewarm,
                                args=(reg_list,),
                                name="eda-docs-prewarm",
                                daemon=True,
                            ).start()
                        self._send_json(200, result)
                        return
                    if path == "/v1/memory":
                        mem = outer.control.memory.remember(
                            eda=str(body.get("eda") or ""),
                            title=str(body.get("title") or ""),
                            note=str(body.get("note") or ""),
                            version=body.get("version"),
                            snippet=str(body.get("snippet") or ""),
                            job_id=body.get("job_id"),
                            tags=tuple(body.get("tags") or ()),
                        )
                        self._send_json(200, {"memory": mem})
                        return
                    if path == "/v1/focus":
                        cur = outer.control.focus.get()
                        req_mode = str(
                            body.get("mode")
                            or (
                                "focus"
                                if body.get("connection_id")
                                else (
                                    cur.get("mode")
                                    if "edit_policy" in body and "connection_id" not in body
                                    else "auto"
                                )
                            )
                        )
                        focus_state = outer.control.set_focus(
                            mode=req_mode,
                            connection_id=body.get("connection_id")
                            if "connection_id" in body
                            else cur.get("connection_id"),
                            workspace=body.get("workspace")
                            if "workspace" in body
                            else cur.get("workspace"),
                            locked=bool(
                                body.get("locked") if "locked" in body else cur.get("locked", False)
                            ),
                            edit_policy=body.get("edit_policy"),
                        )
                        outer.control.events.publish(
                            "topology.updated", outer.control.topology(refresh=False)
                        )
                        self._send_json(200, {"focus": focus_state})
                        return
                    if path == "/v1/staging/groups":
                        result = outer.control.staging.upsert_group(body)
                        clip_text = result.get("clipboard_text")
                        if clip_text and outer.control._clipboard_writer is not None:
                            with contextlib.suppress(Exception):
                                outer.control._clipboard_writer(str(clip_text))
                        self._send_json(200, result)
                        return
                    if path == "/v1/staging/dispatch":
                        batch = outer.control.staging.dispatch(global_note=body.get("global_note"))
                        self._send_json(200, {"status": "dispatched", "batch": batch})
                        return
                    if path.startswith("/v1/jobs/") and path.endswith("/action"):
                        job_id = urllib.parse.unquote(
                            path[len("/v1/jobs/") : -len("/action")]
                        ).strip("/")
                        action = str(body.get("action") or "")
                        result = outer.control.job(
                            job_id=job_id,
                            action=action,
                            connection=body.get("connection"),
                            wait_seconds=body.get("wait_seconds"),
                        )
                        status_code = 200 if result.get("status") != "failed" else 409
                        self._send_json(status_code, result)
                        return
                    self._send_json(404, {"error": f"not found: {path}"})
                except ProvisionError as exc:
                    self._send_json(422, exc.to_dict())
                except KeyError as exc:
                    self._send_json(404, {"error": str(exc)})
                except Exception as exc:
                    self._send_json(400, {"error": str(exc)})

            def do_PATCH(self) -> None:  # noqa: N802
                parsed = urllib.parse.urlparse(self.path)
                query = urllib.parse.parse_qs(parsed.query)
                if not self._is_authorized(query):
                    self._send_json(401, {"error": "unauthorized"})
                    return
                try:
                    body = self._read_json_body()
                    if parsed.path == "/v1/staging/note":
                        batch = outer.control.staging.set_global_note(
                            str(body.get("global_note") or "")
                        )
                        self._send_json(200, batch)
                        return
                    if parsed.path == "/v1/focus":
                        cur = outer.control.focus.get()
                        req_mode = str(
                            body.get("mode")
                            or (
                                "focus"
                                if body.get("connection_id")
                                else (
                                    cur.get("mode")
                                    if "edit_policy" in body and "connection_id" not in body
                                    else "auto"
                                )
                            )
                        )
                        focus_state = outer.control.set_focus(
                            mode=req_mode,
                            connection_id=body.get("connection_id")
                            if "connection_id" in body
                            else cur.get("connection_id"),
                            workspace=body.get("workspace")
                            if "workspace" in body
                            else cur.get("workspace"),
                            locked=bool(
                                body.get("locked") if "locked" in body else cur.get("locked", False)
                            ),
                            edit_policy=body.get("edit_policy"),
                        )
                        outer.control.events.publish(
                            "topology.updated", outer.control.topology(refresh=False)
                        )
                        self._send_json(200, {"focus": focus_state})
                        return
                    self._send_json(404, {"error": f"not found: {parsed.path}"})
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
                    if path == "/v1/focus":
                        focus_state = outer.control.focus.clear()
                        outer.control.events.publish(
                            "topology.updated", outer.control.topology(refresh=False)
                        )
                        self._send_json(200, {"focus": focus_state})
                        return
                    if path.startswith("/v1/memory/"):
                        mid = urllib.parse.unquote(path[len("/v1/memory/") :]).strip("/")
                        removed = outer.control.memory.delete(mid)
                        self._send_json(
                            200 if removed else 404, {"removed": removed, "memory_id": mid}
                        )
                        return
                    if path.startswith("/v1/nodes/"):
                        node_id = urllib.parse.unquote(path[len("/v1/nodes/") :]).strip("/")
                        removed_ids = outer.control.registry.remove_node(node_id)
                        if removed_ids:
                            for cid in removed_ids:
                                outer.control._drop_transport(cid)
                            topo = outer.control.topology(refresh=False)
                            outer.control.events.publish(
                                "targets.updated",
                                {
                                    "targets": [
                                        item.to_dict() for item in outer.control.registry.list()
                                    ],
                                    "nodes": topo["nodes"],
                                    "focus": topo["focus"],
                                },
                            )
                            outer.control.events.publish("topology.updated", topo)
                        self._send_json(
                            200 if removed_ids else 404,
                            {
                                "removed": bool(removed_ids),
                                "node_id": node_id,
                                "removed_connections": removed_ids,
                            },
                        )
                        return
                    if path.startswith("/v1/targets/"):
                        conn_id = urllib.parse.unquote(path[len("/v1/targets/") :]).strip("/")
                        removed = outer.control.registry.remove(conn_id)
                        if removed:
                            outer.control._drop_transport(conn_id)
                            topo = outer.control.topology(refresh=False)
                            outer.control.events.publish(
                                "targets.updated",
                                {
                                    "targets": [
                                        item.to_dict() for item in outer.control.registry.list()
                                    ],
                                    "nodes": topo["nodes"],
                                    "focus": topo["focus"],
                                },
                            )
                            outer.control.events.publish("topology.updated", topo)
                        self._send_json(
                            200 if removed else 404,
                            {"removed": removed, "connection_id": conn_id},
                        )
                        return
                    if path == "/v1/staging":
                        batch = outer.control.staging.clear()
                        threading.Thread(
                            target=outer.control.sync_remote_staging,
                            kwargs={"probe_timeout_seconds": 6.0},
                            daemon=True,
                        ).start()
                        self._send_json(200, {"status": "cleared", "batch": batch})
                        return
                    if path.startswith("/v1/staging/groups/"):
                        group_id = urllib.parse.unquote(path[len("/v1/staging/groups/") :]).strip(
                            "/"
                        )
                        removed, batch = outer.control.staging.delete_group(group_id)
                        if removed:
                            threading.Thread(
                                target=outer.control.sync_remote_staging,
                                kwargs={"probe_timeout_seconds": 6.0},
                                daemon=True,
                            ).start()
                        self._send_json(
                            200 if removed else 404,
                            {"removed": removed, "group_id": group_id, "batch": batch},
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
                            # Auto-register authorized sessions after restart for DSH reconnects.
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
                    # Send initial snapshot event immediately so UI hydrates on connect.
                    topo = outer.control.topology(refresh=False)
                    init_payload = json.dumps(
                        {
                            "batch": outer.control.staging.snapshot(),
                            "jobs": outer.control.jobs.list_recent(limit=15),
                            "focus": topo["focus"],
                            "topology": topo,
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


def run_vnext_server(
    *,
    registry: ConnectionRegistry | None = None,
    port: int = DEFAULT_PORT,
    token: str | None = None,
    sync_interval_seconds: float = 0.4,
    auto_clipboard: bool = True,
) -> None:
    control = VNextControlPlane(
        registry=registry,
        clipboard_writer=write_local_clipboard if auto_clipboard else None,
    )
    server = VNextHTTPServer(
        control,
        port=port,
        token=token,
        sync_interval_seconds=sync_interval_seconds,
        auto_clipboard=auto_clipboard,
    )
    try:
        server.serve_forever()
    finally:
        control.close()
