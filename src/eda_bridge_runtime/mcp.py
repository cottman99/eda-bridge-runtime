"""Unified MCP server (5 tools + MCP Resources + Prompts) for stdio and Streamable HTTP."""

from __future__ import annotations

import contextlib
import json
import sys
import threading
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any, TextIO

from ._version import __version__
from .connections import ConnectionRegistry
from .context_store import parse_eda_resource_uri
from .control_plane import ControlPlane, _eda_display_prefix

MCP_PROTOCOL_VERSIONS: tuple[str, ...] = ("2025-11-25", "2025-06-18", "2025-03-26")
MCP_SERVER_INFO: dict[str, str] = {"name": "eda-bridge-runtime", "version": __version__}
OPENAI_MENTIONS_CAPABILITY: dict[str, str] = {
    "searchTool": "eda.context",
    "searchHint": "Search live ADS / AnsysEM / Virtuoso sessions & captures",
}

_PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"


def _obj_schema(properties: dict[str, Any], required: tuple[str, ...] = ()) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": list(required),
        "additionalProperties": False,
    }


MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "eda.context",
        "title": "Resolve & Discover EDA Contexts",
        "description": (
            "Resolve eda://c/<id>, eda://live/<conn>, mcp-resource://, or @server:eda:// "
            "context references, search live sessions & captures for @ mentions, list recent "
            "captured contexts, or inspect configured local/SSH EDA connections."
        ),
        "inputSchema": _obj_schema(
            {
                "action": {
                    "type": "string",
                    "enum": ["resolve", "recent", "connections", "search"],
                    "description": (
                        "Operation mode: resolve refs, search mentions, list recent contexts, "
                        "or inspect connections."
                    ),
                },
                "query": {
                    "type": "string",
                    "maxLength": 400,
                    "description": (
                        "Search query across recent EDA captures and live sessions "
                        "(used by action='search' and native @ mention pickers)."
                    ),
                },
                "refs": {
                    "type": "array",
                    "items": {"type": "string"},
                    "maxItems": 32,
                    "description": (
                        "Context IDs, eda://c/<id>, eda://live/<conn>, mcp-resource://, "
                        "@server:eda://, or Markdown links."
                    ),
                },
                "connection": {
                    "type": "string",
                    "description": "Optional registered connection_id filter.",
                },
                "include_details": {
                    "type": "boolean",
                    "default": False,
                    "description": "Include captured details (omitted by default).",
                },
                "include_images": {
                    "type": "boolean",
                    "default": False,
                    "description": (
                        "Include base64 images; images in details also require include_details."
                    ),
                },
                "include_manifest": {
                    "type": "boolean",
                    "description": "Set true to fetch the full design manifest over the exec lane.",
                },
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 100,
                    "description": "Maximum recent contexts to return (default 20).",
                },
            }
        ),
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "eda.docs",
        "title": "Query Version-Matched EDA Docs & SDK Symbols",
        "description": (
            "Search version-matched local EDA documentation, read full doc pages, inspect static "
            "SDK Python symbol signatures, or check docs index status."
        ),
        "inputSchema": _obj_schema(
            {
                "action": {
                    "type": "string",
                    "enum": ["query", "symbol", "get", "status"],
                    "description": "Docs lookup action (default: query).",
                },
                "query": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 400,
                    "description": "Search query for action='query' or action='symbol'.",
                },
                "path": {
                    "type": "string",
                    "description": "Document path for action='get'.",
                },
                "focus": {
                    "type": "string",
                    "description": "Optional heading/section focus for action='get'.",
                },
                "sdk": {
                    "type": "string",
                    "description": "Optional SDK filter for action='symbol'.",
                },
                "ref": {
                    "type": "string",
                    "description": (
                        "Optional eda://c/<id> ref used to infer connection and version."
                    ),
                },
                "connection": {
                    "type": "string",
                    "description": "Optional registered connection_id.",
                },
                "eda": {
                    "type": "string",
                    "description": "Optional EDA filter when no ref or connection is given.",
                },
                "max_chars": {"type": "integer", "minimum": 200, "maximum": 65536},
                "refresh": {
                    "type": "boolean",
                    "description": "Set true to rescan/refresh the local docs index cache.",
                },
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 50,
                },
            }
        ),
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "eda.inspect",
        "title": "Read-Only EDA Session Inspection",
        "description": (
            "Execute read-only official code (ADS/AEDT: Python; Virtuoso: SKILL; "
            "JLCEDA: JavaScript) "
            "against a live EDA session or "
            "target resolved from an eda://c/<id> reference without mutating design state."
        ),
        "inputSchema": _obj_schema(
            {
                "code": {
                    "type": "string",
                    "minLength": 1,
                    "description": (
                        "Read-only official code: ADS/AEDT Python, Virtuoso SKILL, "
                        "or JLCEDA JavaScript."
                    ),
                },
                "ref": {
                    "type": "string",
                    "description": (
                        "Optional eda://c/<id> reference (bare ID, URI, or Markdown link)."
                    ),
                },
                "connection": {
                    "type": "string",
                    "description": "Optional registered connection_id.",
                },
                "target": {
                    "type": "object",
                    "description": "Optional explicit target overrides.",
                },
                "timeout_seconds": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 600,
                },
            },
            ("code",),
        ),
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "eda.run",
        "title": "Run Live Action, In-Place Background Solve, or Opt-In Copy-Solve",
        "description": (
            "Execute an official EDA program (ADS/AEDT: Python; Virtuoso: SKILL; "
            "JLCEDA: JavaScript; Spectre/OCEAN via executor_ref) "
            "directly on the currently open workspace "
            "(mode='live', default; alias 'live_patch'), run a long simulation in the background "
            "in-place without cloning the workspace (mode='background'), or explicitly clone an "
            "isolated sandbox copy for parallel/destructive experiments (mode='copy_solve')."
        ),
        "inputSchema": _obj_schema(
            {
                "mode": {
                    "type": "string",
                    "enum": ["live", "background", "copy_solve", "live_patch"],
                    "description": (
                        "Execution mode: 'live' (default; alias 'live_patch') operates directly "
                        "on the open workspace under its configured save policy; "
                        "'background' runs detached "
                        "in-place without copying the workspace; 'copy_solve' creates an opt-in "
                        "isolated sandbox copy."
                    ),
                },
                "code": {
                    "type": "string",
                    "minLength": 1,
                    "description": (
                        "Official program: ADS/AEDT Python, Virtuoso SKILL, JLCEDA JavaScript; "
                        "Spectre/OCEAN via executor_ref."
                    ),
                },
                "ref": {
                    "type": "string",
                    "description": (
                        "Optional eda://c/<id> reference (bare ID, URI, or Markdown link)."
                    ),
                },
                "connection": {
                    "type": "string",
                    "description": "Optional registered connection_id.",
                },
                "target": {
                    "type": "object",
                    "description": "Optional explicit target overrides.",
                },
                "validate_code": {
                    "type": "string",
                    "description": "Optional validation program run after mutation.",
                },
                "branch_name": {
                    "type": "string",
                    "description": (
                        "Optional sibling branch/cell name inside the same workspace for "
                        "live edits."
                    ),
                },
                "max_runtime_seconds": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 86400,
                },
                "idempotency_key": {
                    "type": "string",
                    "description": (
                        "Reuse this key when retrying the same run after a timeout "
                        "to avoid duplicate simulations."
                    ),
                },
                "executor_ref": {
                    "type": "string",
                    "description": (
                        "Optional bridge executor selector for background or copy_solve "
                        "execution, e.g. 'spectre' or 'ocean'."
                    ),
                },
                "stall_timeout_seconds": {
                    "type": "integer",
                    "minimum": 0,
                    "maximum": 86400,
                },
            },
            ("code",),
        ),
        "annotations": {"readOnlyHint": False, "destructiveHint": True, "openWorldHint": False},
    },
    {
        "name": "eda.job",
        "title": "Manage Detached EDA Jobs",
        "description": (
            "Check status, wait for completion, or request cancellation of a detached job."
        ),
        "inputSchema": _obj_schema(
            {
                "action": {
                    "type": "string",
                    "enum": ["status", "wait", "cancel"],
                },
                "job_id": {"type": "string"},
                "patch_id": {"type": "string"},
                "ref": {"type": "string"},
                "connection": {"type": "string"},
                "timeout_seconds": {"type": "integer", "minimum": 1, "maximum": 600},
            },
            ("action",),
        ),
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
    },
]

