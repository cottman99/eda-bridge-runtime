import json
import urllib.error
import urllib.request

import pytest

from eda_bridge_runtime.cli import main
from eda_bridge_runtime.connections import ConnectionRegistry, ConnectionSpec, RuntimeConfig
from eda_bridge_runtime.control_plane import ControlPlane
from eda_bridge_runtime.local_api import LocalAPIServer
from eda_bridge_runtime.mcp import MCP_TOOLS, MCPHandler
from eda_bridge_runtime.protocol import RequestEnvelope, ResponseEnvelope
from eda_bridge_runtime.service import DurableService


@pytest.fixture
def policy_home(tmp_path, monkeypatch):
    monkeypatch.setenv("EDA_RUNTIME_HOME", str(tmp_path / "home"))
    return tmp_path / "home"


def test_persistence_legacy_registry_and_validation(policy_home, capsys):
    config = RuntimeConfig()
    assert config.get() == {"save_policy": "user_approval"}
    registry = ConnectionRegistry()
    legacy = {"connection_id": "test", "eda": "ads", "kind": "local", "command": ["python"]}
    registry.path.parent.mkdir(parents=True)
    registry.path.write_text(json.dumps({"schema_version": 1, "connections": [legacy]}))
    spec = registry.get("test")
    assert spec.save_policy is None
    assert config.resolve(spec)["save_policy_source"] == "global"
    assert main(["config", "set", "save_policy", "auto_save"]) == 0
    capsys.readouterr()
    assert main(["config", "get", "save_policy"]) == 0
    assert json.loads(capsys.readouterr().out)["save_policy"] == "auto_save"
    assert RuntimeConfig().resolve(spec)["save_policy"] == "auto_save"
    registry.set_save_policy("test", "agent_decided")
    fresh = ConnectionRegistry().get("test")
    assert RuntimeConfig().resolve(fresh) == {
        "save_policy": "agent_decided",
        "save_policy_source": "connection",
    }
    registry.set_save_policy("test", None)
    assert RuntimeConfig().resolve(registry.get("test"))["save_policy"] == "auto_save"
    for invalid in ("always", "", None, 7):
        with pytest.raises(ValueError):
            config.set_save_policy(invalid)
    with pytest.raises(ValueError):
        registry.set_save_policy("test", "invalid")


@pytest.mark.parametrize("kind", ["local", "ssh"])
def test_live_policy_executor_and_retired_rollback(policy_home, tmp_path, kind):
    registry = ConnectionRegistry()
    registry.upsert(
        ConnectionSpec(
            "test", "virtuoso", kind, ("python",), host="example.invalid" if kind == "ssh" else None
        )
    )
    calls = []

    class Transport:
        def request(self, envelope, **kwargs):
            calls.append(envelope)
            return ResponseEnvelope(
                request_id=envelope.request_id,
                status="completed",
                data={
                    "source_disk_state": "unchanged",
                    "target_dirty": True,
                    "save_result": "not_saved",
                    "save_policy": envelope.payload.get("save_policy"),
                },
            )

        def close(self):
            pass

    control = ControlPlane(
        registry, state_dir=tmp_path / "state", transport_factory=lambda _: Transport()
    )
    try:
        control.config.set_save_policy("auto_save")
        registry.set_save_policy("test", "user_approval")
        result = control.run(code="pass", connection="test")
        assert calls[-1].payload["save_policy"] == "user_approval"
        assert result["save_policy_source"] == "connection"
        assert result["source_disk_state"] == "unchanged"
        assert result["target_dirty"] is True
        assert result["save_result"] == "not_saved"
        with pytest.raises(TypeError):
            control.run(code="pass", save_policy="auto_save")
        for probe in (False, True):
            assert control.list_connections(probe=probe)[0]["save_policy"] == "user_approval"
        assert (
            control.context(action="resolve", refs="eda://live/test")["live_sessions"][0][
                "save_policy"
            ]
            == "user_approval"
        )
        for mode in ("background", "copy_solve"):
            control.run(code="pass", mode=mode, executor_ref="spectre")
            assert calls[-1].operation == "eda.copy_solve"
            assert calls[-1].payload["executor_ref"] == "spectre"
        handler = MCPHandler(control)
        handler.handle(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "eda.run",
                    "arguments": {
                        "code": "pass",
                        "mode": "copy_solve",
                        "executor_ref": "ocean",
                    },
                },
            }
        )
        assert calls[-1].payload["executor_ref"] == "ocean"
        handler.handle(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "eda.run",
                    "arguments": {"code": "pass", "save_policy": "auto_save"},
                },
            }
        )
        assert calls[-1].payload["save_policy"] == "user_approval"
        count = len(calls)
        assert control.job(action="rollback")["error"]["code"] == "unsupported_operation"
        assert len(calls) == count
        tools = {tool["name"]: tool for tool in MCP_TOOLS}
        assert tools["eda.job"]["inputSchema"]["properties"]["action"]["enum"] == [
            "status",
            "wait",
            "cancel",
        ]
        assert "save_policy" not in tools["eda.run"]["inputSchema"]["properties"]
        assert tools["eda.run"]["inputSchema"]["properties"]["executor_ref"]["type"] == "string"
    finally:
        control.close()


