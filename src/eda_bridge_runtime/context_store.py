"""Unified eda.context-ref/v1 parser, formatter, validator, and local SQLite cache."""

from __future__ import annotations

import copy
import json
import os
import re
import secrets
import sqlite3
import threading
import urllib.parse
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .protocol import utc_now
from .resources import runtime_home

CONTEXT_REF_SCHEMA = "eda.context-ref/v1"
DEFAULT_MCP_SERVER_NAME = "eda-bridge-runtime"
DEFAULT_COPY_LINK_FORMAT = "mcp-resource"
VALID_COPY_LINK_FORMATS: tuple[str, ...] = ("mcp-resource", "eda", "at")

EDA_LINK_RE = re.compile(r"\[([^\]\n]+)\]\((eda://c/([a-z0-9]{6,16}))\)")
EDA_URI_RE = re.compile(r"\beda://c/([a-z0-9]{6,16})\b")
EDA_LIVE_URI_RE = re.compile(r"\beda://live/([A-Za-z0-9._-]+)")
MCP_RESOURCE_LINK_RE = re.compile(
    r"\[([^\]\n]+)\]\((mcp-resource://([^/\s)]+)/([^\s)?]+)(?:\?[^\s)]*)?)\)"
)
MCP_RESOURCE_URI_RE = re.compile(r"\bmcp-resource://([^/\s)]+)/([^\s)?]+)(?:\?[^\s)]*)?")
AT_MENTION_URI_RE = re.compile(
    r"(?:^|[\s\u3002\u3001\uFF0C\uFF1F\uFF01])@([^\s:]+):(eda://(?:c/[a-z0-9]{6,16}|live/[A-Za-z0-9._-]+|recent|connections))\b"
)
EDA_ID_RE = re.compile(r"^[a-z0-9]{6,16}$")
LIVE_CONN_RE = re.compile(r"^[A-Za-z0-9._-]+$")

VALID_SCOPES: frozenset[str] = frozenset(
    {"selection", "design", "workspace", "project", "branch", "dds"}
)


def default_mcp_server_name() -> str:
    """Return the configured MCP server name used for mcp-resource:// and @server:uri links."""
    raw = os.environ.get("EDA_MCP_SERVER_NAME", "").strip()
    return raw or DEFAULT_MCP_SERVER_NAME


def default_copy_link_format() -> str:
    """Return the configured default copy-link format ('mcp-resource', 'eda', or 'at')."""
    raw = os.environ.get("EDA_COPY_LINK_FORMAT", "").strip().lower()
    if raw in VALID_COPY_LINK_FORMATS:
        return raw
    return DEFAULT_COPY_LINK_FORMAT


def default_contexts_db_path() -> Path:
    return runtime_home() / "contexts.sqlite3"


def mint_context_id() -> str:
    """Mint a 6-character lowercase hex context ID."""
    return secrets.token_hex(3)


def _unwrap_resource_uri(raw: str) -> str:
    """Unwrap Markdown links, @server:uri mentions, and mcp-resource://<server>/<encoded>."""
    text = str(raw or "").strip()
    if not text:
        return ""
    md_mcp = MCP_RESOURCE_LINK_RE.fullmatch(text)
    if md_mcp is not None:
        return urllib.parse.unquote(md_mcp.group(4)).strip()
    md_eda = EDA_LINK_RE.fullmatch(text)
    if md_eda is not None:
        return md_eda.group(2).strip()
    if text.startswith("[") and text.endswith(")") and "](" in text:
        href = text.rsplit("](", 1)[1][:-1].strip()
        if href:
            text = href
    mcp_match = MCP_RESOURCE_URI_RE.fullmatch(text)
    if mcp_match is not None:
        return urllib.parse.unquote(mcp_match.group(2)).strip()
    at_match = AT_MENTION_URI_RE.fullmatch(text)
    if at_match is not None:
        return at_match.group(2).strip()
    if text.startswith("@") and ":eda://" in text:
        return text.split(":", 1)[1].strip()
    return text