MCP_RESOURCE_TEMPLATES: list[dict[str, Any]] = [
    {
        "uriTemplate": "eda://c/{id}",
        "name": "EDA Context Reference",
        "description": "Resolve one captured eda.context-ref/v1 JSON payload by short ID.",
        "mimeType": "application/json",
    },
    {
        "uriTemplate": "eda://live/{connection}",
        "name": "Live EDA Session",
        "description": (
            "Inspect live status and recent captures for one configured EDA bridge connection."
        ),
        "mimeType": "application/json",
    },
]

_STATIC_RESOURCES: list[dict[str, Any]] = [
    {
        "uri": "eda://recent",
        "name": "Recent EDA Contexts",
        "description": "Recently captured EDA contexts across all configured bridges.",
        "mimeType": "application/json",
    },
    {
        "uri": "eda://connections",
        "name": "EDA Connections",
        "description": "Configured local and SSH EDA bridge connections.",
        "mimeType": "application/json",
    },
]

_PROMPT_DEFS: dict[str, dict[str, Any]] = {
    "jlceda-minimal": {
        "name": "jlceda-minimal",
        "description": "Minimal operational guardrails for JLCEDA Pro.",
        "file": "jlceda-minimal.md",
    },
    "ads-minimal": {
        "name": "ads-minimal",
        "description": "Minimal operational guardrails for Keysight ADS.",
        "file": "ads-minimal.md",
    },
    "ansysem-minimal": {
        "name": "ansysem-minimal",
        "description": "Minimal operational guardrails for Ansys Electronics Desktop (AEDT).",
        "file": "ansysem-minimal.md",
    },
    "virtuoso-minimal": {
        "name": "virtuoso-minimal",
        "description": "Minimal operational guardrails for Cadence Virtuoso / Maestro.",
        "file": "virtuoso-minimal.md",
    },
}


