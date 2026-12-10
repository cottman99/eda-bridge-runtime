"""Durable worker job state independent of a client connection."""

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from .errors import ExecutionError
from .lease import LeaseStore
from .ledger import ExecutionLedger
from .protocol import RequestEnvelope, utc_now
from .redaction import redact
from .resources import runtime_home

_TRANSITIONS = {
    "queued": {"running", "cancelled", "orphaned"},
    "running": {"completed", "passed", "failed", "cancelled", "orphaned", "uncertain"},
    "uncertain": {"completed", "passed", "failed"},
    "orphaned": {"failed", "cancelled"},
    "completed": set(),
    "passed": set(),
    "failed": set(),
    "cancelled": set(),
}


class JobStore:
    def __init__(self, path: str | Path, *, resource_path: str | Path | None = None):
        self.path = Path(path)
        self.resource_path = (
            Path(resource_path)
            if resource_path is not None
            else runtime_home() / "resources.sqlite3"
        )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.path, timeout=30)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS jobs (
                job_id TEXT PRIMARY KEY, request_id TEXT NOT NULL UNIQUE,
                idempotency_key TEXT UNIQUE, state TEXT NOT NULL, request_json TEXT NOT NULL,
                result_json TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                worker_pid INTEGER, latest_progress_json TEXT, last_cursor INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS job_events (
                cursor INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT NOT NULL,
                timestamp TEXT NOT NULL, state TEXT NOT NULL, detail_json TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_job_events_job_cursor ON job_events(job_id, cursor);
            CREATE TABLE IF NOT EXISTS job_cancellations (
                job_id TEXT PRIMARY KEY, purpose TEXT NOT NULL, requested_at TEXT NOT NULL
            );
            """
        )
        self.connection.execute("BEGIN IMMEDIATE")
        try:
            columns = {row["name"] for row in self.connection.execute("PRAGMA table_info(jobs)")}
            for name, definition in (
                ("worker_pid", "INTEGER"),
                ("latest_progress_json", "TEXT"),
                ("last_cursor", "INTEGER DEFAULT 0"),
            ):
                if name not in columns:
                    self.connection.execute(f"ALTER TABLE jobs ADD COLUMN {name} {definition}")
            self.connection.commit()
        except BaseException:
            self.connection.rollback()
            raise

    def submit(self, request: RequestEnvelope) -> dict[str, Any]:
        request.require_idempotency()
        job_id = f"job_{uuid.uuid4().hex[:12]}"
        now = utc_now()
        self.connection.execute("BEGIN IMMEDIATE")
        try:
            if request.idempotency_key:
                existing = self.connection.execute(
                    "SELECT * FROM jobs WHERE idempotency_key = ?", (request.idempotency_key,)
                ).fetchone()
                if existing:
                    original = RequestEnvelope.from_dict(json.loads(existing["request_json"]))
                    if ExecutionLedger.request_fingerprint(
                        original
                    ) != ExecutionLedger.request_fingerprint(request):
                        raise ExecutionError(
                            "idempotency_conflict",
                            "Idempotency key belongs to a different request",
                            phase="admission",
                        )
                    self.connection.commit()
                    return self._job(existing)
            self.connection.execute(
                "INSERT INTO jobs (job_id, request_id, idempotency_key, state, request_json, "
                "result_json, created_at, updated_at) VALUES (?, ?, ?, 'queued', ?, NULL, ?, ?)",
                (
                    job_id,
                    request.request_id,
                    request.idempotency_key,
                    json.dumps(request.to_dict(), sort_keys=True),
                    now,
                    now,
                ),
            )
            self._event(job_id, "queued", {"request_id": request.request_id})
            self.connection.commit()
        except BaseException:
            self.connection.rollback()
            raise
        return self.get(job_id)

    def transition(
        self, job_id: str, state: str, detail: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        self.connection.execute("BEGIN IMMEDIATE")
        with self.connection:
            row = self.connection.execute(
                "SELECT * FROM jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
            if row is None:
                raise KeyError(job_id)
            current = str(row["state"])
            if state not in _TRANSITIONS[current]:
                raise ValueError(f"invalid job transition: {current} -> {state}")
            now = utc_now()
            result_json = (
                json.dumps(redact(detail), sort_keys=True)
                if state in {"completed", "passed", "failed", "uncertain", "cancelled"}
                else None
            )
            self.connection.execute(
                """UPDATE jobs
                SET state = ?, result_json = COALESCE(?, result_json), updated_at = ?
                WHERE job_id = ?""",
                (state, result_json, now, job_id),
            )
            self._event(job_id, state, detail or {})
        return self.get(job_id)

    def _event(self, job_id: str, state: str, detail: dict[str, Any]) -> dict[str, Any]:
        timestamp = utc_now()
        detail = redact(detail)
        cursor = self.connection.execute(
            "INSERT INTO job_events (job_id, timestamp, state, detail_json) VALUES (?, ?, ?, ?)",
            (job_id, timestamp, state, json.dumps(detail, sort_keys=True)),
        )
        self.connection.execute(
            "UPDATE jobs SET last_cursor = ? WHERE job_id = ?", (cursor.lastrowid, job_id)
        )
        event = detail.get("event")
        if event == "worker.started":
            self.connection.execute(
                "UPDATE jobs SET worker_pid = ? WHERE job_id = ?", (detail["pid"], job_id)
            )
        elif event == "worker.spawned" and state == "queued":
            # Duplicate queued spawns have multiple potential owners. Keep the
            # event fallback until worker.started establishes the actual owner.
            self.connection.execute(
                """UPDATE jobs SET worker_pid = CASE
                    WHEN worker_pid IS NULL AND NOT EXISTS (
                        SELECT 1 FROM job_events WHERE job_id = ? AND cursor < ?
                        AND json_extract(detail_json, '$.event') = 'worker.spawned'
                    ) THEN ? ELSE NULL END WHERE job_id = ?""",
                (job_id, cursor.lastrowid, detail["pid"], job_id),
            )
        if event == "job.progress":
            self.connection.execute(
                "UPDATE jobs SET latest_progress_json = ? WHERE job_id = ?",
                (json.dumps(detail.get("progress"), sort_keys=True), job_id),
            )
        return {
            "cursor": cursor.lastrowid,
            "timestamp": timestamp,
            "state": state,
            "detail": detail,
        }

    def latest_progress(self, job_id: str) -> Any:
        """Read one legacy progress event without materializing event history."""
        row = self.connection.execute(
            """SELECT detail_json FROM job_events WHERE job_id = ?
            AND json_extract(detail_json, '$.event') = 'job.progress'
            ORDER BY cursor DESC LIMIT 1""",
            (job_id,),
        ).fetchone()
        return json.loads(row["detail_json"]).get("progress") if row else None

    def get(self, job_id: str) -> dict[str, Any]:
        row = self.connection.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
        if row is None:
            raise KeyError(job_id)
        return self._job(row)

    def events(self, job_id: str, after_cursor: int = 0) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT * FROM job_events WHERE job_id = ? AND cursor > ? ORDER BY cursor",
            (job_id, after_cursor),
        ).fetchall()
        return [
            {
                "cursor": row["cursor"],
                "timestamp": row["timestamp"],
                "state": row["state"],
                "detail": json.loads(row["detail_json"]),
            }
            for row in rows
        ]

    def request(self, job_id: str) -> RequestEnvelope:
        row = self.connection.execute(
            "SELECT request_json FROM jobs WHERE job_id = ?", (job_id,)
        ).fetchone()
        if row is None:
            raise KeyError(job_id)
        return RequestEnvelope.from_dict(json.loads(row["request_json"]))

    def cancel(self, job_id: str, purpose: str = "User requested cancellation") -> dict[str, Any]:
        reason = str(purpose or "").strip()
        if not reason:
            raise ValueError("Cancellation requires a purpose")
        self.connection.execute("BEGIN IMMEDIATE")
        with self.connection:
            job = self.get(job_id)
            if job["state"] not in {"queued", "running"}:
                return {
                    **job,
                    "status": job["state"],
                    "cancelled": job["state"] == "cancelled",
                    "cancellation_requested": self.cancellation_requested(job_id),
                }
            self.connection.execute(
                "INSERT OR IGNORE INTO job_cancellations VALUES (?, ?, ?)",
                (job_id, reason, utc_now()),
            )
            if job["state"] == "queued":
                self.connection.execute(
                    "UPDATE jobs SET state = 'cancelled', updated_at = ? WHERE job_id = ?",
                    (utc_now(), job_id),
                )
            self._event(
                job_id,
                "cancelled" if job["state"] == "queued" else "running",
                {"event": "cancellation.requested", "purpose": reason},
            )
        job = self.get(job_id)
        return {
            **job,
            "status": "cancellation_requested" if job["state"] == "running" else job["state"],
            "cancelled": job["state"] == "cancelled",
            "cancellation_requested": self.cancellation_requested(job_id),
        }

    def cancellation_requested(self, job_id: str) -> bool:
        return (
            self.connection.execute(
                "SELECT 1 FROM job_cancellations WHERE job_id = ?", (job_id,)
            ).fetchone()
            is not None
        )

    def record_event(self, job_id: str, detail: dict[str, Any]) -> dict[str, Any]:
        self.connection.execute("BEGIN IMMEDIATE")
        with self.connection:
            row = self.connection.execute(
                "SELECT state FROM jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
            if row is None:
                raise KeyError(job_id)
            return self._event(job_id, str(row["state"]), detail)

    def _worker_pids(self, job: dict[str, Any]) -> list[int]:
        if job["worker_pid"] is not None:
            return [int(job["worker_pid"])]
        event_name = "worker.started" if job["state"] == "running" else "worker.spawned"
        pids = [
            int(event["detail"]["pid"])
            for event in self.events(job["job_id"])
            if event["detail"].get("event") == event_name
        ]
        return pids[-1:] if job["state"] == "running" else pids

    def recover_orphans(self, job_id: str | None = None) -> list[dict[str, Any]]:
        """Mark dead workers, taking a write lock only for recovery candidates."""
        query = "SELECT * FROM jobs WHERE state IN ('queued', 'running')"
        rows = self.connection.execute(
            query + (" AND job_id = ?" if job_id is not None else ""),
            (job_id,) if job_id is not None else (),
        ).fetchall()
        recovered = []
        for row in rows:
            current = self._job(row)
            pids = self._worker_pids(current)
            if not pids or any(pid_is_alive(pid) for pid in pids):
                continue
            current_id = current["job_id"]
            self.connection.execute("BEGIN IMMEDIATE")
            with self.connection:
                # Recheck after acquiring the lock: a worker may have started
                # or completed since the initial read.
                current = self.get(current_id)
                if current["state"] not in {"queued", "running"}:
                    continue
                pids = self._worker_pids(current)
                if not pids or any(pid_is_alive(pid) for pid in pids):
                    continue
                self.connection.execute(
                    "UPDATE jobs SET state = 'orphaned', updated_at = ? WHERE job_id = ?",
                    (utc_now(), current_id),
                )
                self._event(
                    current_id, "orphaned", {"event": "worker.orphaned", "last_pid": pids[-1]}
                )
            recovered.append(self.get(current_id))
            resources = LeaseStore(self.resource_path)
            try:
                resources.mark_owner_uncertain(self.request(current_id).request_id)
            finally:
                resources.connection.close()
        return recovered

    def close(self) -> None:
        self.connection.close()

    @staticmethod
    def _job(row: sqlite3.Row) -> dict[str, Any]:
        request = json.loads(row["request_json"])
        return {
            "job_id": row["job_id"],
            "request_id": row["request_id"],
            "idempotency_key": row["idempotency_key"],
            "state": row["state"],
            "request": redact(request),
            "result": json.loads(row["result_json"]) if row["result_json"] else None,
            "worker_pid": row["worker_pid"],
            "latest_progress": (
                json.loads(row["latest_progress_json"]) if row["latest_progress_json"] else None
            ),
            "last_cursor": row["last_cursor"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }


def pid_is_alive(pid: int) -> bool:
    """Return True if a local OS process with the given PID is still running."""
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return ctypes.get_last_error() == 5
        try:
            exit_code = wintypes.DWORD()
            return (
                bool(kernel.GetExitCodeProcess(handle, ctypes.byref(exit_code)))
                and exit_code.value == 259
            )
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


_pid_is_alive = pid_is_alive
