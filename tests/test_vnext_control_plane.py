"""Phase 1 acceptance tests: 4-primitive vNext MCP, local HTTP/SSE, staging sync, and rollback."""

from __future__ import annotations

import io
import json
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from eda_bridge_runtime.connections import ConnectionRegistry, ConnectionSpec
from eda_bridge_runtime.local_api import VNextHTTPServer
from eda_bridge_runtime.protocol import RequestEnvelope, ResponseEnvelope
from eda_bridge_runtime.transport import Transport
from eda_bridge_runtime.vnext_core import (
    VNextControlPlane,
    serve_vnext_stdio,
)


class MockRemoteAdapter(Transport):
    """Simulates a remote Linux eda-server vendor Bridge over SSH."""

    def __init__(self, *, eda: str, rollback_mode: str = "transaction") -> None:
        self.eda = eda
        self.rollback_mode = rollback_mode
        self.live_fingerprint = "sha256:fp_initial_001"
        self.remote_batch: dict[str, Any] = {"state": "collecting", "groups": [], "global_note": ""}
        self.context_calls: list[RequestEnvelope] = []
        self.run_calls: list[RequestEnvelope] = []
        self.rollback_calls: list[RequestEnvelope] = []
        self.poll_count = 0

    def request(self, request: RequestEnvelope) -> ResponseEnvelope:
        op = request.operation
        if op == "vnext.context":
            self.context_calls.append(request)
            dismissed = set(request.payload.get("dismissed_origin_ids") or [])
            if dismissed and isinstance(self.remote_batch.get("groups"), list):
                self.remote_batch = {
                    **self.remote_batch,
                    "groups": [
                        g for g in self.remote_batch["groups"] if g.get("group_id") not in dismissed
                    ],
                }
            return ResponseEnvelope(
                request_id=request.request_id,
                run_id=request.run_id,
                status="passed",
                result={
                    "data": {
                        "version": "ADS 2026 Update 2.1" if self.eda == "ads" else "AEDT 2026 R1",
                        "active_session": {
                            "workspace": "/tmp/demo-eda/MyRF_wrk",
                            "cellview": "lib:coupler:layout",
                            "display": ":4",
                        },
                        "fingerprints": {
                            "/tmp/demo-eda/MyRF_wrk|lib:coupler:layout": (self.live_fingerprint)
                        },
                        "staged_batch": self.remote_batch,
                    }
                },
            )
        if op == "docs.query":
            return ResponseEnvelope(
                request_id=request.request_id,
                run_id=request.run_id,
                status="passed",
                result={
                    "data": {
                        "version": "ADS 2026 Update 2.1",
                        "results": [
                            {
                                "title": "de.db_uu.Transaction",
                                "domain": "python",
                                "excerpt": "Wrap layout edits in db_uu.Transaction(design, label).",
                            }
                        ],
                        "snippets": ["with api.db.Transaction(design, 'edit') as tx: tx.commit()"],
                    }
                },
            )
        if op == "docs.symbol":
            return ResponseEnvelope(
                request_id=request.request_id,
                run_id=request.run_id,
                status="passed",
                result={
                    "data": {
                        "version": "ADS 2026 Update 2.1",
                        "symbols": [
                            {
                                "name": "keysight.ads.de.db_uu.Transaction",
                                "signature": "(design, label: str)",
                            }
                        ],
                    }
                },
            )
        if op in {"vnext.run", "vnext.inspect"}:
            self.run_calls.append(request)
            mode = request.payload["mode"]
            if mode in {"inspect", "live_patch"}:
                cv = request.payload.get("cellview")
                br = request.payload.get("branch_name")
                if mode == "live_patch" and br and cv and ":" in str(cv):
                    parts = str(cv).split(":")
                    if len(parts) == 3:
                        cv = f"{parts[0]}:{br}:{parts[2]}"
                return ResponseEnvelope(
                    request_id=request.request_id,
                    run_id=request.run_id,
                    status="passed",
                    result={
                        "data": {
                            "state": "passed",
                            "patch_id": request.payload["patch_id"],
                            "diff_summary": "Updated M4 trace width by +2 um on RF_IN",
                            "rollback_mode": "none" if mode == "inspect" else self.rollback_mode,
                            "rollback_scope": (
                                "none"
                                if mode == "inspect"
                                else (
                                    "atomic_branch"
                                    if request.payload.get("branch_name")
                                    else getattr(self, "rollback_scope", "patch_only")
                                )
                            ),
                            **(
                                {"rollback_warning": self.rollback_warning}
                                if (
                                    mode == "live_patch"
                                    and not request.payload.get("branch_name")
                                    and getattr(self, "rollback_warning", None)
                                )
                                else {}
                            ),
                            "pre_modified": bool(getattr(self, "pre_modified", False)),
                            "rollback_ready": False
                            if mode == "inspect"
                            else (self.rollback_mode != "none"),
                            "program_result": {"updated_shapes": 2},
                            "validation_result": {"status": "passed"},
                            "workspace": request.payload.get("workspace"),
                            "cellview": cv,
                        }
                    },
                )
            # copy_solve starts async durable job
            return ResponseEnvelope(
                request_id=request.request_id,
                run_id=request.run_id,
                status="accepted",
                result={
                    "data": {
                        "state": "running",
                        "remote_job_id": "remote_job_hfss_001",
                        "diff_summary": "Launched copy_solve on sibling copy",
                        "rollback_mode": "none",
                        "rollback_ready": False,
                    }
                },
            )
        if op == "vnext.job_status":
            self.poll_count += 1
            if self.poll_count < 2:
                return ResponseEnvelope(
                    request_id=request.request_id,
                    run_id=request.run_id,
                    status="passed",
                    result={"data": {"state": "running", "metrics": {"progress_pct": 55}}},
                )
            return ResponseEnvelope(
                request_id=request.request_id,
                run_id=request.run_id,
                status="passed",
                result={
                    "data": {
                        "state": "passed",
                        "metrics": {"s11_db_min": -21.4, "s21_db": -0.32},
                        "evidence_paths": ["/tmp/demo-eda/out/sparams.csv"],
                    }
                },
            )
        if op == "vnext.rollback":
            self.rollback_calls.append(request)
            return ResponseEnvelope(
                request_id=request.request_id,
                run_id=request.run_id,
                status="passed",
                result={
                    "data": {
                        "rolled_back": True,
                        "rollback_mode": request.payload["rollback_mode"],
                        "elapsed_ms": 18.4,
                    }
                },
            )
        if op == "runtime.job_cancel":
            return ResponseEnvelope(
                request_id=request.request_id,
                run_id=request.run_id,
                status="passed",
                result={"data": {"cancelled": True, "job_id": request.payload["job_id"]}},
            )
        return ResponseEnvelope(
            request_id=request.request_id,
            run_id=request.run_id,
            status="failed",
            error={"code": "unsupported_op", "message": f"unexpected op {op}"},
        )

    def close(self) -> None:
        return None


