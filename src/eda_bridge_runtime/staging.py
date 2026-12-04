"""Multi-group annotation staging queue, drift checking, and SSE event bus."""

from __future__ import annotations

import copy
import json
import os
import queue
import re
import tempfile
import threading
from collections import deque
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .protocol import utc_now

MAX_REF_HISTORY = 50
_REF_TOKEN_RE = re.compile(r"(?:\[@eda:|\b)(S\d+)\b", re.IGNORECASE)

_EDA_ALIASES = {
    "ads": "ads",
    "keysight-ads": "ads",
    "ansysem": "ansysem",
    "ansys": "ansysem",
    "ansys-electronics-desktop": "ansysem",
    "aedt": "ansysem",
    "hfss": "ansysem",
}

_CANONICAL_EDA_VENDOR = {
    "ads": "keysight-ads",
    "ansysem": "ansys-electronics-desktop",
}


def normalize_eda_short(value: str | None) -> str | None:
    if value is None:
        return None
    key = str(value).strip().lower()
    if not key:
        return None
    normalized = _EDA_ALIASES.get(key)
    if normalized is None:
        raise ValueError(f"unsupported eda identifier: {value!r}")
    return normalized


def eda_vendor_name(value: str | None) -> str | None:
    short = normalize_eda_short(value)
    return _CANONICAL_EDA_VENDOR[short] if short else None


def _default_label(index: int) -> str:
    return f"#{index + 1}"


def normalize_ref_token(raw: str) -> str:
    """Extract canonical uppercase selection ref ID (e.g. 'S1') from text or [@eda:S1 ...]."""
    text = str(raw or "").strip()
    m = _REF_TOKEN_RE.search(text)
    if m:
        return m.group(1).upper()
    return text.upper()


def _compact_cellview_for_handle(cellview: str, eda: str) -> str:
    cv = str(cellview or "").strip()
    if not cv:
        return str(eda or "eda").strip() or "eda"
    if cv.count(":") >= 2:
        _lib, cell, view = cv.split(":", 2)
        return f"{cell}:{view}" if cell or view else cv
    if ":" in cv:
        proj, _design = cv.split(":", 1)
        return proj or cv
    return cv


def format_selection_handle(record: Mapping[str, Any], *, include_note: bool = False) -> str:
    """Format an immutable, human-readable inline selection handle: [@eda:S1 Target/objs]."""
    ref_id = str(record.get("ref_id") or record.get("label") or "S1").strip()
    short_cv = _compact_cellview_for_handle(
        str(record.get("cellview") or ""), str(record.get("eda") or "")
    )
    sel = record.get("selection") or []
    sel_part = ""
    if isinstance(sel, Sequence) and not isinstance(sel, (str, bytes)):
        if len(sel) > 3:
            sel_part = f"{len(sel)}objs"
        elif len(sel) > 0:
            names = [
                str(
                    s.get("name")
                    or s.get("id")
                    or s.get("inst_name")
                    or s.get("path")
                    or s.get("type")
                    or ""
                ).strip()
                for s in sel
                if isinstance(s, Mapping)
            ]
            sel_part = ",".join(n for n in names if n)
    target = f"{short_cv}/{sel_part}" if sel_part else short_cv
    if len(target) > 56:
        target = target[:55] + "…"
    handle = f"[@eda:{ref_id} {target}]"
    if include_note:
        note = str(record.get("note") or "").strip()
        if note:
            return f"{handle} {note}"
    return handle


def format_batch_handles(
    groups: Sequence[Mapping[str, Any]], *, include_hint: bool = True
) -> str:
    """Format a multi-line clipboard block of immutable inline handles."""
    if not groups:
        return ""
    lines = [format_selection_handle(g, include_note=True) for g in groups]
    if include_hint:
        refs = [str(g.get("ref_id") or g.get("label") or "").strip() for g in groups]
        refs_csv = ", ".join(r for r in refs if r)
        lines.append(
            f"(Use eda.context(refs=[{refs_csv!r}]) to resolve exact paths, objects, and fingerprints.)"
            if "," not in refs_csv and refs_csv
            else f"(Use eda.context(refs={json.dumps([r for r in refs if r])}) to resolve exact paths, objects, and fingerprints.)"
        )
    return "\n".join(lines)


