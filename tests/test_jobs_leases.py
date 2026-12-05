import time

import pytest

from eda_bridge_runtime import jobs
from eda_bridge_runtime.jobs import JobStore, pid_is_alive
from eda_bridge_runtime.lease import LeaseStore, LeaseTicket
from eda_bridge_runtime.protocol import RequestEnvelope, ResponseEnvelope
from eda_bridge_runtime.supervisor import run_job_worker


def request(key="same-key"):
    return RequestEnvelope(
        target={"eda": "example"},
        operation="eda.copy_solve",
        idempotency_key=key,
    )


def test_job_submission_is_idempotent(tmp_path):
    store = JobStore(tmp_path / "jobs.sqlite3", resource_path=tmp_path / "resources.sqlite3")
    envelope = request()
    first = store.submit(envelope)
    second = store.submit(request())
    assert second["job_id"] == first["job_id"]
    assert first["request_id"] == envelope.request_id


def test_job_transitions_and_cursor(tmp_path):
    store = JobStore(tmp_path / "jobs.sqlite3", resource_path=tmp_path / "resources.sqlite3")
    job = store.submit(request())
    store.transition(job["job_id"], "running")
    store.transition(job["job_id"], "completed", {"count": 2})
    events = store.events(job["job_id"], after_cursor=1)
    assert [event["state"] for event in events] == ["running", "completed"]
    with pytest.raises(ValueError):
        store.transition(job["job_id"], "running")


def test_lease_fencing_rejects_stale_owner(tmp_path):
    store = LeaseStore(tmp_path / "leases.sqlite3")
    stale = store.acquire("eda:slot-1", "worker-a", ttl_seconds=0.001)
    assert isinstance(stale, LeaseTicket)
    time.sleep(0.01)
    with pytest.raises(RuntimeError):
        store.acquire("eda:slot-1", "worker-b")
    assert store.release(stale)
    current = store.acquire("eda:slot-1", "worker-b")
    assert current.fencing_token > stale.fencing_token
    assert not store.release(stale)


def test_lease_blocks_other_live_owner(tmp_path):
    store = LeaseStore(tmp_path / "leases.sqlite3")
    store.acquire("eda:slot-1", "worker-a")
    with pytest.raises(RuntimeError, match="leased"):
        store.acquire("eda:slot-1", "worker-b")


def test_durable_worker_reloads_request_and_persists_result(tmp_path):
    store = JobStore(tmp_path / "jobs.sqlite3", resource_path=tmp_path / "resources.sqlite3")
    submitted = store.submit(request())

    def handler(envelope):
        return ResponseEnvelope(
            request_id=envelope.request_id,
            status="completed",
            job_id=submitted["job_id"],
            data={"observed": 7},
        )

    response = run_job_worker(store, submitted["job_id"], handler)
    assert response.status == "completed"
    completed = store.get(submitted["job_id"])
    assert completed["state"] == "completed"
    assert completed["result"]["data"] == {"observed": 7}


def test_durable_worker_normalizes_exception(tmp_path):
    store = JobStore(tmp_path / "jobs.sqlite3", resource_path=tmp_path / "resources.sqlite3")
    submitted = store.submit(request())

    def handler(_envelope):
        raise RuntimeError("synthetic failure")

    response = run_job_worker(store, submitted["job_id"], handler)
    assert response.status == "failed"
    assert store.get(submitted["job_id"])["state"] == "failed"


def test_recovery_marks_dead_worker_orphaned_without_replay(tmp_path, monkeypatch):
    store = JobStore(tmp_path / "jobs.sqlite3", resource_path=tmp_path / "resources.sqlite3")
    submitted = store.submit(request())
    store.record_event(submitted["job_id"], {"event": "worker.spawned", "pid": 987654321})
    store.transition(submitted["job_id"], "running", {"event": "worker.started", "pid": 987654321})
    monkeypatch.setattr("eda_bridge_runtime.jobs.pid_is_alive", lambda _pid: False)
    recovered = store.recover_orphans()
    assert [job["job_id"] for job in recovered] == [submitted["job_id"]]
    assert store.get(submitted["job_id"])["state"] == "orphaned"
    assert store.events(submitted["job_id"])[-1]["detail"]["event"] == "worker.orphaned"


def test_recovery_leaves_live_worker_running(tmp_path, monkeypatch):
    store = JobStore(tmp_path / "jobs.sqlite3", resource_path=tmp_path / "resources.sqlite3")
    submitted = store.submit(request())
    store.transition(submitted["job_id"], "running", {"event": "worker.started", "pid": 123})
    monkeypatch.setattr("eda_bridge_runtime.jobs.pid_is_alive", lambda _pid: True)
    assert store.recover_orphans() == []
    assert store.get(submitted["job_id"])["state"] == "running"


def test_pid_probe_public_and_alias_treat_invalid_pid_as_dead(monkeypatch):
    def invalid_pid(_pid, _signal):
        raise OSError("invalid pid")

    monkeypatch.setattr("eda_bridge_runtime.jobs.os.kill", invalid_pid)
    assert pid_is_alive(2147483647) is False
    assert jobs._pid_is_alive(2147483647) is False


def test_recovery_uses_running_owner_after_duplicate_spawn(tmp_path, monkeypatch):
    store = JobStore(tmp_path / "jobs.sqlite3", resource_path=tmp_path / "resources.sqlite3")
    job_id = store.submit(request())["job_id"]
    store.transition(job_id, "running", {"event": "worker.started", "pid": 101})
    store.record_event(job_id, {"event": "worker.spawned", "pid": 102})
    monkeypatch.setattr("eda_bridge_runtime.jobs.pid_is_alive", lambda pid: pid == 101)
    assert store.recover_orphans() == []
    assert store.get(job_id)["state"] == "running"
    store.transition(job_id, "completed", {"observed": "winner completed"})


def test_recovery_waits_for_every_queued_spawn(tmp_path, monkeypatch):
    store = JobStore(tmp_path / "jobs.sqlite3", resource_path=tmp_path / "resources.sqlite3")
    job_id = store.submit(request())["job_id"]
    store.record_event(job_id, {"event": "worker.spawned", "pid": 101})
    store.record_event(job_id, {"event": "worker.spawned", "pid": 102})
    monkeypatch.setattr("eda_bridge_runtime.jobs.pid_is_alive", lambda pid: pid == 101)
    assert store.recover_orphans() == []
    assert store.get(job_id)["state"] == "queued"