def _http_json(
    url: str,
    *,
    method: str = "GET",
    token: str | None = None,
    body: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], dict[str, Any]]:
    req_headers = dict(headers or {})
    if token is not None:
        req_headers["Authorization"] = f"Bearer {token}"
    raw = None
    if body is not None:
        raw = json.dumps(body).encode("utf-8")
        req_headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=raw, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            text = resp.read().decode("utf-8")
            return resp.status, dict(resp.headers.items()), json.loads(text) if text else {}
    except urllib.error.HTTPError as exc:
        text = exc.read().decode("utf-8")
        return exc.code, dict(exc.headers.items()), json.loads(text) if text else {}


def _make_setup(tmp_path: Path, *, rollback_mode: str = "transaction"):
    reg_path = tmp_path / "connections.json"
    registry = ConnectionRegistry(reg_path)
    registry.upsert(
        ConnectionSpec(
            connection_id="ads-display4",
            eda="keysight-ads",
            kind="ssh",
            host="eda-server",
            command=("ads-agent", "runtime", "serve"),
        )
    )
    registry.upsert(
        ConnectionSpec(
            connection_id="ansys-display4",
            eda="ansys-electronics-desktop",
            kind="ssh",
            host="eda-server",
            command=("ansysem-agent", "runtime", "serve"),
        )
    )
    adapters = {
        "ads-display4": MockRemoteAdapter(eda="ads", rollback_mode=rollback_mode),
        "ansys-display4": MockRemoteAdapter(eda="ansysem", rollback_mode="none"),
    }
    control = VNextControlPlane(
        registry=registry,
        state_dir=tmp_path / "state",
        transport_factory=lambda spec: adapters[spec.connection_id],
    )
    return control, adapters, reg_path


