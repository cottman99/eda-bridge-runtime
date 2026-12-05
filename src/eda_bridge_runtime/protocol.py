"""Versioned Protocol v2 wire contracts shared by every transport and bridge worker."""

from __future__ import annotations

import os
import platform
import socket
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

PROTOCOL_VERSION = 2
HANDSHAKE_PROTOCOL = "eda-runtime.handshake/v2"
REQUEST_PROTOCOL = "eda-runtime.request/v2"
RESPONSE_PROTOCOL = "eda-runtime.response/v2"
EVENT_PROTOCOL = "eda-runtime.event/v2"

FAST_OPS_LIST: tuple[str, ...] = (
    "bridge.info",
    "context.list",
    "context.get",
    "docs.status",
    "docs.query",
    "docs.get",
    "docs.symbol",
    "job.status",
    "job.cancel",
)
FAST_OPS: frozenset[str] = frozenset(FAST_OPS_LIST)

EXEC_OPS: frozenset[str] = frozenset(
    {
        "eda.inspect",
        "eda.live_patch",
        "eda.copy_solve",
        "eda.rollback",
    }
)

ALL_BRIDGE_OPS: frozenset[str] = FAST_OPS | EXEC_OPS

MUTATING_OPS: frozenset[str] = frozenset(
    {
        "eda.live_patch",
        "eda.copy_solve",
        "eda.rollback",
        "native.execute",
    }
)

RESPONSE_STATUSES: frozenset[str] = frozenset({"completed", "accepted", "failed", "cancelled"})


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def make_error(
    code: str,
    message: str,
    *,
    recoverable: bool = False,
    details: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "code": str(code or "execution_failed"),
        "message": str(message or "execution failed"),
        "recoverable": bool(recoverable),
        "details": dict(details or {}),
    }


def format_v2_error(facts: Mapping[str, Any]) -> dict[str, Any]:
    """Normalize ExecutionError/error_facts dictionaries into the Protocol v2 error shape."""
    code = str(facts.get("code") or "execution_failed")
    message = str(facts.get("message") or code)
    if "recoverable" in facts and isinstance(facts.get("details"), Mapping):
        return {
            "code": code,
            "message": message,
            "recoverable": bool(facts.get("recoverable")),
            "details": dict(facts["details"]),
        }
    details: dict[str, Any] = {}
    if isinstance(facts.get("details"), Mapping):
        details.update(facts["details"])
    for key in ("phase", "evidence", "exception_type", "execution_uncertain"):
        if key in facts and facts[key] not in (None, {}):
            details[key] = facts[key]
    recoverable = bool(
        facts.get("recoverable", code in {"resource_busy", "knowledge_building", "timed_out"})
    )
    return {
        "code": code,
        "message": message,
        "recoverable": recoverable,
        "details": details,
    }


@dataclass(frozen=True)
class HandshakeRequest:
    protocol: str = HANDSHAKE_PROTOCOL
    version: int = PROTOCOL_VERSION

    def __post_init__(self) -> None:
        if self.protocol != HANDSHAKE_PROTOCOL:
            raise ValueError(f"unsupported handshake protocol: {self.protocol}")
        if self.version != PROTOCOL_VERSION:
            raise ValueError(f"unsupported protocol version: {self.version}")

    def to_dict(self) -> dict[str, Any]:
        return {"protocol": self.protocol, "version": self.version}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> HandshakeRequest:
        return cls(
            protocol=str(data.get("protocol", "")),
            version=int(data.get("version", 0)),
        )