def _jsonrpc_result(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


class MCPHandler:
    """JSON-RPC 2.0 MCP dispatcher implementing 5 Tools, MCP Resources, and Prompts."""

    def __init__(self, control: ControlPlane, *, resources_list_changed: bool = False) -> None:
        self.control = control
        self.resources_list_changed = resources_list_changed

    def handle(self, message: Mapping[str, Any]) -> dict[str, Any] | None:
        method = str(message.get("method") or "")
        req_id = message.get("id")
        params = message.get("params") if isinstance(message.get("params"), Mapping) else {}

        # Notifications have no id (or start with notifications/)
        if method.startswith("notifications/") or ("id" not in message and method):
            return None

        if method == "ping":
            return _jsonrpc_result(req_id, {})

        if method == "initialize":
            requested = str(params.get("protocolVersion") or MCP_PROTOCOL_VERSIONS[0])
            version = requested if requested in MCP_PROTOCOL_VERSIONS else MCP_PROTOCOL_VERSIONS[0]
            return _jsonrpc_result(
                req_id,
                {
                    "protocolVersion": version,
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "resources": {"listChanged": self.resources_list_changed},
                        "prompts": {"listChanged": False},
                        "extensions": {
                            "openai/mentions": dict(OPENAI_MENTIONS_CAPABILITY),
                        },
                        "experimental": {
                            "openai/mentions": dict(OPENAI_MENTIONS_CAPABILITY),
                        },
                    },
                    "serverInfo": MCP_SERVER_INFO,
                },
            )

        if method == "tools/list":
            return _jsonrpc_result(req_id, {"tools": MCP_TOOLS})

        if method == "tools/call":
            return self._handle_tool_call(req_id, params)

        if method == "resources/list":
            return _jsonrpc_result(req_id, {"resources": self._list_resources()})

        if method == "resources/templates/list":
            return _jsonrpc_result(req_id, {"resourceTemplates": MCP_RESOURCE_TEMPLATES})

        if method == "resources/read":
            return self._handle_resource_read(req_id, params)

        if method == "prompts/list":
            prompts = [
                {"name": item["name"], "description": item["description"], "arguments": []}
                for item in _PROMPT_DEFS.values()
            ]
            return _jsonrpc_result(req_id, {"prompts": prompts})

        if method == "prompts/get":
            name = str(params.get("name") or "")
            meta = _PROMPT_DEFS.get(name)
            if meta is None:
                return _jsonrpc_error(req_id, -32602, f"unknown prompt: {name}")
            text = (_PROMPTS_DIR / meta["file"]).read_text(encoding="utf-8")
            return _jsonrpc_result(
                req_id,
                {
                    "description": meta["description"],
                    "messages": [{"role": "user", "content": {"type": "text", "text": text}}],
                },
            )

        return _jsonrpc_error(req_id, -32601, f"method not found: {method}")

    def _list_resources(self) -> list[dict[str, Any]]:
        resources: list[dict[str, Any]] = []
        for item in self.control.list_recent_contexts(limit=20, refresh=False):
            uri = str(item.get("uri") or f"eda://c/{item.get('id', '')}")
            label = str(item.get("label") or uri)
            desc_parts = [
                str(item.get("eda") or "").strip(),
                str(item.get("design_or_cellview") or "").strip(),
                str(item.get("hostname") or "").strip(),
            ]
            desc = " · ".join(p for p in desc_parts if p)
            resources.append(
                {
                    "uri": uri,
                    "name": label,
                    "description": desc or "Captured EDA context reference.",
                    "mimeType": "application/json",
                }
            )
        for spec in self.control.registry.list():
            prefix = _eda_display_prefix(spec.eda, host=spec.host if spec.kind == "ssh" else None)
            title = f"{prefix} · Live ({spec.connection_id})"
            desc_parts = [
                str(spec.version or "").strip(),
                str(spec.host if spec.kind == "ssh" else "local").strip(),
                "live EDA session",
            ]
            resources.append(
                {
                    "uri": f"eda://live/{spec.connection_id}",
                    "name": title,
                    "description": " · ".join(p for p in desc_parts if p),
                    "mimeType": "application/json",
                }
            )
        resources.extend(_STATIC_RESOURCES)
        return resources

    def _handle_resource_read(self, req_id: Any, params: Mapping[str, Any]) -> dict[str, Any]:
        raw_uri = str(params.get("uri") or "").strip()
        if not raw_uri:
            return _jsonrpc_error(req_id, -32602, "uri is required")

        parsed = parse_eda_resource_uri(raw_uri)
        if parsed is None:
            return _jsonrpc_error(req_id, -32002, f"unknown resource URI: {raw_uri}")

        kind, key = parsed
        if kind == "recent":
            payload = {"contexts": self.control.list_recent_contexts(limit=20, refresh=False)}
            return _jsonrpc_result(
                req_id,
                {
                    "contents": [
                        {
                            "uri": "eda://recent",
                            "mimeType": "application/json",
                            "text": json.dumps(payload, ensure_ascii=False, indent=2),
                        }
                    ]
                },
            )

        if kind == "connections":
            payload = {"connections": self.control.list_connections(probe=True)}
            return _jsonrpc_result(
                req_id,
                {
                    "contents": [
                        {
                            "uri": "eda://connections",
                            "mimeType": "application/json",
                            "text": json.dumps(payload, ensure_ascii=False, indent=2),
                        }
                    ]
                },
            )

        if kind == "live":
            try:
                live_payload = self.control.resolve_live_connection(key)
            except KeyError:
                return _jsonrpc_error(req_id, -32002, f"live connection not found: {raw_uri}")
            return _jsonrpc_result(
                req_id,
                {
                    "contents": [
                        {
                            "uri": live_payload["uri"],
                            "mimeType": "application/json",
                            "text": json.dumps(live_payload, ensure_ascii=False, indent=2),
                        }
                    ]
                },
            )

        if kind == "context":
            res = self.control.resolve_contexts([key])
            if not res["contexts"]:
                return _jsonrpc_error(req_id, -32002, f"resource not found: {raw_uri}")
            ctx = res["contexts"][0]
            return _jsonrpc_result(
                req_id,
                {
                    "contents": [
                        {
                            "uri": ctx["uri"],
                            "mimeType": "application/json",
                            "text": json.dumps(ctx, ensure_ascii=False, indent=2),
                        }
                    ]
                },
            )

        return _jsonrpc_error(req_id, -32002, f"unknown resource URI: {raw_uri}")

    def _handle_tool_call(self, req_id: Any, params: Mapping[str, Any]) -> dict[str, Any]:
        name = str(params.get("name") or "")
        args = params.get("arguments")
        if args is None:
            args = {}
        if not isinstance(args, Mapping):
            return _jsonrpc_error(req_id, -32602, "arguments must be an object")

        try:
            if name == "eda.context":
                raw_action = args.get("action")
                is_mention_search = str(raw_action or "").strip().lower() == "search" or (
                    raw_action is None and "query" in args and not args.get("refs")
                )
                if is_mention_search:
                    items = self.control.search_mentions(
                        query=str(args.get("query") or ""),
                        limit=int(args.get("limit", 15)),
                    )
                    # Strictly {"items": [...]} to satisfy Codex openai/mentions strict Zod schema.
                    data = {"items": items}
                else:
                    data = self.control.context(
                        action=raw_action,
                        refs=args.get("refs"),
                        connection=args.get("connection"),
                        include_manifest=bool(args.get("include_manifest", False)),
                        include_details=bool(args.get("include_details", False)),
                        include_images=bool(args.get("include_images", False)),
                        limit=int(args.get("limit", 20)),
                    )
            elif name == "eda.docs":
                data = self.control.docs(
                    action=str(args.get("action") or "query"),
                    query=args.get("query"),
                    path=args.get("path"),
                    focus=args.get("focus"),
                    sdk=args.get("sdk"),
                    ref=args.get("ref"),
                    connection=args.get("connection"),
                    eda=args.get("eda"),
                    limit=int(args.get("limit", 10)),
                    max_chars=args.get("max_chars"),
                    refresh=bool(args.get("refresh", False)),
                )
            elif name == "eda.inspect":
                data = self.control.inspect(
                    code=str(args.get("code") or ""),
                    ref=args.get("ref"),
                    connection=args.get("connection"),
                    target=args.get("target"),
                    timeout_seconds=int(args.get("timeout_seconds", 60)),
                )
            elif name == "eda.run":
                data = self.control.run(
                    mode=str(args.get("mode") or "live"),
                    code=str(args.get("code") or ""),
                    ref=args.get("ref"),
                    connection=args.get("connection"),
                    target=args.get("target"),
                    validate_code=args.get("validate_code"),
                    branch_name=args.get("branch_name"),
                    max_runtime_seconds=args.get("max_runtime_seconds"),
                    stall_timeout_seconds=args.get("stall_timeout_seconds"),
                    executor_ref=args.get("executor_ref"),
                    idempotency_key=args.get("idempotency_key"),
                )
            elif name == "eda.job":
                data = self.control.job(
                    action=str(args.get("action") or ""),
                    job_id=args.get("job_id"),
                    patch_id=args.get("patch_id"),
                    ref=args.get("ref"),
                    connection=args.get("connection"),
                    timeout_seconds=int(args.get("timeout_seconds", 30)),
                )
            else:
                return _jsonrpc_error(req_id, -32602, f"unknown tool: {name}")
        except Exception as exc:
            err_payload = {"ok": False, "error": {"code": type(exc).__name__, "message": str(exc)}}
            return _jsonrpc_result(
                req_id,
                {
                    "isError": True,
                    "content": [
                        {"type": "text", "text": json.dumps(err_payload, ensure_ascii=False)}
                    ],
                    "structuredContent": err_payload,
                },
            )

        is_err = data.get("ok") is False
        return _jsonrpc_result(
            req_id,
            {
                "isError": is_err,
                "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}],
                "structuredContent": data,
            },
        )


