"""Unified Protocol v2 ControlPlane orchestrating local and SSH EDA bridges."""

from __future__ import annotations

import concurrent.futures
import contextlib
import json
import logging
import os
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from .clipboard import expire_mirrored_clipboard, repair_mirrored_html
from .connections import ConnectionRegistry, ConnectionSpec, RuntimeConfig, normalize_eda_name
from .context_store import (
    CONTEXT_REF_SCHEMA,
    ContextStore,
    extract_eda_ids,
    extract_live_connections,
    format_copy_link,
    format_live_copy_link,
    parse_eda_resource_uri,
    project_context,
    validate_context_ref,
)
from .events import EventBus
from .job_index import JobIndex
from .protocol import RequestEnvelope, ResponseEnvelope, new_id
from .resources import runtime_home
from .transport import Transport

TERMINAL_JOB_STATUSES = frozenset({"completed", "failed", "cancelled", "rolled_back"})
LIVE_SESSION_SCHEMA = "eda.live-session/v1"
_RAW_EDA_DISPLAY_PREFIX: dict[str, str] = {
    "maestro": "Maestro",
    "adexl": "Maestro",
    "ade-xl": "Maestro",
    "ade-explorer": "Maestro",
    "ade-assembler": "Maestro",
    "viva": "ViVA",
    "virtuoso": "Virtuoso",
    "cadence-virtuoso": "Virtuoso",
    "ic": "Virtuoso",
    "virtuoso-ic": "Virtuoso",
    "jlceda": "JLCEDA",
    "jlceda-pro": "JLCEDA",
    "easyeda": "JLCEDA",
    "easyeda-pro": "JLCEDA",
    "lceda": "JLCEDA",
    "lceda-pro": "JLCEDA",
    "jlceda-sch": "JLCEDA SCH",
    "jlceda-pcb": "JLCEDA PCB",
    "jlceda-lib": "JLCEDA LIB",
}
_JLCEDA_FAMILY: frozenset[str] = frozenset(
    {
        "jlceda",
        "jlceda-pro",
        "jlceda_pro",
        "jlceda pro",
        "lceda",
        "lceda-pro",
        "easyeda",
        "easyeda-pro",
        "easyeda_pro",
        "easyeda pro",
        "jlceda-sch",
        "jlceda-pcb",
        "jlceda-lib",
    }
)
_VIRTUOSO_FAMILY: frozenset[str] = frozenset(
    {
        "virtuoso",
        "cadence-virtuoso",
        "cadence_virtuoso",
        "cadence virtuoso",
        "virtuoso-ic",
        "ic",
        "maestro",
        "adexl",
        "ade-xl",
        "ade-assembler",
        "ade-explorer",
        "viva",
        "spectre",
        "ocean",
    }
)


def _default_local_bridge_context_dirs() -> tuple[Path, ...]:
    """Return local ADS, AnsysEM, and Virtuoso context drop dirs for zero-RPC ingestion."""
    dirs: list[Path] = []
    ads_data = os.environ.get("ADS_AGENT_DATA_DIR", "").strip()
    if ads_data:
        dirs.append(Path(ads_data).expanduser() / "contexts")
    else:
        ads_home = os.environ.get("ADS_AGENT_HOME", "").strip()
        ads_root = Path(ads_home).expanduser() if ads_home else Path.home() / ".ads-agent"
        dirs.append(ads_root / "contexts")

    aedt_home = os.environ.get("ANSYSEM_AGENT_HOME", "").strip()
    dirs.append(
        (Path(aedt_home).expanduser() if aedt_home else Path.home() / ".ansysem-agent") / "contexts"
    )

    virt_data = os.environ.get("VIRTUOSO_AGENT_DATA_DIR", "").strip()
    if virt_data:
        dirs.append(Path(virt_data).expanduser() / "contexts")
    else:
        virt_home = os.environ.get("VIRTUOSO_AGENT_HOME", "").strip()
        virt_root = Path(virt_home).expanduser() if virt_home else Path.home() / ".virtuoso-agent"
        dirs.append(virt_root / "contexts")

    jlc_data = os.environ.get("JLCEDA_AGENT_DATA_DIR", "").strip()
    if jlc_data:
        dirs.append(Path(jlc_data).expanduser() / "contexts")
    else:
        jlc_home = os.environ.get("JLCEDA_AGENT_HOME", "").strip()
        jlc_root = Path(jlc_home).expanduser() if jlc_home else Path.home() / ".jlceda-agent"
        dirs.append(jlc_root / "contexts")
    return tuple(dirs)


def _eda_display_prefix(eda: str, *, host: str | None = None) -> str:
    raw = str(eda or "").strip().lower()
    head = _RAW_EDA_DISPLAY_PREFIX.get(raw)
    if head is None:
        short = normalize_eda_name(eda) or str(eda or "EDA").strip()
        mapping = {
            "ads": "ADS",
            "dds": "DDS",
            "hfss": "HFSS",
            "hfss3dlayout": "HFSS 3D",
            "aedt": "AEDT",
            "ansysem": "AnsysEM",
            "virtuoso": "Virtuoso",
            "jlceda": "JLCEDA",
        }
        head = mapping.get(short.lower(), short.upper() if short else "EDA")
    if host and str(host).strip():
        short_host = str(host).strip().split("@")[-1].split(".")[0]
        if short_host:
            return f"{head}@{short_host}"
    return head