def parse_eda_resource_uri(raw: str) -> tuple[str, str] | None:
    """Parse one canonical, mcp-resource://, @server:, or Markdown EDA resource reference.

    Returns ``("context", cid)``, ``("live", connection_id)``, ``("recent", "")``,
    ``("connections", "")``, or ``None`` if unrecognized.
    """
    inner = _unwrap_resource_uri(raw)
    if not inner:
        return None
    if inner == "eda://recent":
        return ("recent", "")
    if inner == "eda://connections":
        return ("connections", "")
    if inner.startswith("eda://c/"):
        cid = inner[len("eda://c/") :].strip().lower()
        return ("context", cid) if EDA_ID_RE.fullmatch(cid) else None
    if inner.startswith("eda://live/"):
        conn_id = urllib.parse.unquote(inner[len("eda://live/") :]).strip()
        return ("live", conn_id) if LIVE_CONN_RE.fullmatch(conn_id) else None
    if EDA_ID_RE.fullmatch(inner.lower()):
        return ("context", inner.lower())
    return None


def extract_eda_ids(text_or_refs: str | Sequence[str]) -> list[str]:
    """Extract deduplicated canonical context IDs from bare IDs, URIs, @mentions, or links."""
    if isinstance(text_or_refs, str):
        items: Sequence[str] = [text_or_refs]
    elif isinstance(text_or_refs, Sequence):
        items = text_or_refs
    else:
        raise TypeError("text_or_refs must be a string or sequence of strings")

    found: list[str] = []
    seen: set[str] = set()

    def _add(cid: str) -> None:
        norm = cid.strip().lower()
        if norm and norm not in seen and EDA_ID_RE.fullmatch(norm):
            seen.add(norm)
            found.append(norm)

    for raw in items:
        text = str(raw or "").strip()
        if not text:
            continue
        if EDA_ID_RE.fullmatch(text):
            _add(text)
            continue
        matched_any = False
        # Preserve left-to-right order across all supported URI and link syntaxes.
        hits: list[tuple[int, str]] = []
        for match in EDA_LINK_RE.finditer(text):
            hits.append((match.start(), match.group(3)))
        for match in MCP_RESOURCE_URI_RE.finditer(text):
            inner = urllib.parse.unquote(match.group(2)).strip()
            if inner.startswith("eda://c/"):
                cid = inner[len("eda://c/") :].strip().lower()
                if EDA_ID_RE.fullmatch(cid):
                    hits.append((match.start(), cid))
        for match in AT_MENTION_URI_RE.finditer(text):
            inner = match.group(2).strip()
            if inner.startswith("eda://c/"):
                cid = inner[len("eda://c/") :].strip().lower()
                if EDA_ID_RE.fullmatch(cid):
                    hits.append((match.start(), cid))
        for match in EDA_URI_RE.finditer(text):
            hits.append((match.start(), match.group(1)))
        hits.sort(key=lambda pair: pair[0])
        for _, cid in hits:
            _add(cid)
            matched_any = True
        if not matched_any and EDA_ID_RE.fullmatch(text.lower()):
            _add(text.lower())
    return found


def extract_live_connections(text_or_refs: str | Sequence[str]) -> list[str]:
    """Extract deduplicated live connection IDs from eda://live/<conn>, mcp-resource://, or @."""
    if isinstance(text_or_refs, str):
        items: Sequence[str] = [text_or_refs]
    elif isinstance(text_or_refs, Sequence):
        items = text_or_refs
    else:
        raise TypeError("text_or_refs must be a string or sequence of strings")

    found: list[str] = []
    seen: set[str] = set()

    def _add(conn_id: str) -> None:
        norm = urllib.parse.unquote(conn_id).strip()
        if norm and norm not in seen and LIVE_CONN_RE.fullmatch(norm):
            seen.add(norm)
            found.append(norm)

    for raw in items:
        text = str(raw or "").strip()
        if not text:
            continue
        hits: list[tuple[int, str]] = []
        for match in MCP_RESOURCE_URI_RE.finditer(text):
            inner = urllib.parse.unquote(match.group(2)).strip()
            if inner.startswith("eda://live/"):
                hits.append((match.start(), inner[len("eda://live/") :]))
        for match in AT_MENTION_URI_RE.finditer(text):
            inner = match.group(2).strip()
            if inner.startswith("eda://live/"):
                hits.append((match.start(), inner[len("eda://live/") :]))
        for match in EDA_LIVE_URI_RE.finditer(text):
            hits.append((match.start(), match.group(1)))
        hits.sort(key=lambda pair: pair[0])
        for _, conn_id in hits:
            _add(conn_id)
    return found


