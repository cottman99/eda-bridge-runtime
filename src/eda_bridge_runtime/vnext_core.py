"""vNext 4-primitive control plane and MCP JSON-RPC dispatcher."""

from __future__ import annotations

import ast
import concurrent.futures
import contextlib
import hashlib
import inspect
import json
import os
import sys
import threading
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, TextIO

from ._version import __version__
from .connections import ConnectionRegistry, ConnectionSpec, runtime_home
from .protocol import RequestEnvelope, ResponseEnvelope, project_run, utc_now
from .staging import EventBus, StagingStore, eda_vendor_name, normalize_eda_short
from .transport import Transport
from .verified_memory import VerifiedMemoryStore
from .vnext_jobs import VALID_ROLLBACK_MODES, VNextJobStore

MCP_PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26")
VNEXT_SERVER_INFO = {"name": "eda-bridge-vnext", "version": __version__}
VALID_EDIT_POLICIES = ("in_place", "branch_design", "isolated_copy")


def _obj_schema(properties: dict[str, Any], required: tuple[str, ...] = ()) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": list(required),
        "additionalProperties": False,
    }


VNEXT_TOOLS: list[dict[str, Any]] = [
    {
        "name": "eda.context",
        "title": "Inspect Active EDA Context & Staged Annotations",
        "description": (
            "Discover all configured nodes, installed EDA versions, active local/SSH sessions, "
            "design manifests, current soft/locked focus, Staged Batch, recent selection refs "
            "(S1..Sn), and cellview fingerprint drift. IMPORTANT: Whenever the user's message "
            "contains inline handles like [@eda:S1 ...] or selection refs like S1, S3, call "
            "eda.context(refs=['S1', ...]) FIRST to resolve exact workspace, cellview, objects, "
            "bbox, notes, and fingerprints — never guess."
        ),
        "inputSchema": _obj_schema(
            {
                "eda": {
                    "type": "string",
                    "enum": ["ads", "ansysem"],
                    "description": "Optional EDA filter.",
                },
                "node": {
                    "type": "string",
                    "description": "Optional machine/node_id filter (e.g. local, eda-server).",
                },
                "connection": {
                    "type": "string",
                    "description": "Optional registered connection_id (e.g. eda-server-ads).",
                },
                "refs": {
                    "type": "array",
                    "items": {"type": "string"},
                    "maxItems": 32,
                    "description": (
                        "Optional selection reference IDs (e.g. ['S1', 'S3'] or '[@eda:S1 ...]') "
                        "to resolve active or historical selections from ring history."
                    ),
                },
            }
        ),
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "eda.docs",
        "title": "Query Version-Locked EDA Docs & SDK Symbols",
        "description": (
            "Search the exact installed EDA version's local documentation, verified snippets, "
            "and static SDK Python signatures/docstrings."
        ),
        "inputSchema": _obj_schema(
            {
                "eda": {"type": "string", "enum": ["ads", "ansysem"]},
                "query": {"type": "string", "minLength": 1, "maxLength": 400},
                "scope": {
                    "type": "string",
                    "enum": ["all", "docs", "symbol"],
                    "description": "Search docs, static SDK symbols, or both (default: all).",
                },
                "limit": {"type": "integer", "minimum": 1, "maximum": 20},
                "node": {
                    "type": "string",
                    "description": "Optional machine/node_id (e.g. local, eda-server).",
                },
                "connection": {
                    "type": "string",
                    "description": "Optional registered connection_id.",
                },
            },
            ("eda", "query"),
        ),
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "eda.inspect",
        "title": "Read-Only Inspect Active EDA Session",
        "description": (
            "Execute read-only official Keysight ADS or Ansys PyAEDT/PyEDB Python "
            "(defining def run(api, context) -> dict) against live open sessions without "
            "transactions, project copies, or undo bars. "
            "ADS tip: context['designs']['lib:cell:view'] gives all open read-only designs "
            "(Design exposes .lib_name/.cell_name/.view_name/.lcv_name, NOT .name). "
            "inst.bbox is a BoxF (read .x1, .y1, .x2, .y2 — NOT iterable); inst.parameters is a "
            "collection with NO .keys() (iterate `for p in inst.parameters:` or index "
            "`inst.parameters['name'].value`). "
            "Return JSON-serializable primitives (float/str/dict/list) only. "
            "AEDT 3D Layout tip: attaches live without copying .aedt; api delegates directly to "
            "Hfss3dLayout (both api.modeler and api.app.modeler work). Use "
            "api.modeler.geometries[name].obounding_box (plus placement_layer, net_name); "
            "Modeler3DLayout has NO .primitives, and avoid geometries[name].bounding_box "
            "which returns [0,0,0,0]. "
            "Set consume_staging=true to atomically consume ONLY this EDA's staged groups "
            "upon success (safe to pass in parallel on ADS and AEDT calls)."
        ),
        "inputSchema": _obj_schema(
            {
                "eda": {"type": "string", "enum": ["ads", "ansysem"]},
                "code": {
                    "type": "string",
                    "minLength": 5,
                    "description": (
                        "Official read-only Python defining def run(api, context) -> dict."
                    ),
                },
                "summary": {
                    "type": "string",
                    "minLength": 3,
                    "maxLength": 240,
                    "description": "Short engineering summary of the read-only query.",
                },
                "node": {
                    "type": "string",
                    "description": "Optional target node_id for explicit cross-node routing.",
                },
                "connection": {
                    "type": "string",
                    "description": (
                        "Optional connection_id; inferred from Staged Batch, workspace, or focus."
                    ),
                },
                "workspace": {
                    "type": "string",
                    "description": (
                        "Optional explicit workspace/project path when not using Staged Batch."
                    ),
                },
                "cellview": {
                    "type": "string",
                    "description": (
                        "Optional explicit target cellview/design (e.g. 'my_lib:my_cell:layout' "
                        "or 'MyProject:MyDesign') when editing a non-active open design."
                    ),
                },
                "wait_seconds": {
                    "type": "integer",
                    "minimum": 0,
                    "maximum": 300,
                },
                "consume_staging": {
                    "type": "boolean",
                    "description": (
                        "Set true on the final call after all staged items are handled to clear "
                        "both local and remote staging queues cleanly."
                    ),
                },
            },
            ("eda", "code", "summary"),
        ),
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False},
    },
    {
        "name": "eda.run",
        "title": "Run Mutating or Copy-Solve EDA Python Program",
        "description": (
            "Execute official Keysight ADS or Ansys PyAEDT/PyEDB Python "
            "(defining def run(api, context) -> dict). Runtime automatically handles idempotency, "
            "fingerprint drift checks, focus/lock safety, and job receipts. Prefer eda.inspect "
            "for read-only queries. Under default edit_policy='in_place', use mode='live_patch' "
            "on the currently open design (never auto-saving) without creating new windows, "
            "branches, or copies unless requested or edit_policy requires it. "
            "ADS live_patch tip: context['design'] is already resolved to the target open design "
            "(pass cellview='lib:cell:view' for a non-active open window) and auto-wrapped in "
            "db_uu.Transaction — mutate directly and trigger PCell callbacks when updating "
            "parameters: e.g. `inst = context['design'].instances['inst_name']; "
            "inst.parameters['param_name'].value = 'new_val'; "
            "api.de.db.invoke_parameter_changed_callback(inst, ['param_name'])` (this immediately "
            "recomputes derived PDK parameters and regenerates PCell layout artwork inside the "
            "transaction, so run() can read back updated params and inst.bbox "
            "(.x1/.y1/.x2/.y2) in ONE call without extra inspect loops). "
            "Return plain JSON primitives (str/float/dict/list; "
            "NEVER return Design/Instance/Param/BoxF objects). "
            "validate_code is optional: omit for routine parameter edits where run() returns "
            "readback values directly; when used, return {'status': 'passed', ...} "
            "using verified attrs only. "
            "AEDT tip: api exposes Hfss3dLayout methods directly in BOTH live_patch and "
            "copy_solve (use api.modeler, api.variable_manager, api.analyze_setup, api.post — "
            "do NOT rely on api.app in copy_solve). "
            "In live_patch, aedt_undo undoes 1 step "
            "(pass branch_name for atomic multi-step geometry edits). "
            "ADS copy_solve tip: opens context['workspace'] via "
            "api.de.open_workspace(context['workspace']), generates netlist via "
            "api.db.open_design('lib:cell:schematic', api.db.DesignMode.READ_ONLY)"
            ".generate_netlist(), runs keysight.edatoolbox.ads.CircuitSimulator()"
            ".run_netlist(netlist, output_dir=...), and reads .ds via "
            "keysight.ads.dataset.open(...); AEDT copy_solve runs on the staged .aedt copy "
            "and reads reports via api.post.get_solution_data(...). "
            "Long solves (EM/large circuits): copy_solve runs in an isolated sibling copy "
            "without locking the live window, exposes context['helpers'] "
            "(AnsysEM: configure_discrete_sweep, solve_and_extract_sparams, preflight_summary, "
            "emit_progress; ADS: run_schematic_sim, emit_progress), and promotes files written "
            "to context['artifact_root'] (plus auto summary.json / sparams.json / .sNp) "
            "into the job's output artifact_root for fast readback. "
            "Solver budget defaults: max_runtime_seconds (3600s AEDT / 1800s ADS) + "
            "stall_timeout_seconds (900s). Pass wait_seconds=20 only for quick circuit sims if "
            "you want inline completion; if eda.run returns state='running' (detached=True), "
            "report the job_id and current progress to the user and end the turn — "
            "do NOT spin-loop eda.job(action='wait')."
        ),
        "inputSchema": _obj_schema(
            {
                "eda": {"type": "string", "enum": ["ads", "ansysem"]},
                "code": {
                    "type": "string",
                    "minLength": 5,
                    "description": "Official Python code defining def run(api, context) -> dict.",
                },
                "mode": {"type": "string", "enum": ["inspect", "live_patch", "copy_solve"]},
                "summary": {
                    "type": "string",
                    "minLength": 3,
                    "maxLength": 240,
                    "description": "Short engineering summary of the operation.",
                },
                "validate_code": {
                    "type": "string",
                    "description": "Optional Python defining def validate(api, context) -> dict.",
                },
                "branch_name": {
                    "type": "string",
                    "description": (
                        "Optional sibling design/cell name inside the same open ADS library or "
                        "AEDT project (only when edit_policy='branch_design' or explicitly asked)."
                    ),
                },
                "node": {
                    "type": "string",
                    "description": "Optional target node_id for explicit cross-node routing.",
                },
                "connection": {
                    "type": "string",
                    "description": (
                        "Optional connection_id; inferred from Staged Batch, workspace, or focus."
                    ),
                },
                "workspace": {
                    "type": "string",
                    "description": (
                        "Optional explicit workspace/project path when not using Staged Batch."
                    ),
                },
                "cellview": {
                    "type": "string",
                    "description": (
                        "Optional explicit target cellview/design (e.g. 'my_lib:my_cell:layout' "
                        "or 'MyProject:MyDesign') when editing a non-active open design."
                    ),
                },
                "wait_seconds": {
                    "type": "integer",
                    "minimum": 0,
                    "maximum": 300,
                    "description": (
                        "Initial synchronous wait window (seconds) before detaching copy_solve "
                        "(never kills the remote solver; omit or pass 0 to detach immediately, "
                        "or pass 15-30 for quick circuit sims)."
                    ),
                },
                "max_runtime_seconds": {
                    "type": "integer",
                    "minimum": 30,
                    "maximum": 86400,
                    "description": (
                        "Remote solver execution budget in seconds for copy_solve "
                        "(default 3600s for AnsysEM, 1800s for ADS; independent of wait_seconds)."
                    ),
                },
                "stall_timeout_seconds": {
                    "type": "integer",
                    "minimum": 0,
                    "maximum": 86400,
                    "description": (
                        "No-progress watchdog in seconds for copy_solve (default 900s; 0 disables)."
                    ),
                },
                "consume_staging": {
                    "type": "boolean",
                    "description": (
                        "Optional: set true when this run completes the active staged batch "
                        "and should clear local and remote staging queues."
                    ),
                },
            },
            ("eda", "code", "mode", "summary"),
        ),
        "annotations": {"readOnlyHint": False, "destructiveHint": True, "openWorldHint": False},
    },
    {
        "name": "eda.job",
        "title": "Inspect, Accept, Rollback, Remember, or Cancel EDA Job",
        "description": (
            "Check or wait for a durable job's progress/metrics, rollback a live patch according "
            "to its reported rollback_mode, accept a patch (never implicitly saving the original "
            "project), promote a passed job's verified pitfall/recipe into version-scoped "
            "verified_memory (action='remember'), or cancel a running solve. "
            "Do NOT auto-call action='accept' or 'rollback' after a live_patch unless the user "
            "explicitly asks — leave live_patch jobs pending so the engineer can review and click "
            "Accept or Revert in the UI. For long detached copy_solve jobs, prefer "
            "action='status' or let the UI progress/completion notification handle waiting "
            "instead of polling action='wait'."
        ),
        "inputSchema": _obj_schema(
            {
                "job_id": {"type": "string", "minLength": 3, "maxLength": 128},
                "action": {
                    "type": "string",
                    "enum": ["status", "wait", "accept", "rollback", "cancel", "remember"],
                },
                "connection": {"type": "string"},
                "wait_seconds": {"type": "integer", "minimum": 1, "maximum": 300},
                "title": {
                    "type": "string",
                    "description": "Short title when action='remember'.",
                },
                "note": {
                    "type": "string",
                    "description": "Verified rule, pitfall, or takeaway when action='remember'.",
                },
            },
            ("job_id", "action"),
        ),
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
    },
]


