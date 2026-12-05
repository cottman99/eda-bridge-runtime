"""Agent-neutral Protocol v2 execution runtime for local and remote EDA bridges."""

from ._version import __version__
from .adapter import Adapter, AdapterContext, AdapterResult
from .connections import ConnectionRegistry, ConnectionSpec
from .context_store import (
    CONTEXT_REF_SCHEMA,
    EDA_LINK_RE,
    EDA_URI_RE,
    ContextStore,
    extract_eda_ids,
    format_markdown_link,
    validate_context_ref,
)
from .control_plane import ControlPlane
from .events import EventBus
from .job_index import JobIndex
from .jobs import JobStore, pid_is_alive
from .ledger import ExecutionLedger
from .local_api import LocalAPIServer
from .mcp import MCP_RESOURCE_TEMPLATES, MCP_TOOLS, MCPHandler, serve_mcp_stdio
from .native_program import (
    NATIVE_PROGRAM_SCHEMA,
    OPERATION_CLASSES,
    native_program_capability_contract,
    validate_native_program,
    validate_python_program,
)
from .protocol import (
    FAST_OPS,
    HANDSHAKE_PROTOCOL,
    PROTOCOL_VERSION,
    REQUEST_PROTOCOL,
    RESPONSE_PROTOCOL,
    HandshakeRequest,
    HandshakeResponse,
    RequestEnvelope,
    ResponseEnvelope,
)
from .resources import runtime_home
from .runtime import Runtime
from .supervisor import run_job_worker, spawn_detached_worker
from .transport import (
    DualLaneTransport,
    LocalTransport,
    PersistentStdioTransport,
    SSHStdioTransport,
    Transport,
    serve_json_lines,
)

__all__ = [
    "__version__",
    "Adapter",
    "AdapterContext",
    "AdapterResult",
    "CONTEXT_REF_SCHEMA",
    "ConnectionRegistry",
    "ConnectionSpec",
    "ContextStore",
    "ControlPlane",
    "DualLaneTransport",
    "EDA_LINK_RE",
    "EDA_URI_RE",
    "EventBus",
    "ExecutionLedger",
    "FAST_OPS",
    "HANDSHAKE_PROTOCOL",
    "HandshakeRequest",
    "HandshakeResponse",
    "JobIndex",
    "JobStore",
    "LocalAPIServer",
    "LocalTransport",
    "MCPHandler",
    "MCP_RESOURCE_TEMPLATES",
    "MCP_TOOLS",
    "NATIVE_PROGRAM_SCHEMA",
    "OPERATION_CLASSES",
    "PROTOCOL_VERSION",
    "PersistentStdioTransport",
    "REQUEST_PROTOCOL",
    "RESPONSE_PROTOCOL",
    "RequestEnvelope",
    "ResponseEnvelope",
    "Runtime",
    "SSHStdioTransport",
    "Transport",
    "extract_eda_ids",
    "format_markdown_link",
    "native_program_capability_contract",
    "pid_is_alive",
    "run_job_worker",
    "runtime_home",
    "serve_json_lines",
    "serve_mcp_stdio",
    "spawn_detached_worker",
    "validate_context_ref",
    "validate_native_program",
    "validate_python_program",
]