def test_phase1_full_http_mcp_sse_and_rollback(tmp_path: Path) -> None:
    control, adapters, _ = _make_setup(tmp_path)
    server = VNextHTTPServer(control, port=0, state_path=tmp_path / "vnext-server.json")
    info = server.start(write_state=True)
    token = info["token"]

    sse_events: list[tuple[str, dict[str, Any]]] = []
    sse_ready = threading.Event()
    sse_stop = threading.Event()

    def _read_sse() -> None:
        req = urllib.request.Request(f"{info['sse_url']}?token={token}")
        with urllib.request.urlopen(req, timeout=10) as resp:
            event_name = ""
            for raw_line in resp:
                line = raw_line.decode("utf-8").rstrip("\r\n")
                if line.startswith("event: "):
                    event_name = line[7:]
                elif line.startswith("data: "):
                    sse_events.append((event_name, json.loads(line[6:])))
                    if event_name == "snapshot":
                        sse_ready.set()
                    if event_name == "patch.rolled_back" or sse_stop.is_set():
                        break

    sse_thread = threading.Thread(target=_read_sse, daemon=True)
    sse_thread.start()
    assert sse_ready.wait(timeout=5)

    try:
        # 1. Auth gate
        status, _, _ = _http_json(f"{info['api_url']}/v1/staging")
        assert status == 401

        # 2. Stage Group A and Group B via local HTTP API
        s1, _, g1 = _http_json(
            f"{info['api_url']}/v1/staging/groups",
            method="POST",
            token=token,
            body={
                "eda": "ads",
                "connection_id": "ads-display4",
                "workspace": "/tmp/demo-eda/MyRF_wrk",
                "cellview": "lib:coupler:layout",
                "cellview_fingerprint": "sha256:fp_initial_001",
                "selection": [{"id": "obj_1", "type": "polygon", "layer": "M4", "net": "RF_IN"}],
                "bbox_uu": [10.0, 20.0, 80.0, 40.0],
                "note": "线宽微调 +2 um",
            },
        )
        assert s1 == 200
        assert g1["group"]["label"] == "#1"

        s2, _, g2 = _http_json(
            f"{info['api_url']}/v1/staging/groups",
            method="POST",
            token=token,
            body={
                "eda": "ads",
                "connection_id": "ads-display4",
                "workspace": "/tmp/demo-eda/MyRF_wrk",
                "cellview": "lib:coupler:layout",
                "cellview_fingerprint": "sha256:fp_initial_001",
                "selection": [{"id": "obj_2", "type": "pin", "layer": "M4", "net": "RF_OUT"}],
                "note": "保持耦合间距不变",
            },
        )
        assert s2 == 200
        assert g2["group"]["label"] == "#2"

        # 3. Dispatch batch
        sd, _, disp = _http_json(
            f"{info['api_url']}/v1/staging/dispatch",
            method="POST",
            token=token,
            body={"global_note": "先做实时版图微调，不跑全波 EM"},
        )
        assert sd == 200
        assert disp["batch"]["state"] == "dispatched"
        assert len(disp["batch"]["groups"]) == 2

        # 4. Stateful Streamable HTTP MCP: initialize + tools/list + prompts/get
        si, hdrs, init_res = _http_json(
            info["mcp_url"],
            method="POST",
            token=token,
            body={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2025-11-25"},
            },
        )
        assert si == 200
        session_id = hdrs.get("Mcp-Session-Id")
        assert session_id

        _, _, list_res = _http_json(
            info["mcp_url"],
            method="POST",
            token=token,
            headers={"Mcp-Session-Id": session_id},
            body={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        )
        assert [t["name"] for t in list_res["result"]["tools"]] == [
            "eda.context",
            "eda.docs",
            "eda.inspect",
            "eda.run",
            "eda.job",
        ]

        _, _, prompt_res = _http_json(
            info["mcp_url"],
            method="POST",
            token=token,
            headers={"Mcp-Session-Id": session_id},
            body={
                "jsonrpc": "2.0",
                "id": 3,
                "method": "prompts/get",
                "params": {"name": "ads-minimal"},
            },
        )
        assert "eda.docs" in prompt_res["result"]["messages"][0]["content"]["text"]

        # 5. eda.context sees both staged groups and zero drift
        _, _, ctx_res = _http_json(
            info["mcp_url"],
            method="POST",
            token=token,
            headers={"Mcp-Session-Id": session_id},
            body={
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "eda.context", "arguments": {"eda": "ads"}},
            },
        )
        ctx = ctx_res["result"]["structuredContent"]
        assert len(ctx["staged_batch"]["groups"]) == 2
        assert ctx["drift_warnings"] == []

        # 6. eda.docs returns both docs hits and static SDK symbols
        _, _, doc_res = _http_json(
            info["mcp_url"],
            method="POST",
            token=token,
            headers={"Mcp-Session-Id": session_id},
            body={
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {"name": "eda.docs", "arguments": {"eda": "ads", "query": "Transaction"}},
            },
        )
        docs = doc_res["result"]["structuredContent"]
        assert docs["hits"] and docs["symbols"]

        # 7. eda.run(live_patch) + automatic deduplication
        code = "def run(api, context):\n    return {'ok': True}\n"
        _, _, run_res = _http_json(
            info["mcp_url"],
            method="POST",
            token=token,
            headers={"Mcp-Session-Id": session_id},
            body={
                "jsonrpc": "2.0",
                "id": 6,
                "method": "tools/call",
                "params": {
                    "name": "eda.run",
                    "arguments": {
                        "eda": "ads",
                        "mode": "live_patch",
                        "summary": "Widen M4 trace by 2 um",
                        "code": code,
                    },
                },
            },
        )
        run_data = run_res["result"]["structuredContent"]
        assert run_data["status"] == "passed"
        assert run_data["rollback_mode"] == "transaction"
        assert run_data["rollback_ready"] is True
        job_id = run_data["job_id"]

        # Replay same code/batch -> deduplicated without invoking remote adapter twice
        _, _, run_dup = _http_json(
            info["mcp_url"],
            method="POST",
            token=token,
            headers={"Mcp-Session-Id": session_id},
            body={
                "jsonrpc": "2.0",
                "id": 7,
                "method": "tools/call",
                "params": {
                    "name": "eda.run",
                    "arguments": {
                        "eda": "ads",
                        "mode": "live_patch",
                        "summary": "Widen M4 trace by 2 um",
                        "code": code,
                    },
                },
            },
        )
        assert run_dup["result"]["structuredContent"]["deduplicated"] is True
        assert len(adapters["ads-display4"].run_calls) == 1

        # 8. Rollback via eda.job(action="rollback")
        _, _, rb_res = _http_json(
            info["mcp_url"],
            method="POST",
            token=token,
            headers={"Mcp-Session-Id": session_id},
            body={
                "jsonrpc": "2.0",
                "id": 8,
                "method": "tools/call",
                "params": {
                    "name": "eda.job",
                    "arguments": {"job_id": job_id, "action": "rollback"},
                },
            },
        )
        rb_data = rb_res["result"]["structuredContent"]
        assert rb_data["rolled_back"] is True
        assert rb_data["state"] == "rolled_back"
        assert len(adapters["ads-display4"].rollback_calls) == 1

        sse_thread.join(timeout=5)
        seen_names = [name for name, _ in sse_events]
        assert "snapshot" in seen_names
        assert "staging.updated" in seen_names
        assert "staging.dispatched" in seen_names
        assert "patch.ready" in seen_names
        assert "patch.rolled_back" in seen_names
    finally:
        sse_stop.set()
        server.stop()
        control.close()