def format_selection_summary(selection: Sequence[Any]) -> str:
    """Summarize up to 3 selected names, compacting >3 items per Contract §1.1."""
    names: list[str] = []
    for item in selection:
        if isinstance(item, Mapping):
            name = str(item.get("name") or item.get("id") or item.get("kind") or "").strip()
        else:
            name = str(item or "").strip()
        if name:
            names.append(name)
    if not names:
        return ""
    if len(names) <= 3:
        return ",".join(names)
    return f"{names[0]},{names[1]} +{len(names) - 2}"


def build_context_label(
    eda_prefix: str,
    design_or_cell: str,
    *,
    selection_summary: str = "",
    host: str | None = None,
) -> str:
    """Build the canonical display label for local or remote SSH context links."""
    prefix = str(eda_prefix or "EDA").strip()
    if host and str(host).strip():
        prefix = f"{prefix}@{str(host).strip()}"
    parts = [prefix, str(design_or_cell or "design").strip()]
    if selection_summary and str(selection_summary).strip():
        parts.append(str(selection_summary).strip())
    return " · ".join(parts)


def _sanitize_label(label: str) -> str:
    text = str(label or "").strip()
    if "]" in text or "\n" in text or "\r" in text:
        text = text.replace("]", ")").replace("\r", " ").replace("\n", " ").strip()
    return text or "EDA"


def format_markdown_link(
    context_id: str,
    label: str | None = None,
    *,
    eda_prefix: str | None = None,
    design_or_cell: str | None = None,
    selection_summary: str = "",
    host: str | None = None,
) -> str:
    """Format `[<label>](eda://c/<id>)` per Contract §1.1."""
    cid = str(context_id or "").strip().lower()
    if not EDA_ID_RE.fullmatch(cid):
        raise ValueError(f"invalid context id: {context_id!r}")
    effective_label = _sanitize_label(
        str(label).strip()
        if label is not None and str(label).strip()
        else build_context_label(
            eda_prefix or "EDA",
            design_or_cell or "design",
            selection_summary=selection_summary,
            host=host,
        )
    )
    return f"[{effective_label}](eda://c/{cid})"


def format_resource_copy_link(
    uri: str,
    label: str,
    *,
    fmt: str | None = None,
    server_name: str | None = None,
) -> str:
    """Format an EDA resource URI for clipboard copy across native Agent clients.

    Formats:
    - ``mcp-resource`` (default): ``[label](mcp-resource://<server>/<encodedUri>)``
      -> collapses into a native inline capsule in Codex App, Codex VS Code, and DSH.
    - ``eda``: ``[label](eda://...)`` (shortest link)
    - ``at``: ``@<server>:eda://...`` (auto-read paste in Claude Code CLI & Gemini CLI)
    """
    clean_uri = str(uri or "").strip()
    if not clean_uri:
        raise ValueError("resource uri is required")
    effective_label = _sanitize_label(label)
    eff_fmt = (fmt or default_copy_link_format()).strip().lower()
    if eff_fmt not in VALID_COPY_LINK_FORMATS:
        eff_fmt = DEFAULT_COPY_LINK_FORMAT
    eff_server = (server_name or default_mcp_server_name()).strip() or DEFAULT_MCP_SERVER_NAME
    if eff_fmt == "eda":
        return f"[{effective_label}]({clean_uri})"
    if eff_fmt == "at":
        return f"@{eff_server}:{clean_uri}"
    encoded_server = urllib.parse.quote(eff_server, safe="")
    encoded_uri = urllib.parse.quote(clean_uri, safe="")
    return f"[{effective_label}](mcp-resource://{encoded_server}/{encoded_uri})"