def load_prompt_text(name: str) -> str:
    filename = f"{name}.md"
    path = Path(__file__).resolve().parent / "prompts" / filename
    if not path.is_file():
        raise KeyError(f"unknown prompt: {name}")
    return path.read_text(encoding="utf-8")


VNEXT_PROMPTS: list[dict[str, Any]] = [
    {
        "name": "ads-minimal",
        "description": "Minimal safety guardrails for Keysight ADS vNext official Python.",
        "arguments": [],
    },
    {
        "name": "ansysem-minimal",
        "description": "Minimal safety guardrails for Ansys AEDT/HFSS/PyEDB vNext workflows.",
        "arguments": [],
    },
]


def _validate_python_entrypoint(source: str, entrypoint: str) -> None:
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise ValueError(f"invalid Python syntax in {entrypoint} code: {exc.msg}") from exc
    has_fn = any(
        isinstance(node, ast.FunctionDef) and node.name == entrypoint for node in tree.body
    )
    if not has_fn:
        raise ValueError(f"code must define top-level function def {entrypoint}(api, context)")


def _extract_data(response: Mapping[str, Any]) -> dict[str, Any]:
    result = response.get("result")
    if not isinstance(result, Mapping):
        return {}
    data = result.get("data")
    unwrapped = dict(data) if isinstance(data, Mapping) else dict(result)
    if isinstance(unwrapped.get("bridge"), Mapping):
        return dict(unwrapped["bridge"])
    return unwrapped