def test_phase1_remote_staging_sync_drift_and_copy_solve(tmp_path: Path) -> None:
    control, adapters, _ = _make_setup(tmp_path, rollback_mode="none")
    try:
        # Simulate Linux eda-server ADS popover writing Group A directly on the remote host
        adapters["ads-display4"].remote_batch = {
            "state": "dispatched",
            "global_note": "Remote staged from DISPLAY=:4",
            "groups": [
                {
                    "group_id": "remote_G1",
                    "label": "A组",
                    "eda": "ads",
                    "workspace": "/tmp/demo-eda/MyRF_wrk",
                    "cellview": "lib:coupler:layout",
                    "cellview_fingerprint": "sha256:fp_initial_001",
                    "selection": [
                        {"id": "poly_9", "type": "polygon", "layer": "M4", "net": "RF_IN"}
                    ],
                    "note": "从远端 Linux 浮窗标注",
                    "updated_at": "2026-11-28T13:40:00.000+00:00",
                }
            ],
        }
        ctx = control.context(eda="ads")
        assert ctx["staged_batch"]["state"] == "dispatched"
        assert len(ctx["staged_batch"]["groups"]) == 1
        gid = ctx["staged_batch"]["groups"][0]["group_id"]

        # Simulate design drift on remote ADS -> eda.run MUST refuse before mutating
        adapters["ads-display4"].live_fingerprint = "sha256:fp_DRIFTED_999"
        drift_run = control.run(
            eda="ads",
            mode="live_patch",
            summary="Should stop on drift",
            code="def run(api, context):\n    return {'ok': True}\n",
        )
        assert drift_run["status"] == "failed"
        assert drift_run["error"]["code"] == "fingerprint_drift"
        assert len(adapters["ads-display4"].run_calls) == 0

        # Deleting the group prevents resurrection on subsequent remote sync
        removed, _ = control.staging.delete_group(gid)
        assert removed is True
        ctx_after = control.context(eda="ads")
        assert ctx_after["staged_batch"]["groups"] == []

        # Honest rollback_mode="none" refuses automatic rollback
        adapters["ads-display4"].live_fingerprint = "sha256:fp_initial_001"
        no_rb = control.run(
            eda="ads",
            mode="live_patch",
            summary="Irreversible live op",
            code="def run(api, context):\n    return {'ok': True}\n",
        )
        assert no_rb["rollback_mode"] == "none"
        assert no_rb["rollback_ready"] is False
        rb_attempt = control.job(job_id=no_rb["job_id"], action="rollback")
        assert rb_attempt["status"] == "failed"
        assert rb_attempt["error"]["code"] == "rollback_unavailable"

        # copy_solve durable polling on AnsysEM returns final S-parameter evidence
        solve = control.run(
            eda="ansysem",
            mode="copy_solve",
            summary="Solve 1-5 GHz S-parameters on sibling copy",
            code="def run(api, context):\n    return {'solved': True}\n",
        )
        assert solve["status"] == "running"
        done = control.job(job_id=solve["job_id"], action="wait", wait_seconds=5)
        assert done["state"] == "passed"
        assert done["metrics"]["s11_db_min"] == -21.4
        assert done["evidence_paths"] == ["/tmp/demo-eda/out/sparams.csv"]

        # Accept marks live patch accepted and clears active groups (no zombie items)
        acc = control.job(job_id=no_rb["job_id"], action="accept")
        assert acc["accepted"] is True
        assert control.staging.snapshot()["groups"] == []

        # Inspect mode works even while locked onto ans-display4 and sets rollback_mode=none
        control.focus.set(mode="focus", connection_id="ansys-display4", locked=True)
        control.staging.upsert_group(
            {
                "eda": "ads",
                "connection_id": "ads-display4",
                "cellview": "lib:c1:layout",
                "note": "n1",
            }
        )
        control.staging.upsert_group(
            {
                "eda": "ads",
                "connection_id": "ads-display4",
                "cellview": "lib:c2:layout",
                "note": "n2",
            }
        )
        insp = control.run(
            eda="ads",
            mode="inspect",
            summary="Read-only multi-cellview inspect",
            code="def run(api, context):\n    return {'ok': True}\n",
        )
        assert insp["status"] == "passed"
        assert insp["rollback_mode"] == "none"
        assert insp["rollback_ready"] is False
        last_req = adapters["ads-display4"].run_calls[-1]
        assert last_req.payload["mode"] == "inspect"
        assert last_req.payload["cellview"] is None
        assert last_req.payload["cellviews"] == ["lib:c1:layout", "lib:c2:layout"]
        control.focus.set(mode="auto")

        # Cancel transitions running copy_solve job to cancelled
        solve2 = control.run(
            eda="ansysem",
            mode="copy_solve",
            summary="Long EM sweep to cancel",
            code="def run(api, context):\n    return {'sweep': 2}\n",
        )
        assert solve2["status"] == "running"
        cancelled = control.job(job_id=solve2["job_id"], action="cancel")
        assert cancelled["state"] == "cancelled"
    finally:
        control.close()


