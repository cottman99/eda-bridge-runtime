"""Persistent local tracking for vNext jobs (live_patch and copy_solve)."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .protocol import utc_now

VALID_ROLLBACK_MODES = frozenset(
    {"transaction", "aedt_undo", "delete_branch", "inverse", "revert_unsaved", "none"}
)


class VNextJobStore:
    """SQLite store mapping vNext job_ids to remote connections, rollback state, and evidence."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, timeout=30, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS vnext_jobs (
                job_id TEXT PRIMARY KEY,
                idempotency_key TEXT UNIQUE,
                connection_id TEXT NOT NULL,
                eda TEXT NOT NULL,
                mode TEXT NOT NULL,
                summary TEXT NOT NULL,
                state TEXT NOT NULL,
                rollback_mode TEXT NOT NULL,
                rollback_ready INTEGER NOT NULL DEFAULT 0,
                accepted INTEGER NOT NULL DEFAULT 0,
                rolled_back INTEGER NOT NULL DEFAULT 0,
                remote_job_id TEXT,
                remote_patch_id TEXT,
                batch_id TEXT,
                payload_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def find_by_idempotency_key(self, key: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM vnext_jobs WHERE idempotency_key = ?", (key,)
            ).fetchone()
            return self._row_to_dict(row) if row is not None else None

    def create(
        self,
        *,
        idempotency_key: str,
        connection_id: str,
        eda: str,
        mode: str,
        summary: str,
        state: str = "running",
        rollback_mode: str = "none",
        rollback_ready: bool = False,
        remote_job_id: str | None = None,
        remote_patch_id: str | None = None,
        batch_id: str | None = None,
        payload: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        if rollback_mode not in VALID_ROLLBACK_MODES:
            rollback_mode = "none"
        job_id = f"vj_{uuid.uuid4().hex[:16]}"
        now = utc_now()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO vnext_jobs (
                    job_id, idempotency_key, connection_id, eda, mode, summary, state,
                    rollback_mode, rollback_ready, accepted, rolled_back,
                    remote_job_id, remote_patch_id, batch_id, payload_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job_id,
                    idempotency_key,
                    connection_id,
                    eda,
                    mode,
                    summary,
                    state,
                    rollback_mode,
                    1 if rollback_ready else 0,
                    remote_job_id,
                    remote_patch_id,
                    batch_id,
                    json.dumps(dict(payload or {}), ensure_ascii=False, sort_keys=True),
                    now,
                    now,
                ),
            )
            self._conn.commit()
            return self.get(job_id)

    def update(
        self,
        job_id: str,
        *,
        state: str | None = None,
        rollback_mode: str | None = None,
        rollback_ready: bool | None = None,
        accepted: bool | None = None,
        rolled_back: bool | None = None,
        remote_job_id: str | None = None,
        remote_patch_id: str | None = None,
        payload_updates: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            current = self.get(job_id)
            merged_payload = dict(current["payload"])
            if payload_updates:
                merged_payload.update(payload_updates)
            next_rollback_mode = (
                rollback_mode if rollback_mode is not None else current["rollback_mode"]
            )
            if next_rollback_mode not in VALID_ROLLBACK_MODES:
                next_rollback_mode = "none"
            now = utc_now()
            self._conn.execute(
                """
                UPDATE vnext_jobs
                SET state = ?,
                    rollback_mode = ?,
                    rollback_ready = ?,
                    accepted = ?,
                    rolled_back = ?,
                    remote_job_id = ?,
                    remote_patch_id = ?,
                    payload_json = ?,
                    updated_at = ?
                WHERE job_id = ?
                """,
                (
                    state if state is not None else current["state"],
                    next_rollback_mode,
                    1
                    if (rollback_ready if rollback_ready is not None else current["rollback_ready"])
                    else 0,
                    1 if (accepted if accepted is not None else current["accepted"]) else 0,
                    1
                    if (rolled_back if rolled_back is not None else current["rolled_back"])
                    else 0,
                    remote_job_id if remote_job_id is not None else current["remote_job_id"],
                    remote_patch_id if remote_patch_id is not None else current["remote_patch_id"],
                    json.dumps(merged_payload, ensure_ascii=False, sort_keys=True),
                    now,
                    job_id,
                ),
            )
            self._conn.commit()
            return self.get(job_id)

    def get(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM vnext_jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
            if row is None:
                raise KeyError(f"unknown job_id: {job_id}")
            return self._row_to_dict(row)

    def list_recent(self, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM vnext_jobs ORDER BY updated_at DESC LIMIT ?",
                (max(1, min(limit, 200)),),
            ).fetchall()
            return [self._row_to_dict(row) for row in rows]

    def list_active(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM vnext_jobs
                WHERE state IN ('queued', 'running', 'accepted')
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                (max(1, min(limit, 200)),),
            ).fetchall()
            return [self._row_to_dict(row) for row in rows]

    def supersede_open_in_place_patches(
        self,
        *,
        connection_id: str,
        cellview: str | None,
        new_job_id: str,
        rollback_mode: str = "",
    ) -> list[dict[str, Any]]:
        """Auto-accept older unaccepted patches on the same cellview (LIFO in-place or same branch)."""
        in_place_modes = {"revert_unsaved", "aedt_undo", "transaction"}
        target_modes = (
            {"delete_branch"}
            if rollback_mode == "delete_branch"
            else in_place_modes
        )
        superseded: list[dict[str, Any]] = []
        target_cv = str(cellview or "").strip() or None
        if rollback_mode == "delete_branch" and target_cv is None:
            return superseded
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM vnext_jobs
                WHERE connection_id = ?
                  AND job_id != ?
                  AND mode = 'live_patch'
                  AND state = 'passed'
                  AND accepted = 0
                  AND rolled_back = 0
                ORDER BY updated_at DESC
                LIMIT 50
                """,
                (connection_id, new_job_id),
            ).fetchall()
            for row in rows:
                rec = self._row_to_dict(row)
                if rec["rollback_mode"] not in target_modes:
                    continue
                rec_cv = str((rec.get("payload") or {}).get("cellview") or "").strip() or None
                if rollback_mode == "delete_branch":
                    if rec_cv != target_cv:
                        continue
                elif target_cv is not None and rec_cv is not None and rec_cv != target_cv:
                    continue
                upd = self.update(
                    rec["job_id"],
                    accepted=True,
                    rollback_ready=False,
                    payload_updates={"superseded_by": new_job_id},
                )
                superseded.append(upd)
        return superseded

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        payload = json.loads(row["payload_json"]) if row["payload_json"] else {}
        return {
            "job_id": row["job_id"],
            "idempotency_key": row["idempotency_key"],
            "connection_id": row["connection_id"],
            "eda": row["eda"],
            "mode": row["mode"],
            "summary": row["summary"],
            "state": row["state"],
            "rollback_mode": row["rollback_mode"],
            "rollback_ready": bool(row["rollback_ready"]),
            "accepted": bool(row["accepted"]),
            "rolled_back": bool(row["rolled_back"]),
            "remote_job_id": row["remote_job_id"],
            "remote_patch_id": row["remote_patch_id"],
            "batch_id": row["batch_id"],
            "payload": payload,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
