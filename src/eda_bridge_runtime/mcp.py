"""Unified MCP server (5 tools + MCP Resources + Prompts) for stdio and Streamable HTTP."""

from __future__ import annotations

import json
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any, TextIO

from ._version import __version__
from .connections import ConnectionRegistry
from .context_store import extract_eda_ids
from .control_plane import ControlPlane

MCP_PROTOCOL_VERSIONS: tuple[str, ...] = ("2025-11-25", "2025-06-18", "2025-03-26")
MCP_SERVER_INFO: dict[str, str] = {"name": "eda-bridge-runtime", "version": __version__}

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
            "Resolve eda://c/<id> context references (accepting bare IDs, URIs, or Markdown "
            "links), list recent captured contexts, or inspect configured local/SSH EDA "
            "connections."
        ),
        "inputSchema": _obj_schema(
            {
                "action": {
                    "type": "string",
                    "enum": ["resolve", "recent", "connections"],
                    "description": (
                        "Operation mode: resolve refs, list recent contexts, or inspect"
                        " connections."
                    ),
                },
                "refs": {
                    "type": "array",
                    "items": {"type": "string"},
                    "maxItems": 32,
                    "description": (
                        "Context IDs, eda://c/<id> URIs, or Markdown [label](eda://c/<id>) links."
                    ),
                },
                "connection": {
                    "type": "string",
                    "description": "Optional registered connection_id filter.",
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
            "Execute read-only official Python inspection code against a live EDA session or "
            "target resolved from an eda://c/<id> reference without mutating design state."
        ),
        "inputSchema": _obj_schema(
            {
                "code": {
                    "type": "string",
                    "minLength": 1,
                    "description": (
                        "Read-only official Python code to execute on the target EDA bridge."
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
        "title": "Execute Reversible Live Patch or Detached Copy-Solve",
        "description": (
            "Execute a mutating EDA Python program in mode='live_patch' (reversible live edit) "
            "or mode='copy_solve' (detached background solve on an isolated copy)."
        ),
        "inputSchema": _obj_schema(
            {
                "mode": {
                    "type": "string",
                    "enum": ["live_patch", "copy_solve"],
                    "description": "Execution mode: reversible live_patch or detached copy_solve.",
                },
                "code": {
                    "type": "string",
                    "minLength": 1,
                    "description": "Official EDA Python program to execute.",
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
                        "Optional sibling branch/cell name for branched live_patch edits."
                    ),
                },
                "max_runtime_seconds": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 86400,
                },
                "stall_timeout_seconds": {
                    "type": "integer",
                    "minimum": 0,
                    "maximum": 86400,
                },
            },
            ("mode", "code"),
        ),
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "eda.job",
        "title": "Manage Detached EDA Jobs & Reversible Patches",
        "description": (
            "Check status, wait for completion, cancel a running copy_solve job, or roll back a "
            "live_patch using job_id or patch_id."
        ),
        "inputSchema": _obj_schema(
            {
                "action": {
                    "type": "string",
                    "enum": ["status", "wait", "cancel", "rollback"],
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
    }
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
}


def _jsonrpc_result(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


class MCPHandler:
    """JSON-RPC 2.0 MCP dispatcher implementing 5 Tools, MCP Resources, and Prompts."""

    def __init__(self, control: ControlPlane) -> None:
        self.control = control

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
                        "resources": {"listChanged": True},
                        "prompts": {"listChanged": False},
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
        resources: list[dict[str, Any]] = list(_STATIC_RESOURCES)
        for item in self.control.list_recent_contexts(limit=20, refresh=False):
            uri = str(item.get("uri") or f"eda://c/{item.get('id', '')}")
            label = str(item.get("label") or uri)
            desc_parts = [
                str(item.get("eda") or "").strip(),
                str(item.get("design_or_cellview") or "").strip(),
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
        return resources

    def _handle_resource_read(self, req_id: Any, params: Mapping[str, Any]) -> dict[str, Any]:
        uri = str(params.get("uri") or "").strip()
        if not uri:
            return _jsonrpc_error(req_id, -32602, "uri is required")

        if uri == "eda://recent":
            payload = {"contexts": self.control.list_recent_contexts(limit=20, refresh=False)}
            return _jsonrpc_result(
                req_id,
                {
                    "contents": [
                        {
                            "uri": uri,
                            "mimeType": "application/json",
                            "text": json.dumps(payload, ensure_ascii=False, indent=2),
                        }
                    ]
                },
            )

        if uri == "eda://connections":
            payload = {"connections": self.control.list_connections(probe=True)}
            return _jsonrpc_result(
                req_id,
                {
                    "contents": [
                        {
                            "uri": uri,
                            "mimeType": "application/json",
                            "text": json.dumps(payload, ensure_ascii=False, indent=2),
                        }
                    ]
                },
            )

        if uri.startswith("eda://c/"):
            ids = extract_eda_ids(uri)
            if not ids:
                return _jsonrpc_error(req_id, -32602, f"invalid context resource URI: {uri}")
            res = self.control.resolve_contexts(ids)
            if not res["contexts"]:
                return _jsonrpc_error(req_id, -32002, f"resource not found: {uri}")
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

        return _jsonrpc_error(req_id, -32002, f"unknown resource URI: {uri}")

    def _handle_tool_call(self, req_id: Any, params: Mapping[str, Any]) -> dict[str, Any]:
        name = str(params.get("name") or "")
        args = params.get("arguments")
        if args is None:
            args = {}
        if not isinstance(args, Mapping):
            return _jsonrpc_error(req_id, -32602, "arguments must be an object")

        try:
            if name == "eda.context":
                data = self.control.context(
                    action=args.get("action"),
                    refs=args.get("refs"),
                    connection=args.get("connection"),
                    include_manifest=bool(args.get("include_manifest", False)),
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
                    mode=str(args.get("mode") or ""),
                    code=str(args.get("code") or ""),
                    ref=args.get("ref"),
                    connection=args.get("connection"),
                    target=args.get("target"),
                    validate_code=args.get("validate_code"),
                    branch_name=args.get("branch_name"),
                    max_runtime_seconds=args.get("max_runtime_seconds"),
                    stall_timeout_seconds=args.get("stall_timeout_seconds"),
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
) -> None:
    """Serve the unified MCP JSON-RPC 2.0 server over stdio."""
    owned = control is None
    active_control = control or ControlPlane(registry=registry)
    handler = MCPHandler(active_control)
    in_stream = input_stream or sys.stdin
    out_stream = output_stream or sys.stdout
    try:
        for line in in_stream:
            stripped = line.strip()
            if not stripped:
                continue
            try:
                message = json.loads(stripped)
                if not isinstance(message, Mapping):
                    reply: dict[str, Any] | None = _jsonrpc_error(
                        None, -32600, "JSON-RPC message must be an object"
                    )
                else:
                    reply = handler.handle(message)
            except json.JSONDecodeError as exc:
                reply = _jsonrpc_error(None, -32700, f"parse error: {exc}")
            if reply is not None:
                out_stream.write(json.dumps(reply, ensure_ascii=False) + "\n")
                out_stream.flush()
    finally:
        if owned:
            active_control.close()