def test_phase1_stdio_mcp_smoke_for_codex_and_pi(tmp_path: Path) -> None:
    _, _, reg_path = _make_setup(tmp_path)
    req_lines = (
        "\n".join(
            [
                json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}),
                json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
                json.dumps({"jsonrpc": "2.0", "id": 3, "method": "prompts/list"}),
            ]
        )
        + "\n"
    )
    out = io.StringIO()
    serve_vnext_stdio(
        registry=ConnectionRegistry(reg_path),
        input_stream=io.StringIO(req_lines),
        output_stream=out,
    )
    replies = [json.loads(line) for line in out.getvalue().strip().splitlines()]
    assert len(replies) == 3
    assert [t["name"] for t in replies[1]["result"]["tools"]] == [
        "eda.context",
        "eda.docs",
        "eda.inspect",
        "eda.run",
        "eda.job",
    ]
    inspect_tool = next(t for t in replies[1]["result"]["tools"] if t["name"] == "eda.inspect")
    assert inspect_tool["annotations"]["readOnlyHint"] is True
    assert inspect_tool["annotations"]["destructiveHint"] is False
    assert [p["name"] for p in replies[2]["result"]["prompts"]] == [
        "ads-minimal",
        "ansysem-minimal",
    ]


def test_eda_inspect_consume_staging_prunes_local_and_remote(tmp_path: Path) -> None:
    control, adapters, reg_path = _make_setup(tmp_path)
    try:
        adapters["ads-display4"].remote_batch = {
            "state": "collecting",
            "groups": [
                {
                    "group_id": "remote_G_ads",
                    "eda": "ads",
                    "cellview": "lib:c1:layout",
                    "note": "inspect ads",
                }
            ],
        }
        adapters["ansys-display4"].remote_batch = {
            "state": "collecting",
            "groups": [
                {
                    "group_id": "remote_G_ansys",
                    "eda": "ansysem",
                    "cellview": "Demo_Via:Design1",
                    "note": "inspect ansys",
                }
            ],
        }
        from eda_bridge_runtime.vnext_core import VNextMCPHandler

        handler = VNextMCPHandler(control)
        ctx_reply = handler.handle(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": "eda.context", "arguments": {}},
            }
        )
        assert ctx_reply is not None
        assert len(control.staging.snapshot()["groups"]) == 2

        insp_reply = handler.handle(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "eda.inspect",
                    "arguments": {
                        "eda": "ads",
                        "summary": "Inspect ADS and consume only ADS staged groups",
                        "code": "def run(api, context):\n    return {'ok': True}\n",
                        "consume_staging": True,
                    },
                },
            }
        )
        assert insp_reply is not None
        res_data = insp_reply["result"]["structuredContent"]
        assert res_data["status"] == "passed"
        assert res_data["mode"] == "inspect"
        assert res_data["staging_consumed"] is True
        # ADS group is gone locally & remotely; AnsysEM group remains renumbered to #1
        rem_groups = control.staging.snapshot()["groups"]
        assert len(rem_groups) == 1
        assert rem_groups[0]["eda"] == "ansysem"
        assert rem_groups[0]["label"] == "#1"
        assert adapters["ads-display4"].remote_batch["groups"] == []
        assert len(adapters["ansys-display4"].remote_batch["groups"]) == 1
        assert any(
            "remote_G_ads" in (c.payload.get("dismissed_origin_ids") or [])
            for c in adapters["ads-display4"].context_calls
        )

        # Now inspect AnsysEM with consume_staging=True -> clears the remaining group cleanly
        ans_reply = handler.handle(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "eda.inspect",
                    "arguments": {
                        "eda": "ansysem",
                        "summary": "Inspect AEDT and consume remaining AnsysEM staged groups",
                        "code": "def run(api, context):\n    return {'ok': True}\n",
                        "consume_staging": True,
                    },
                },
            }
        )
        assert ans_reply is not None
        ans_data = ans_reply["result"]["structuredContent"]
        assert ans_data["status"] == "passed"
        assert ans_data["staging_consumed"] is True
        assert control.staging.snapshot()["groups"] == []
        assert adapters["ansys-display4"].remote_batch["groups"] == []
        assert any(
            "remote_G_ansys" in (c.payload.get("dismissed_origin_ids") or [])
            for c in adapters["ansys-display4"].context_calls
        )
    finally:
        control.close()