def serve_mcp_stdio(
    *,
    registry: ConnectionRegistry | None = None,
    control: ControlPlane | None = None,
    input_stream: TextIO | None = None,
    output_stream: TextIO | None = None,
    watch_resources: bool = True,
    watch_interval_seconds: float = 0.8,
) -> None:
    """Serve the unified MCP JSON-RPC 2.0 server over stdio with live list_changed push."""
    owned = control is None
    active_control = control or ControlPlane(registry=registry)
    handler = MCPHandler(active_control, resources_list_changed=True)
    in_stream = input_stream or sys.stdin
    out_stream = output_stream or sys.stdout
    write_lock = threading.Lock()
    stop_event = threading.Event()
    initialized_event = threading.Event()
    watcher: threading.Thread | None = None

    def _emit(payload: Mapping[str, Any]) -> bool:
        encoded = json.dumps(payload, ensure_ascii=False) + "\n"
        with write_lock:
            try:
                out_stream.write(encoded)
                out_stream.flush()
                return True
            except (BrokenPipeError, OSError, ValueError):
                return False

    def _watch_loop() -> None:
        last_fp: tuple[Any, ...] | None = None
        last_remote_poll = 0.0
        while not stop_event.wait(max(0.05, float(watch_interval_seconds))):
            if not initialized_event.is_set():
                continue
            if last_fp is None:
                last_fp = baseline_fp[0]
            now = time.monotonic()
            should_poll_remote = (now - last_remote_poll) >= 3.0 and any(
                spec.kind == "ssh" for spec in active_control.registry.list()
            )
            if should_poll_remote:
                last_remote_poll = now
            try:
                fp = active_control.resource_fingerprint(poll_remote=should_poll_remote)
            except Exception:
                continue
            if last_fp is None:
                last_fp = fp
                continue
            if fp != last_fp:
                last_fp = fp
                if not _emit({"jsonrpc": "2.0", "method": "notifications/resources/list_changed"}):
                    break

    baseline_fp: list[tuple[Any, ...] | None] = [None]
    if watch_resources and watch_interval_seconds > 0:
        watcher = threading.Thread(
            target=_watch_loop,
            name="eda-mcp-resource-watcher",
            daemon=True,
        )
        watcher.start()

    try:
        for line in in_stream:
            stripped = line.strip()
            if not stripped:
                continue
            method = ""
            try:
                message = json.loads(stripped)
                if not isinstance(message, Mapping):
                    reply: dict[str, Any] | None = _jsonrpc_error(
                        None, -32600, "JSON-RPC message must be an object"
                    )
                else:
                    method = str(message.get("method") or "")
                    reply = handler.handle(message)
            except json.JSONDecodeError as exc:
                reply = _jsonrpc_error(None, -32700, f"parse error: {exc}")
            if method == "initialize" and baseline_fp[0] is None:
                with contextlib.suppress(Exception):
                    baseline_fp[0] = active_control.resource_fingerprint()
            if reply is not None and not _emit(reply):
                break
            if method in {"initialize", "notifications/initialized"} and not (
                initialized_event.is_set()
            ):
                if baseline_fp[0] is None:
                    with contextlib.suppress(Exception):
                        baseline_fp[0] = active_control.resource_fingerprint()
                initialized_event.set()
    finally:
        stop_event.set()
        if watcher is not None:
            watcher.join(timeout=1.5)
        if owned:
            active_control.close()