@pytest.mark.parametrize("initial", ["queued", "running", "completed", "failed", "cancelled"])
def test_two_stage_cancel_and_late_events(policy_home, tmp_path, initial):
    service = DurableService(
        tmp_path / "worker.sqlite3",
        tmp_path / "ledger.sqlite3",
        runtime_factory=lambda _: None,
        worker_command=lambda *_: [],
    )
    request = RequestEnvelope(
        operation="eda.copy_solve", target={"eda": "example"}, idempotency_key="two-stage"
    )
    jid = service.store.submit(request)["job_id"]
    if initial != "queued":
        service.store.transition(jid, "running")
        if initial != "running":
            service.store.transition(jid, initial, {"evidence": "original"})
    registry = ConnectionRegistry()
    registry.upsert(ConnectionSpec("test", "example", "local", ("python",)))

    class Transport:
        def request(self, envelope, **kwargs):
            return service.handle(envelope)

        def close(self):
            pass

    control = ControlPlane(
        registry, state_dir=tmp_path / "client", transport_factory=lambda _: Transport()
    )
    control.jobs.record_job(
        job_id=jid,
        remote_job_id=jid,
        connection_id="test",
        eda="example",
        mode="copy_solve",
        status=initial,
    )
    try:
        response = control.job(action="cancel", job_id=jid)
        expected = (
            "cancelled"
            if initial == "queued"
            else "cancellation_requested"
            if initial == "running"
            else initial
        )
        assert response["status"] == expected
        assert response["cancelled"] is (expected == "cancelled")
        if initial == "running":
            assert response["cancellation_requested"] is True
            assert service.store.get(jid)["state"] == "running"
            assert control.job(action="status", job_id=jid)["status"] != "cancelled"
            service.store.transition(jid, "cancelled", {"evidence": "worker stopped"})
        terminal = "cancelled" if initial in {"running", "queued"} else initial
        assert control.job(action="status", job_id=jid)["status"] == terminal
        before = service.store.get(jid)
        with pytest.raises(ValueError):
            service.store.transition(jid, "running", {"evidence": "late"})
        assert service.store.get(jid) == before
        indexed = control.jobs.get_job(jid)
        assert control.jobs.update_job(jid, status="running", result={"late": True}) == indexed
        assert (
            control.jobs.record_job(
                job_id=jid, connection_id="test", eda="example", mode="copy_solve", status="running"
            )
            == indexed
        )
    finally:
        control.close()
        service.store.close()


def test_policy_http_and_ui(policy_home, tmp_path):
    registry = ConnectionRegistry()
    registry.upsert(ConnectionSpec("test", "ads", "local", ("python",)))
    control = ControlPlane(registry, state_dir=tmp_path / "state")
    server = LocalAPIServer(control, port=0, state_path=tmp_path / "server.json")
    info = server.start(write_state=False)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def call(path, body=None, auth=True):
        headers = {"Content-Type": "application/json"}
        if auth:
            headers["Authorization"] = "Bearer " + info["token"]
        request = urllib.request.Request(
            info["api_url"] + path,
            headers=headers,
            data=json.dumps(body).encode() if body is not None else None,
        )
        with opener.open(request, timeout=10) as response:
            return json.load(response)

    try:
        assert call("/v1/config")["save_policy"] == "user_approval"
        assert call("/v1/config", {"save_policy": "auto_save"})["save_policy"] == "auto_save"
        assert (
            call("/v1/connections/test/policy", {"save_policy": "agent_decided"})[
                "save_policy_source"
            ]
            == "connection"
        )
        assert (
            call("/v1/connections/test/policy", {"save_policy": None})["save_policy"] == "auto_save"
        )
        with pytest.raises(urllib.error.HTTPError) as error:
            call("/v1/config", {"save_policy": "invalid"})
        assert error.value.code == 400
        with pytest.raises(urllib.error.HTTPError) as error:
            call("/v1/config", {"save_policy": "user_approval"}, auth=False)
        assert error.value.code == 401
        assert RuntimeConfig().get()["save_policy"] == "auto_save"
        with opener.open(info["api_url"] + "/ui?token=" + info["token"]) as response:
            html = response.read().decode()
        assert "data-policy" in html
        assert "ROLLBACK" not in html
    finally:
        server.stop()
        control.close()


@pytest.mark.parametrize("kind", ["local", "ssh"])
def test_connect_save_policy(policy_home, monkeypatch, capsys, kind):
    def provision(*args, **kwargs):
        registry = args[0] if kind == "local" else kwargs["registry"]
        spec = ConnectionSpec(
            "new", "ads", kind, ("python",), host="example.invalid" if kind == "ssh" else None
        )
        registry.upsert(spec)
        return {"registered": [spec.to_dict()]}

    method = "connect_local_targets" if kind == "local" else "provision_ssh_host"
    monkeypatch.setattr("eda_bridge_runtime.provisioner." + method, provision)
    target = ["--local"] if kind == "local" else ["--ssh", "example.invalid"]
    assert main(["connect", *target, "--save-policy", "agent_decided"]) == 0
    assert ConnectionRegistry().get("new").save_policy == "agent_decided"
    assert json.loads(capsys.readouterr().out)["registered"][0]["save_policy"] == "agent_decided"