def test_edit_policy_persists_across_focus_updates_and_forwards_branch_name(tmp_path: Path) -> None:
    control, adapters, _ = _make_setup(tmp_path)
    try:
        # Default policy is in_place
        assert control.focus.get()["edit_policy"] == "in_place"

        # Switching policy in auto mode preserves auto and sets branch_design
        f1 = control.set_focus(mode="auto", edit_policy="branch_design")
        assert f1["mode"] == "auto"
        assert f1["edit_policy"] == "branch_design"

        # Setting focus without edit_policy preserves previously chosen edit_policy
        f2 = control.set_focus(mode="focus", connection_id="ads-display4", locked=False)
        assert f2["mode"] == "focus"
        assert f2["edit_policy"] == "branch_design"

        # Switching back to in_place keeps focused target intact
        f3 = control.set_focus(
            mode="focus", connection_id="ads-display4", locked=False, edit_policy="in_place"
        )
        assert f3["connection_id"] == "ads-display4"
        assert f3["edit_policy"] == "in_place"

        # branch_name is forwarded to backend transport when specified
        res = control.run(
            eda="ads",
            mode="live_patch",
            branch_name="coupler_opt1",
            summary="Test branch_name forwarding",
            code="def run(api, context):\n    return {'ok': True}\n",
        )
        assert res["status"] == "passed"
        assert adapters["ads-display4"].run_calls[-1].payload["branch_name"] == "coupler_opt1"
    finally:
        control.close()


def test_rollback_scope_warning_propagation_and_lifo_superseding(tmp_path: Path) -> None:
    control, adapters, _ = _make_setup(tmp_path, rollback_mode="revert_unsaved")
    try:
        # 1. Patch 1 on lib:c1:layout (clean -> patch_only)
        p1 = control.run(
            eda="ads",
            mode="live_patch",
            cellview="lib:c1:layout",
            summary="Patch 1 on c1",
            code="def run(api, context):\n    return {'step': 1}\n",
        )
        assert p1["rollback_scope"] == "patch_only"
        assert p1["pre_modified"] is False
        assert "rollback_warning" not in p1

        # 2. Patch on different cellview lib:c2:layout -> must NOT supersede c1
        p_other = control.run(
            eda="ads",
            mode="live_patch",
            cellview="lib:c2:layout",
            summary="Patch on c2",
            code="def run(api, context):\n    return {'step': 2}\n",
        )
        assert control.jobs.get(p1["job_id"])["rollback_ready"] is True
        assert control.jobs.get(p1["job_id"])["accepted"] is False

        # 3. Branch patch on lib:c1:layout -> must NOT supersede in-place p1
        adapters["ads-display4"].rollback_mode = "delete_branch"
        p_branch = control.run(
            eda="ads",
            mode="live_patch",
            cellview="lib:c1:layout",
            branch_name="c1_opt",
            summary="Branch patch on c1",
            code="def run(api, context):\n    return {'step': 3}\n",
        )
        assert p_branch["rollback_scope"] == "atomic_branch"
        assert control.jobs.get(p1["job_id"])["rollback_ready"] is True

        # 4. Stacked in-place Patch 2 on lib:c1:layout supersedes p1 only
        adapters["ads-display4"].rollback_mode = "revert_unsaved"
        adapters["ads-display4"].pre_modified = True
        adapters["ads-display4"].rollback_scope = "to_last_disk_save"
        adapters["ads-display4"].rollback_warning = "Prior unsaved edits exist."
        p2 = control.run(
            eda="ads",
            mode="live_patch",
            cellview="lib:c1:layout",
            summary="Patch 2 stacked on c1",
            code="def run(api, context):\n    return {'step': 4}\n",
        )
        assert p2["rollback_scope"] == "to_last_disk_save"
        assert p2["pre_modified"] is True
        assert p2["rollback_warning"] == "Prior unsaved edits exist."

        p1_after = control.jobs.get(p1["job_id"])
        assert p1_after["accepted"] is True
        assert p1_after["rollback_ready"] is False
        assert p1_after["payload"]["superseded_by"] == p2["job_id"]
        assert control.jobs.get(p_other["job_id"])["rollback_ready"] is True
        assert control.jobs.get(p_branch["job_id"])["rollback_ready"] is True

        # 5. Follow-up delete_branch patch on SAME branch supersedes earlier bar on that branch
        adapters["ads-display4"].rollback_mode = "delete_branch"
        p_branch_2 = control.run(
            eda="ads",
            mode="live_patch",
            cellview="lib:c1_opt:layout",
            branch_name="c1_opt",
            summary="Follow-up on c1_opt",
            code="def run(api, context):\n    return {'step': 5}\n",
        )
        assert control.jobs.get(p_branch["job_id"])["accepted"] is True
        assert control.jobs.get(p_branch["job_id"])["rollback_ready"] is False
        assert (
            control.jobs.get(p_branch["job_id"])["payload"]["superseded_by"] == p_branch_2["job_id"]
        )
        assert control.jobs.get(p_branch_2["job_id"])["rollback_ready"] is True
        assert control.jobs.get(p_other["job_id"])["rollback_ready"] is True
    finally:
        control.close()