def _batch_id(seq: int) -> str:
    day = datetime.now(timezone.utc).strftime("%Y%m%d")
    return f"batch_{day}_{seq:03d}"


class EventBus:
    """Thread-safe in-process pub/sub with bounded replay for SSE clients."""

    def __init__(self, *, history_size: int = 128) -> None:
        self._lock = threading.RLock()
        self._seq = 0
        self._history: deque[dict[str, Any]] = deque(maxlen=history_size)
        self._subscribers: set[queue.Queue[dict[str, Any]]] = set()

    def publish(self, event_type: str, data: Mapping[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._seq += 1
            event = {
                "id": self._seq,
                "event": str(event_type),
                "timestamp": utc_now(),
                "data": copy.deepcopy(dict(data)),
            }
            self._history.append(event)
            dead: list[queue.Queue[dict[str, Any]]] = []
            for subscriber in list(self._subscribers):
                try:
                    subscriber.put_nowait(event)
                except queue.Full:
                    # Drop oldest item so a slow client never stalls Runtime.
                    try:
                        subscriber.get_nowait()
                        subscriber.put_nowait(event)
                    except Exception:
                        dead.append(subscriber)
            for subscriber in dead:
                self._subscribers.discard(subscriber)
            return copy.deepcopy(event)

    def subscribe(self, *, last_event_id: int | None = None) -> queue.Queue[dict[str, Any]]:
        sub: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=256)
        with self._lock:
            if last_event_id is not None:
                for event in self._history:
                    if int(event["id"]) > last_event_id:
                        try:
                            sub.put_nowait(copy.deepcopy(event))
                        except queue.Full:
                            break
            self._subscribers.add(sub)
        return sub

    def unsubscribe(self, subscriber: queue.Queue[dict[str, Any]]) -> None:
        with self._lock:
            self._subscribers.discard(subscriber)

    def recent(self, limit: int = 32) -> list[dict[str, Any]]:
        with self._lock:
            items = list(self._history)[-max(1, limit) :]
            return copy.deepcopy(items)


def _normalize_selection(raw: Any) -> list[dict[str, Any]]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError("selection must be a list of objects")
    items: list[dict[str, Any]] = []
    for entry in raw[:200]:
        if not isinstance(entry, Mapping):
            raise ValueError("each selection item must be an object")
        items.append(copy.deepcopy(dict(entry)))
    return items


def _normalize_bbox(raw: Any) -> list[float] | None:
    if raw is None:
        return None
    if (
        not isinstance(raw, (list, tuple))
        or len(raw) != 4
        or any(not isinstance(v, (int, float)) or isinstance(v, bool) for v in raw)
    ):
        raise ValueError("bbox_uu must be a 4-number array [x1, y1, x2, y2]")
    return [float(v) for v in raw]


class StagingStore:
    """Thread-safe multi-group annotation staging queue with optional JSON persistence."""

    def __init__(
        self,
        path: str | Path | None = None,
        *,
        event_bus: EventBus | None = None,
    ) -> None:
        self.path = Path(path) if path is not None else None
        self.events = event_bus or EventBus()
        self._lock = threading.RLock()
        self._batch_seq = 1
        self._group_seq = 0
        self._ref_seq = 0
        self._ref_history: list[dict[str, Any]] = []
        self._dismissed_origins: set[tuple[str, str]] = set()
        self._initialized_connections: set[str] = set()
        self._seen_copy_stamps: dict[str, str] = {}
        self._last_file_sig: tuple[int, int] | None = None
        self._batch = self._fresh_batch()
        self._load()

    def _fresh_batch(self) -> dict[str, Any]:
        now = utc_now()
        return {
            "batch_id": _batch_id(self._batch_seq),
            "state": "collecting",
            "global_note": "",
            "groups": [],
            "created_at": now,
            "updated_at": now,
            "dispatched_at": None,
        }

    def _load(self) -> None:
        if self.path is None or not self.path.is_file():
            self._last_file_sig = None
            return
        try:
            st = self.path.stat()
            sig = (int(st.st_mtime_ns), int(st.st_size))
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(data, dict) or not isinstance(data.get("batch"), dict):
            return
        self._last_file_sig = sig
        self._batch_seq = max(1, int(data.get("batch_seq", 1)))
        self._group_seq = max(0, int(data.get("group_seq", 0)))
        self._ref_seq = max(0, int(data.get("ref_seq", 0)))
        self._dismissed_origins = {
            (str(pair[0]), str(pair[1]))
            for pair in data.get("dismissed_origins", [])
            if isinstance(pair, list) and len(pair) == 2
        }
        raw_hist = data.get("ref_history")
        if isinstance(raw_hist, list):
            self._ref_history = [
                copy.deepcopy(item) for item in raw_hist if isinstance(item, dict)
            ][-MAX_REF_HISTORY:]
        self._batch = copy.deepcopy(data["batch"])
        for grp in self._batch.get("groups") or []:
            if isinstance(grp, dict) and not grp.get("ref_id"):
                self._ref_seq += 1
                grp["ref_id"] = f"S{self._ref_seq}"
                grp["handle"] = format_selection_handle(grp)
                self._record_ref_history_locked(grp)

    def _save(self) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema_version": 1,
            "batch_seq": self._batch_seq,
            "group_seq": self._group_seq,
            "ref_seq": self._ref_seq,
            "ref_history": self._ref_history[-MAX_REF_HISTORY:],
            "dismissed_origins": sorted([list(p) for p in self._dismissed_origins])[-500:],
            "batch": self._batch,
        }
        fd, tmp = tempfile.mkstemp(prefix="staging-", suffix=".json", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(payload, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
            os.replace(tmp, self.path)
            try:
                st = self.path.stat()
                self._last_file_sig = (int(st.st_mtime_ns), int(st.st_size))
            except OSError:
                pass
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)

    def _reload_if_changed_locked(self) -> None:
        if self.path is None:
            return
        try:
            st = self.path.stat()
            sig: tuple[int, int] | None = (int(st.st_mtime_ns), int(st.st_size))
        except OSError:
            sig = None
        if sig is not None and sig != self._last_file_sig:
            self._load()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            self._reload_if_changed_locked()
            return copy.deepcopy(self._batch)

    def dismissed_origin_ids(self, connection_id: str) -> list[str]:
        with self._lock:
            self._reload_if_changed_locked()
            return sorted(
                origin_id
                for cid, origin_id in self._dismissed_origins
                if cid == connection_id
            )

    def _renumber_labels_locked(self) -> None:
        for idx, item in enumerate(self._batch["groups"]):
            item["label"] = _default_label(idx)

    def _record_ref_history_locked(self, record: Mapping[str, Any]) -> None:
        ref_id = str(record.get("ref_id") or "").strip()
        if not ref_id:
            return
        entry = copy.deepcopy(dict(record))
        self._ref_history = [item for item in self._ref_history if item.get("ref_id") != ref_id]
        self._ref_history.append(entry)
        if len(self._ref_history) > MAX_REF_HISTORY:
            self._ref_history = self._ref_history[-MAX_REF_HISTORY:]

    def resolve_refs(self, refs: Iterable[str]) -> list[dict[str, Any]]:
        """Resolve canonical selection handles (e.g. 'S1', '[@eda:S1 ...]') from queue or ring history."""
        with self._lock:
            self._reload_if_changed_locked()
            active_by_ref = {
                str(item.get("ref_id") or "").upper(): item
                for item in self._batch.get("groups") or []
                if item.get("ref_id")
            }
            history_by_ref = {
                str(item.get("ref_id") or "").upper(): item
                for item in self._ref_history
                if item.get("ref_id")
            }
            out: list[dict[str, Any]] = []
            seen: set[str] = set()
            for raw in refs:
                ref_id = normalize_ref_token(str(raw))
                if not ref_id or ref_id in seen:
                    continue
                seen.add(ref_id)
                if ref_id in active_by_ref:
                    item = copy.deepcopy(active_by_ref[ref_id])
                    item["active"] = True
                    out.append(item)
                elif ref_id in history_by_ref:
                    item = copy.deepcopy(history_by_ref[ref_id])
                    item["active"] = False
                    out.append(item)
            return out

    def recent_refs(self, limit: int = 20) -> list[dict[str, Any]]:
        """Return compact summaries of recent selection handles (newest first)."""
        with self._lock:
            self._reload_if_changed_locked()
            active_refs = {
                str(item.get("ref_id") or "").upper()
                for item in self._batch.get("groups") or []
                if item.get("ref_id")
            }
            items = list(reversed(self._ref_history[-max(1, min(int(limit), MAX_REF_HISTORY)) :]))
            return [
                {
                    "ref_id": item.get("ref_id"),
                    "handle": item.get("handle") or format_selection_handle(item),
                    "eda": item.get("eda"),
                    "cellview": item.get("cellview"),
                    "note": item.get("note") or "",
                    "active": str(item.get("ref_id") or "").upper() in active_refs,
                }
                for item in items
            ]

    def _upsert_group_locked(self, data: Mapping[str, Any]) -> dict[str, Any]:
        eda = normalize_eda_short(str(data.get("eda") or "ads"))
        workspace = str(data.get("workspace") or "").strip()
        cellview = str(data.get("cellview") or "").strip()
        fingerprint = str(data.get("cellview_fingerprint") or "").strip()
        note = str(data.get("note") or "").strip()
        connection_id = str(data.get("connection_id") or "").strip() or None
        origin_group_id = str(data.get("origin_group_id") or "").strip() or None
        selection = _normalize_selection(data.get("selection"))
        bbox_uu = _normalize_bbox(data.get("bbox_uu"))
        context_token = str(data.get("context_token") or "").strip() or None

        if self._batch.get("state") == "consumed":
            self._batch_seq += 1
            self._group_seq = 0
            self._batch = self._fresh_batch()

        groups: list[dict[str, Any]] = self._batch["groups"]
        requested_id = str(data.get("group_id") or "").strip()
        existing_index = None
        if requested_id:
            for idx, item in enumerate(groups):
                if item.get("group_id") == requested_id:
                    existing_index = idx
                    break
        if existing_index is None and origin_group_id:
            for idx, item in enumerate(groups):
                if (
                    item.get("origin_group_id") == origin_group_id
                    and item.get("connection_id") == connection_id
                ):
                    existing_index = idx
                    break

        now = utc_now()
        if existing_index is not None:
            prior = groups[existing_index]
            group_id = prior["group_id"]
            ref_id = str(prior.get("ref_id") or "").strip()
            if not ref_id:
                self._ref_seq += 1
                ref_id = f"S{self._ref_seq}"
            label = str(
                data.get("label") or prior.get("label") or _default_label(existing_index)
            )
            created_at = prior.get("created_at") or now
        else:
            self._group_seq += 1
            self._ref_seq += 1
            group_id = requested_id or f"G{self._group_seq}"
            ref_id = f"S{self._ref_seq}"
            label = str(data.get("label") or _default_label(len(groups)))
            created_at = now

        record: dict[str, Any] = {
            "group_id": group_id,
            "ref_id": ref_id,
            "label": label,
            "eda": eda,
            "connection_id": connection_id,
            "workspace": workspace,
            "cellview": cellview,
            "cellview_fingerprint": fingerprint,
            "selection": selection,
            "bbox_uu": bbox_uu,
            "note": note,
            "created_at": created_at,
            "updated_at": now,
        }
        record["handle"] = format_selection_handle(record)
        if origin_group_id:
            record["origin_group_id"] = origin_group_id
        if data.get("origin_updated_at"):
            record["origin_updated_at"] = str(data.get("origin_updated_at"))
        if context_token:
            record["context_token"] = context_token

        if existing_index is not None:
            groups[existing_index] = record
        else:
            groups.append(record)

        self._renumber_labels_locked()
        self._record_ref_history_locked(record)
        if data.get("global_note") is not None:
            self._batch["global_note"] = str(data.get("global_note") or "").strip()
        if self._batch["state"] == "dispatched":
            # New edits reopen the batch for dispatch unless explicitly dispatched again.
            self._batch["state"] = "collecting"
            self._batch["dispatched_at"] = None
        self._batch["updated_at"] = now
        return record

    def upsert_group(self, data: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(data, Mapping):
            raise ValueError("group payload must be an object")
        copy_intent = str(data.get("copy_intent") or "").strip().lower()
        clipboard_text: str | None = None
        with self._lock:
            self._reload_if_changed_locked()
            record = self._upsert_group_locked(data)
            if copy_intent == "single":
                clipboard_text = format_selection_handle(
                    record, include_note=bool(record.get("note"))
                )
            elif copy_intent == "batch" and self._batch["groups"]:
                clipboard_text = format_batch_handles(self._batch["groups"], include_hint=True)
            self._save()
            snapshot = copy.deepcopy(self._batch)

        self.events.publish(
            "staging.updated",
            {"action": "upsert_group", "group_id": record["group_id"], "batch": snapshot},
        )
        out: dict[str, Any] = {"group": copy.deepcopy(record), "batch": snapshot}
        if clipboard_text:
            out["clipboard_text"] = clipboard_text
            out["copy_intent"] = copy_intent
        return out

    def set_global_note(self, note: str) -> dict[str, Any]:
        with self._lock:
            self._reload_if_changed_locked()
            self._batch["global_note"] = str(note or "").strip()
            self._batch["updated_at"] = utc_now()
            self._save()
            snapshot = copy.deepcopy(self._batch)
        self.events.publish("staging.updated", {"action": "global_note", "batch": snapshot})
        return snapshot

    def _delete_group_locked(self, group_id: str) -> bool:
        remaining: list[dict[str, Any]] = []
        removed = False
        for item in self._batch["groups"]:
            if item.get("group_id") == group_id:
                removed = True
                if item.get("connection_id") and item.get("origin_group_id"):
                    self._dismissed_origins.add(
                        (str(item["connection_id"]), str(item["origin_group_id"]))
                    )
            else:
                remaining.append(item)
        if removed:
            self._batch["groups"] = remaining
            self._renumber_labels_locked()
            self._batch["updated_at"] = utc_now()
        return removed

    def delete_group(self, group_id: str) -> tuple[bool, dict[str, Any]]:
        with self._lock:
            self._reload_if_changed_locked()
            removed = self._delete_group_locked(group_id)
            if removed:
                self._save()
            snapshot = copy.deepcopy(self._batch)
        if removed:
            self.events.publish(
                "staging.updated",
                {"action": "delete_group", "group_id": group_id, "batch": snapshot},
            )
        return removed, snapshot

    def clear(self) -> dict[str, Any]:
        with self._lock:
            self._reload_if_changed_locked()
            for item in self._batch["groups"]:
                if item.get("connection_id") and item.get("origin_group_id"):
                    self._dismissed_origins.add(
                        (str(item["connection_id"]), str(item["origin_group_id"]))
                    )
            self._batch_seq += 1
            self._group_seq = 0
            self._batch = self._fresh_batch()
            self._save()
            snapshot = copy.deepcopy(self._batch)
        self.events.publish("staging.updated", {"action": "clear", "batch": snapshot})
        return snapshot

    def dispatch(self, *, global_note: str | None = None) -> dict[str, Any]:
        with self._lock:
            self._reload_if_changed_locked()
            if not self._batch["groups"]:
                raise ValueError("cannot dispatch an empty staging batch")
            if global_note is not None:
                self._batch["global_note"] = str(global_note).strip()
            now = utc_now()
            self._batch["state"] = "dispatched"
            self._batch["dispatched_at"] = now
            self._batch["updated_at"] = now
            self._save()
            snapshot = copy.deepcopy(self._batch)
        self.events.publish("staging.dispatched", {"batch": snapshot})
        return snapshot

    def mark_consumed(self, batch_id: str | None = None) -> dict[str, Any]:
        with self._lock:
            self._reload_if_changed_locked()
            if batch_id and self._batch.get("batch_id") != batch_id:
                return copy.deepcopy(self._batch)
            for item in self._batch["groups"]:
                if item.get("connection_id") and item.get("origin_group_id"):
                    self._dismissed_origins.add(
                        (str(item["connection_id"]), str(item["origin_group_id"]))
                    )
            self._batch_seq += 1
            self._group_seq = 0
            self._batch = self._fresh_batch()
            self._save()
            snapshot = copy.deepcopy(self._batch)
        self.events.publish("staging.updated", {"action": "consumed", "batch": snapshot})
        return snapshot

    def consume_groups(self, group_ids: Iterable[str]) -> tuple[list[str], dict[str, Any]]:
        """Atomically consume specific group IDs without disturbing unrelated EDA groups."""
        want = {str(gid) for gid in group_ids if gid}
        if not want:
            return [], self.snapshot()
        removed_ids: list[str] = []
        with self._lock:
            self._reload_if_changed_locked()
            kept: list[dict[str, Any]] = []
            for item in self._batch["groups"]:
                gid = str(item.get("group_id") or "")
                if gid in want:
                    removed_ids.append(gid)
                    if item.get("connection_id") and item.get("origin_group_id"):
                        self._dismissed_origins.add(
                            (str(item["connection_id"]), str(item["origin_group_id"]))
                        )
                else:
                    kept.append(item)
            if not removed_ids:
                return [], copy.deepcopy(self._batch)
            if not kept:
                self._batch_seq += 1
                self._group_seq = 0
                self._batch = self._fresh_batch()
            else:
                self._batch["groups"] = kept
                self._renumber_labels_locked()
                self._batch["updated_at"] = utc_now()
            self._save()
            snapshot = copy.deepcopy(self._batch)
        self.events.publish(
            "staging.updated",
            {"action": "consume_groups", "consumed_group_ids": removed_ids, "batch": snapshot},
        )
        return removed_ids, snapshot

    def merge_remote_batch(
        self,
        *,
        connection_id: str,
        eda: str,
        remote_batch: Mapping[str, Any],
    ) -> dict[str, Any]:
        """Atomically synchronize groups staged on a remote EDA host into the local queue."""
        remote_groups = remote_batch.get("groups") or []
        if not isinstance(remote_groups, list):
            return {"changed": False, "dispatched": False, "batch": self.snapshot()}

        changed = False
        dispatched = False
        clipboard_text: str | None = None
        copy_intent_out: str | None = None
        snapshot: dict[str, Any]
        with self._lock:
            self._reload_if_changed_locked()
            first_sync = connection_id not in self._initialized_connections
            self._initialized_connections.add(connection_id)
            existing_by_origin = {
                item.get("origin_group_id"): item
                for item in self._batch["groups"]
                if item.get("connection_id") == connection_id and item.get("origin_group_id")
            }
            seen_remote_origins: set[str] = set()
            last_touched_group: dict[str, Any] | None = None
            for raw in remote_groups:
                if not isinstance(raw, Mapping):
                    continue
                origin_id = str(raw.get("group_id") or raw.get("origin_group_id") or "").strip()
                if not origin_id:
                    continue
                seen_remote_origins.add(origin_id)
                if (connection_id, origin_id) in self._dismissed_origins:
                    continue
                sel_len = len(raw.get("selection") or [])
                remote_stamp = str(
                    raw.get("updated_at")
                    or raw.get("created_at")
                    or f"{raw.get('label', '')}|{raw.get('note', '')}|{sel_len}"
                )
                prior = existing_by_origin.get(origin_id)
                if prior is not None and (
                    prior.get("origin_updated_at") == remote_stamp
                    or (
                        prior.get("note") == str(raw.get("note") or "").strip()
                        and prior.get("cellview") == str(raw.get("cellview") or "").strip()
                        and len(prior.get("selection") or []) == len(raw.get("selection") or [])
                    )
                ):
                    continue
                payload = {
                    **dict(raw),
                    "eda": normalize_eda_short(str(raw.get("eda") or eda)),
                    "connection_id": connection_id,
                    "origin_group_id": origin_id,
                    "origin_updated_at": remote_stamp,
                }
                payload.pop("group_id", None)
                payload.pop("label", None)
                payload.pop("ref_id", None)
                payload.pop("handle", None)
                if prior is not None:
                    payload["group_id"] = prior["group_id"]
                last_touched_group = self._upsert_group_locked(payload)
                changed = True

            # Bidirectional delete: remove local items whose remote origin was deleted/cleared
            stale_ids = [
                item["group_id"]
                for item in list(self._batch["groups"])
                if item.get("connection_id") == connection_id
                and item.get("origin_group_id")
                and item.get("origin_group_id") not in seen_remote_origins
            ]
            for gid in stale_ids:
                if self._delete_group_locked(gid):
                    changed = True

            # Release dismissed origins that no longer exist remotely.
            prev_dismissed = len(self._dismissed_origins)
            self._dismissed_origins = {
                pair
                for pair in self._dismissed_origins
                if pair[0] != connection_id or pair[1] in seen_remote_origins
            }
            dismissed_changed = len(self._dismissed_origins) != prev_dismissed

            remote_note = str(remote_batch.get("global_note") or "").strip()
            if remote_note and remote_note != self._batch.get("global_note"):
                self._batch["global_note"] = remote_note
                self._batch["updated_at"] = utc_now()
                changed = True

            should_dispatch = (
                str(remote_batch.get("state") or "") == "dispatched"
                and self._batch["groups"]
                and self._batch.get("state") != "dispatched"
            )
            if should_dispatch:
                now = utc_now()
                self._batch["state"] = "dispatched"
                self._batch["dispatched_at"] = now
                self._batch["updated_at"] = now
                dispatched = True

            # Explicit copy-intent tracking (never hijacks host clipboard on startup)
            copy_stamp = str(
                remote_batch.get("copy_requested_at") or remote_batch.get("copy_seq") or ""
            ).strip()
            copy_intent = str(remote_batch.get("copy_intent") or "").strip().lower()
            if first_sync:
                if copy_stamp:
                    self._seen_copy_stamps[connection_id] = copy_stamp
            elif copy_stamp and copy_stamp != self._seen_copy_stamps.get(connection_id):
                self._seen_copy_stamps[connection_id] = copy_stamp
                if copy_intent == "single":
                    conn_groups = [
                        g for g in self._batch["groups"] if g.get("connection_id") == connection_id
                    ]
                    target_grp = last_touched_group or (conn_groups[-1] if conn_groups else None)
                    if target_grp is not None:
                        clipboard_text = format_selection_handle(
                            target_grp, include_note=bool(target_grp.get("note"))
                        )
                        copy_intent_out = "single"
                elif copy_intent == "batch" and self._batch["groups"]:
                    clipboard_text = format_batch_handles(self._batch["groups"], include_hint=True)
                    copy_intent_out = "batch"

            if changed or dispatched or dismissed_changed:
                self._renumber_labels_locked()
                self._save()
            snapshot = copy.deepcopy(self._batch)

        if dispatched:
            self.events.publish("staging.dispatched", {"batch": snapshot})
        elif changed:
            self.events.publish("staging.updated", {"action": "sync_remote", "batch": snapshot})
        out: dict[str, Any] = {"changed": changed, "dispatched": dispatched, "batch": snapshot}
        if clipboard_text:
            out["clipboard_text"] = clipboard_text
            out["copy_intent"] = copy_intent_out
        return out

    def check_drift(
        self,
        live_fingerprints: Mapping[tuple[str, str], str],
        *,
        connection_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Return drift warnings where a staged group's fingerprint no longer matches live state."""
        warnings: list[dict[str, Any]] = []
        batch = self.snapshot()
        for group in batch.get("groups", []):
            if connection_id and group.get("connection_id") not in {None, connection_id}:
                continue
            expected = str(group.get("cellview_fingerprint") or "").strip()
            if not expected:
                continue
            key = (str(group.get("workspace") or ""), str(group.get("cellview") or ""))
            current = live_fingerprints.get(key)
            if current is None and key[1]:
                # Fallback match by cellview alone when workspace path formatting differs.
                current = next(
                    (fp for (ws, cv), fp in live_fingerprints.items() if cv == key[1]),
                    None,
                )
            if current is None:
                continue
            if current != expected:
                warnings.append(
                    {
                        "group_id": group.get("group_id"),
                        "label": group.get("label"),
                        "workspace": key[0],
                        "cellview": key[1],
                        "reason": "cellview_fingerprint_changed",
                        "expected_fingerprint": expected,
                        "current_fingerprint": current,
                    }
                )
        return warnings
