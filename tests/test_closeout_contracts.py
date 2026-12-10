import json

import pytest

from eda_bridge_runtime import cli
from eda_bridge_runtime.control_plane import ControlPlane
from eda_bridge_runtime.protocol import RequestEnvelope
from eda_bridge_runtime.service import DurableService


@pytest.mark.parametrize(
    ("connections", "status"),
    [
        ([], "ok"),
        ([{"reachable": True}], "ok"),
        ([{"reachable": False}], "degraded"),
        ([{"reachable": True}, {"reachable": False}], "degraded"),
    ],
)
def test_doctor_probe_status(tmp_path, monkeypatch, capsys, connections, status):
    monkeypatch.setenv("EDA_RUNTIME_HOME", str(tmp_path))
    monkeypatch.setattr(ControlPlane, "list_connections", lambda self, **kw: connections)
    assert cli.main(["doctor", "--probe", "--registry", str(tmp_path / "registry.json")]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == status


def test_job_status_preserves_running_and_cancellation(tmp_path, monkeypatch):
    service = DurableService(
        tmp_path / "jobs.db",
        tmp_path / "ledger.db",
        resource_path=tmp_path / "resources.db",
        runtime_factory=lambda _: None,
        worker_command=lambda *_: [],
    )
    monkeypatch.setattr("eda_bridge_runtime.jobs.pid_is_alive", lambda _: True)
    try:
        job_id = service.store.submit(
            RequestEnvelope(
                operation="eda.copy_solve",
                idempotency_key="status-regression",
            )
        )["job_id"]
        request = RequestEnvelope(operation="job.status", payload={"job_id": job_id})
        assert service.handle(request).data["status"] == "queued"
        service.store.transition(job_id, "running", {"event": "worker.started", "pid": 123})
        assert service.handle(request).data["status"] == "running"
        service.store.cancel(job_id, "Verify cancellation status")
        assert service.handle(request).data["status"] == "cancellation_requested"
        service.store.transition(job_id, "cancelled", {})
        assert service.handle(request).data["status"] == "cancelled"
    finally:
        service.store.close()
