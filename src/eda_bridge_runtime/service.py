"""Durable submission service for local and SSH bridge workers (Protocol v2)."""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .jobs import JobStore
from .protocol import RequestEnvelope, ResponseEnvelope, make_error
from .supervisor import spawn_detached_worker


class DurableService:
    def __init__(
        self,
        jobs_path: str | Path,
        ledger_path: str | Path,
        *,
        runtime_factory: Callable[[Path], Any],
        worker_command: Callable[[RequestEnvelope, str], list[str]],
        resource_path: str | Path | None = None,
    ):
        self.jobs_path = Path(jobs_path).resolve()
        self.ledger_path = Path(ledger_path).resolve()
        self.store = JobStore(self.jobs_path, resource_path=resource_path)
        self.runtime_factory = runtime_factory
        self.worker_command = worker_command
        self.spawn = spawn_detached_worker

    def prepare_request(self, request: RequestEnvelope) -> RequestEnvelope:
        return request

    def should_detach(self, request: RequestEnvelope) -> bool:
        return request.operation == "eda.copy_solve" or request.is_mutating

    def handle(self, request: RequestEnvelope) -> ResponseEnvelope:
        started = time.monotonic()

        def _ms() -> int:
            return int(round((time.monotonic() - started) * 1000))

        if request.operation == "job.cancel":
            job_id = str(request.payload["job_id"])
            purpose = str(request.payload.get("reason") or "User requested cancellation")
            job = self.store.cancel(job_id, purpose)
            return ResponseEnvelope(
                request_id=request.request_id,
                status="completed",
                job_id=job_id,
                data={
                    "job_id": job_id,
                    "status": job["status"],
                    "cancelled": job["cancelled"],
                    "cancellation_requested": job["cancellation_requested"],
                },
                duration_ms=_ms(),
            )

        if request.operation == "job.status":
            job_id = str(request.payload["job_id"])
            self.store.recover_orphans(job_id=job_id)
            job = self.store.get(job_id)
            progress = job["latest_progress"]
            if progress is None:
                progress = self.store.latest_progress(job_id)
            result_envelope = job.get("result") or {}
            return ResponseEnvelope(
                request_id=request.request_id,
                status="completed",
                job_id=job_id,
                data={
                    "job_id": job_id,
                    "status": (
                        "cancellation_requested"
                        if job["state"] == "running" and self.store.cancellation_requested(job_id)
                        else self._public_status(job["state"])
                    ),
                    "progress": progress,
                    "percent": progress.get("percent") if isinstance(progress, dict) else None,
                    "stage": progress.get("stage") if isinstance(progress, dict) else job["state"],
                    "elapsed_seconds": (
                        progress.get("elapsed_seconds") if isinstance(progress, dict) else None
                    ),
                    "result": result_envelope.get("data"),
                    "error": result_envelope.get("error"),
                    "artifacts": (result_envelope.get("data") or {}).get("artifacts"),
                },
                duration_ms=_ms(),
            )

        request = self.prepare_request(request)
        if not self.should_detach(request):
            return self.runtime_factory(self.ledger_path).execute(request)

        job = self.store.submit(request)
        spawned = any(
            event["detail"].get("event") == "worker.spawned"
            for event in self.store.events(job["job_id"])
        )
        if job["state"] == "queued" and not spawned:
            self.spawn(
                self.worker_command(request, job["job_id"]),
                job_id=job["job_id"],
                log_path=self.jobs_path.parent / "job-logs" / (job["job_id"] + ".log"),
                store=self.store,
            )
            job = self.store.get(job["job_id"])

        state = str(job["state"])
        if state in {"queued", "running"}:
            return ResponseEnvelope(
                request_id=request.request_id,
                status="accepted",
                job_id=job["job_id"],
                data={"job_id": job["job_id"], "state": state},
                duration_ms=_ms(),
            )
        if state == "orphaned":
            return ResponseEnvelope(
                request_id=request.request_id,
                status="failed",
                job_id=job["job_id"],
                error=make_error(
                    "execution_uncertain",
                    "Worker ended without a terminal result; reconcile before another write",
                    details={"execution_uncertain": True},
                ),
                duration_ms=_ms(),
            )
        stored = job.get("result") or {}
        resp_status = self._public_status(state)
        return ResponseEnvelope(
            request_id=request.request_id,
            status=resp_status,
            job_id=job["job_id"],
            data=dict(stored.get("data") or {}),
            error=stored.get("error")
            or (make_error("execution_failed", "Job failed") if resp_status == "failed" else None),
            duration_ms=_ms(),
        )

    @staticmethod
    def _public_status(state: str) -> str:
        if state in {"completed", "passed"}:
            return "completed"
        if state in {"queued", "running", "accepted"}:
            return state
        if state == "cancelled":
            return "cancelled"
        return "failed"
