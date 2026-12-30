import json
import sqlite3

import pytest

from eda_bridge_runtime.ledger import ExecutionLedger
from eda_bridge_runtime.protocol import RequestEnvelope


def test_ledger_hash_chain_and_finalization(tmp_path):
    ledger = ExecutionLedger(tmp_path / "ledger.sqlite3")
    first = ledger.append(
        run_id="run-1", request_id="req-1", event_type="started", source="test", payload={}
    )
    second = ledger.append(
        run_id="run-1", request_id="req-1", event_type="done", source="test", payload={}
    )
    assert second["previous_hash"] == first["event_hash"]
    assert ledger.verify("run-1")
    ledger.finalize("run-1")
    with pytest.raises(ValueError, match="finalized"):
        ledger.append(
            run_id="run-1", request_id="req-1", event_type="late", source="test", payload={}
        )


def test_ledger_redacts_secrets(tmp_path):
    ledger = ExecutionLedger(tmp_path / "ledger.sqlite3")
    ledger.append(
        run_id="run-1",
        request_id="req-1",
        event_type="test",
        source="test",
        payload={"auth_token": "abc", "message": "Bearer abc.def"},
    )
    payload = ledger.events()[0]["payload"]
    assert payload == {"auth_token": "[REDACTED]", "message": "Bearer [REDACTED]"}


def test_events_are_database_append_only(tmp_path):
    path = tmp_path / "ledger.sqlite3"
    ledger = ExecutionLedger(path)
    ledger.append(run_id="run-1", request_id="req-1", event_type="test", source="test", payload={})
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        ledger._connection.execute("DELETE FROM events")


def test_export_is_valid_ndjson(tmp_path):
    ledger = ExecutionLedger(tmp_path / "ledger.sqlite3")
    ledger.append(
        run_id="run-1", request_id="req-1", event_type="test", source="test", payload={"x": 1}
    )
    destination = tmp_path / "events.ndjson"
    ledger.export_ndjson(destination)
    assert json.loads(destination.read_text(encoding="utf-8"))["payload"] == {"x": 1}


def test_idempotency_claim_is_persistent_and_detects_conflict(tmp_path):
    ledger = ExecutionLedger(tmp_path / "ledger.sqlite3")
    request = RequestEnvelope(
        target={"eda": "fake"},
        operation="eda.live_patch",
        payload={"value": 1},
        idempotency_key="property-1",
    )
    assert ledger.claim_idempotency(request)["state"] == "claimed"
    assert ledger.claim_idempotency(request)["state"] == "in_progress"
    ledger.complete_idempotency(request, {"status": "completed", "request_id": request.request_id})
    assert ledger.claim_idempotency(request)["state"] == "completed"
    conflicting = RequestEnvelope(
        target={"eda": "fake"},
        operation="eda.live_patch",
        payload={"value": 2},
        idempotency_key="property-1",
    )
    assert ledger.claim_idempotency(conflicting)["state"] == "conflict"


def terminal(ledger, rid, status="completed"):
    ledger.append(
        run_id=rid,
        request_id=rid,
        event_type="request.completed",
        source="runtime",
        payload={"observed_result": {"status": status}},
    )
    ledger.finalize(rid)


def age(ledger):
    with ledger._connection as db:
        db.execute("UPDATE finalized_runs SET finalized_at='2000-01-01T00:00:00Z'")


def test_expiry_protects_active_replay_and_recent_runs(tmp_path, monkeypatch):
    monkeypatch.setenv("EDA_LEDGER_RETENTION_DAYS", "30")
    path = tmp_path / "audit.db"
    req = RequestEnvelope(operation="eda.live_patch", request_id="done", idempotency_key="once")
    active = RequestEnvelope(
        operation="eda.copy_solve", request_id="active", idempotency_key="busy"
    )
    with ExecutionLedger(path) as ledger:
        ledger.claim_idempotency(req)
        ledger.complete_idempotency(req, {"status": "completed", "data": {"answer": 42}})
        ledger.claim_idempotency(active)
        terminal(ledger, "done")
        terminal(ledger, "error", "failed")
        terminal(ledger, "active", "failed")
        terminal(ledger, "pending", "accepted")
        ledger.record_request(RequestEnvelope(operation="eda.inspect", request_id="open"), {})
        age(ledger)
        assert ledger.prune()["eligible"] == 2
        assert ledger.verify("done")
    with ExecutionLedger(path) as ledger:
        terminal(ledger, "new")
        assert not ledger.events(run_id="done")
        assert not ledger.events(run_id="error")
        for rid in ("active", "open", "new", "pending"):
            assert ledger.verify(rid)
        assert ledger.claim_idempotency(req)["response"]["data"] == {"answer": 42}
        assert ledger.claim_idempotency(active)["state"] == "in_progress"
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            ledger._connection.execute("DELETE FROM events")


def test_prune_rollback_restores_delete_guard(tmp_path):
    with ExecutionLedger(tmp_path / "ledger.db") as ledger:
        terminal(ledger, "old")
        age(ledger)
        ledger._connection.execute("""CREATE TRIGGER fail BEFORE DELETE ON finalized_runs
            BEGIN SELECT RAISE(ABORT,'interrupted'); END""")
        with pytest.raises(sqlite3.IntegrityError, match="interrupted"):
            ledger.prune(apply=True)
        assert ledger.verify("old")
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            ledger._connection.execute("DELETE FROM events")
        with pytest.raises(ValueError):
            ledger.prune(days=0, apply=True)


def test_legacy_rows_do_not_block_expiry(tmp_path):
    with ExecutionLedger(tmp_path / "mixed.db") as ledger:
        for i in range(18):
            terminal(ledger, str(i), "passed")
        with ledger._connection as db:
            db.execute("UPDATE finalized_runs SET finalized_at='2000-01-01T03:01:07.688+08:00'")
            db.execute("UPDATE finalized_runs SET finalized_at='unknown' WHERE run_id='0'")
            db.execute("UPDATE finalized_runs SET final_hash='legacy' WHERE run_id='1'")
            db.execute("DELETE FROM retention_state")
        first = ledger.prune(automatic=True, apply=True)
        assert first["unverified"] == 2 and first["removed"] == 14
        assert ledger.prune(automatic=True, apply=True)["removed"] == 2
        assert [e["run_id"] for e in ledger.events()] == ["0", "1"]