class TargetResolutionError(ValueError):
    """Structured routing failure (ambiguous multi-target or locked focus guard)."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "ambiguous_target",
        details: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.details = dict(details or {})

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": "failed",
            "error": {
                "code": self.code,
                "message": str(self),
                **self.details,
            },
        }


class FocusStore:
    """Persistent soft/locked default focus target for zero-ambiguity daily workflows."""

    def __init__(self, path: str | Path, *, event_bus: EventBus | None = None) -> None:
        self.path = Path(path)
        self.events = event_bus
        self._lock = threading.RLock()

    @staticmethod
    def default_state() -> dict[str, Any]:
        return {
            "schema_version": 1,
            "mode": "auto",
            "locked": False,
            "edit_policy": "in_place",
            "connection_id": None,
            "node_id": None,
            "eda": None,
            "workspace": None,
            "label": None,
            "updated_at": None,
        }

    def get(self) -> dict[str, Any]:
        with self._lock:
            if not self.path.is_file():
                return self.default_state()
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if not isinstance(raw, Mapping):
                    return self.default_state()
                merged = self.default_state()
                merged.update({k: raw.get(k) for k in merged if k in raw})
                if merged.get("mode") not in {"auto", "focus"}:
                    merged["mode"] = "auto"
                if merged.get("edit_policy") not in VALID_EDIT_POLICIES:
                    merged["edit_policy"] = "in_place"
                merged["locked"] = bool(merged.get("locked")) and merged["mode"] == "focus"
                return merged
            except (OSError, ValueError):
                return self.default_state()

    def set(
        self,
        *,
        mode: str = "focus",
        connection_id: str | None = None,
        node_id: str | None = None,
        eda: str | None = None,
        workspace: str | None = None,
        label: str | None = None,
        locked: bool = False,
        edit_policy: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            existing = self.get()
            eff_policy = (
                edit_policy
                if edit_policy in VALID_EDIT_POLICIES
                else (
                    existing.get("edit_policy")
                    if existing.get("edit_policy") in VALID_EDIT_POLICIES
                    else "in_place"
                )
            )
            if edit_policy is not None and edit_policy not in VALID_EDIT_POLICIES:
                raise ValueError(f"edit_policy must be one of {VALID_EDIT_POLICIES}")
            if mode == "auto" or not connection_id:
                state = self.default_state()
                state["edit_policy"] = eff_policy
                state["updated_at"] = utc_now()
            else:
                state = {
                    "schema_version": 1,
                    "mode": "focus",
                    "locked": bool(locked),
                    "edit_policy": eff_policy,
                    "connection_id": str(connection_id),
                    "node_id": str(node_id) if node_id else None,
                    "eda": normalize_eda_short(eda) if eda else None,
                    "workspace": str(workspace).strip() or None if workspace else None,
                    "label": str(label).strip() or None if label else None,
                    "updated_at": utc_now(),
                }
            self._write(state)
            if self.events is not None:
                self.events.publish("focus.updated", {"focus": state})
            return state

    def clear(self) -> dict[str, Any]:
        return self.set(mode="auto")

    def _write(self, state: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(self.path)


def _resolve_workspace_target(workspace: str | None, short_eda: str | None) -> str | None:
    """Read optional project-level .eda-target.json pinned connection_id."""
    if not workspace:
        return None
    try:
        base = Path(workspace)
    except OSError:
        return None
    for cand_dir in (base, base.parent):
        cfg = cand_dir / ".eda-target.json"
        if not cfg.is_file():
            continue
        try:
            data = json.loads(cfg.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, Mapping):
            continue
        if short_eda and isinstance(data.get(short_eda), str) and data[short_eda].strip():
            return data[short_eda].strip()
        if isinstance(data.get("connection_id"), str) and data["connection_id"].strip():
            return data["connection_id"].strip()
    return None


class VNextControlPlane:
    """Single source of truth for vNext staging sync, 4 primitives, topology, and durable jobs."""

    def __init__(
        self,
        registry: ConnectionRegistry | None = None,
        *,
        staging: StagingStore | None = None,
        jobs: VNextJobStore | None = None,
        focus: FocusStore | None = None,
        memory: VerifiedMemoryStore | None = None,
        event_bus: EventBus | None = None,
        transport_factory: Callable[[ConnectionSpec], Transport] | None = None,
        state_dir: str | Path | None = None,
        clipboard_writer: Callable[[str], bool] | None = None,
    ) -> None:
        base_dir = Path(state_dir) if state_dir is not None else runtime_home()
        self.registry = registry or ConnectionRegistry()
        self.events = event_bus or (staging.events if staging is not None else EventBus())
        self.staging = staging or StagingStore(
            base_dir / "vnext-staging.json", event_bus=self.events
        )
        self.focus = focus or FocusStore(base_dir / "vnext-focus.json", event_bus=self.events)
        self.jobs = jobs or VNextJobStore(base_dir / "vnext-jobs.sqlite3")
        self.memory = memory or VerifiedMemoryStore(base_dir / "verified-memory.sqlite3")
        self._transport_factory = transport_factory
        self._clipboard_writer = clipboard_writer
        self._transports: dict[str, Transport] = {}
        self._transport_lock = threading.RLock()
        self._live_cache: dict[str, dict[str, Any]] = {}
        self._live_cache_lock = threading.RLock()
        self._backoff: dict[str, tuple[int, float]] = {}
        self._job_sync_lock = threading.Lock()

    def close(self) -> None:
        with self._transport_lock:
            for transport in self._transports.values():
                with contextlib.suppress(Exception):
                    transport.close()
            self._transports.clear()
        self.jobs.close()
        self.memory.close()

    def _get_transport(self, spec: ConnectionSpec) -> Transport:
        with self._transport_lock:
            transport = self._transports.get(spec.connection_id)
            if transport is None:
                transport = (
                    self._transport_factory(spec)
                    if self._transport_factory is not None
                    else spec.open()
                )
                self._transports[spec.connection_id] = transport
            return transport

    def _drop_transport(self, connection_id: str) -> None:
        with self._transport_lock:
            transport = self._transports.pop(connection_id, None)
            if transport is not None:
                with contextlib.suppress(Exception):
                    transport.close()

    def _request(
        self,
        spec: ConnectionSpec,
        *,
        operation: str,
        payload: dict[str, Any],
        purpose: str,
        idempotency_key: str | None = None,
        target_extra: Mapping[str, Any] | None = None,
        timeout_seconds: float | None = None,
    ) -> ResponseEnvelope:
        target: dict[str, Any] = {
            "eda": spec.eda,
            "connection_id": spec.connection_id,
            **(dict(target_extra) if target_extra else {}),
        }
        envelope = RequestEnvelope(
            purpose=purpose[:240],
            target=target,
            operation=operation,
            payload=payload,
            idempotency_key=idempotency_key,
        )
        transport = self._get_transport(spec)
        try:
            if timeout_seconds is not None:
                sig = inspect.signature(transport.request)
                if "timeout_seconds" in sig.parameters:
                    return transport.request(envelope, timeout_seconds=timeout_seconds)
            return transport.request(envelope)
        except Exception:
            self._drop_transport(spec.connection_id)
            raise

    def _candidate_dict(self, spec: ConnectionSpec) -> dict[str, Any]:
        return {
            "connection_id": spec.connection_id,
            "node_id": spec.effective_node_id(),
            "kind": spec.kind,
            "host": spec.host,
            "eda": normalize_eda_short(spec.eda) or spec.eda,
            "label": spec.label or spec.version or spec.connection_id,
            "version": spec.version,
            "install_root": spec.install_root,
        }

    def _check_focus_lock(self, spec: ConnectionSpec, *, mutating: bool) -> None:
        if not mutating:
            return
        cur_focus = self.focus.get()
        if (
            cur_focus.get("mode") == "focus"
            and cur_focus.get("locked")
            and cur_focus.get("connection_id")
            and cur_focus["connection_id"] != spec.connection_id
        ):
            raise TargetResolutionError(
                f"Focus is locked to {cur_focus['connection_id']}; unlock focus before mutating "
                f"{spec.connection_id}",
                code="focus_locked",
                details={
                    "locked_connection_id": cur_focus["connection_id"],
                    "requested_connection_id": spec.connection_id,
                    "focus": cur_focus,
                },
            )

    def _resolve_connection(
        self,
        *,
        eda: str | None = None,
        connection: str | None = None,
        node: str | None = None,
        workspace: str | None = None,
        mutating: bool = False,
    ) -> ConnectionSpec:
        vendor = eda_vendor_name(eda)
        short_eda = normalize_eda_short(eda)

        # Level 1: Explicit connection_id always wins (subject to hard lock if mutating).
        if connection:
            spec = self.registry.resolve(connection_id=connection, eda=vendor)
            self._check_focus_lock(spec, mutating=mutating)
            return spec

        all_specs = self.registry.list()
        eda_specs = [s for s in all_specs if not vendor or s.eda == vendor]

        # Level 2: Explicit node_id (cross-node routing via Prompt).
        if node:
            node_key = node.strip().lower()
            node_matches = [
                s
                for s in eda_specs
                if s.effective_node_id().lower() == node_key
                or (s.host and s.host.lower() == node_key)
            ]
            if len(node_matches) == 1:
                self._check_focus_lock(node_matches[0], mutating=mutating)
                return node_matches[0]
            if len(node_matches) > 1:
                cur_focus = self.focus.get()
                if cur_focus.get("mode") == "focus" and cur_focus.get("connection_id"):
                    focused = next(
                        (s for s in node_matches if s.connection_id == cur_focus["connection_id"]),
                        None,
                    )
                    if focused is not None:
                        self._check_focus_lock(focused, mutating=mutating)
                        return focused
                raise TargetResolutionError(
                    f"Node '{node}' has {len(node_matches)} matching {short_eda or 'EDA'} "
                    "installs; specify connection_id explicitly.",
                    code="ambiguous_target",
                    details={"candidates": [self._candidate_dict(s) for s in node_matches]},
                )
            raise ValueError(f"No {short_eda or 'EDA'} connection registered on node '{node}'")

        # Level 3: Active Staged Batch (Ctrl+Shift+A GUI selection anchor).
        batch = self.staging.snapshot()
        staged_conns = {
            str(g.get("connection_id"))
            for g in batch.get("groups", [])
            if g.get("connection_id")
            and (short_eda is None or normalize_eda_short(g.get("eda")) == short_eda)
        }
        if len(staged_conns) == 1:
            spec = self.registry.resolve(connection_id=next(iter(staged_conns)), eda=vendor)
            self._check_focus_lock(spec, mutating=mutating)
            return spec

        # Level 4: Workspace-level .eda-target.json binding.
        ws_conn = _resolve_workspace_target(workspace, short_eda)
        if ws_conn:
            spec = self.registry.resolve(connection_id=ws_conn, eda=vendor)
            self._check_focus_lock(spec, mutating=mutating)
            return spec

        # Level 5: Soft / Locked Focus target matching requested EDA.
        cur_focus = self.focus.get()
        if cur_focus.get("mode") == "focus" and cur_focus.get("connection_id"):
            focused = next(
                (s for s in eda_specs if s.connection_id == cur_focus["connection_id"]), None
            )
            if focused is not None:
                self._check_focus_lock(focused, mutating=mutating)
                return focused

        # Level 6: Unique single match (zero-config pass-through).
        if len(eda_specs) == 1:
            self._check_focus_lock(eda_specs[0], mutating=mutating)
            return eda_specs[0]

        # Level 7: Multi-target ambiguity safety guard (never guess silently).
        if len(eda_specs) > 1:
            raise TargetResolutionError(
                f"{short_eda or 'requested EDA'} matches {len(eda_specs)} connections; "
                "set a default focus or pass connection / node explicitly.",
                code="ambiguous_target",
                details={"candidates": [self._candidate_dict(s) for s in eda_specs]},
            )
        return self.registry.resolve(eda=vendor)

    def _candidate_connections(
        self,
        *,
        eda: str | None = None,
        connection: str | None = None,
        node: str | None = None,
    ) -> list[ConnectionSpec]:
        vendor = eda_vendor_name(eda)
        if connection:
            return [self.registry.resolve(connection_id=connection, eda=vendor)]
        items = self.registry.list()
        if vendor:
            items = [item for item in items if item.eda == vendor]
        if node:
            node_key = node.strip().lower()
            items = [
                item
                for item in items
                if item.effective_node_id().lower() == node_key
                or (item.host and item.host.lower() == node_key)
            ]
        return items

    def set_focus(
        self,
        *,
        mode: str = "focus",
        connection_id: str | None = None,
        workspace: str | None = None,
        locked: bool = False,
        edit_policy: str | None = None,
    ) -> dict[str, Any]:
        if mode == "auto" or not connection_id:
            return self.focus.set(mode="auto", edit_policy=edit_policy)
        spec = self.registry.resolve(connection_id=connection_id)
        short = normalize_eda_short(spec.eda) or spec.eda
        ws_name = Path(workspace).name if workspace else None
        ver_lbl = spec.label or spec.version or spec.connection_id
        label = f"{ver_lbl} · {ws_name}" if ws_name else ver_lbl
        return self.focus.set(
            mode="focus",
            connection_id=spec.connection_id,
            node_id=spec.effective_node_id(),
            eda=short,
            workspace=workspace,
            label=label,
            locked=bool(locked),
            edit_policy=edit_policy,
        )

    def topology(self, *, refresh: bool = False) -> dict[str, Any]:
        """Build unified Node -> Installs -> Live Sessions topology tree + Focus state."""
        if refresh:
            self.sync_remote_staging()
        nodes = self.registry.list_nodes()
        cur_focus = self.focus.get()
        # Auto-heal stale focus if its connection was removed.
        registered_ids = {s.connection_id for s in self.registry.list()}
        if (
            cur_focus.get("mode") == "focus"
            and cur_focus.get("connection_id")
            and cur_focus["connection_id"] not in registered_ids
        ):
            cur_focus = self.focus.clear()

        reachable_count = 0
        live_session_count = 0
        install_count = 0
        with self._live_cache_lock:
            cache_snap = dict(self._live_cache)

        for node_obj in nodes:
            node_reachable = False
            for inst in node_obj["installs"]:
                install_count += 1
                cid = inst["connection_id"]
                live = cache_snap.get(cid)
                if live:
                    inst["reachable"] = bool(live.get("reachable"))
                    if live.get("version"):
                        inst["version"] = live["version"]
                        if inst["label"] == cid:
                            inst["label"] = live["version"]
                    inst["active_session"] = live.get("active_session")
                    inst["live_sessions"] = live.get("live_sessions") or []
                    inst["error"] = live.get("error")
                    inst["checked_at"] = live.get("checked_at")
                else:
                    inst["reachable"] = None
                    inst["active_session"] = None
                    inst["live_sessions"] = []
                if inst["reachable"]:
                    reachable_count += 1
                    node_reachable = True
                sessions = inst.get("live_sessions") or []
                if sessions:
                    live_session_count += len(sessions)
                elif inst.get("active_session"):
                    live_session_count += 1
            node_obj["reachable"] = node_reachable

        return {
            "focus": cur_focus,
            "nodes": nodes,
            "summary": {
                "node_count": len(nodes),
                "install_count": install_count,
                "reachable_count": reachable_count,
                "live_session_count": live_session_count,
            },
        }

    def _probe_one_connection(
        self,
        spec: ConnectionSpec,
        *,
        respect_backoff: bool,
        probe_timeout_seconds: float | None,
        include_manifest: bool = False,
    ) -> tuple[dict[str, Any], dict[tuple[str, str], str]]:
        short = normalize_eda_short(spec.eda) or spec.eda
        now = time.monotonic()
        with self._live_cache_lock:
            failures, retry_at = self._backoff.get(spec.connection_id, (0, 0.0))
            cached = self._live_cache.get(spec.connection_id)
        if (
            not include_manifest
            and respect_backoff
            and failures > 0
            and now < retry_at
            and cached is not None
        ):
            return dict(cached), {}

        view: dict[str, Any] = {
            "connection_id": spec.connection_id,
            "node_id": spec.effective_node_id(),
            "eda": short,
            "kind": spec.kind,
            "host": spec.host,
            "label": spec.label or spec.version or spec.connection_id,
            "install_root": spec.install_root,
            "reachable": False,
            "active_session": None,
        }
        fps_out: dict[tuple[str, str], str] = {}
        try:
            dismissed_ids = self.staging.dismissed_origin_ids(spec.connection_id)
            req_payload: dict[str, Any] = {"mutating": False}
            if dismissed_ids:
                req_payload["dismissed_origin_ids"] = dismissed_ids
            if include_manifest:
                req_payload["include_manifest"] = True
            resp = self._request(
                spec,
                operation="vnext.context",
                payload=req_payload,
                purpose=f"Sync vNext context and staging from {spec.connection_id}",
                timeout_seconds=probe_timeout_seconds,
            )
            if resp.status == "passed":
                data = _extract_data(resp.to_dict())
                view["reachable"] = True
                active_session = data.get("active_session")
                if (
                    not include_manifest
                    and isinstance(active_session, dict)
                    and "design_manifest" not in active_session
                    and isinstance(cached, dict)
                    and isinstance(cached.get("active_session"), dict)
                    and "design_manifest" in cached["active_session"]
                ):
                    prev_active = cached["active_session"]
                    if (
                        prev_active.get("display") == active_session.get("display")
                        and prev_active.get("workspace") == active_session.get("workspace")
                        and prev_active.get("project") == active_session.get("project")
                    ):
                        active_session = {
                            **active_session,
                            "design_manifest": prev_active["design_manifest"],
                        }
                view["active_session"] = active_session
                if "live_sessions" in data:
                    view["live_sessions"] = data.get("live_sessions")
                view["version"] = data.get("version") or spec.version
                if "docs_ready" in data:
                    view["docs_ready"] = bool(data["docs_ready"])
                fps = data.get("fingerprints") or {}
                if isinstance(fps, Mapping):
                    for raw_key, fp in fps.items():
                        if isinstance(raw_key, str) and "|" in raw_key:
                            ws, cv = raw_key.split("|", 1)
                            fps_out[(ws, cv)] = str(fp)
                elif isinstance(fps, list):
                    for item in fps:
                        if isinstance(item, Mapping):
                            fps_out[
                                (
                                    str(item.get("workspace") or ""),
                                    str(item.get("cellview") or ""),
                                )
                            ] = str(item.get("fingerprint") or "")
                remote_batch = data.get("staged_batch")
                if isinstance(remote_batch, Mapping):
                    raw_groups = remote_batch.get("groups")
                    if isinstance(raw_groups, list):
                        owned_groups = [
                            g
                            for g in raw_groups
                            if isinstance(g, Mapping)
                            and (normalize_eda_short(str(g.get("eda") or short)) or short) == short
                        ]
                        filtered_batch = {**dict(remote_batch), "groups": owned_groups}
                    else:
                        filtered_batch = remote_batch
                    merge_res = self.staging.merge_remote_batch(
                        connection_id=spec.connection_id,
                        eda=short,
                        remote_batch=filtered_batch,
                    )
                    clip_text = merge_res.get("clipboard_text")
                    if clip_text and self._clipboard_writer is not None:
                        copied = False
                        with contextlib.suppress(Exception):
                            copied = bool(self._clipboard_writer(str(clip_text)))
                        if copied:
                            self.events.publish(
                                "staging.copied",
                                {
                                    "connection_id": spec.connection_id,
                                    "copy_intent": merge_res.get("copy_intent"),
                                    "text": clip_text,
                                },
                            )
            else:
                view["error"] = (resp.error or {}).get("message") or resp.status
        except Exception as exc:
            view["error"] = str(exc)

        view["checked_at"] = utc_now()
        with self._live_cache_lock:
            self._live_cache[spec.connection_id] = dict(view)
            if view["reachable"]:
                self._backoff.pop(spec.connection_id, None)
            else:
                new_fail = failures + 1
                delay = min(30.0, 5.0 * (2 ** min(new_fail - 1, 3)))
                self._backoff[spec.connection_id] = (new_fail, time.monotonic() + delay)
        return view, fps_out

    def sync_remote_staging(
        self,
        *,
        eda: str | None = None,
        connection: str | None = None,
        node: str | None = None,
        respect_backoff: bool = False,
        probe_timeout_seconds: float | None = 10.0,
        include_manifest: bool = False,
    ) -> tuple[list[dict[str, Any]], dict[tuple[str, str], str]]:
        """Probe candidate connections in parallel, merge staging, and collect fingerprints."""
        candidates = self._candidate_connections(eda=eda, connection=connection, node=node)
        if not candidates:
            return [], {}
        if len(candidates) == 1:
            view, fps = self._probe_one_connection(
                candidates[0],
                respect_backoff=respect_backoff,
                probe_timeout_seconds=probe_timeout_seconds,
                include_manifest=include_manifest,
            )
            return [view], fps

        connection_views: list[dict[str, Any]] = []
        live_fingerprints: dict[tuple[str, str], str] = {}
        max_workers = min(8, len(candidates))
        with concurrent.futures.ThreadPoolExecutor(
            max_workers=max_workers, thread_name_prefix="eda-sync"
        ) as pool:
            futures = [
                pool.submit(
                    self._probe_one_connection,
                    spec,
                    respect_backoff=respect_backoff,
                    probe_timeout_seconds=probe_timeout_seconds,
                    include_manifest=include_manifest,
                )
                for spec in candidates
            ]
            for fut in futures:
                view, fps = fut.result()
                connection_views.append(view)
                live_fingerprints.update(fps)
        return connection_views, live_fingerprints

    # ── Primitive 1: eda.context ──────────────────────────────────────────────

    def context(
        self,
        *,
        eda: str | None = None,
        connection: str | None = None,
        node: str | None = None,
        refs: Sequence[str] | None = None,
    ) -> dict[str, Any]:
        connections, live_fingerprints = self.sync_remote_staging(
            eda=eda,
            connection=connection,
            node=node,
            probe_timeout_seconds=25.0,
            include_manifest=True,
        )
        batch = self.staging.snapshot()
        drift_warnings = self.staging.check_drift(live_fingerprints, connection_id=connection)
        topo = self.topology(refresh=False)
        out: dict[str, Any] = {
            "status": "ok",
            "focus": topo["focus"],
            "nodes": topo["nodes"],
            "connections": connections,
            "staged_batch": batch,
            "recent_refs": self.staging.recent_refs(limit=20),
            "drift_warnings": drift_warnings,
        }
        if refs:
            out["resolved_refs"] = self.staging.resolve_refs(refs)
        return out

    # ── Primitive 2: eda.docs ─────────────────────────────────────────────────

    def docs(
        self,
        *,
        eda: str,
        query: str,
        scope: str = "all",
        limit: int = 5,
        connection: str | None = None,
        node: str | None = None,
    ) -> dict[str, Any]:
        short_eda = normalize_eda_short(eda)
        if not short_eda:
            raise ValueError("eda is required")
        if scope not in {"all", "docs", "symbol"}:
            raise ValueError("scope must be all, docs, or symbol")
        limit = max(1, min(int(limit), 20))
        spec = self._resolve_connection(
            eda=short_eda, connection=connection, node=node, mutating=False
        )

        hits: list[dict[str, Any]] = []
        symbols: list[dict[str, Any]] = []
        snippets: list[dict[str, Any]] = []
        version: str | None = None
        warnings: list[str] = []

        if scope in {"all", "docs"}:
            resp = self._request(
                spec,
                operation="docs.query",
                payload={"mutating": False, "query": query, "limit": limit},
                purpose=f"Query {short_eda} documentation for {query[:120]}",
            )
            if resp.status == "passed":
                data = _extract_data(resp.to_dict())
                if isinstance(data.get("bridge"), Mapping):
                    data = dict(data["bridge"])
                version = (
                    data.get("version")
                    or data.get("ads_version")
                    or data.get("aedt_version")
                    or (data.get("instance") or {}).get("product_version")
                )
                raw_hits = (
                    data.get("results")
                    or data.get("hits")
                    or data.get("matches")
                    or data.get("items")
                    or []
                )
                if isinstance(raw_hits, list):
                    hits = raw_hits[:limit]
                raw_snippets = data.get("snippets") or []
                if isinstance(raw_snippets, list):
                    snippets = raw_snippets[:limit]
            else:
                warnings.append(f"docs.query failed: {(resp.error or {}).get('message')}")

        if scope in {"all", "symbol"}:
            resp = self._request(
                spec,
                operation="docs.symbol",
                payload={"mutating": False, "query": query, "symbol": query, "limit": limit},
                purpose=f"Inspect {short_eda} SDK symbol for {query[:120]}",
            )
            if resp.status == "passed":
                data = _extract_data(resp.to_dict())
                if isinstance(data.get("bridge"), Mapping):
                    data = dict(data["bridge"])
                if not version:
                    version = (
                        data.get("version")
                        or data.get("sdk_version")
                        or (data.get("instance") or {}).get("product_version")
                    )
                raw_syms = (
                    data.get("symbols")
                    or data.get("matches")
                    or data.get("results")
                    or data.get("items")
                    or []
                )
                if isinstance(raw_syms, list):
                    symbols = raw_syms[:limit]
                elif data.get("signature") or data.get("docstring"):
                    symbols = [data]
            else:
                if scope == "symbol":
                    warnings.append(f"docs.symbol failed: {(resp.error or {}).get('message')}")

        effective_version = version or spec.version
        verified_mem = self.memory.search(
            query, eda=short_eda, version=effective_version, limit=min(3, limit)
        )
        return {
            "status": "ok" if (hits or symbols or verified_mem or not warnings) else "error",
            "connection_id": spec.connection_id,
            "eda": short_eda,
            "version": effective_version,
            "query": query,
            "scope": scope,
            "hits": hits,
            "symbols": symbols,
            "snippets": snippets,
            "verified_memory": verified_mem,
            **({"warnings": warnings} if warnings else {}),
        }

    # ── Primitive 3: eda.run ──────────────────────────────────────────────────

    def run(
        self,
        *,
        eda: str,
        code: str,
        mode: str,
        summary: str,
        validate_code: str | None = None,
        branch_name: str | None = None,
        connection: str | None = None,
        node: str | None = None,
        workspace: str | None = None,
        cellview: str | None = None,
        wait_seconds: int | None = None,
        max_runtime_seconds: int | None = None,
        stall_timeout_seconds: int | None = None,
        consume_staging: bool = False,
    ) -> dict[str, Any]:
        short_eda = normalize_eda_short(eda)
        if not short_eda:
            raise ValueError("eda is required")
        if mode not in {"inspect", "live_patch", "copy_solve"}:
            raise ValueError("mode must be 'inspect', 'live_patch', or 'copy_solve'")
        is_mutating = mode != "inspect"
        summary_clean = str(summary or "").strip()
        if not 3 <= len(summary_clean) <= 240:
            raise ValueError("summary must contain 3..240 characters")
        _validate_python_entrypoint(code, "run")
        if validate_code:
            _validate_python_entrypoint(validate_code, "validate")

        try:
            spec = self._resolve_connection(
                eda=short_eda,
                connection=connection,
                node=node,
                workspace=workspace,
                mutating=is_mutating,
            )
        except TargetResolutionError as exc:
            return exc.to_dict()

        # Sync remote staging and verify fingerprint consistency before mutating.
        _, live_fingerprints = self.sync_remote_staging(connection=spec.connection_id)
        batch = self.staging.snapshot()
        relevant_groups = [
            g
            for g in batch.get("groups", [])
            if g.get("connection_id") in {None, spec.connection_id}
            and normalize_eda_short(g.get("eda")) == short_eda
        ]
        drift_warnings = self.staging.check_drift(
            live_fingerprints, connection_id=spec.connection_id
        )
        if is_mutating and drift_warnings:
            return {
                "status": "failed",
                "error": {
                    "code": "fingerprint_drift",
                    "message": (
                        "Staged cellview fingerprint drifted from live EDA state; "
                        "re-capture before editing."
                    ),
                },
                "connection_id": spec.connection_id,
                "eda": short_eda,
                "drift_warnings": drift_warnings,
            }

        # Deterministic server-managed idempotency key for mutating runs; fresh key for inspect.
        if mode == "inspect":
            idempotency_key = f"vnext-inspect-{uuid.uuid4().hex[:20]}"
        else:
            key_seed = json.dumps(
                {
                    "connection_id": spec.connection_id,
                    "eda": short_eda,
                    "mode": mode,
                    "code_sha256": hashlib.sha256(code.encode("utf-8")).hexdigest(),
                    "validate_sha256": (
                        hashlib.sha256(validate_code.encode("utf-8")).hexdigest()
                        if validate_code
                        else None
                    ),
                    "batch_id": batch.get("batch_id") if relevant_groups else None,
                    "fingerprints": [g.get("cellview_fingerprint") for g in relevant_groups],
                    "workspace": workspace,
                    "cellview": str(cellview).strip() if cellview else None,
                    "branch_name": str(branch_name).strip() if branch_name else None,
                },
                sort_keys=True,
                separators=(",", ":"),
            )
            idempotency_key = "vnext-" + hashlib.sha256(key_seed.encode("utf-8")).hexdigest()[:24]

            existing = self.jobs.find_by_idempotency_key(idempotency_key)
            if (
                existing is not None
                and not existing["rolled_back"]
                and existing["state"] not in {"failed", "cancelled"}
            ):
                payload = existing["payload"]
                return {
                    "job_id": existing["job_id"],
                    "connection_id": existing["connection_id"],
                    "eda": existing["eda"],
                    "mode": existing["mode"],
                    "status": existing["state"],
                    "deduplicated": True,
                    "summary": existing["summary"],
                    "diff_summary": payload.get("diff_summary"),
                    "rollback_mode": existing["rollback_mode"],
                    **(
                        {"rollback_scope": payload["rollback_scope"]}
                        if payload.get("rollback_scope")
                        else {}
                    ),
                    **(
                        {"rollback_warning": payload["rollback_warning"]}
                        if payload.get("rollback_warning")
                        else {}
                    ),
                    **(
                        {"pre_modified": payload["pre_modified"]}
                        if "pre_modified" in payload
                        else {}
                    ),
                    "rollback_ready": existing["rollback_ready"],
                    "metrics": payload.get("metrics"),
                    "artifacts": payload.get("artifacts", []),
                    "evidence_paths": payload.get("evidence_paths", []),
                    **(
                        {"output_workspace": payload["output_workspace"]}
                        if payload.get("output_workspace")
                        else {}
                    ),
                    **(
                        {"artifact_root": payload["artifact_root"]}
                        if payload.get("artifact_root")
                        else {}
                    ),
                    "program_result": payload.get("program_result"),
                    "validation_result": payload.get("validation_result"),
                }
            if existing is not None:
                idempotency_key = f"{idempotency_key}-r-{uuid.uuid4().hex[:6]}"

        patch_id = "patch_" + idempotency_key[-16:]
        cur_focus = self.focus.get()
        focus_ws = (
            str(cur_focus.get("workspace"))
            if cur_focus.get("mode") == "focus"
            and cur_focus.get("connection_id") == spec.connection_id
            and cur_focus.get("workspace")
            else None
        )
        with self._live_cache_lock:
            live_sess = (self._live_cache.get(spec.connection_id) or {}).get("active_session")
        active_ws = None
        if isinstance(live_sess, Mapping):
            raw_ws = live_sess.get("workspace") or live_sess.get("project")
            if isinstance(raw_ws, str) and raw_ws.strip():
                active_ws = raw_ws.strip()
        inferred_workspace = (
            workspace
            or next(
                (str(g.get("workspace")) for g in relevant_groups if g.get("workspace")),
                None,
            )
            or focus_ws
            or active_ws
        )
        unique_cellviews = sorted(
            {str(g.get("cellview")).strip() for g in relevant_groups if g.get("cellview")}
        )
        explicit_cellview = str(cellview).strip() if cellview else None
        live_cellview = (
            str(live_sess.get("cellview")).strip()
            if isinstance(live_sess, Mapping)
            and isinstance(live_sess.get("cellview"), str)
            and str(live_sess.get("cellview")).strip()
            else None
        )
        same_live_ws = live_cellview is not None and (
            not workspace
            or not active_ws
            or os.path.normcase(str(workspace).rstrip("\\/"))
            == os.path.normcase(str(active_ws).rstrip("\\/"))
        )
        inferred_cellview = (
            explicit_cellview
            or (unique_cellviews[0] if len(unique_cellviews) == 1 else None)
            or (live_cellview if (same_live_ws and not unique_cellviews) else None)
        )

        job = self.jobs.create(
            idempotency_key=idempotency_key,
            connection_id=spec.connection_id,
            eda=short_eda,
            mode=mode,
            summary=summary_clean,
            state="running",
            rollback_mode="none",
            rollback_ready=False,
            remote_patch_id=patch_id,
            batch_id=batch.get("batch_id") if relevant_groups else None,
            payload={
                "workspace": inferred_workspace,
                "cellview": inferred_cellview,
                "group_ids": [g.get("group_id") for g in relevant_groups],
                "code": code[:4000],
            },
        )
        self.events.publish(
            "job.progress",
            {
                "job_id": job["job_id"],
                "connection_id": spec.connection_id,
                "eda": short_eda,
                "mode": mode,
                "state": "running",
                "summary": summary_clean,
            },
        )

        effective_wait = (
            int(wait_seconds) if wait_seconds is not None else (60 if mode == "live_patch" else 0)
        )
        default_budget = 3600 if short_eda == "ansysem" else 1800
        effective_max_runtime = (
            max(30, min(int(max_runtime_seconds), 86400))
            if max_runtime_seconds is not None
            else default_budget
        )
        effective_stall = (
            max(0, min(int(stall_timeout_seconds), 86400))
            if stall_timeout_seconds is not None
            else 900
        )
        wire_payload: dict[str, Any] = {
            "mutating": is_mutating,
            "mode": mode,
            "code": code,
            "validate_code": validate_code,
            "branch_name": str(branch_name).strip() or None if branch_name else None,
            "summary": summary_clean,
            "patch_id": patch_id,
            "workspace": inferred_workspace,
            "cellview": inferred_cellview,
            "cellviews": unique_cellviews,
            "staged_batch": (
                {
                    "batch_id": batch.get("batch_id"),
                    "global_note": batch.get("global_note"),
                    "groups": relevant_groups,
                }
                if relevant_groups
                else None
            ),
            "wait_seconds": effective_wait,
            "max_runtime_seconds": effective_max_runtime,
            "stall_timeout_seconds": effective_stall,
        }

        try:
            resp = self._request(
                spec,
                operation="vnext.inspect" if mode == "inspect" else "vnext.run",
                payload=wire_payload,
                purpose=summary_clean,
                idempotency_key=idempotency_key,
            )
            resp_dict = resp.to_dict()
        except Exception as exc:
            self.jobs.update(
                job["job_id"],
                state="uncertain",
                payload_updates={"error": {"code": type(exc).__name__, "message": str(exc)}},
            )
            self.events.publish(
                "job.progress",
                {
                    "job_id": job["job_id"],
                    "state": "uncertain",
                    "error": str(exc),
                },
            )
            raise

        data = _extract_data(resp_dict)
        projected = project_run(resp_dict)
        remote_job_id = data.get("remote_job_id") or projected.get("job_id")
        state = str(data.get("state") or resp_dict.get("status") or "failed")
        rollback_mode = str(data.get("rollback_mode") or "none")
        if rollback_mode not in VALID_ROLLBACK_MODES:
            rollback_mode = "none"
        rollback_ready = bool(data.get("rollback_ready", False)) and rollback_mode != "none"
        remote_patch_id = str(data.get("patch_id") or patch_id)

        rollback_scope = str(
            data.get("rollback_scope") or ("none" if rollback_mode == "none" else "")
        )
        rollback_warning = data.get("rollback_warning")
        payload_updates = {
            "diff_summary": data.get("diff_summary") or summary_clean,
            "metrics": data.get("metrics"),
            "artifacts": data.get("artifacts") or resp_dict.get("result", {}).get("artifacts", []),
            "evidence_paths": data.get("evidence_paths") or [],
            "program_result": data.get("program_result"),
            "validation_result": data.get("validation_result"),
            "progress": data.get("progress"),
            "elapsed_seconds": data.get("elapsed_seconds"),
            "max_runtime_seconds": effective_max_runtime,
            "stall_timeout_seconds": effective_stall,
            "workspace": data.get("workspace") or inferred_workspace,
            "cellview": data.get("cellview") or inferred_cellview,
            "error": resp_dict.get("error"),
        }
        out_ws = data.get("output_workspace") or data.get("output_project")
        if out_ws:
            payload_updates["output_workspace"] = out_ws
        if data.get("artifact_root"):
            payload_updates["artifact_root"] = data.get("artifact_root")
        if rollback_scope:
            payload_updates["rollback_scope"] = rollback_scope
        if rollback_warning:
            payload_updates["rollback_warning"] = str(rollback_warning)
        if "pre_modified" in data:
            payload_updates["pre_modified"] = bool(data["pre_modified"])
        if mode == "inspect":
            rollback_mode = "none"
            rollback_ready = False
            payload_updates["rollback_scope"] = "none"
        updated = self.jobs.update(
            job["job_id"],
            state=state,
            rollback_mode=rollback_mode,
            rollback_ready=rollback_ready,
            accepted=True if mode == "inspect" else None,
            remote_job_id=str(remote_job_id) if remote_job_id else None,
            remote_patch_id=remote_patch_id,
            payload_updates=payload_updates,
        )

        if (
            mode == "live_patch"
            and state == "passed"
            and rollback_mode in {"revert_unsaved", "aedt_undo", "transaction", "delete_branch"}
        ):
            superseded = self.jobs.supersede_open_in_place_patches(
                connection_id=spec.connection_id,
                cellview=payload_updates.get("cellview"),
                new_job_id=updated["job_id"],
                rollback_mode=rollback_mode,
            )
            for sup in superseded:
                self.events.publish(
                    "job.progress",
                    {
                        "job_id": sup["job_id"],
                        "connection_id": spec.connection_id,
                        "eda": short_eda,
                        "mode": sup["mode"],
                        "state": sup["state"],
                        "accepted": True,
                        "rollback_ready": False,
                        "superseded_by": updated["job_id"],
                    },
                )

        self.events.publish(
            "job.progress",
            {
                "job_id": updated["job_id"],
                "connection_id": spec.connection_id,
                "eda": short_eda,
                "mode": mode,
                "state": state,
                "summary": summary_clean,
                "progress": payload_updates.get("progress"),
                "elapsed_seconds": payload_updates.get("elapsed_seconds"),
                "metrics": payload_updates["metrics"],
            },
        )
        if (
            mode == "copy_solve"
            and remote_job_id
            and state in {"queued", "running", "accepted"}
            and effective_wait > 0
        ):
            inline_deadline = time.monotonic() + min(int(effective_wait), 300)
            while updated["state"] in {"queued", "running", "accepted"}:
                remaining = inline_deadline - time.monotonic()
                if remaining <= 0:
                    break
                time.sleep(min(1.0, remaining))
                updated, _ = self._poll_job_once(updated, spec=spec)
            state = updated["state"]
            payload_updates = dict(updated.get("payload") or payload_updates)
            rollback_mode = updated["rollback_mode"]
            rollback_ready = updated["rollback_ready"]

        if mode == "live_patch" and state == "passed":
            self.events.publish(
                "patch.ready",
                {
                    "job_id": updated["job_id"],
                    "connection_id": spec.connection_id,
                    "eda": short_eda,
                    "summary": summary_clean,
                    "diff_summary": payload_updates.get("diff_summary"),
                    "rollback_mode": rollback_mode,
                    **({"rollback_scope": rollback_scope} if rollback_scope else {}),
                    **({"rollback_warning": str(rollback_warning)} if rollback_warning else {}),
                    **(
                        {"pre_modified": payload_updates["pre_modified"]}
                        if "pre_modified" in payload_updates
                        else {}
                    ),
                    "rollback_ready": rollback_ready,
                    "workspace": payload_updates.get("workspace"),
                    "cellview": payload_updates.get("cellview"),
                },
            )

        staging_consumed = False
        consumed_group_ids: list[str] = []
        if consume_staging and state == "passed":
            target_ids = [str(g["group_id"]) for g in relevant_groups if g.get("group_id")]
            if target_ids:
                consumed_group_ids, _ = self.staging.consume_groups(target_ids)
                if consumed_group_ids:
                    self.sync_remote_staging(
                        connection=spec.connection_id, probe_timeout_seconds=6.0
                    )
                    staging_consumed = True

        detached = mode == "copy_solve" and state in {"queued", "running", "accepted"}
        err_obj = payload_updates.get("error") or resp_dict.get("error")
        return {
            "job_id": updated["job_id"],
            "connection_id": spec.connection_id,
            "eda": short_eda,
            "mode": mode,
            "status": state,
            "state": state,
            **({"detached": True} if detached else {}),
            **(
                {
                    "next_action": (
                        f"Isolated copy_solve detached in background "
                        f"(budget={effective_max_runtime}s, stall={effective_stall}s). "
                        f"Report job_id={updated['job_id']} and progress to the user; "
                        "do not spin-loop eda.job(action='wait')."
                    )
                }
                if detached
                else {}
            ),
            "summary": summary_clean,
            "diff_summary": payload_updates.get("diff_summary"),
            "rollback_mode": rollback_mode,
            **({"rollback_scope": rollback_scope} if rollback_scope else {}),
            **({"rollback_warning": str(rollback_warning)} if rollback_warning else {}),
            **(
                {"pre_modified": payload_updates["pre_modified"]}
                if "pre_modified" in payload_updates
                else {}
            ),
            "rollback_ready": rollback_ready,
            **(
                {"progress": payload_updates["progress"]}
                if payload_updates.get("progress") is not None
                else {}
            ),
            **(
                {"elapsed_seconds": payload_updates["elapsed_seconds"]}
                if payload_updates.get("elapsed_seconds") is not None
                else {}
            ),
            "max_runtime_seconds": effective_max_runtime,
            "stall_timeout_seconds": effective_stall,
            "metrics": payload_updates.get("metrics"),
            "artifacts": payload_updates.get("artifacts", []),
            "evidence_paths": payload_updates.get("evidence_paths", []),
            **(
                {"output_workspace": payload_updates["output_workspace"]}
                if payload_updates.get("output_workspace")
                else {}
            ),
            **(
                {"artifact_root": payload_updates["artifact_root"]}
                if payload_updates.get("artifact_root")
                else {}
            ),
            "program_result": payload_updates.get("program_result"),
            "validation_result": payload_updates.get("validation_result"),
            **(
                {"staging_consumed": True, "consumed_group_ids": consumed_group_ids}
                if staging_consumed
                else {}
            ),
            **(
                {"drift_warnings": drift_warnings} if (mode == "inspect" and drift_warnings) else {}
            ),
            **({"error": err_obj} if err_obj else {}),
        }

    # ── Primitive 4: eda.job ──────────────────────────────────────────────────

    def job(
        self,
        *,
        job_id: str,
        action: str,
        connection: str | None = None,
        wait_seconds: int | None = None,
        title: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        if action not in {"status", "wait", "accept", "rollback", "cancel", "remember"}:
            raise ValueError("action must be status, wait, accept, rollback, cancel, or remember")
        record = self.jobs.get(job_id)
        spec = self.registry.resolve(connection_id=connection or record["connection_id"])

        if action == "remember":
            if record["state"] != "passed":
                raise ValueError(
                    f"only passed jobs can be promoted to verified_memory (state={record['state']})"
                )
            with self._live_cache_lock:
                cached = self._live_cache.get(spec.connection_id) or {}
            ver = str(cached.get("version") or spec.version or "")
            payload = record.get("payload") or {}
            mem = self.memory.remember(
                eda=record["eda"],
                version=ver,
                title=title or record["summary"],
                note=note or str(payload.get("diff_summary") or record["summary"]),
                snippet=str(payload.get("code") or ""),
                job_id=job_id,
                tags=(record["mode"],),
            )
            return self._job_view(record, action="remember", memory=mem)

        if action == "accept":
            if record["rolled_back"]:
                raise ValueError("cannot accept a job that was already rolled back")
            updated = self.jobs.update(job_id, accepted=True)
            if record.get("batch_id"):
                self.staging.mark_consumed(record["batch_id"])
                threading.Thread(
                    target=self.sync_remote_staging,
                    kwargs={"probe_timeout_seconds": 6.0},
                    daemon=True,
                ).start()
            self.events.publish(
                "patch.accepted",
                {
                    "job_id": job_id,
                    "connection_id": spec.connection_id,
                    "eda": record["eda"],
                    "summary": record["summary"],
                    "note": "Accepted in Runtime without implicitly saving original EDA project.",
                },
            )
            return self._job_view(updated, action="accept")

        if action == "rollback":
            if record["rolled_back"]:
                return self._job_view(record, action="rollback", already_rolled_back=True)
            if not record["rollback_ready"] or record["rollback_mode"] == "none":
                return {
                    **self._job_view(record, action="rollback"),
                    "status": "failed",
                    "error": {
                        "code": "rollback_unavailable",
                        "message": (
                            f"Job {job_id} has rollback_mode={record['rollback_mode']!r} "
                            "and cannot be automatically rolled back."
                        ),
                    },
                }
            resp = self._request(
                spec,
                operation="vnext.rollback",
                payload={
                    "mutating": True,
                    "job_id": job_id,
                    "patch_id": record["remote_patch_id"],
                    "rollback_mode": record["rollback_mode"],
                    "workspace": record["payload"].get("workspace"),
                    "cellview": record["payload"].get("cellview"),
                },
                purpose=f"Rollback live patch {job_id}",
                idempotency_key=f"vnext-rb-{job_id}-{uuid.uuid4().hex[:8]}",
            )
            resp_dict = resp.to_dict()
            data = _extract_data(resp_dict)
            if resp.status != "passed":
                return {
                    **self._job_view(record, action="rollback"),
                    "status": "failed",
                    "error": resp_dict.get("error")
                    or {"code": "rollback_failed", "message": "Rollback failed"},
                }
            updated = self.jobs.update(
                job_id,
                state="rolled_back",
                rollback_ready=False,
                rolled_back=True,
                payload_updates={"rollback_result": data},
            )
            self.events.publish(
                "patch.rolled_back",
                {
                    "job_id": job_id,
                    "connection_id": spec.connection_id,
                    "eda": record["eda"],
                    "rollback_mode": record["rollback_mode"],
                    "rollback_result": data,
                },
            )
            return self._job_view(updated, action="rollback", rollback_result=data)

        if action == "cancel":
            if not record.get("remote_job_id"):
                updated = self.jobs.update(job_id, state="cancelled")
                return self._job_view(updated, action="cancel")
            resp = self._request(
                spec,
                operation="runtime.job_cancel",
                payload={"mutating": True, "job_id": record["remote_job_id"]},
                purpose=f"Cancel EDA job {job_id}",
                idempotency_key=f"vnext-cancel-{job_id}",
            )
            state = "cancelled" if resp.status == "passed" else record["state"]
            updated = self.jobs.update(job_id, state=state)
            self.events.publish(
                "job.progress",
                {"job_id": job_id, "state": state, "cancellation_requested": True},
            )
            return self._job_view(updated, action="cancel")

        # status or wait
        deadline = (
            time.monotonic() + max(1, min(int(wait_seconds or 60), 300))
            if action == "wait"
            else 0.0
        )
        current = record
        while current.get("remote_job_id") and current["state"] in {
            "queued",
            "running",
            "accepted",
        }:
            current, _ = self._poll_job_once(current, spec=spec)
            if action != "wait" or current["state"] not in {"queued", "running", "accepted"}:
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(0.5, remaining))

        return self._job_view(current, action=action)

    def _poll_job_once(
        self,
        record: dict[str, Any],
        *,
        spec: ConnectionSpec | None = None,
        probe_timeout_seconds: float | None = None,
    ) -> tuple[dict[str, Any], bool]:
        """Poll one remote durable job once, sync local store, and publish SSE updates."""
        job_id = record["job_id"]
        if not record.get("remote_job_id"):
            return record, False
        resolved_spec = spec or self.registry.resolve(connection_id=record["connection_id"])
        prev_state = str(record["state"])
        prev_progress = (record.get("payload") or {}).get("progress")
        resp = self._request(
            resolved_spec,
            operation="vnext.job_status",
            payload={"mutating": False, "job_id": record["remote_job_id"]},
            purpose=f"Poll durable EDA job {job_id}",
            timeout_seconds=probe_timeout_seconds,
        )
        resp_dict = resp.to_dict()
        data = _extract_data(resp_dict)
        if resp.status != "passed" or not data:
            return record, False
        raw_state = str(data.get("state") or prev_state)
        new_state = "failed" if raw_state == "orphaned" else raw_state
        payload_updates: dict[str, Any] = {}
        for field in (
            "metrics",
            "artifacts",
            "evidence_paths",
            "output_workspace",
            "artifact_root",
            "diff_summary",
            "program_result",
            "validation_result",
            "progress",
            "elapsed_seconds",
            "error",
        ):
            if field in data and data[field] is not None:
                payload_updates[field] = data[field]
        if "output_workspace" not in payload_updates and data.get("output_project"):
            payload_updates["output_workspace"] = data["output_project"]
        updated = self.jobs.update(
            job_id,
            state=new_state,
            rollback_mode=data.get("rollback_mode"),
            rollback_ready=data.get("rollback_ready"),
            payload_updates=payload_updates,
        )
        new_progress = (updated.get("payload") or {}).get("progress")
        changed = (new_state != prev_state) or (new_progress != prev_progress)
        if changed:
            self.events.publish(
                "job.progress",
                {
                    "job_id": job_id,
                    "connection_id": resolved_spec.connection_id,
                    "eda": updated["eda"],
                    "mode": updated["mode"],
                    "state": updated["state"],
                    "summary": updated["summary"],
                    "progress": new_progress,
                    "elapsed_seconds": (updated.get("payload") or {}).get("elapsed_seconds"),
                    "metrics": (updated.get("payload") or {}).get("metrics"),
                },
            )
            if prev_state in {"queued", "running", "accepted"} and new_state not in {
                "queued",
                "running",
                "accepted",
            }:
                self.events.publish(
                    "job.completed",
                    {
                        "job_id": job_id,
                        "connection_id": resolved_spec.connection_id,
                        "eda": updated["eda"],
                        "mode": updated["mode"],
                        "state": new_state,
                        "summary": updated["summary"],
                        "diff_summary": (updated.get("payload") or {}).get("diff_summary"),
                        "metrics": (updated.get("payload") or {}).get("metrics"),
                        "output_workspace": (updated.get("payload") or {}).get("output_workspace"),
                        "artifact_root": (updated.get("payload") or {}).get("artifact_root"),
                        "program_result": (updated.get("payload") or {}).get("program_result"),
                        "error": (updated.get("payload") or {}).get("error"),
                        "elapsed_seconds": (updated.get("payload") or {}).get("elapsed_seconds"),
                    },
                )
        return updated, changed

    def sync_active_jobs(self, *, probe_timeout_seconds: float = 8.0) -> list[dict[str, Any]]:
        """Background-poll active remote jobs so SSE updates DSH UI without LLM polling."""
        if not self._job_sync_lock.acquire(blocking=False):
            return []
        try:
            active = self.jobs.list_active(limit=30)
            results: list[dict[str, Any]] = []
            if not active:
                return results
            for record in active:
                if not record.get("remote_job_id"):
                    continue
                with contextlib.suppress(Exception):
                    updated, _ = self._poll_job_once(
                        record, probe_timeout_seconds=probe_timeout_seconds
                    )
                    results.append(updated)
            return results
        finally:
            self._job_sync_lock.release()

    @staticmethod
    def _job_view(record: dict[str, Any], *, action: str, **extra: Any) -> dict[str, Any]:
        payload = record.get("payload") or {}
        return {
            "job_id": record["job_id"],
            "connection_id": record["connection_id"],
            "eda": record["eda"],
            "mode": record["mode"],
            "action": action,
            "state": record["state"],
            "status": (
                "ok"
                if (action in {"accept", "cancel", "remember"} or record["state"] != "failed")
                else "failed"
            ),
            "summary": record["summary"],
            "rollback_mode": record["rollback_mode"],
            **(
                {"rollback_scope": payload["rollback_scope"]}
                if payload.get("rollback_scope")
                else {}
            ),
            **(
                {"rollback_warning": payload["rollback_warning"]}
                if payload.get("rollback_warning")
                else {}
            ),
            **({"pre_modified": payload["pre_modified"]} if "pre_modified" in payload else {}),
            "rollback_ready": record["rollback_ready"],
            "accepted": record["accepted"],
            "rolled_back": record["rolled_back"],
            "diff_summary": payload.get("diff_summary"),
            **({"progress": payload["progress"]} if payload.get("progress") is not None else {}),
            **(
                {"elapsed_seconds": payload["elapsed_seconds"]}
                if payload.get("elapsed_seconds") is not None
                else {}
            ),
            **(
                {"max_runtime_seconds": payload["max_runtime_seconds"]}
                if payload.get("max_runtime_seconds") is not None
                else {}
            ),
            **(
                {"stall_timeout_seconds": payload["stall_timeout_seconds"]}
                if payload.get("stall_timeout_seconds") is not None
                else {}
            ),
            "metrics": payload.get("metrics"),
            "artifacts": payload.get("artifacts", []),
            "evidence_paths": payload.get("evidence_paths", []),
            **(
                {"output_workspace": payload["output_workspace"]}
                if payload.get("output_workspace")
                else {}
            ),
            **({"artifact_root": payload["artifact_root"]} if payload.get("artifact_root") else {}),
            "program_result": payload.get("program_result"),
            "validation_result": payload.get("validation_result"),
            **({"error": payload["error"]} if payload.get("error") else {}),
            "created_at": record["created_at"],
            "updated_at": record["updated_at"],
            **extra,
        }


class VNextMCPHandler:
    """Protocol-agnostic MCP JSON-RPC 2.0 handler serving the 4 vNext primitives + 2 prompts."""

    def __init__(self, control: VNextControlPlane) -> None:
        self.control = control

    def handle(self, message: Mapping[str, Any]) -> dict[str, Any] | None:
        if message.get("jsonrpc") != "2.0":
            return self._error(message.get("id"), -32600, "Invalid JSON-RPC request")
        method = message.get("method")
        if "id" not in message:
            # Notifications (e.g. notifications/initialized) require no JSON-RPC reply.
            return None
        req_id = message["id"]

        if method == "initialize":
            params = message.get("params") or {}
            requested = str(params.get("protocolVersion") or MCP_PROTOCOL_VERSIONS[0])
            selected = requested if requested in MCP_PROTOCOL_VERSIONS else MCP_PROTOCOL_VERSIONS[0]
            return self._ok(
                req_id,
                {
                    "protocolVersion": selected,
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "prompts": {"listChanged": False},
                    },
                    "serverInfo": VNEXT_SERVER_INFO,
                    "instructions": (
                        "Use eda.context to inspect active sessions and staged annotations "
                        "(pass refs=['S1', ...] whenever the user references [@eda:S1 ...] "
                        "or S1..Sn to resolve exact workspace/objects/notes from active or "
                        "ring history), eda.docs to verify version-locked APIs, eda.inspect "
                        "for read-only queries across live sessions (with consume_staging=true "
                        "on the final call), eda.run for live_patch or copy_solve, and "
                        "eda.job to track, accept, or rollback."
                    ),
                },
            )
        if method == "ping":
            return self._ok(req_id, {})
        if method == "tools/list":
            return self._ok(req_id, {"tools": VNEXT_TOOLS})
        if method == "prompts/list":
            return self._ok(req_id, {"prompts": VNEXT_PROMPTS})
        if method == "prompts/get":
            params = message.get("params") or {}
            name = str(params.get("name") or "")
            try:
                text = load_prompt_text(name)
            except KeyError:
                return self._error(req_id, -32602, f"Unknown prompt: {name}")
            return self._ok(
                req_id,
                {
                    "description": f"Minimal safety prompt for {name}",
                    "messages": [
                        {
                            "role": "user",
                            "content": {"type": "text", "text": text},
                        }
                    ],
                },
            )
        if method != "tools/call":
            return self._error(req_id, -32601, f"Method not found: {method}")

        params = message.get("params") or {}
        name = str(params.get("name") or "")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, Mapping):
            return self._error(req_id, -32602, "Tool arguments must be an object")

        try:
            if name == "eda.context":
                value = self.control.context(
                    eda=arguments.get("eda"),
                    connection=arguments.get("connection"),
                    node=arguments.get("node"),
                    refs=arguments.get("refs"),
                )
            elif name == "eda.docs":
                value = self.control.docs(
                    eda=str(arguments["eda"]),
                    query=str(arguments["query"]),
                    scope=str(arguments.get("scope") or "all"),
                    limit=int(arguments.get("limit") or 5),
                    connection=arguments.get("connection"),
                    node=arguments.get("node"),
                )
            elif name == "eda.inspect":
                value = self.control.run(
                    eda=str(arguments["eda"]),
                    code=str(arguments["code"]),
                    mode="inspect",
                    summary=str(arguments["summary"]),
                    connection=arguments.get("connection"),
                    node=arguments.get("node"),
                    workspace=arguments.get("workspace"),
                    cellview=arguments.get("cellview"),
                    wait_seconds=arguments.get("wait_seconds"),
                    max_runtime_seconds=arguments.get("max_runtime_seconds"),
                    stall_timeout_seconds=arguments.get("stall_timeout_seconds"),
                    consume_staging=bool(arguments.get("consume_staging", False)),
                )
            elif name == "eda.run":
                value = self.control.run(
                    eda=str(arguments["eda"]),
                    code=str(arguments["code"]),
                    mode=str(arguments["mode"]),
                    summary=str(arguments["summary"]),
                    validate_code=arguments.get("validate_code"),
                    branch_name=arguments.get("branch_name"),
                    connection=arguments.get("connection"),
                    node=arguments.get("node"),
                    workspace=arguments.get("workspace"),
                    cellview=arguments.get("cellview"),
                    wait_seconds=arguments.get("wait_seconds"),
                    max_runtime_seconds=arguments.get("max_runtime_seconds"),
                    stall_timeout_seconds=arguments.get("stall_timeout_seconds"),
                    consume_staging=bool(arguments.get("consume_staging", False)),
                )
            elif name == "eda.job":
                value = self.control.job(
                    job_id=str(arguments["job_id"]),
                    action=str(arguments["action"]),
                    connection=arguments.get("connection"),
                    wait_seconds=arguments.get("wait_seconds"),
                    title=arguments.get("title"),
                    note=arguments.get("note"),
                )
            else:
                return self._error(req_id, -32602, f"Unknown tool: {name}")
            is_error = value.get("status") in {"failed", "error"}
            return self._ok(req_id, self._tool_result(value, is_error=is_error))
        except Exception as exc:
            err_val = {
                "status": "error",
                "error": {"code": type(exc).__name__, "message": str(exc)},
            }
            return self._ok(req_id, self._tool_result(err_val, is_error=True))

    @staticmethod
    def _ok(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    @staticmethod
    def _error(req_id: Any, code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}

    @staticmethod
    def _tool_result(value: dict[str, Any], *, is_error: bool) -> dict[str, Any]:
        return {
            "content": [{"type": "text", "text": json.dumps(value, ensure_ascii=False)}],
            "structuredContent": value,
            "isError": is_error,
        }


def serve_vnext_stdio(
    *,
    registry: ConnectionRegistry | None = None,
    input_stream: TextIO | None = None,
    output_stream: TextIO | None = None,
) -> None:
    """Serve the 4-primitive vNext MCP protocol over newline-delimited JSON-RPC stdio."""
    control = VNextControlPlane(registry=registry)
    handler = VNextMCPHandler(control)
    in_stream = input_stream or sys.stdin
    out_stream = output_stream or sys.stdout
    try:
        for line in in_stream:
            raw = line.strip()
            if not raw:
                continue
            try:
                message = json.loads(raw)
            except ValueError:
                reply = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": "Parse error"},
                }
            else:
                reply = handler.handle(message)
            if reply is not None:
                out_stream.write(
                    json.dumps(reply, ensure_ascii=False, separators=(",", ":")) + "\n"
                )
                out_stream.flush()
    finally:
        control.close()