def test_http_get_mcp_returns_405_and_context_gates_manifest(tmp_path: Path) -> None:
    control, adapters, _ = _make_setup(tmp_path)
    srv = VNextHTTPServer(control, port=0, sync_interval_seconds=60.0)
    info = srv.start(write_state=False)
    try:
        # 1. Authorized GET /mcp returns 405 Method Not Allowed with Allow header (not 404).
        req = urllib.request.Request(
            f"{info['api_url']}/mcp",
            method="GET",
            headers={"Authorization": f"Bearer {info['token']}"},
        )
        try:
            urllib.request.urlopen(req, timeout=5)
        except urllib.error.HTTPError as err:
            assert err.code == 405
            allow = err.headers.get("Allow", "")
            assert "POST" in allow
            assert "DELETE" in allow
        else:
            raise AssertionError("GET /mcp must return HTTP 405 Method Not Allowed")

        # 2. Unauthenticated GET /mcp must still return 401.
        req_noauth = urllib.request.Request(f"{info['api_url']}/mcp", method="GET")
        try:
            urllib.request.urlopen(req_noauth, timeout=5)
        except urllib.error.HTTPError as err:
            assert err.code == 401
        else:
            raise AssertionError("Unauthenticated GET /mcp must return 401")

        # 3. Background sync_remote_staging omits include_manifest; explicit context() sets it.
        adapters["ads-display4"].context_calls.clear()
        control.sync_remote_staging(eda="ads")
        assert adapters["ads-display4"].context_calls[-1].payload.get("include_manifest") is None

        control.context(eda="ads")
        assert adapters["ads-display4"].context_calls[-1].payload.get("include_manifest") is True
    finally:
        srv.stop()
        control.close()


