"""Worker Kernel public export surface (stdlib-only, zero control-plane imports)."""

from __future__ import annotations

from ._version import __version__
from .adapter import Adapter, AdapterContext, AdapterResult
from .admission import assert_admission
from .build_lock import build_lock
from .cancellation import cancellation_scope, check_cancellation, emit_progress, progress_scope
from .errors import ExecutionError, error_facts
from .execution_scope import current_execution, execution_scope
from .html_utils import html_to_markdown
from .jobs import JobStore, pid_is_alive
from .lease import Lease, LeaseStore, LeaseTicket
from .ledger import ExecutionLedger
from .native_program import (
    NATIVE_PROGRAM_SCHEMA,
    OPERATION_CLASSES,
    native_program_capability_contract,
    validate_native_program,
    validate_operation_class,
    validate_python_program,
)
from .process_execution import run_owned_process
from .promotion import promote_paths
from .protocol import (
    ALL_BRIDGE_OPS,
    EVENT_PROTOCOL,
    EXEC_OPS,
    FAST_OPS,
    FAST_OPS_LIST,
    HANDSHAKE_PROTOCOL,
    MUTATING_OPS,
    PROTOCOL_VERSION,
    REQUEST_PROTOCOL,
    RESPONSE_PROTOCOL,
    RESPONSE_STATUSES,
    HandshakeRequest,
    HandshakeResponse,
    RequestEnvelope,
    ResponseEnvelope,
    RuntimeFacts,
    format_v2_error,
    make_error,
    new_id,
    utc_now,
)
from .python_execution import BoundedTextIO, execute_python
from .redaction import redact
from .resources import resource_keys, runtime_home
from .retention import retain_stage
from .runtime import Runtime
from .service import DurableService
from .source_symbols import describe_symbols, ensure_symbol_index
from .supervisor import run_job_worker, spawn_detached_worker
from .transport import (
    DualLaneTransport,
    LocalTransport,
    PersistentStdioTransport,
    SSHStdioTransport,
    Transport,
    serve_json_lines,
)

# Contract §3.1 — ADS vendored subset (self-contained & stdlib-only).
KERNEL_VENDORED_FILES: tuple[str, ...] = (
    "admission.py",
    "errors.py",
    "lease.py",
    "native_program.py",
    "python_execution.py",
)

# Contract §3.2 — Full Remote Worker Kernel subset shipped in SSH provisioning tarballs.
KERNEL_MODULES: tuple[str, ...] = (
    "_version.py",
    "adapter.py",
    "admission.py",
    "build_lock.py",
    "cancellation.py",
    "errors.py",
    "execution_scope.py",
    "html_utils.py",
    "jobs.py",
    "kernel.py",
    "lease.py",
    "ledger.py",
    "native_program.py",
    "process_execution.py",
    "promotion.py",
    "protocol.py",
    "python_execution.py",
    "redaction.py",
    "resources.py",
    "retention.py",
    "runtime.py",
    "service.py",
    "source_symbols.py",
    "supervisor.py",
    "transport.py",
)

__all__ = [
    "__version__",
    "ALL_BRIDGE_OPS",
    "Adapter",
    "AdapterContext",
    "AdapterResult",
    "BoundedTextIO",
    "DualLaneTransport",
    "DurableService",
    "EVENT_PROTOCOL",
    "EXEC_OPS",
    "ExecutionError",
    "ExecutionLedger",
    "FAST_OPS",
    "FAST_OPS_LIST",
    "HANDSHAKE_PROTOCOL",
    "HandshakeRequest",
    "HandshakeResponse",
    "JobStore",
    "KERNEL_MODULES",
    "KERNEL_VENDORED_FILES",
    "Lease",
    "LeaseStore",
    "LeaseTicket",
    "LocalTransport",
    "MUTATING_OPS",
    "NATIVE_PROGRAM_SCHEMA",
    "OPERATION_CLASSES",
    "PROTOCOL_VERSION",
    "PersistentStdioTransport",
    "REQUEST_PROTOCOL",
    "RESPONSE_PROTOCOL",
    "RESPONSE_STATUSES",
    "RequestEnvelope",
    "ResponseEnvelope",
    "Runtime",
    "RuntimeFacts",
    "SSHStdioTransport",
    "Transport",
    "assert_admission",
    "build_lock",
    "cancellation_scope",
    "check_cancellation",
    "current_execution",
    "describe_symbols",
    "emit_progress",
    "ensure_symbol_index",
    "error_facts",
    "execute_python",
    "execution_scope",
    "format_v2_error",
    "html_to_markdown",
    "make_error",
    "native_program_capability_contract",
    "new_id",
    "pid_is_alive",
    "progress_scope",
    "promote_paths",
    "redact",
    "resource_keys",
    "retain_stage",
    "run_job_worker",
    "run_owned_process",
    "runtime_home",
    "serve_json_lines",
    "spawn_detached_worker",
    "utc_now",
    "validate_native_program",
    "validate_operation_class",
    "validate_python_program",
]