@dataclass(frozen=True)
class HandshakeResponse:
    bridge: str
    bridge_version: str
    fast_ops: tuple[str, ...] = FAST_OPS_LIST
    protocol: str = HANDSHAKE_PROTOCOL
    version: int = PROTOCOL_VERSION

    def __post_init__(self) -> None:
        if self.protocol != HANDSHAKE_PROTOCOL:
            raise ValueError(f"unsupported handshake protocol: {self.protocol}")
        if self.version != PROTOCOL_VERSION:
            raise ValueError(f"unsupported protocol version: {self.version}")
        if not str(self.bridge).strip():
            raise ValueError("handshake bridge name is required")
        if not str(self.bridge_version).strip():
            raise ValueError("handshake bridge_version is required")
        if not isinstance(self.fast_ops, tuple):
            object.__setattr__(self, "fast_ops", tuple(str(op) for op in self.fast_ops))

    def to_dict(self) -> dict[str, Any]:
        return {
            "protocol": self.protocol,
            "version": self.version,
            "bridge": self.bridge,
            "bridge_version": self.bridge_version,
            "fast_ops": list(self.fast_ops),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> HandshakeResponse:
        ops = data.get("fast_ops", FAST_OPS_LIST)
        if not isinstance(ops, Sequence) or isinstance(ops, str | bytes):
            raise ValueError("handshake fast_ops must be a list of operation names")
        return cls(
            protocol=str(data.get("protocol", "")),
            version=int(data.get("version", 0)),
            bridge=str(data.get("bridge", "")),
            bridge_version=str(data.get("bridge_version", "")),
            fast_ops=tuple(str(op) for op in ops),
        )


@dataclass(frozen=True)
class RequestEnvelope:
    operation: str
    target: dict[str, Any] = field(default_factory=dict)
    payload: dict[str, Any] = field(default_factory=dict)
    timeout_seconds: int | float = 30
    idempotency_key: str | None = None
    request_id: str = field(default_factory=lambda: new_id("req"))
    protocol: str = REQUEST_PROTOCOL
    created_at: str = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        if not isinstance(self.operation, str) or not self.operation.strip():
            raise ValueError("operation is required")
        if not isinstance(self.target, dict):
            raise TypeError("target must be an object")
        if not isinstance(self.payload, dict):
            raise TypeError("payload must be an object")
        if isinstance(self.timeout_seconds, bool) or self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if not isinstance(self.request_id, str) or not self.request_id.strip():
            raise ValueError("request_id is required")
        if self.protocol != REQUEST_PROTOCOL:
            raise ValueError(f"unsupported request protocol: {self.protocol}")

    @property
    def is_mutating(self) -> bool:
        if "mutating" in self.payload:
            return bool(self.payload["mutating"])
        return self.operation in MUTATING_OPS

    @property
    def is_fast_op(self) -> bool:
        if self.operation == "bridge.info" and bool(self.payload.get("include_manifest")):
            return False
        return self.operation in FAST_OPS

    def require_idempotency(self) -> None:
        if self.is_mutating and not self.idempotency_key:
            raise ValueError("mutating requests require idempotency_key")

    def to_dict(self) -> dict[str, Any]:
        return {
            "protocol": self.protocol,
            "request_id": self.request_id,
            "operation": self.operation,
            "target": self.target,
            "payload": self.payload,
            "timeout_seconds": self.timeout_seconds,
            "idempotency_key": self.idempotency_key,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RequestEnvelope:
        if not isinstance(data, Mapping):
            raise TypeError("request envelope must be a JSON object")
        return cls(
            protocol=str(data.get("protocol", REQUEST_PROTOCOL)),
            request_id=str(data.get("request_id") or new_id("req")),
            operation=str(data.get("operation") or ""),
            target=dict(data.get("target") or {}),
            payload=dict(data.get("payload") or {}),
            timeout_seconds=data.get("timeout_seconds", 30),
            idempotency_key=data.get("idempotency_key"),
            created_at=str(data.get("created_at") or utc_now()),
        )


@dataclass(frozen=True)
class ResponseEnvelope:
    request_id: str
    status: str = "completed"
    ok: bool | None = None
    job_id: str | None = None
    data: dict[str, Any] = field(default_factory=dict)
    error: dict[str, Any] | None = None
    duration_ms: int = 0
    protocol: str = RESPONSE_PROTOCOL

    def __post_init__(self) -> None:
        if self.protocol != RESPONSE_PROTOCOL:
            raise ValueError(f"unsupported response protocol: {self.protocol}")
        if self.status not in RESPONSE_STATUSES:
            raise ValueError(f"invalid response status: {self.status}")
        if not isinstance(self.data, dict):
            raise TypeError("response data must be a flat JSON object")
        expected_ok = self.status in {"completed", "accepted"}
        if self.ok is None:
            object.__setattr__(self, "ok", expected_ok)
        elif bool(self.ok) != expected_ok:
            raise ValueError(f"response ok={self.ok} conflicts with status={self.status!r}")
        if self.status == "failed" and not self.error:
            raise ValueError("failed response requires error")
        if self.duration_ms < 0:
            object.__setattr__(self, "duration_ms", 0)

    def to_dict(self) -> dict[str, Any]:
        return {
            "protocol": self.protocol,
            "request_id": self.request_id,
            "ok": bool(self.ok),
            "status": self.status,
            "job_id": self.job_id,
            "data": self.data,
            "error": self.error,
            "duration_ms": int(self.duration_ms),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ResponseEnvelope:
        if not isinstance(data, Mapping):
            raise TypeError("response envelope must be a JSON object")
        return cls(
            protocol=str(data.get("protocol", RESPONSE_PROTOCOL)),
            request_id=str(data.get("request_id") or ""),
            ok=data.get("ok"),
            status=str(data.get("status") or ""),
            job_id=data.get("job_id"),
            data=dict(data.get("data") or {}),
            error=dict(data["error"]) if isinstance(data.get("error"), Mapping) else None,
            duration_ms=int(data.get("duration_ms") or 0),
        )


@dataclass(frozen=True)
class RuntimeFacts:
    runtime_version: str
    hostname: str = field(default_factory=socket.gethostname)
    os: str = field(default_factory=platform.platform)
    python: str = field(default_factory=platform.python_version)
    display: str | None = field(default_factory=lambda: os.environ.get("DISPLAY"))

    def to_dict(self) -> dict[str, str | None]:
        return asdict(self)