def test_immutable_selection_handles_ring_history_and_antihijack_clipboard(tmp_path: Path) -> None:
    copied_clips: list[str] = []
    control, adapters, _ = _make_setup(tmp_path)
    control._clipboard_writer = lambda txt: (copied_clips.append(txt), True)[1]
    try:
        # 1. Remote already had a copy_stamp BEFORE Runtime -> NEVER hijack clipboard on sync
        adapters["ads-display4"].remote_batch = {
            "state": "collecting",
            "copy_intent": "single",
            "copy_requested_at": "2026-12-01T00:00:00Z",
            "copy_seq": 1,
            "groups": [
                {
                    "group_id": "remote_old_1",
                    "eda": "ads",
                    "workspace": "/tmp/ws",
                    "cellview": "my_lib:amp:layout",
                    "selection": [{"id": "C1"}, {"id": "L1"}],
                    "note": "Check input match",
                }
            ],
        }
        control.sync_remote_staging(eda="ads")
        assert copied_clips == []
        snap1 = control.staging.snapshot()
        assert snap1["groups"][0]["ref_id"] == "S1"
        assert snap1["groups"][0]["handle"] == "[@eda:S1 amp:layout/C1,L1]"

        # 2. Remote quiet stage (copy_intent="none") adds S2 without touching clipboard
        adapters["ads-display4"].remote_batch = {
            **adapters["ads-display4"].remote_batch,
            "copy_intent": "none",
            "groups": [
                *adapters["ads-display4"].remote_batch["groups"],
                {
                    "group_id": "remote_2",
                    "eda": "ads",
                    "workspace": "/tmp/ws",
                    "cellview": "my_lib:amp:layout",
                    "selection": [{"id": f"X{i}"} for i in range(6)],
                    "note": "",
                },
            ],
        }
        control.sync_remote_staging(eda="ads")
        assert copied_clips == []
        snap2 = control.staging.snapshot()
        assert snap2["groups"][1]["ref_id"] == "S2"
        assert snap2["groups"][1]["handle"] == "[@eda:S2 amp:layout/6objs]"

        # 3. Remote Enter (copy_intent="single") writes ONLY S3/S4 handle to clipboard
        adapters["ansys-display4"].remote_batch = {
            "state": "staging",
            "copy_intent": "single",
            "copy_requested_at": "2026-12-03T06:00:00Z",
            "copy_seq": 2,
            "groups": [
                {
                    "group_id": "aedt_1",
                    "eda": "ansysem",
                    "workspace": "/tmp/Via.aedt",
                    "cellview": "Via:Nominal",
                    "selection": [{"name": "via_1"}, {"name": "via_2"}],
                    "note": "Move 50um apart",
                }
            ],
        }
        # First sync seeds baseline for ansys-display4 (anti-hijack), second triggers new stamp
        control.sync_remote_staging(eda="ansysem")
        assert copied_clips == []
        adapters["ansys-display4"].remote_batch = {
            **adapters["ansys-display4"].remote_batch,
            "copy_intent": "single",
            "copy_requested_at": "2026-12-03T06:00:05Z",
            "copy_seq": 3,
            "groups": [
                *adapters["ansys-display4"].remote_batch["groups"],
                {
                    "group_id": "aedt_2",
                    "eda": "ansysem",
                    "workspace": "/tmp/Via.aedt",
                    "cellview": "Via:Nominal",
                    "selection": [{"name": "line_3"}],
                    "note": "",
                },
            ],
        }
        control.sync_remote_staging(eda="ansysem")
        assert len(copied_clips) == 1
        assert copied_clips[-1] == "[@eda:S4 Via/line_3]"

        # 4. Delete S1 -> S2 stays S2 (immutable!), and S1 remains resolvable from ring history!
        control.staging.delete_group(snap1["groups"][0]["group_id"])
        snap_after_del = control.staging.snapshot()
        assert [g["ref_id"] for g in snap_after_del["groups"]] == ["S2", "S3", "S4"]

        ctx = control.context(refs=["[@eda:S1 amp:layout/C1,L1]", "S4"])
        resolved = {item["ref_id"]: item for item in ctx["resolved_refs"]}
        assert resolved["S1"]["active"] is False
        assert resolved["S1"]["note"] == "Check input match"
        assert resolved["S4"]["active"] is True
        assert resolved["S4"]["selection"][0]["name"] == "line_3"

        # 5. Remote Ctrl+Enter (copy_intent="batch") writes full active batch + eda.context hint
        adapters["ansys-display4"].remote_batch = {
            **adapters["ansys-display4"].remote_batch,
            "state": "dispatched",
            "copy_intent": "batch",
            "copy_requested_at": "2026-12-03T06:00:10Z",
            "copy_seq": 4,
        }
        control.sync_remote_staging(eda="ansysem")
        assert len(copied_clips) == 2
        assert "[@eda:S2 amp:layout/6objs]" in copied_clips[-1]
        assert "[@eda:S4 Via/line_3]" in copied_clips[-1]
        assert "eda.context(refs=" in copied_clips[-1]
    finally:
        control.close()


def test_staging_store_reloads_external_process_writes(tmp_path: Path) -> None:
    from eda_bridge_runtime.staging import StagingStore

    staging_path = tmp_path / "vnext-staging.json"
    store_a = StagingStore(staging_path)
    store_b = StagingStore(staging_path)

    res1 = store_a.upsert_group(
        {
            "eda": "ads",
            "workspace": "/tmp/demo_wrk",
            "cellview": "lib_a:amp:layout",
            "selection": [{"name": "C1", "type": "inst"}],
            "note": "first note",
        }
    )
    assert res1["group"]["ref_id"] == "S1"

    # Existing long-lived store_b must immediately observe store_a's S1 write.
    resolved = store_b.resolve_refs(["[@eda:S1 amp:layout/C1]"])
    assert len(resolved) == 1
    assert resolved[0]["ref_id"] == "S1"
    assert resolved[0]["note"] == "first note"
    recent = store_b.recent_refs()
    assert [r["ref_id"] for r in recent] == ["S1"]

    # Adding via store_b must advance monotonically to S2 rather than colliding on S1.
    res2 = store_b.upsert_group(
        {
            "eda": "ansysem",
            "workspace": "/tmp/demo.aedt",
            "cellview": "proj:design1",
            "selection": [{"name": "trace_1", "type": "object"}],
            "note": "second note",
        }
    )
    assert res2["group"]["ref_id"] == "S2"
    assert [g["ref_id"] for g in store_a.snapshot()["groups"]] == ["S1", "S2"]