def format_copy_link(
    context_id: str,
    label: str | None = None,
    *,
    fmt: str | None = None,
    server_name: str | None = None,
    eda_prefix: str | None = None,
    design_or_cell: str | None = None,
    selection_summary: str = "",
    host: str | None = None,
) -> str:
    """Format one captured context ID for clipboard copy."""
    cid = str(context_id or "").strip().lower()
    if not EDA_ID_RE.fullmatch(cid):
        raise ValueError(f"invalid context id: {context_id!r}")
    effective_label = _sanitize_label(
        str(label).strip()
        if label is not None and str(label).strip()
        else build_context_label(
            eda_prefix or "EDA",
            design_or_cell or "design",
            selection_summary=selection_summary,
            host=host,
        )
    )
    return format_resource_copy_link(
        f"eda://c/{cid}", effective_label, fmt=fmt, server_name=server_name
    )


def format_live_copy_link(
    connection_id: str,
    label: str,
    *,
    fmt: str | None = None,
    server_name: str | None = None,
) -> str:
    """Format one live connection resource ``eda://live/<connection_id>`` for clipboard copy."""
    conn_id = str(connection_id or "").strip()
    if not LIVE_CONN_RE.fullmatch(conn_id):
        raise ValueError(f"invalid connection id: {connection_id!r}")
    return format_resource_copy_link(
        f"eda://live/{conn_id}", label, fmt=fmt, server_name=server_name
    )


