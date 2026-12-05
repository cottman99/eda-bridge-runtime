"""Unified Protocol v2 ControlPlane orchestrating local and SSH EDA bridges."""

from __future__ import annotations

import concurrent.futures
import contextlib
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from .connections import ConnectionRegistry, ConnectionSpec, normalize_eda_name
from .context_store import CONTEXT_REF_SCHEMA, ContextStore, extract_eda_ids, validate_context_ref
from .events import EventBus
from .job_index import JobIndex
from .protocol import RequestEnvelope, ResponseEnvelope, new_id
from .resources import runtime_home
from .transport import Transport

TERMINAL_JOB_STATUSES = frozenset({"completed", "failed", "cancelled", "rolled_back"})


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
    ) -> None:
        self.registry = registry or ConnectionRegistry()
        self.state_dir = Path(state_dir) if state_dir is not None else runtime_home()
        self.events = event_bus or EventBus()
        self.contexts = ContextStore(self.state_dir / "contexts.sqlite3")
        self.jobs = JobIndex(self.state_dir / "jobs-index.sqlite3")
        self._transport_factory = transport_factory or (lambda spec: spec.open_dual_lane())
        self._transports: dict[str, Transport] = {}
        self._transport_lock = threading.RLock()
        self._clipboard_writer = clipboard_writer
        self._seen_latest_ids: dict[str, str] = {}
        self._clipboard_lock = threading.RLock()
        self._recent_cache_ttl = max(0.0, float(recent_cache_ttl_seconds))
        self._recent_cache_at = 0.0
        self._recent_cache_items: list[dict[str, Any]] = []
        self._recent_cache_lock = threading.RLock()

    def close(self) -> None:
        with self._transport_lock:
            transports = list(self._transports.values())
            self._transports.clear()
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
        if transport is not None:
            with contextlib.suppress(Exception):
                transport.close()
        with self._recent_cache_lock:
            self._recent_cache_at = 0.0

    def _get_transport(self, spec: ConnectionSpec) -> Transport:
        with self._transport_lock:
            transport = self._transports.get(spec.connection_id)
            if transport is None:
                transport = self._transport_factory(spec)
                self._transports[spec.connection_id] = transport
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
            return [{**spec.to_dict(), "eda_short": normalize_eda_name(spec.eda)} for spec in specs]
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
        return [results[spec.connection_id] for spec in specs]

    # ------------------------------------------------------------------
    # Context Discovery & Resolution
    # ------------------------------------------------------------------

    def list_recent_contexts(
        self, *, limit: int = 20, refresh: bool = False, timeout_seconds: float = 5.0
    ) -> list[dict[str, Any]]:
        bounded = max(1, min(int(limit), 200))
        now = time.monotonic()
        with self._recent_cache_lock:
            if (
                not refresh
                and self._recent_cache_ttl > 0
                and self._recent_cache_at > 0
                and (now - self._recent_cache_at) < self._recent_cache_ttl
            ):
                return list(self._recent_cache_items[:bounded])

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
            self._recent_cache_at = time.monotonic()
        return list(ordered[:bounded])

    def resolve_contexts(
        self,
        refs: str | Sequence[str],
        *,
        connection: str | None = None,
        include_manifest: bool = False,
        timeout_seconds: float = 10.0,
    ) -> dict[str, Any]:
        ids = extract_eda_ids(refs)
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
        still_missing = [cid for cid in ids if cid not in resolved]
        out: dict[str, Any] = {
            "contexts": ordered,
            "contexts_by_id": {item["id"]: item for item in ordered},
            "missing": still_missing,
        }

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

    def context(
        self,
        *,
        action: str | None = None,
        refs: Sequence[str] | str | None = None,
        connection: str | None = None,
        include_manifest: bool = False,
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
                "contexts": self.list_recent_contexts(limit=limit, refresh=True),
            }
        if eff_action == "resolve" and refs:
            res = self.resolve_contexts(
                refs, connection=connection, include_manifest=include_manifest
            )
            return {"action": "resolve", **res}
        out: dict[str, Any] = {
            "action": eff_action,
            "connections": self.list_connections(probe=True),
            "recent": self.list_recent_contexts(limit=limit, refresh=False),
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
            if focus:
                payload["focus"] = str(focus).strip()
        else:
            if not query or not str(query).strip():
                raise ValueError("query is required for docs action='symbol'")
            operation = "docs.symbol"
            payload = {"query": str(query).strip(), "limit": max(1, min(int(limit), 50))}
            if sdk:
                payload["sdk"] = str(sdk).strip()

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
        mode: str,
        code: str,
        ref: str | None = None,
        connection: str | None = None,
        target: Mapping[str, Any] | None = None,
        validate_code: str | None = None,
        branch_name: str | None = None,
        max_runtime_seconds: int | None = None,
        stall_timeout_seconds: int | None = None,
    ) -> dict[str, Any]:
        clean_mode = str(mode or "").strip().lower()
        if clean_mode not in {"live_patch", "copy_solve"}:
            raise ValueError("eda.run mode must be 'live_patch' or 'copy_solve'")
        if not isinstance(code, str) or not code.strip():
            raise ValueError("code is required for eda.run")

        spec, merged_target, _ = self._resolve_target_and_spec(
            ref=ref, connection=connection, target=target
        )
        eda_short = normalize_eda_name(spec.eda) or spec.eda
        idem = new_id("idem")

        if clean_mode == "live_patch":
            payload: dict[str, Any] = {"code": code}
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
                mode="live_patch",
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
                "mode": "live_patch",
                "job_id": job_id,
                "connection_id": spec.connection_id,
                "duration_ms": resp.duration_ms,
                **resp.data,
                **({"error": resp.error} if resp.error else {}),
            }
            self.events.publish("job.updated", out)
            return out

        # copy_solve (detached)
        payload = {"code": code}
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
            mode="copy_solve",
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
            "mode": "copy_solve",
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
    # Job Lifecycle & Rollback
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
            return self._rollback_patch(
                patch_id=patch_id,
                job_id=job_id,
                ref=ref,
                connection=connection,
                timeout_seconds=timeout_seconds,
            )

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
            cancelled = bool(resp.data.get("cancelled", resp.ok))
            new_status = str(resp.data.get("status") or ("cancelled" if cancelled else "failed"))
            if indexed is not None:
                self.jobs.update_job(jid, status=new_status, error=resp.error)
            out = {
                "ok": resp.ok,
                "job_id": jid,
                "connection_id": spec.connection_id,
                "status": new_status,
                "cancelled": cancelled,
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
            self.jobs.update_job(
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

    def _rollback_patch(
        self,
        *,
        patch_id: str | None,
        job_id: str | None,
        ref: str | None,
        connection: str | None,
        timeout_seconds: int,
    ) -> dict[str, Any]:
        resolved_patch_id = str(patch_id or "").strip() or None
        indexed_job = self.jobs.get_job(job_id) if job_id else None
        if not resolved_patch_id and indexed_job is not None:
            resolved_patch_id = indexed_job.get("patch_id")
        if not resolved_patch_id:
            raise ValueError("patch_id (or job_id with an associated patch_id) is required")

        patch = self.jobs.get_patch(resolved_patch_id)
        conn_id = (
            connection
            or (patch["connection_id"] if patch else None)
            or (indexed_job["connection_id"] if indexed_job else None)
        )
        saved_target = dict((patch or {}).get("target") or {})
        if conn_id:
            spec = self.registry.resolve(connection_id=conn_id)
            target = saved_target
        else:
            spec, target, _ = self._resolve_target_and_spec(ref=ref, target=saved_target)

        resp = self._send(
            spec,
            "eda.rollback",
            target=target,
            payload={"patch_id": resolved_patch_id},
            timeout_seconds=max(30.0, float(timeout_seconds)),
            idempotency_key=new_id("idem"),
        )
        rolled_back = bool(resp.data.get("rolled_back", resp.ok))
        detail = str(resp.data.get("detail") or "")
        if rolled_back and patch is not None:
            self.jobs.mark_patch_rolled_back(resolved_patch_id, detail=detail)
        out: dict[str, Any] = {
            "ok": resp.ok,
            "connection_id": spec.connection_id,
            "patch_id": resolved_patch_id,
            "rolled_back": rolled_back,
            "rollback_mode": resp.data.get("rollback_mode")
            or (patch.get("rollback_mode") if patch else None),
            "detail": detail,
            **({"error": resp.error} if resp.error else {}),
        }
        self.events.publish("patch.rolled_back", out)
        return out

    # ------------------------------------------------------------------
    # Opt-in Remote Clipboard Mirroring
    # ------------------------------------------------------------------

    def mirror_remote_clipboard_once(
        self, *, include_local: bool = False, timeout_seconds: float = 4.0
    ) -> list[dict[str, Any]]:
        """Check SSH bridges on the fast lane for a newly captured context and mirror markdown."""
        specs = [spec for spec in self.registry.list() if include_local or spec.kind == "ssh"]
        if not specs:
            return []

        mirrored: list[dict[str, Any]] = []
        for spec in specs:
            try:
                resp = self._send(
                    spec,
                    "context.list",
                    payload={"limit": 1},
                    timeout_seconds=timeout_seconds,
                )
            except Exception:
                continue
            if not resp.ok:
                continue
            latest_id = str(resp.data.get("latest_id") or "").strip().lower()
            if not latest_id:
                contexts = resp.data.get("contexts") or []
                if contexts and isinstance(contexts[0], Mapping):
                    latest_id = str(contexts[0].get("id") or "").strip().lower()
            if not latest_id:
                continue

            with self._clipboard_lock:
                first_seen = spec.connection_id not in self._seen_latest_ids
                prev = self._seen_latest_ids.get(spec.connection_id)
                self._seen_latest_ids[spec.connection_id] = latest_id
            if first_seen or latest_id == prev:
                continue

            markdown = ""
            contexts = resp.data.get("contexts") or []
            if contexts and isinstance(contexts[0], Mapping):
                first = contexts[0]
                if str(first.get("id") or "").strip().lower() == latest_id:
                    markdown = str(first.get("markdown") or "").strip()
                    if first.get("schema") == CONTEXT_REF_SCHEMA:
                        with contextlib.suppress(Exception):
                            validate_context_ref(first)
                            self.contexts.upsert(first, connection_id=spec.connection_id)
            if not markdown:
                resolved = self.resolve_contexts([latest_id], connection=spec.connection_id)
                if resolved["contexts"]:
                    markdown = str(resolved["contexts"][0].get("markdown") or "").strip()
            if not markdown:
                continue
            written = False
            if self._clipboard_writer is not None:
                with contextlib.suppress(Exception):
                    written = bool(self._clipboard_writer(markdown))
            entry = {
                "connection_id": spec.connection_id,
                "id": latest_id,
                "uri": f"eda://c/{latest_id}",
                "markdown": markdown,
                "clipboard_written": written,
            }
            mirrored.append(entry)
            self.events.publish("context.captured", entry)
        return mirrored