class ControlPlane:
    """Orchestrates all EDA connections via DualLaneTransport, ContextStore, and JobIndex."""

    def __init__(
        self,
        registry: ConnectionRegistry | None = None,
        *,
        state_dir: str | Path | None = None,
        event_bus: EventBus | None = None,
        transport_factory: Callable[[ConnectionSpec], Transport] | None = None,
        clipboard_writer: Callable[[str], bool] | None = None,
        recent_cache_ttl_seconds: float = 1.5,
        local_context_dirs: Sequence[str | Path] | None = None,
    ) -> None:
        self.registry = registry or ConnectionRegistry()
        self.config = RuntimeConfig()
        self.state_dir = Path(state_dir) if state_dir is not None else runtime_home()
        self.events = event_bus or EventBus()
        self.contexts = ContextStore(self.state_dir / "contexts.sqlite3")
        self.jobs = JobIndex(self.state_dir / "jobs-index.sqlite3")
        self._transport_factory = transport_factory or (lambda spec: spec.open_dual_lane())
        self._transports: dict[str, Transport] = {}
        self._transport_specs: dict[str, ConnectionSpec] = {}
        self._last_mirrored = ""
        self._expiry_pending = False
        self._mirror_failed: set[str] = set()
        self._transport_lock = threading.RLock()
        self._clipboard_writer = clipboard_writer
        self._seen_latest_ids: dict[str, str] = {}
        self._clipboard_lock = threading.RLock()
        self._recent_cache_ttl = max(0.0, float(recent_cache_ttl_seconds))
        self._recent_cache_at = 0.0
        self._recent_cache_rev: tuple[int, str, int] | None = None
        self._recent_cache_items: list[dict[str, Any]] = []
        self._recent_cache_lock = threading.RLock()
        if local_context_dirs is not None:
            self._local_context_dirs = tuple(Path(p) for p in local_context_dirs)
        elif state_dir is None:
            self._local_context_dirs = _default_local_bridge_context_dirs()
        else:
            self._local_context_dirs = ()
        self._local_dir_state: dict[str, tuple[int, int, int, int, int]] = {}
        self._local_file_state: dict[str, tuple[int, int, int]] = {}
        self._local_ingest_lock = threading.RLock()

    def close(self) -> None:
        with self._transport_lock:
            transports = list(self._transports.values())
            self._transports.clear()
            self._transport_specs.clear()
        for transport in transports:
            with contextlib.suppress(Exception):
                transport.close()
        with contextlib.suppress(Exception):
            self.contexts.close()
        with contextlib.suppress(Exception):
            self.jobs.close()

    def drop_transport(self, connection_id: str) -> None:
        with self._transport_lock:
            transport = self._transports.pop(connection_id, None)
            self._transport_specs.pop(connection_id, None)
        with self._clipboard_lock:
            self._seen_latest_ids.pop(connection_id, None)
            self._mirror_failed.discard(connection_id)
        if transport is not None:
            with contextlib.suppress(Exception):
                transport.close()
        with self._recent_cache_lock:
            self._recent_cache_at = 0.0

    def _get_transport(self, spec: ConnectionSpec) -> Transport:
        with self._transport_lock:
            transport = self._transports.get(spec.connection_id)
            if transport is not None and self._transport_specs.get(spec.connection_id) != spec:
                self.drop_transport(spec.connection_id)
                transport = None
            if transport is None:
                transport = self._transport_factory(spec)
                self._transports[spec.connection_id] = transport
                self._transport_specs[spec.connection_id] = spec
            return transport

    def _send(
        self,
        spec: ConnectionSpec,
        operation: str,
        *,
        target: Mapping[str, Any] | None = None,
        payload: Mapping[str, Any] | None = None,
        timeout_seconds: float | None = None,
        idempotency_key: str | None = None,
    ) -> ResponseEnvelope:
        effective_timeout = float(
            timeout_seconds if timeout_seconds is not None else spec.timeout_seconds
        )
        req = RequestEnvelope(
            operation=operation,
            target=dict(target or {}),
            payload=dict(payload or {}),
            timeout_seconds=effective_timeout,
            idempotency_key=idempotency_key,
        )
        transport = self._get_transport(spec)
        try:
            return transport.request(req, timeout_seconds=effective_timeout)
        except TypeError:
            # Support minimal custom/mock Transport implementations without timeout_seconds kwarg.
            return transport.request(req)

    # ------------------------------------------------------------------
    # Connections & Health
    # ------------------------------------------------------------------

    def test_connection(
        self, connection_id: str, *, include_manifest: bool = False, timeout_seconds: float = 8.0
    ) -> dict[str, Any]:
        spec = self.registry.resolve(connection_id=connection_id)
        base = {
            **spec.to_dict(),
            "eda_short": normalize_eda_name(spec.eda),
        }
        try:
            resp = self._send(
                spec,
                "bridge.info",
                payload={"include_manifest": bool(include_manifest)},
                timeout_seconds=timeout_seconds,
            )
            if not resp.ok:
                return {
                    **base,
                    "reachable": False,
                    "error": resp.error,
                    "duration_ms": resp.duration_ms,
                }
            return {
                **base,
                "reachable": True,
                "duration_ms": resp.duration_ms,
                **self.config.resolve(spec),
                **resp.data,
            }
        except Exception as exc:
            return {
                **base,
                "reachable": False,
                "error": {"code": type(exc).__name__, "message": str(exc)},
            }

    def list_connections(
        self, *, probe: bool = False, timeout_seconds: float = 6.0
    ) -> list[dict[str, Any]]:
        specs = self.registry.list()
        if not specs:
            return []
        if not probe:
            return [
                {
                    **spec.to_dict(),
                    **self.config.resolve(spec),
                    "eda_short": normalize_eda_name(spec.eda),
                }
                for spec in specs
            ]
        results: dict[str, dict[str, Any]] = {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, len(specs))) as pool:
            futs = {
                pool.submit(
                    self.test_connection, spec.connection_id, timeout_seconds=timeout_seconds
                ): spec.connection_id
                for spec in specs
            }
            for fut in concurrent.futures.as_completed(futs):
                cid = futs[fut]
                try:
                    results[cid] = fut.result()
                except Exception as exc:
                    results[cid] = {
                        "connection_id": cid,
                        "reachable": False,
                        "error": {"code": type(exc).__name__, "message": str(exc)},
                    }
        return [{**results[spec.connection_id], **self.config.resolve(spec)} for spec in specs]

    # ------------------------------------------------------------------
    # Context Discovery & Resolution
    # ------------------------------------------------------------------

    def _infer_local_connection_id(self, eda: str) -> str | None:
        raw_eda = str(eda or "").strip().lower()
        short = normalize_eda_name(eda)
        local_specs = [spec for spec in self.registry.list() if spec.kind == "local"]
        for spec in local_specs:
            spec_raw = str(spec.eda or "").strip().lower()
            spec_short = normalize_eda_name(spec.eda)
            if (
                spec_short == short
                or (
                    short in {"hfss", "hfss3dlayout", "aedt"}
                    and spec_short in {"ansysem", "aedt", "hfss"}
                )
                or (
                    (short in _VIRTUOSO_FAMILY or raw_eda in _VIRTUOSO_FAMILY)
                    and (spec_short in _VIRTUOSO_FAMILY or spec_raw in _VIRTUOSO_FAMILY)
                )
                or (
                    (short in _JLCEDA_FAMILY or raw_eda in _JLCEDA_FAMILY)
                    and (spec_short in _JLCEDA_FAMILY or spec_raw in _JLCEDA_FAMILY)
                )
            ):
                return spec.connection_id
        return None

    def _ingest_local_context_dirs(self, *, max_per_dir: int = 25) -> int:
        """Ingest newly written or updated local bridge JSONs with O(1) stat gating."""
        if not self._local_context_dirs:
            return 0
        ingested = 0
        with self._local_ingest_lock:
            for root in self._local_context_dirs:
                key = str(root)
                try:
                    st = root.stat()
                except OSError:
                    continue
                if not root.is_dir():
                    continue
                files: list[tuple[int, int, int, Path]] = []
                max_file_mtime = 0
                total_size = 0
                ino_xor = 0
                try:
                    with os.scandir(root) as it:
                        for entry in it:
                            if not entry.name.endswith(".json"):
                                continue
                            try:
                                if not entry.is_file():
                                    continue
                                fst = entry.stat()
                            except OSError:
                                continue
                            mtime_ns = int(fst.st_mtime_ns)
                            size = int(fst.st_size)
                            ino = int(getattr(fst, "st_ino", 0) or 0)
                            if mtime_ns > max_file_mtime:
                                max_file_mtime = mtime_ns
                            total_size += size
                            ino_xor ^= ino
                            files.append((mtime_ns, size, ino, Path(entry.path)))
                except OSError:
                    continue
                dir_sig = (int(st.st_mtime_ns), len(files), max_file_mtime, total_size, ino_xor)
                if self._local_dir_state.get(key) == dir_sig:
                    continue
                files.sort(key=lambda item: item[0], reverse=True)
                for mtime_ns, size, ino, path in files[:max_per_dir]:
                    file_key = str(path)
                    file_sig = (mtime_ns, size, ino)
                    if self._local_file_state.get(file_key) == file_sig:
                        continue
                    try:
                        raw = json.loads(path.read_text(encoding="utf-8"))
                    except (OSError, ValueError):
                        continue
                    if not isinstance(raw, Mapping) or raw.get("schema") != CONTEXT_REF_SCHEMA:
                        self._local_file_state[file_key] = file_sig
                        continue
                    conn_id = str(raw.get("connection_id") or "")
                    if not conn_id:
                        conn_id = self._infer_local_connection_id(str(raw.get("eda") or "")) or ""
                    cid = str(raw.get("id") or path.stem).strip().lower()
                    existing = self.contexts.get(cid)
                    try:
                        stored = self.contexts.upsert(raw, connection_id=conn_id)
                    except Exception:
                        continue
                    self._local_file_state[file_key] = file_sig
                    if existing != stored:
                        ingested += 1
                        self.events.publish("context.captured", stored)
                self._local_dir_state[key] = dir_sig
        if ingested > 0:
            with self._recent_cache_lock:
                self._recent_cache_at = 0.0
        return ingested

    def resource_fingerprint(self, *, poll_remote: bool = False) -> tuple[Any, ...]:
        """Return a fast revision tuple reflecting local (and optionally remote) captures."""
        self._ingest_local_context_dirs()
        if poll_remote:
            # Pull newest remote Copy for AI captures over already-warm fast lanes.
            with contextlib.suppress(Exception):
                self.list_recent_contexts(limit=10, refresh=True, timeout_seconds=2.5)
        ctx_rev = self.contexts.revision_token()
        reg_sig = (0, 0)
        with contextlib.suppress(OSError):
            st = self.registry.path.stat()
            reg_sig = (int(st.st_mtime_ns), int(st.st_size))
        return (ctx_rev, reg_sig)

    def list_recent_contexts(
        self,
        *,
        limit: int = 20,
        refresh: bool = False,
        timeout_seconds: float = 5.0,
        include_details: bool = False,
        include_images: bool = False,
    ) -> list[dict[str, Any]]:
        bounded = max(1, min(int(limit), 200))
        self._ingest_local_context_dirs()
        cur_rev = self.contexts.revision_token()
        now = time.monotonic()
        with self._recent_cache_lock:
            if (
                not refresh
                and self._recent_cache_ttl > 0
                and self._recent_cache_at > 0
                and self._recent_cache_rev == cur_rev
                and (now - self._recent_cache_at) < self._recent_cache_ttl
            ):
                return [
                    project_context(
                        item, include_details=include_details, include_images=include_images
                    )
                    for item in self._recent_cache_items[:bounded]
                ]

        specs = self.registry.list()
        by_id: dict[str, dict[str, Any]] = {}
        for cached in self.contexts.list_recent(limit=max(bounded, 50)):
            cid = str(cached.get("id") or "")
            if cid:
                by_id[cid] = cached

        if specs:

            def _fetch_one(spec: ConnectionSpec) -> tuple[str, list[dict[str, Any]]]:
                try:
                    resp = self._send(
                        spec,
                        "context.list",
                        payload={"limit": bounded},
                        timeout_seconds=timeout_seconds,
                    )
                    if not resp.ok:
                        return spec.connection_id, []
                    items = resp.data.get("contexts") or []
                    return (
                        spec.connection_id,
                        [dict(item) for item in items if isinstance(item, Mapping)],
                    )
                except Exception:
                    return spec.connection_id, []

            with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, len(specs))) as pool:
                for cid_conn, items in pool.map(_fetch_one, specs):
                    for item in items:
                        item_id = str(item.get("id") or "").strip().lower()
                        if not item_id:
                            continue
                        item.setdefault("uri", f"eda://c/{item_id}")
                        item.setdefault("connection_id", cid_conn)
                        if item.get("schema") == CONTEXT_REF_SCHEMA:
                            with contextlib.suppress(Exception):
                                item = self.contexts.upsert(item, connection_id=cid_conn)
                        existing = by_id.get(item_id)
                        if existing is None or (
                            item.get("schema") == CONTEXT_REF_SCHEMA
                            and existing.get("schema") != CONTEXT_REF_SCHEMA
                        ):
                            by_id[item_id] = item
                        elif not existing.get("connection_id"):
                            existing["connection_id"] = cid_conn

        ordered = sorted(
            by_id.values(),
            key=lambda item: str(item.get("captured_at") or ""),
            reverse=True,
        )
        with self._recent_cache_lock:
            self._recent_cache_items = ordered
            self._recent_cache_rev = self.contexts.revision_token()
            self._recent_cache_at = time.monotonic()
        return [
            project_context(item, include_details=include_details, include_images=include_images)
            for item in ordered[:bounded]
        ]

    def resolve_live_connection(
        self,
        connection_id: str,
        *,
        include_manifest: bool = False,
        include_details: bool = False,
        include_images: bool = False,
        timeout_seconds: float = 8.0,
    ) -> dict[str, Any]:
        """Resolve an `eda://live/<connection_id>` resource on demand."""
        spec = self.registry.resolve(connection_id=connection_id)
        info = self.test_connection(
            spec.connection_id,
            include_manifest=include_manifest,
            timeout_seconds=timeout_seconds,
        )
        recent = self.contexts.list_recent(limit=5, connection_id=spec.connection_id)
        if info.get("reachable"):
            try:
                resp = self._send(
                    spec,
                    "context.list",
                    payload={"limit": 5},
                    timeout_seconds=min(timeout_seconds, 5.0),
                )
                if resp.ok:
                    fresh: list[dict[str, Any]] = []
                    for item in resp.data.get("contexts") or []:
                        if not isinstance(item, Mapping):
                            continue
                        if item.get("schema") == CONTEXT_REF_SCHEMA:
                            with contextlib.suppress(Exception):
                                stored = self.contexts.upsert(
                                    item, connection_id=spec.connection_id
                                )
                                fresh.append(stored)
                                continue
                        fresh.append(dict(item))
                    if fresh:
                        recent = fresh
            except Exception:
                pass
        prefix = _eda_display_prefix(spec.eda, host=spec.host if spec.kind == "ssh" else None)
        label = f"{prefix} · Live ({spec.connection_id})"
        return {
            "schema": LIVE_SESSION_SCHEMA,
            **self.config.resolve(spec),
            "uri": f"eda://live/{spec.connection_id}",
            "label": label,
            "connection_id": spec.connection_id,
            "eda": spec.eda,
            "eda_short": normalize_eda_name(spec.eda),
            "kind": spec.kind,
            "host": spec.host,
            "version": info.get("eda_versions") or ([spec.version] if spec.version else []),
            "reachable": bool(info.get("reachable")),
            "sessions": info.get("sessions") or [],
            "recent_contexts": [
                project_context(
                    self._context_policy(item),
                    include_details=include_details,
                    include_images=include_images,
                )
                for item in recent
            ],
            "info": {key: value for key, value in info.items() if key != "sessions"},
        }

    def list_mention_entries(
        self,
        query: str = "",
        *,
        limit: int = 15,
        refresh: bool = False,
    ) -> list[dict[str, Any]]:
        """Return unified searchable mention entries across recent captures and live connections."""
        bounded = max(1, min(int(limit), 50))
        tokens = [tok for tok in str(query or "").strip().lower().split() if tok]

        def _matches(haystack: str) -> bool:
            if not tokens:
                return True
            lower = haystack.lower()
            return all(tok in lower for tok in tokens)

        entries: list[dict[str, Any]] = []
        recent = self.list_recent_contexts(limit=max(bounded * 2, 30), refresh=refresh)
        for item in recent:
            cid = str(item.get("id") or "").strip().lower()
            if not cid:
                continue
            uri = str(item.get("uri") or f"eda://c/{cid}")
            label = str(item.get("label") or uri).strip()
            eda = str(item.get("eda") or "").strip()
            design = str(item.get("design_or_cellview") or "").strip()
            hostname = str(item.get("hostname") or "").strip()
            conn_id = str(item.get("connection_id") or "").strip()
            sel_names = " ".join(
                str(s.get("name") or "")
                for s in (item.get("selection") or [])
                if isinstance(s, Mapping)
            )
            hay = f"{label} {eda} {design} {hostname} {conn_id} {cid} {uri} {sel_names}"
            if not _matches(hay):
                continue
            subtitle_parts = [p for p in (design, hostname or conn_id) if p]
            subtitle = " · ".join(subtitle_parts)
            entries.append(
                {
                    "type": "resource",
                    "kind": "capture",
                    "resourceUri": uri,
                    "title": label,
                    "subtitle": subtitle,
                    "eda": eda,
                    "connection_id": conn_id or None,
                    "id": cid,
                    "markdown": str(item.get("markdown") or f"[{label}]({uri})"),
                    "copy_link": format_copy_link(cid, label),
                }
            )

        for spec in self.registry.list():
            uri = f"eda://live/{spec.connection_id}"
            prefix = _eda_display_prefix(spec.eda, host=spec.host if spec.kind == "ssh" else None)
            title = f"{prefix} · Live ({spec.connection_id})"
            sub_parts = [
                p
                for p in (
                    spec.version,
                    spec.host if spec.kind == "ssh" else "local",
                    "live session",
                )
                if p
            ]
            subtitle = " · ".join(sub_parts)
            hay = (
                f"{title} {subtitle} {spec.connection_id} {spec.eda} "
                f"{spec.label or ''} {spec.host or ''} {uri} live"
            )
            if not _matches(hay):
                continue
            entries.append(
                {
                    "type": "resource",
                    "kind": "live",
                    "resourceUri": uri,
                    "title": title,
                    "subtitle": subtitle,
                    "eda": normalize_eda_name(spec.eda) or spec.eda,
                    "connection_id": spec.connection_id,
                    "id": spec.connection_id,
                    "markdown": f"[{title}]({uri})",
                    "copy_link": format_live_copy_link(spec.connection_id, title),
                }
            )

        return entries[:bounded]

    def search_mentions(
        self,
        query: str = "",
        *,
        limit: int = 15,
        refresh: bool = False,
    ) -> list[dict[str, Any]]:
        """Return strictly valid Codex `openai/mentions` resource items (no extraneous keys)."""
        effective_refresh = refresh or not str(query or "").strip()
        out: list[dict[str, Any]] = []
        for entry in self.list_mention_entries(query=query, limit=limit, refresh=effective_refresh):
            item: dict[str, Any] = {
                "type": "resource",
                "resourceUri": entry["resourceUri"],
                "title": entry["title"],
            }
            subtitle = str(entry.get("subtitle") or "").strip()
            if subtitle:
                item["subtitle"] = subtitle
            out.append(item)
        return out

    def resolve_contexts(
        self,
        refs: str | Sequence[str],
        *,
        connection: str | None = None,
        include_manifest: bool = False,
        include_details: bool = False,
        include_images: bool = False,
        timeout_seconds: float = 10.0,
    ) -> dict[str, Any]:
        self._ingest_local_context_dirs()
        ids = extract_eda_ids(refs)
        live_conns = extract_live_connections(refs)
        resolved: dict[str, dict[str, Any]] = {}
        missing: list[str] = []

        for cid in ids:
            cached = self.contexts.get(cid)
            if cached is not None and (
                not connection or cached.get("connection_id") in {None, connection}
            ):
                resolved[cid] = cached
            else:
                missing.append(cid)

        if missing:
            candidate_specs = (
                [self.registry.resolve(connection_id=connection)]
                if connection
                else self.registry.list()
            )
            if candidate_specs:

                def _query_spec(spec: ConnectionSpec) -> tuple[str, dict[str, Any]]:
                    try:
                        resp = self._send(
                            spec,
                            "context.get",
                            payload={"ids": list(missing)},
                            timeout_seconds=timeout_seconds,
                        )
                        if not resp.ok:
                            return spec.connection_id, {}
                        raw_map = resp.data.get("contexts") or {}
                        if isinstance(raw_map, Mapping):
                            return spec.connection_id, dict(raw_map)
                    except Exception:
                        pass
                    return spec.connection_id, {}

                with concurrent.futures.ThreadPoolExecutor(
                    max_workers=min(8, len(candidate_specs))
                ) as pool:
                    for conn_id, ctx_map in pool.map(_query_spec, candidate_specs):
                        for raw_id, raw_ctx in ctx_map.items():
                            if not isinstance(raw_ctx, Mapping):
                                continue
                            try:
                                stored = self.contexts.upsert(raw_ctx, connection_id=conn_id)
                            except Exception:
                                continue
                            norm_id = stored["id"]
                            if norm_id not in resolved:
                                resolved[norm_id] = stored
                            if raw_id != norm_id and raw_id not in resolved:
                                resolved[raw_id] = stored

        ordered = [resolved[cid] for cid in ids if cid in resolved]
        ordered = [
            project_context(
                self._context_policy(item),
                include_details=include_details,
                include_images=include_images,
            )
            for item in ordered
        ]
        still_missing = [cid for cid in ids if cid not in resolved]
        live_sessions: list[dict[str, Any]] = []
        for conn_id in live_conns:
            try:
                live_sessions.append(
                    self.resolve_live_connection(
                        conn_id,
                        include_manifest=include_manifest,
                        include_details=include_details,
                        include_images=include_images,
                        timeout_seconds=timeout_seconds,
                    )
                )
            except KeyError:
                still_missing.append(f"eda://live/{conn_id}")
        out: dict[str, Any] = {
            "contexts": ordered,
            "missing": still_missing,
        }
        if live_sessions:
            out["live_sessions"] = live_sessions

        if include_manifest:
            manifest_conns: list[str] = []
            if connection:
                manifest_conns.append(connection)
            else:
                for item in ordered:
                    cid_conn = item.get("connection_id")
                    if cid_conn and cid_conn not in manifest_conns:
                        manifest_conns.append(str(cid_conn))
            manifests: dict[str, Any] = {}
            for conn_id in manifest_conns:
                info = self.test_connection(conn_id, include_manifest=True, timeout_seconds=30.0)
                manifests[conn_id] = info.get("manifest") if info.get("reachable") else info
            out["manifests"] = manifests
        return out

    def _context_policy(self, item: dict[str, Any]) -> dict[str, Any]:
        spec = self.registry.get(str(item.get("connection_id") or ""))
        return {**item, **self.config.resolve(spec)} if spec else item

    def context(
        self,
        *,
        action: str | None = None,
        refs: Sequence[str] | str | None = None,
        connection: str | None = None,
        include_manifest: bool = False,
        include_details: bool = False,
        include_images: bool = False,
        limit: int = 20,
    ) -> dict[str, Any]:
        eff_action = (action or ("resolve" if refs else "overview")).strip().lower()
        if eff_action == "connections":
            return {
                "action": "connections",
                "connections": self.list_connections(probe=True),
            }
        if eff_action == "recent":
            return {
                "action": "recent",
                "contexts": [
                    self._context_policy(x)
                    for x in self.list_recent_contexts(
                        limit=limit,
                        refresh=True,
                        include_details=include_details,
                        include_images=include_images,
                    )
                ],
            }
        if eff_action == "resolve" and refs:
            res = self.resolve_contexts(
                refs,
                connection=connection,
                include_manifest=include_manifest,
                include_details=include_details,
                include_images=include_images,
            )
            return {"action": "resolve", **res}
        out: dict[str, Any] = {
            "action": eff_action,
            "connections": self.list_connections(probe=True),
            "recent": [
                self._context_policy(x)
                for x in self.list_recent_contexts(
                    limit=limit,
                    refresh=False,
                    include_details=include_details,
                    include_images=include_images,
                )
            ],
        }
        if include_manifest:
            target_conns = (
                [connection]
                if connection
                else [str(c["connection_id"]) for c in out["connections"] if c.get("reachable")]
            )
            manifests: dict[str, Any] = {}
            for conn_id in target_conns:
                info = self.test_connection(conn_id, include_manifest=True, timeout_seconds=30.0)
                manifests[conn_id] = info.get("manifest") if info.get("reachable") else info
            out["manifests"] = manifests
        return out

    # ------------------------------------------------------------------
    # Target Routing Helper
    # ------------------------------------------------------------------

    def _resolve_target_and_spec(
        self,
        *,
        ref: str | None = None,
        connection: str | None = None,
        eda: str | None = None,
        target: Mapping[str, Any] | None = None,
    ) -> tuple[ConnectionSpec, dict[str, Any], dict[str, Any] | None]:
        ctx: dict[str, Any] | None = None
        merged_target: dict[str, Any] = {}
        inferred_conn = connection
        inferred_eda = eda

        if ref:
            parsed_ref = parse_eda_resource_uri(ref)
            if parsed_ref is not None and parsed_ref[0] == "live":
                live_conn_id = parsed_ref[1]
                # Live links name a connection, never a cached editor or process.
                if inferred_conn and inferred_conn != live_conn_id:
                    raise ValueError("connection conflicts with the live reference")
                inferred_conn = live_conn_id
            else:
                res = self.resolve_contexts([ref], connection=connection)
                if not res["contexts"]:
                    raise KeyError(f"context reference not found: {ref}")
                ctx = res["contexts"][0]
                inferred_conn = inferred_conn or ctx.get("connection_id")
                inferred_eda = inferred_eda or ctx.get("eda")
                merged_target = {
                    "context_id": ctx["id"],
                    "context_uri": ctx["uri"],
                    "eda": ctx["eda"],
                    "eda_version": ctx.get("eda_version"),
                    "workspace_or_project": ctx.get("workspace_or_project"),
                    "design_or_cellview": ctx.get("design_or_cellview"),
                    "editor": ctx.get("editor"),
                    "scope": ctx.get("scope"),
                    "session": ctx.get("session") or {},
                    "selection": ctx.get("selection") or [],
                    "branch_items": ctx.get("branch_items") or [],
                    "revision": ctx.get("revision"),
                }

        if target:
            merged_target.update(dict(target))
            inferred_eda = inferred_eda or merged_target.get("eda")

        spec = self.registry.resolve(connection_id=inferred_conn, eda=inferred_eda)
        merged_target.setdefault("eda", normalize_eda_name(spec.eda) or spec.eda)
        return spec, merged_target, ctx

    # ------------------------------------------------------------------
    # Docs
    # ------------------------------------------------------------------

    def docs(
        self,
        *,
        action: str = "query",
        query: str | None = None,
        path: str | None = None,
        focus: str | None = None,
        sdk: str | None = None,
        ref: str | None = None,
        connection: str | None = None,
        eda: str | None = None,
        limit: int = 10,
        max_chars: int | None = None,
        refresh: bool = False,
    ) -> dict[str, Any]:
        act = str(action or "query").strip().lower()
        if act not in {"query", "symbol", "get", "status"}:
            raise ValueError(f"unsupported docs action: {action!r}")

        spec, target, ctx = self._resolve_target_and_spec(ref=ref, connection=connection, eda=eda)
        eda_version = (ctx or {}).get("eda_version") or spec.version
        payload: dict[str, Any] = {}
        if act == "status":
            operation = "docs.status"
            if eda_version:
                payload["eda_version"] = eda_version
        elif act == "query":
            if not query or not str(query).strip():
                raise ValueError("query is required for docs action='query'")
            operation = "docs.query"
            payload = {"query": str(query).strip(), "limit": max(1, min(int(limit), 50))}
            if eda_version:
                payload["eda_version"] = eda_version
        elif act == "get":
            if not path or not str(path).strip():
                raise ValueError("path is required for docs action='get'")
            operation = "docs.get"
            payload = {"path": str(path).strip()}
            if max_chars is not None:
                payload["max_chars"] = max_chars
            if focus:
                payload["focus"] = str(focus).strip()
        else:
            if not query or not str(query).strip():
                raise ValueError("query is required for docs action='symbol'")
            operation = "docs.symbol"
            payload = {"query": str(query).strip(), "limit": max(1, min(int(limit), 50))}
            if sdk:
                payload["sdk"] = str(sdk).strip()

        if refresh:
            payload["refresh"] = True
        resp = self._send(spec, operation, target=target, payload=payload, timeout_seconds=30.0)
        return {
            "ok": resp.ok,
            "status": resp.status,
            "action": act,
            "connection_id": spec.connection_id,
            "duration_ms": resp.duration_ms,
            **resp.data,
            **({"error": resp.error} if resp.error else {}),
        }

    # ------------------------------------------------------------------
    # Inspect & Run (live_patch / copy_solve)
    # ------------------------------------------------------------------

    def inspect(
        self,
        code: str,
        *,
        ref: str | None = None,
        connection: str | None = None,
        target: Mapping[str, Any] | None = None,
        timeout_seconds: int = 60,
    ) -> dict[str, Any]:
        if not isinstance(code, str) or not code.strip():
            raise ValueError("code is required for eda.inspect")
        bounded_timeout = max(1, min(int(timeout_seconds), 600))
        spec, merged_target, _ = self._resolve_target_and_spec(
            ref=ref, connection=connection, target=target
        )
        resp = self._send(
            spec,
            "eda.inspect",
            target=merged_target,
            payload={"code": code, "timeout_seconds": bounded_timeout},
            timeout_seconds=bounded_timeout + 10,
        )
        return {
            "ok": resp.ok,
            "status": resp.status,
            "connection_id": spec.connection_id,
            "duration_ms": resp.duration_ms,
            **resp.data,
            **({"error": resp.error} if resp.error else {}),
        }

    def run(
        self,
        *,
        mode: str = "live",
        code: str,
        ref: str | None = None,
        connection: str | None = None,
        target: Mapping[str, Any] | None = None,
        validate_code: str | None = None,
        branch_name: str | None = None,
        max_runtime_seconds: int | None = None,
        stall_timeout_seconds: int | None = None,
        executor_ref: str | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        clean_mode = str(mode or "live").strip().lower()
        if clean_mode not in {"live", "live_patch", "background", "copy_solve"}:
            raise ValueError("eda.run mode must be 'live', 'background', or 'copy_solve'")
        if not isinstance(code, str) or not code.strip():
            raise ValueError("code is required for eda.run")

        spec, merged_target, _ = self._resolve_target_and_spec(
            ref=ref, connection=connection, target=target
        )
        eda_short = normalize_eda_name(spec.eda) or spec.eda
        idem = idempotency_key if idempotency_key is not None else new_id("idem")

        if clean_mode in {"live", "live_patch"}:
            effective_mode = "live_patch" if clean_mode == "live_patch" else "live"
            policy = self.config.resolve(spec)
            payload: dict[str, Any] = {"code": code, "save_policy": policy["save_policy"]}
            if validate_code:
                payload["validate_code"] = validate_code
            if branch_name:
                payload["branch_name"] = branch_name
            if max_runtime_seconds is not None:
                payload["timeout_seconds"] = int(max_runtime_seconds)
            rpc_timeout = float(max_runtime_seconds or max(spec.timeout_seconds, 120.0))
            resp = self._send(
                spec,
                "eda.live_patch",
                target=merged_target,
                payload=payload,
                timeout_seconds=rpc_timeout,
                idempotency_key=idem,
            )
            patch_id = str(resp.data.get("patch_id") or "") or None
            job_id = str(resp.job_id or resp.data.get("job_id") or new_id("job"))
            self.jobs.record_job(
                job_id=job_id,
                connection_id=spec.connection_id,
                eda=eda_short,
                mode=effective_mode,
                status=resp.status,
                patch_id=patch_id,
                result=resp.data.get("result"),
                error=resp.error,
            )
            if patch_id:
                self.jobs.record_patch(
                    patch_id=patch_id,
                    job_id=job_id,
                    connection_id=spec.connection_id,
                    eda=eda_short,
                    rollback_mode=resp.data.get("rollback_mode"),
                    rollback_scope=resp.data.get("rollback_scope"),
                    rollback_warning=resp.data.get("rollback_warning"),
                    branch_name=resp.data.get("branch_name") or branch_name,
                    target=merged_target,
                )
            out: dict[str, Any] = {
                "ok": resp.ok,
                "status": resp.status,
                "mode": effective_mode,
                "job_id": job_id,
                "connection_id": spec.connection_id,
                "duration_ms": resp.duration_ms,
                **policy,
                **resp.data,
                **({"error": resp.error} if resp.error else {}),
            }
            self.events.publish("job.updated", out)
            return out

        # background (in-place on current workspace) or copy_solve (opt-in isolated copy)
        isolate_copy = clean_mode == "copy_solve"
        payload = {"code": code, "isolate_copy": isolate_copy}
        if executor_ref is not None:
            payload["executor_ref"] = executor_ref
        if validate_code:
            payload["validate_code"] = validate_code
        if max_runtime_seconds is not None:
            payload["max_runtime_seconds"] = int(max_runtime_seconds)
        if stall_timeout_seconds is not None:
            payload["stall_timeout_seconds"] = int(stall_timeout_seconds)
        resp = self._send(
            spec,
            "eda.copy_solve",
            target=merged_target,
            payload=payload,
            timeout_seconds=max(60.0, spec.timeout_seconds),
            idempotency_key=idem,
        )
        remote_job_id = str(resp.job_id or resp.data.get("job_id") or "") or None
        local_job_id = remote_job_id or new_id("job")
        patch_id = str(resp.data.get("patch_id") or "") or None
        self.jobs.record_job(
            job_id=local_job_id,
            connection_id=spec.connection_id,
            eda=eda_short,
            mode=clean_mode,
            status=resp.status,
            remote_job_id=remote_job_id,
            patch_id=patch_id,
            stage_dir=resp.data.get("stage_dir"),
            result=resp.data.get("result"),
            error=resp.error,
        )
        if patch_id:
            self.jobs.record_patch(
                patch_id=patch_id,
                job_id=local_job_id,
                connection_id=spec.connection_id,
                eda=eda_short,
                target=merged_target,
            )
        out = {
            "ok": resp.ok,
            "status": resp.status,
            "mode": clean_mode,
            "job_id": local_job_id,
            "remote_job_id": remote_job_id,
            "connection_id": spec.connection_id,
            "duration_ms": resp.duration_ms,
            **resp.data,
            **({"error": resp.error} if resp.error else {}),
        }
        self.events.publish("job.created", out)
        return out

    # ------------------------------------------------------------------
    # Job Lifecycle
    # ------------------------------------------------------------------

    def job(
        self,
        *,
        action: str,
        job_id: str | None = None,
        patch_id: str | None = None,
        ref: str | None = None,
        connection: str | None = None,
        timeout_seconds: int = 30,
    ) -> dict[str, Any]:
        act = str(action or "").strip().lower()
        if act not in {"status", "wait", "cancel", "rollback"}:
            raise ValueError(f"unsupported job action: {action!r}")

        if act == "rollback":
            return {
                "ok": False,
                "status": "failed",
                "error": {
                    "code": "unsupported_operation",
                    "message": "Generic in-place rollback is retired.",
                },
            }

        if not job_id or not str(job_id).strip():
            raise ValueError(f"job_id is required for job action={act!r}")
        jid = str(job_id).strip()
        indexed = self.jobs.get_job(jid)
        conn_id = connection or (indexed["connection_id"] if indexed else None)
        spec = self.registry.resolve(connection_id=conn_id)
        remote_jid = (indexed.get("remote_job_id") if indexed else None) or jid

        if act == "cancel":
            resp = self._send(
                spec,
                "job.cancel",
                payload={"job_id": remote_jid},
                timeout_seconds=min(30.0, float(timeout_seconds)),
            )
            cancelled = resp.data.get("status") == "cancelled"
            requested = bool(resp.data.get("cancellation_requested", False))
            new_status = str(
                resp.data.get("status")
                or (
                    "cancelled"
                    if cancelled
                    else "cancellation_requested"
                    if requested
                    else "unknown"
                )
            )
            if indexed is not None:
                updated = self.jobs.update_job(jid, status=new_status, error=resp.error)
                new_status = updated["status"]
                cancelled = new_status == "cancelled"
            out = {
                "ok": resp.ok,
                "job_id": jid,
                "connection_id": spec.connection_id,
                "status": new_status,
                "cancelled": cancelled,
                "cancellation_requested": requested,
                **({"error": resp.error} if resp.error else {}),
            }
            self.events.publish("job.updated", out)
            return out

        if act == "status":
            return self._poll_job_status(
                spec,
                local_job_id=jid,
                remote_job_id=remote_jid,
                indexed=indexed,
                timeout_seconds=min(30.0, float(timeout_seconds)),
            )

        # act == "wait"
        deadline = time.monotonic() + max(1.0, float(timeout_seconds))
        sleep_step = 0.2
        latest = self._poll_job_status(
            spec,
            local_job_id=jid,
            remote_job_id=remote_jid,
            indexed=indexed,
            timeout_seconds=min(30.0, float(timeout_seconds)),
        )
        while latest.get("status") not in TERMINAL_JOB_STATUSES:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                latest["timed_out"] = True
                break
            time.sleep(min(sleep_step, remaining))
            sleep_step = min(1.0, sleep_step * 1.5)
            indexed = self.jobs.get_job(jid)
            latest = self._poll_job_status(
                spec,
                local_job_id=jid,
                remote_job_id=remote_jid,
                indexed=indexed,
                timeout_seconds=min(30.0, max(5.0, remaining)),
            )
        return latest

    def _poll_job_status(
        self,
        spec: ConnectionSpec,
        *,
        local_job_id: str,
        remote_job_id: str,
        indexed: dict[str, Any] | None,
        timeout_seconds: float,
    ) -> dict[str, Any]:
        indexed = self.jobs.get_job(local_job_id) or indexed
        if indexed and indexed["status"] in TERMINAL_JOB_STATUSES:
            return {"ok": indexed["status"] != "failed", **indexed}
        prev_status = indexed.get("status") if indexed else None
        resp = self._send(
            spec,
            "job.status",
            payload={"job_id": remote_job_id},
            timeout_seconds=timeout_seconds,
        )
        data = dict(resp.data)
        status = str(data.get("status") or resp.status)
        if indexed is not None:
            updated = self.jobs.update_job(
                local_job_id,
                status=status,
                stage=data.get("stage"),
                percent=data.get("percent"),
                elapsed_seconds=data.get("elapsed_seconds"),
                progress=data.get("progress"),
                result=data.get("result"),
                error=data.get("error") or resp.error,
                artifacts=data.get("artifacts"),
            )
            if updated["status"] != status:
                return {"ok": updated["status"] != "failed", **updated}
        out: dict[str, Any] = {
            "ok": resp.ok,
            "job_id": local_job_id,
            "connection_id": spec.connection_id,
            "status": status,
            "progress": data.get("progress"),
            "percent": data.get("percent"),
            "stage": data.get("stage"),
            "elapsed_seconds": data.get("elapsed_seconds"),
            **({"result": data["result"]} if "result" in data else {}),
            **({"artifacts": data["artifacts"]} if data.get("artifacts") is not None else {}),
            **(
                {"error": data.get("error") or resp.error}
                if (data.get("error") or resp.error)
                else {}
            ),
        }
        if prev_status not in TERMINAL_JOB_STATUSES and status in TERMINAL_JOB_STATUSES:
            self.events.publish("job.completed", out)
        else:
            self.events.publish("job.updated", out)
        return out

    # ------------------------------------------------------------------
    # Opt-in Remote Clipboard Mirroring
    # ------------------------------------------------------------------

    def _mirror_error(self, connection_id: str, reason: str) -> None:
        if connection_id not in self._mirror_failed:
            self._mirror_failed.add(connection_id)
            logging.getLogger(__name__).warning(
                "Copy for AI mirror failed for %s (%s). Check the connection and copy again.",
                connection_id,
                reason,
            )
            self.events.publish(
                "clipboard.error", {"connection_id": connection_id, "reason": reason}
            )

    def mirror_remote_clipboard_once(
        self, *, include_local: bool = False, timeout_seconds: float = 4.0
    ) -> list[dict[str, Any]]:
        """Check SSH bridges on the fast lane for a newly captured context and mirror markdown."""
        specs = [spec for spec in self.registry.list() if include_local or spec.kind == "ssh"]
        active = {s.connection_id for s in specs}
        with self._clipboard_lock:
            removed = set(self._seen_latest_ids) - active
        for cid in removed:
            self.drop_transport(cid)
        old_link = self._last_mirrored
        if not specs:
            if old_link and expire_mirrored_clipboard(old_link):
                self._last_mirrored = ""
            return []

        mirrored: list[dict[str, Any]] = []
        with self._transport_lock:
            changed = any(
                spec.connection_id in self._transport_specs
                and self._transport_specs[spec.connection_id] != spec
                for spec in specs
            )
        failed = bool(removed or changed or self._expiry_pending)
        # A failed poll on any vendor may leave another vendor's reference on Windows.
        # Clear on transition, then let healthy vendors keep serving new selections.
        for spec in specs:
            try:
                resp = self._send(
                    spec,
                    "context.list",
                    payload={"limit": 1},
                    timeout_seconds=timeout_seconds,
                )
            except Exception:
                failed |= spec.connection_id not in self._mirror_failed
                self._mirror_error(spec.connection_id, "poll_failed")
                continue
            if not resp.ok:
                failed |= spec.connection_id not in self._mirror_failed
                self._mirror_error(spec.connection_id, "poll_failed")
                continue
            latest_id = str(resp.data.get("latest_id") or "").strip().lower()
            if not latest_id:
                contexts = resp.data.get("contexts") or []
                if contexts and isinstance(contexts[0], Mapping):
                    latest_id = str(contexts[0].get("id") or "").strip().lower()
            if not latest_id:
                # Seed empty baseline so the very first Copy for AI on a fresh remote host
                # is mirrored immediately instead of being skipped as `first_seen`.
                with self._clipboard_lock:
                    if self._seen_latest_ids.get(spec.connection_id):
                        failed = True
                    self._seen_latest_ids[spec.connection_id] = ""
                self._mirror_failed.discard(spec.connection_id)
                continue

            with self._clipboard_lock:
                first_seen = spec.connection_id not in self._seen_latest_ids
                prev = self._seen_latest_ids.get(spec.connection_id)
                if first_seen:
                    self._seen_latest_ids[spec.connection_id] = latest_id
            if first_seen or latest_id == prev:
                self._mirror_failed.discard(spec.connection_id)
                continue

            markdown = ""
            label = ""
            contexts = resp.data.get("contexts") or []
            if contexts and isinstance(contexts[0], Mapping):
                first = contexts[0]
                if str(first.get("id") or "").strip().lower() == latest_id:
                    markdown = str(first.get("markdown") or "").strip()
                    label = str(first.get("label") or "").strip()
                    if first.get("schema") == CONTEXT_REF_SCHEMA:
                        with contextlib.suppress(Exception):
                            validate_context_ref(first)
                            self.contexts.upsert(first, connection_id=spec.connection_id)
            if not markdown:
                try:
                    resolved = self.resolve_contexts([latest_id], connection=spec.connection_id)
                except Exception:
                    resolved = {"contexts": []}
                if resolved["contexts"]:
                    markdown = str(resolved["contexts"][0].get("markdown") or "").strip()
                    label = label or str(resolved["contexts"][0].get("label") or "").strip()
            if not markdown:
                failed = True
                self._mirror_error(spec.connection_id, "missing_context")
                continue
            copy_text = format_copy_link(latest_id, label) if label else markdown
            written = False
            if self._clipboard_writer is not None:
                with contextlib.suppress(Exception):
                    written = bool(self._clipboard_writer(copy_text))
            if self._clipboard_writer is None or written:
                self._mirror_failed.discard(spec.connection_id)
                if written:
                    self._last_mirrored = copy_text
                with self._clipboard_lock:
                    self._seen_latest_ids[spec.connection_id] = latest_id
            else:
                failed = True
                self._mirror_error(spec.connection_id, "write_failed")
            entry = {
                "connection_id": spec.connection_id,
                "id": latest_id,
                "uri": f"eda://c/{latest_id}",
                "markdown": markdown,
                "copy_link": copy_text,
                "clipboard_written": written,
            }
            mirrored.append(entry)
            self.events.publish("context.captured", entry)
        self._expiry_pending = False
        if not failed and old_link and old_link == self._last_mirrored:
            repair_mirrored_html(old_link)
        if failed and old_link and old_link == self._last_mirrored:
            if expire_mirrored_clipboard(old_link):
                self._last_mirrored = ""
            else:
                self._expiry_pending = True
        return mirrored
