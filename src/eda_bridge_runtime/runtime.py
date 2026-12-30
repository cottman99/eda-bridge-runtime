"""Request orchestration, resource leasing, and evidence capture."""

from __future__ import annotations

import contextlib
import threading
import time
from pathlib import Path
from typing import Any

from ._version import __version__
from .adapter import Adapter, AdapterContext, AdapterResult
from .cancellation import check_cancellation
from .errors import error_facts
from .execution_scope import execution_scope
from .lease import LeaseStore
from .ledger import ExecutionLedger
from .protocol import (
    RequestEnvelope,
    ResponseEnvelope,
    RuntimeFacts,
    format_v2_error,
    make_error,
)
from .resources import resource_keys, runtime_home


def _normalize_adapter_status(status: str) -> tuple[str, bool]:
    if status in {"completed", "passed"}:
        return "completed", False
    if status == "accepted":
        return "accepted", False
    if status == "cancelled":
        return "cancelled", False
    if status == "uncertain":
        return "failed", True
    return "failed", False


class Runtime:
    def __init__(self, ledger: ExecutionLedger, *, resource_path: str | Path | None = None):
        self.ledger = ledger
        self._adapters: dict[str, Adapter] = {}
        self.facts = RuntimeFacts(runtime_version=__version__)
        self.resource_path = (
            Path(resource_path)
            if resource_path is not None
            else runtime_home() / "resources.sqlite3"
        )
        self.resources = LeaseStore(self.resource_path)

    def register(self, eda: str, adapter: Adapter) -> None:
        if eda in self._adapters:
            raise ValueError(f"adapter already registered for {eda}")
        self._adapters[eda] = adapter

    def execute(self, request: RequestEnvelope) -> ResponseEnvelope:
        request.require_idempotency()
        started = time.monotonic()
        run_id = request.request_id
        # Discovery and status polls can carry large, repeated snapshots. Defer
        # only these reads until their outcome is known. All other operations
        # retain durable pre-execution admission, including cancel and solve.
        poll = (
            request.operation in {"context.list", "bridge.info", "docs.status", "job.status"}
            and not request.is_mutating
        )
        pending: list[tuple[str, dict[str, Any]]] = []
        if not poll:
            self.ledger.record_request(request, self.facts.to_dict())

        def _elapsed_ms() -> int:
            return int(round((time.monotonic() - started) * 1000))

        if request.is_mutating:
            claim = self.ledger.claim_idempotency(request)
            if claim["state"] != "claimed":
                response = self._idempotency_response(request, claim, duration_ms=_elapsed_ms())
                self._record_completed(request, response, started)
                return response

        eda = str(request.target.get("eda") or request.target.get("bridge") or "")
        adapter = self._adapters.get(eda)
        if adapter is None:
            if poll:
                self.ledger.record_request(request, self.facts.to_dict())
            response = ResponseEnvelope(
                request_id=request.request_id,
                status="failed",
                error=make_error("adapter_not_found", f"no adapter registered for {eda}"),
                duration_ms=_elapsed_ms(),
            )
            if request.is_mutating:
                self.ledger.complete_idempotency(request, response.to_dict())
            self._record_completed(request, response, started)
            return response

        def persist(event_type: str, payload: dict[str, Any]) -> None:
            self.ledger.append(
                run_id=run_id,
                request_id=request.request_id,
                event_type=event_type,
                source=f"adapter:{adapter.name}",
                payload={"operation": request.operation, "observed": payload},
            )

        def emit(event_type: str, payload: dict[str, Any]) -> None:
            if poll:
                pending.append((event_type, payload))
            else:
                persist(event_type, payload)

        leases = []
        response: ResponseEnvelope | None = None
        execution_uncertain = False
        stop_heartbeat = threading.Event()
        heartbeat_thread: threading.Thread | None = None
        try:
            needs_admission = getattr(
                adapter, "requires_admission", lambda value: value.is_mutating
            )
            if (
                request.operation != "runtime.capabilities"
                and not request.is_mutating
                and needs_admission(request)
            ):
                raise ValueError(
                    "This registered operation requires mutation admission and an idempotency key"
                )
            if request.is_mutating:
                resolver = getattr(adapter, "resource_keys", resource_keys)
                leases = self.resources.acquire_many(
                    resolver(request),
                    run_id,
                    wait_seconds=min(300, float(request.payload.get("queue_timeout_seconds", 30))),
                )

            def _renew_loop() -> None:
                while not stop_heartbeat.wait(20.0):
                    for lease in leases:
                        with contextlib.suppress(Exception):
                            self.resources.renew(lease, ttl_seconds=90)

            if leases:
                heartbeat_thread = threading.Thread(
                    target=_renew_loop,
                    name=f"eda-lease-hb-{run_id[-8:]}",
                    daemon=True,
                )
                heartbeat_thread.start()

            def assert_current() -> None:
                check_cancellation()
                for lease in leases:
                    self.resources.assert_current(lease)

            emit("adapter.started", {"adapter": adapter.name, "version": adapter.version})
            if request.operation == "runtime.capabilities":
                capabilities = adapter.capabilities(request.target)
                emit(
                    "adapter.capabilities.observed",
                    {"adapter": adapter.name, "version": adapter.version},
                )
                result = AdapterResult(status="completed", result={"capabilities": capabilities})
            else:
                assert_current()
                admission_ticket = (
                    {
                        "store": str(self.resource_path),
                        "leases": [lease.__dict__ for lease in leases],
                    }
                    if leases
                    else {}
                )
                adapter_context = AdapterContext(
                    emit=emit,
                    fencing_token=leases[0].fencing_token if leases else None,
                    assert_current=assert_current,
                    admission=admission_ticket,
                )
                with execution_scope(adapter_context.admission, request.operation):
                    result = adapter.execute(request, adapter_context)

            norm_status, is_uncertain = _normalize_adapter_status(result.status)
            execution_uncertain = is_uncertain
            data = dict(result.result or {})
            if result.artifacts and "artifacts" not in data:
                data["artifacts"] = list(result.artifacts)
            job_id = str(data["job_id"]) if isinstance(data.get("job_id"), str) else None
            err: dict[str, Any] | None = None
            if result.error:
                err = format_v2_error(result.error)
                if err.get("details", {}).get("execution_uncertain"):
                    execution_uncertain = True
            elif norm_status == "failed":
                err = make_error(
                    "execution_uncertain" if is_uncertain else "execution_failed",
                    "Adapter returned a failed result",
                    details={"execution_uncertain": True} if is_uncertain else {},
                )
            response = ResponseEnvelope(
                request_id=request.request_id,
                status=norm_status,
                job_id=job_id,
                data=data,
                error=err,
                duration_ms=_elapsed_ms(),
            )
        except Exception as exc:  # adapter boundary intentionally normalizes failures
            facts = error_facts(exc)
            execution_uncertain = bool(facts.get("execution_uncertain"))
            response = ResponseEnvelope(
                request_id=request.request_id,
                status="failed",
                error=format_v2_error(facts),
                duration_ms=_elapsed_ms(),
            )
        finally:
            stop_heartbeat.set()
            if heartbeat_thread is not None:
                with contextlib.suppress(Exception):
                    heartbeat_thread.join(timeout=1.0)
            for lease in reversed(leases):
                if response is None or execution_uncertain:
                    self.resources.mark_uncertain(lease)
                else:
                    self.resources.release(lease)

        if poll:
            if response.status == "completed" and response.error is None:
                return response
            self.ledger.record_request(request, self.facts.to_dict())
            for event_type, payload in pending:
                persist(event_type, payload)
        if request.is_mutating:
            self.ledger.complete_idempotency(request, response.to_dict())
        self._record_completed(request, response, started)
        return response

    @staticmethod
    def _idempotency_response(
        request: RequestEnvelope, claim: dict[str, Any], *, duration_ms: int
    ) -> ResponseEnvelope:
        if claim["state"] == "completed":
            previous = claim["response"]
            prev_data = dict(previous.get("data") or {})
            prev_data["deduplicated"] = True
            prev_data["original_request_id"] = previous.get("request_id")
            return ResponseEnvelope(
                request_id=request.request_id,
                status=str(previous.get("status") or "completed"),
                job_id=previous.get("job_id"),
                data=prev_data,
                error=previous.get("error"),
                duration_ms=duration_ms,
            )
        if claim["state"] == "in_progress":
            return ResponseEnvelope(
                request_id=request.request_id,
                status="accepted",
                data={
                    "deduplicated": True,
                    "state": "in_progress",
                    "first_request_id": claim["first_request_id"],
                },
                duration_ms=duration_ms,
            )
        return ResponseEnvelope(
            request_id=request.request_id,
            status="failed",
            error=make_error(
                "idempotency_conflict",
                "idempotency key was reused for a different operation",
            ),
            duration_ms=duration_ms,
        )

    def _record_completed(
        self, request: RequestEnvelope, response: ResponseEnvelope, started: float
    ) -> None:
        self.ledger.append(
            run_id=request.request_id,
            request_id=request.request_id,
            event_type="request.completed",
            source="runtime",
            payload={
                "observed_result": response.to_dict(),
                "timing": {"runtime_total_ms": round((time.monotonic() - started) * 1000, 3)},
            },
        )
        self.ledger.finalize(request.request_id)