def validate_context_ref(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Validate and normalize one `eda.context-ref/v1` JSON object."""
    if not isinstance(payload, Mapping):
        raise TypeError("context ref must be an object")
    schema = payload.get("schema")
    if schema != CONTEXT_REF_SCHEMA:
        raise ValueError(f"unsupported context ref schema: {schema!r}")

    cid = str(payload.get("id") or "").strip()
    if not EDA_ID_RE.fullmatch(cid):
        raise ValueError(f"invalid context id: {cid!r}")

    expected_uri = f"eda://c/{cid}"
    uri = str(payload.get("uri") or "").strip()
    if uri != expected_uri:
        raise ValueError(f"context uri {uri!r} does not match {expected_uri!r}")

    label = str(payload.get("label") or "").strip()
    if not label:
        raise ValueError("context label is required")

    markdown = str(payload.get("markdown") or "").strip()
    link_match = EDA_LINK_RE.fullmatch(markdown)
    mcp_match = MCP_RESOURCE_LINK_RE.fullmatch(markdown)
    valid_markdown = bool(
        (link_match and link_match.group(2) == expected_uri)
        or (mcp_match and urllib.parse.unquote(mcp_match.group(4)).strip() == expected_uri)
    )
    if not valid_markdown:
        raise ValueError(f"context markdown {markdown!r} does not match canonical link format")

    eda = str(payload.get("eda") or "").strip()
    if not eda:
        raise ValueError("context eda is required")

    hostname = str(payload.get("hostname") or "").strip()
    if not hostname:
        raise ValueError("context hostname is required")

    captured_at = str(payload.get("captured_at") or "").strip()
    if not captured_at:
        raise ValueError("context captured_at is required")

    scope = str(payload.get("scope") or "").strip()
    if scope not in VALID_SCOPES:
        raise ValueError(f"unsupported context scope: {scope!r}")

    workspace_or_project = payload.get("workspace_or_project")
    if not isinstance(workspace_or_project, str):
        raise ValueError("workspace_or_project must be a string")

    design_or_cellview = payload.get("design_or_cellview")
    if not isinstance(design_or_cellview, str):
        raise ValueError("design_or_cellview must be a string")

    session = payload.get("session")
    if session is not None and not isinstance(session, Mapping):
        raise ValueError("session must be an object")

    selection = payload.get("selection")
    if selection is not None and not isinstance(selection, list):
        raise ValueError("selection must be a list")

    branch_items = payload.get("branch_items")
    if branch_items is not None and not isinstance(branch_items, list):
        raise ValueError("branch_items must be a list")

    bbox_uu = payload.get("bbox_uu")
    if bbox_uu is not None and (
        not isinstance(bbox_uu, list)
        or len(bbox_uu) != 4
        or any(not isinstance(v, int | float) or isinstance(v, bool) for v in bbox_uu)
    ):
        raise ValueError("bbox_uu must be null or a 4-number list")

    revision = payload.get("revision")
    if revision is not None and not isinstance(revision, Mapping):
        raise ValueError("revision must be null or an object")

    normalized: dict[str, Any] = {
        **copy.deepcopy(dict(payload)),
        "schema": CONTEXT_REF_SCHEMA,
        "id": cid,
        "uri": expected_uri,
        "label": label,
        "markdown": markdown,
        "eda": eda,
        "eda_version": payload.get("eda_version"),
        "hostname": hostname,
        "captured_at": captured_at,
        "scope": scope,
        "workspace_or_project": workspace_or_project,
        "design_or_cellview": design_or_cellview,
        "editor": payload.get("editor"),
        "session": copy.deepcopy(dict(session or {})),
        "selection": copy.deepcopy(list(selection or [])),
        "branch_items": [str(item) for item in (branch_items or [])],
        "bbox_uu": [float(v) for v in bbox_uu] if bbox_uu is not None else None,
        "revision": copy.deepcopy(dict(revision)) if revision is not None else None,
    }
    if payload.get("connection_id"):
        normalized["connection_id"] = str(payload["connection_id"])
    if isinstance(payload.get("summary"), str) and payload["summary"].strip():
        normalized["summary"] = payload["summary"]
    if isinstance(payload.get("details"), Mapping):
        normalized["details"] = copy.deepcopy(dict(payload["details"]))
    return normalized


def project_context(
    context: Mapping[str, Any], *, include_details: bool = False, include_images: bool = False
) -> dict[str, Any]:
    """Build an independent LLM view without changing the stored context.

    Byte counts use UTF-8 JSON for details and UTF-8 text for base64 values.
    Images inside details require both flags to be returned.
    """
    details_bytes = 0
    image_bytes = 0
    has_details = False
    has_image = False

    def visit(value: Any, *, visible: bool = True) -> Any:
        nonlocal details_bytes, image_bytes, has_details, has_image
        if isinstance(value, Mapping):
            result = {}
            for key, child in value.items():
                if key.endswith("_base64"):
                    has_image = True
                    if not include_images or not visible:
                        image_bytes += len(str(child).encode("utf-8"))
                    elif visible:
                        result[key] = copy.deepcopy(child)
                elif key == "details":
                    has_details = True
                    if visible:
                        details_bytes += len(json.dumps(child, ensure_ascii=False).encode("utf-8"))
                    projected = visit(child, visible=visible and include_details)
                    if visible and include_details:
                        result[key] = projected
                else:
                    projected = visit(child, visible=visible)
                    if visible:
                        result[key] = projected
            return result
        if isinstance(value, list):
            return [visit(child, visible=visible) for child in value]
        return copy.deepcopy(value) if visible else None

    projected = visit(context)
    if has_details:
        projected.update(has_details=True, details_bytes=details_bytes)
    if has_image:
        projected["has_image"] = True
    if image_bytes:
        projected["image_omitted_bytes"] = image_bytes
    if (has_details and not include_details) or image_bytes:
        projected["read_hint"] = (
            "Use eda.context with refs=[uri], include_details=true to read details; "
            "also set include_images=true to retrieve base64 images."
        )
    return projected


class ContextStore:
    """Local SQLite cache (`~/.eda-bridge-runtime/contexts.sqlite3`) for eda.context-ref/v1."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else default_contexts_db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, timeout=30, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS contexts (
                id TEXT PRIMARY KEY,
                connection_id TEXT,
                eda TEXT NOT NULL,
                hostname TEXT NOT NULL,
                label TEXT NOT NULL,
                markdown TEXT NOT NULL,
                uri TEXT NOT NULL,
                scope TEXT NOT NULL,
                design_or_cellview TEXT NOT NULL,
                captured_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                payload_json TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS contexts_captured_idx
                ON contexts(captured_at DESC, updated_at DESC);
            CREATE INDEX IF NOT EXISTS contexts_conn_idx
                ON contexts(connection_id, captured_at DESC);
            """
        )
        self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def upsert(self, ref: Mapping[str, Any], *, connection_id: str | None = None) -> dict[str, Any]:
        normalized = validate_context_ref(ref)
        effective_conn = connection_id or normalized.get("connection_id")
        if effective_conn:
            normalized["connection_id"] = str(effective_conn)
        now = utc_now()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO contexts (
                    id, connection_id, eda, hostname, label, markdown, uri,
                    scope, design_or_cellview, captured_at, updated_at, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    connection_id = COALESCE(excluded.connection_id, contexts.connection_id),
                    eda = excluded.eda,
                    hostname = excluded.hostname,
                    label = excluded.label,
                    markdown = excluded.markdown,
                    uri = excluded.uri,
                    scope = excluded.scope,
                    design_or_cellview = excluded.design_or_cellview,
                    captured_at = excluded.captured_at,
                    updated_at = excluded.updated_at,
                    payload_json = excluded.payload_json
                """,
                (
                    normalized["id"],
                    normalized.get("connection_id"),
                    normalized["eda"],
                    normalized["hostname"],
                    normalized["label"],
                    normalized["markdown"],
                    normalized["uri"],
                    normalized["scope"],
                    normalized["design_or_cellview"],
                    normalized["captured_at"],
                    now,
                    json.dumps(normalized, ensure_ascii=False, sort_keys=True),
                ),
            )
            self._conn.commit()
        return normalized

    def get(self, context_id: str) -> dict[str, Any] | None:
        ids = extract_eda_ids(context_id)
        if not ids:
            return None
        with self._lock:
            row = self._conn.execute(
                "SELECT connection_id, payload_json FROM contexts WHERE id = ?",
                (ids[0],),
            ).fetchone()
            return self._row_to_payload(row) if row is not None else None

    def list_recent(
        self,
        *,
        limit: int = 20,
        connection_id: str | None = None,
        eda: str | None = None,
    ) -> list[dict[str, Any]]:
        bounded = max(1, min(int(limit), 500))
        clauses: list[str] = []
        params: list[Any] = []
        if connection_id:
            clauses.append("connection_id = ?")
            params.append(connection_id)
        if eda:
            clauses.append("LOWER(eda) = LOWER(?)")
            params.append(eda)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._lock:
            rows = self._conn.execute(
                f"""
                SELECT connection_id, payload_json
                FROM contexts {where}
                ORDER BY captured_at DESC, updated_at DESC
                LIMIT ?
                """,  # noqa: S608
                [*params, bounded],
            ).fetchall()
            return [self._row_to_payload(row) for row in rows]

    def latest_for_connection(self, connection_id: str) -> dict[str, Any] | None:
        items = self.list_recent(limit=1, connection_id=connection_id)
        return items[0] if items else None

    def revision_token(self) -> tuple[int, str, int]:
        """Return a fast `(count, max_updated_at, file_mtime_ns)` revision token."""
        mtime_ns = 0
        try:
            mtime_ns = int(self.path.stat().st_mtime_ns)
        except OSError:
            mtime_ns = 0
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS cnt, COALESCE(MAX(updated_at), '') AS latest FROM contexts"
            ).fetchone()
            cnt = int(row["cnt"] or 0) if row is not None else 0
            latest = str(row["latest"] or "") if row is not None else ""
        return (cnt, latest, mtime_ns)

    def prune(self, *, keep: int = 200) -> int:
        bounded = max(0, int(keep))
        with self._lock:
            cursor = self._conn.execute(
                """
                DELETE FROM contexts
                WHERE id NOT IN (
                    SELECT id FROM contexts
                    ORDER BY captured_at DESC, updated_at DESC
                    LIMIT ?
                )
                """,
                (bounded,),
            )
            self._conn.commit()
            return int(cursor.rowcount or 0)

    @staticmethod
    def _row_to_payload(row: sqlite3.Row) -> dict[str, Any]:
        payload = json.loads(row["payload_json"])
        if row["connection_id"] and not payload.get("connection_id"):
            payload["connection_id"] = row["connection_id"]
        return payload
