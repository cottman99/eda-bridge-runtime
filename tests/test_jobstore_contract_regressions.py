import json
import sqlite3
from pathlib import Path

import pytest

from eda_bridge_runtime import ConnectionRegistry, ConnectionSpec, ControlPlane
from eda_bridge_runtime.jobs import JobStore
from eda_bridge_runtime.mcp import MCP_TOOLS, MCPHandler
from eda_bridge_runtime.protocol import RequestEnvelope, ResponseEnvelope
from eda_bridge_runtime.service import DurableService


def no_history(*args, **kwargs):
    pytest.fail("Unexpected event history read")


def test_event_cache_and_status_without_history_or_write_lock(tmp_path, monkeypatch):
    service = DurableService(
        tmp_path / "jobs.db",
        tmp_path / "ledger.db",
        resource_path=tmp_path / "resources.db",
        runtime_factory=no_history,
        worker_command=no_history,
    )
    store = service.store
    try:
        job_id = store.submit(RequestEnvelope(operation="eda.copy_solve", idempotency_key="a"))[
            "job_id"
        ]
        other_id = store.submit(RequestEnvelope(operation="eda.copy_solve", idempotency_key="b"))[
            "job_id"
        ]
        store.transition(job_id, "running", {"event": "worker.started", "pid": 101})
        store.transition(other_id, "running", {"event": "worker.started", "pid": 102})
        monkeypatch.setattr(store, "events", no_history)
        monkeypatch.setattr("eda_bridge_runtime.jobs.pid_is_alive", lambda pid: pid == 101)
        for percent in range(100):
            event = store.record_event(
                job_id, {"event": "job.progress", "progress": {"percent": percent}}
            )
        assert store.get(job_id)["last_cursor"] == event["cursor"]
        row = store.connection.execute(
            "SELECT * FROM job_events WHERE cursor = ?", (event["cursor"],)
        ).fetchone()
        assert event == {
            "cursor": row["cursor"],
            "timestamp": row["timestamp"],
            "state": row["state"],
            "detail": json.loads(row["detail_json"]),
        }
        monkeypatch.setattr(store, "latest_progress", no_history)
        statements = []
        store.connection.set_trace_callback(statements.append)
        response = service.handle(
            RequestEnvelope(operation="job.status", payload={"job_id": job_id})
        )
        assert response.data["percent"] == 99
        assert store.get(other_id)["state"] == "running"
        assert not any("BEGIN" in sql.upper() or "JOB_EVENTS" in sql.upper() for sql in statements)
    finally:
        store.close()


def test_legacy_migration_progress_and_worker_fallback(tmp_path, monkeypatch):
    path = tmp_path / "jobs.db"
    with sqlite3.connect(path) as db:
        db.execute("""CREATE TABLE jobs (
            job_id TEXT PRIMARY KEY, request_id TEXT NOT NULL UNIQUE,
            idempotency_key TEXT UNIQUE, state TEXT NOT NULL, request_json TEXT NOT NULL,
            result_json TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
    store = JobStore(path, resource_path=tmp_path / "resources.db")
    try:
        job_id = store.submit(
            RequestEnvelope(operation="eda.copy_solve", idempotency_key="legacy")
        )["job_id"]
        store.transition(job_id, "running", {"event": "worker.started", "pid": 101})
        store.record_event(job_id, {"event": "job.progress", "progress": {"percent": 12}})
        store.record_event(job_id, {"event": "job.progress", "progress": {"percent": 34}})
        store.record_event(job_id, {"event": "log"})
        with store.connection:
            store.connection.execute(
                "UPDATE jobs SET worker_pid = NULL, latest_progress_json = NULL"
            )
        assert store.latest_progress(job_id) == {"percent": 34}
        monkeypatch.setattr("eda_bridge_runtime.jobs.pid_is_alive", lambda pid: False)
        assert store.recover_orphans(job_id=job_id)[0]["state"] == "orphaned"
        assert "idx_job_events_job_cursor" in {
            row["name"] for row in store.connection.execute("PRAGMA index_list(job_events)")
        }
    finally:
        store.close()
    JobStore(path).close()


@pytest.mark.parametrize("mode", ["live", "live_patch", "background", "copy_solve"])
def test_mcp_passes_idempotency_and_docs_bound(tmp_path, mode):
    calls = []

    class Transport:
        def request(self, envelope, **kwargs):
            calls.append(envelope)
            return ResponseEnvelope(request_id=envelope.request_id, status="completed", data={})

        def close(self):
            pass

    registry = ConnectionRegistry(tmp_path / "connections.json")
    registry.upsert(
        ConnectionSpec(connection_id="test", eda="ads", kind="local", command=("bridge",))
    )
    control = ControlPlane(registry, state_dir=tmp_path, transport_factory=lambda spec: Transport())
    handler = MCPHandler(control)

    def call(name, arguments):
        result = handler.handle(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments},
            }
        )
        assert not result["result"].get("isError")

    try:
        call(
            "eda.run",
            {"code": "pass", "mode": mode, "connection": "test", "idempotency_key": "retry-key"},
        )
        assert calls[-1].idempotency_key == "retry-key"
        call("eda.run", {"code": "pass", "mode": mode, "connection": "test"})
        assert calls[-1].idempotency_key.startswith("idem_")
        call(
            "eda.docs", {"action": "get", "path": "guide", "connection": "test", "max_chars": 1234}
        )
        assert calls[-1].operation == "docs.get"
        assert calls[-1].payload["max_chars"] == 1234
        call("eda.docs", {"action": "get", "path": "guide", "connection": "test"})
        assert "max_chars" not in calls[-1].payload
    finally:
        control.close()


def test_public_contract_schema_and_skill():
    tools = {tool["name"]: tool for tool in MCP_TOOLS}
    assert tools["eda.run"]["annotations"]["destructiveHint"] is True
    assert tools["eda.run"]["inputSchema"]["properties"]["idempotency_key"]["type"] == "string"
    assert tools["eda.docs"]["inputSchema"]["properties"]["max_chars"] == {
        "type": "integer",
        "minimum": 200,
        "maximum": 65536,
    }
    for name in ("eda.inspect", "eda.run"):
        for language in ("Python", "SKILL", "JavaScript"):
            assert language in tools[name]["description"]
            assert language in tools[name]["inputSchema"]["properties"]["code"]["description"]
    skill = (
        Path(__file__).parents[1] / "plugins/eda-bridge-runtime/skills/eda-runtime-control/SKILL.md"
    ).read_text()
    assert "rollback" not in skill.lower()
    assert "reversible" not in skill.lower()
    assert "save_policy" in skill
    assert "executor_ref" in skill
