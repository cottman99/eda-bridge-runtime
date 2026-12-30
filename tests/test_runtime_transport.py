import io
import json
import os
import sys
import time

from eda_bridge_runtime.adapter import Adapter, AdapterResult
from eda_bridge_runtime.ledger import ExecutionLedger
from eda_bridge_runtime.protocol import HANDSHAKE_PROTOCOL, RequestEnvelope
from eda_bridge_runtime.runtime import Runtime
from eda_bridge_runtime.transport import (
    LocalTransport,
    PersistentStdioTransport,
    SSHStdioTransport,
    serve_json_lines,
)


class FakeAdapter(Adapter):
    name = "fake"
    version = "1"

    def capabilities(self, target=None):
        del target
        return {"operations": ["eda.inspect"], "escape_lanes": []}

    def execute(self, request, context):
        context.emit("adapter.observation", {"operation": request.operation})
        return AdapterResult(status="completed", result={"value": 42})


class CountingAdapter(FakeAdapter):
    def __init__(self):
        self.calls = 0

    def execute(self, request, context):
        self.calls += 1
        return super().execute(request, context)


def make_runtime(tmp_path):
    runtime = Runtime(
        ExecutionLedger(tmp_path / "ledger.sqlite3"),
        resource_path=tmp_path / "resources.sqlite3",
    )
    runtime.register("fake", FakeAdapter())
    return runtime


def read_request():
    return RequestEnvelope(
        target={"eda": "fake"},
        operation="eda.inspect",
        payload={"code": "result = 42"},
    )


def test_local_transport_and_ledger_verification(tmp_path):
    runtime = make_runtime(tmp_path)
    req = read_request()
    response = LocalTransport(runtime.execute).request(req)
    assert response.status == "completed"
    assert response.ok is True
    assert response.data == {"value": 42}
    events = runtime.ledger.events(run_id=req.request_id)
    observation = next(event for event in events if event["event_type"] == "adapter.observation")
    assert observation["payload"]["operation"] == "eda.inspect"
    assert runtime.ledger.verify(req.request_id)


def test_runtime_exposes_adapter_capabilities_without_adapter_execute(tmp_path):
    runtime = Runtime(
        ExecutionLedger(tmp_path / "ledger.sqlite3"),
        resource_path=tmp_path / "resources.sqlite3",
    )
    adapter = CountingAdapter()
    runtime.register("fake", adapter)
    request = RequestEnvelope(
        target={"eda": "fake", "profile": "test"},
        operation="runtime.capabilities",
        payload={},
    )
    response = runtime.execute(request)
    assert response.status == "completed"
    assert response.data["capabilities"]["operations"] == ["eda.inspect"]
    assert adapter.calls == 0
    assert runtime.ledger.verify(request.request_id)


def test_missing_adapter_is_audited_failure(tmp_path):
    runtime = make_runtime(tmp_path)
    request = RequestEnvelope(
        target={"eda": "missing"},
        operation="eda.inspect",
        payload={},
    )
    response = runtime.execute(request)
    assert response.status == "failed"
    assert response.ok is False
    assert response.error["code"] == "adapter_not_found"
    assert runtime.ledger.verify(request.request_id)


def test_json_lines_server_v2_handshake_and_envelope(tmp_path):
    runtime = make_runtime(tmp_path)
    request = read_request()
    source = io.StringIO(
        json.dumps({"protocol": HANDSHAKE_PROTOCOL, "version": 2})
        + "\n"
        + json.dumps(request.to_dict())
        + "\n"
    )
    destination = io.StringIO()
    serve_json_lines(
        source,
        destination,
        runtime.execute,
        bridge="fake",
        bridge_version="0.5.0a1",
    )
    responses = [json.loads(line) for line in destination.getvalue().splitlines()]
    assert responses[0]["protocol"] == HANDSHAKE_PROTOCOL
    assert responses[0]["version"] == 2
    assert responses[0]["bridge"] == "fake"
    assert responses[0]["bridge_version"] == "0.5.0a1"
    assert "context.get" in responses[0]["fast_ops"]
    assert responses[1]["status"] == "completed"
    assert responses[1]["data"] == {"value": 42}


def test_json_lines_server_isolates_bad_frame_and_continues(tmp_path):
    runtime = make_runtime(tmp_path)
    request = read_request()
    source = io.StringIO("not-json\n" + json.dumps(request.to_dict()) + "\n")
    destination = io.StringIO()
    serve_json_lines(source, destination, runtime.execute)
    responses = [json.loads(line) for line in destination.getvalue().splitlines()]
    assert responses[0]["status"] == "failed"
    assert responses[0]["error"]["code"] == "JSONDecodeError"
    assert responses[1]["status"] == "completed"


def test_json_lines_handshake_rejects_unsupported_version(tmp_path):
    destination = io.StringIO()
    serve_json_lines(
        io.StringIO(json.dumps({"protocol": HANDSHAKE_PROTOCOL, "version": 9}) + "\n"),
        destination,
        make_runtime(tmp_path).execute,
    )
    assert json.loads(destination.getvalue())["version"] is None


def test_json_lines_preserves_structured_admission_error():
    from eda_bridge_runtime.errors import ExecutionError

    def handler(_request):
        raise ExecutionError(
            "idempotency_conflict",
            "Different request",
            phase="admission",
            evidence={"owner": "first"},
        )

    destination = io.StringIO()
    serve_json_lines(io.StringIO(json.dumps(read_request().to_dict()) + "\n"), destination, handler)
    error = json.loads(destination.getvalue())["error"]
    assert error["code"] == "idempotency_conflict"
    assert error["details"]["phase"] == "admission"
    assert error["details"]["evidence"] == {"owner": "first"}


def test_mutation_is_not_executed_twice_for_same_key(tmp_path):
    runtime = Runtime(
        ExecutionLedger(tmp_path / "ledger.sqlite3"),
        resource_path=tmp_path / "resources.sqlite3",
    )
    adapter = CountingAdapter()
    runtime.register("fake", adapter)
    first = RequestEnvelope(
        target={"eda": "fake"},
        operation="eda.live_patch",
        payload={"value": 1},
        idempotency_key="stable-key",
    )
    assert runtime.execute(first).status == "completed"
    retry = RequestEnvelope(
        target=first.target,
        operation=first.operation,
        payload=first.payload,
        idempotency_key=first.idempotency_key,
    )
    response = runtime.execute(retry)
    assert response.status == "completed"
    assert response.data["deduplicated"] is True
    assert response.data["original_request_id"] == first.request_id
    assert adapter.calls == 1


def test_mutation_key_conflict_is_rejected(tmp_path):
    runtime = Runtime(
        ExecutionLedger(tmp_path / "ledger.sqlite3"),
        resource_path=tmp_path / "resources.sqlite3",
    )
    runtime.register("fake", CountingAdapter())
    first = RequestEnvelope(
        target={"eda": "fake"},
        operation="eda.live_patch",
        payload={"value": 1},
        idempotency_key="stable-key",
    )
    runtime.execute(first)
    conflict = RequestEnvelope(
        target={"eda": "fake"},
        operation="eda.live_patch",
        payload={"value": 2},
        idempotency_key="stable-key",
    )
    response = runtime.execute(conflict)
    assert response.status == "failed"
    assert response.error["code"] == "idempotency_conflict"


def test_ssh_transport_uses_one_remote_command_string_and_env():
    transport = SSHStdioTransport(
        "eda.example",
        ["ads-agent", "runtime", "serve", "--ledger", "/tmp/a b.sqlite3"],
        env={"HPEESOF_DIR": "/opt/keysight/ADS2026"},
    )
    assert transport.command[0] == "ssh"
    assert transport.command[-2] == "eda.example"
    assert "/usr/bin/env HPEESOF_DIR=/opt/keysight/ADS2026" in transport.command[-1]
    assert "'/tmp/a b.sqlite3'" in transport.command[-1]
    assert "BatchMode=yes" in transport.command
    assert "ServerAliveInterval=15" in transport.command
    assert transport.timeout_seconds == 30


def test_transport_close_is_bounded_and_stops_descendant_process(tmp_path):
    heartbeat = tmp_path / "descendant-heartbeat.txt"
    child_code = (
        "import pathlib,sys,time; p=pathlib.Path(sys.argv[1]); "
        "[(p.open('a').write('x'), time.sleep(0.05)) for _ in range(1200)]"
    )
    parent_code = (
        "import json,pathlib,subprocess,sys,time; "
        "child=subprocess.Popen([sys.executable,'-u','-c',sys.argv[2],sys.argv[1]]); "
        "p=pathlib.Path(sys.argv[1]); "
        "deadline=time.monotonic()+5; "
        "\nwhile not p.exists() and time.monotonic()<deadline: time.sleep(0.01); "
        "\nprint(json.dumps({'protocol':'eda-runtime.handshake/v2','version':2,"
        "'bridge':'test','bridge_version':'0.5.0a1','fast_ops':[]}),flush=True); "
        "time.sleep(60)"
    )
    transport = PersistentStdioTransport(
        [sys.executable, "-u", "-c", parent_code, str(heartbeat), child_code],
        timeout_seconds=5,
    )
    transport._start()
    assert heartbeat.is_file()

    started = time.monotonic()
    transport.close()
    elapsed = time.monotonic() - started
    size_after_close = os.path.getsize(heartbeat)
    time.sleep(0.25)

    assert elapsed < 4
    assert os.path.getsize(heartbeat) == size_after_close


def test_poll_snapshots_return_in_full_without_ledger_writes(tmp_path):
    runtime = make_runtime(tmp_path)

    class Snapshot(FakeAdapter):
        def execute(self, request, context):
            context.emit("adapter.observation", {"sample": True})
            return AdapterResult(status="completed", result=request.payload)

    runtime.register("snapshot", Snapshot())
    before = runtime.ledger._connection.total_changes
    for op in ("context.list", "bridge.info", "docs.status", "job.status"):
        for items in ([], ["x" * 8192], ["x" * 8192], ["changed"]):
            req = RequestEnvelope(
                operation=op, target={"eda": "snapshot"}, payload={"items": items}
            )
            assert LocalTransport(runtime.execute).request(req).data == req.payload
    assert runtime.ledger._connection.total_changes == before


def test_poll_failure_preserves_audit_and_mutating_override(tmp_path):
    runtime = make_runtime(tmp_path)

    class Broken(FakeAdapter):
        def execute(self, request, context):
            context.emit("adapter.observation", {"sample": True})
            raise ValueError("poll failed")

    runtime.register("broken", Broken())
    for name in ("broken", "missing"):
        req = RequestEnvelope(operation="context.list", target={"eda": name})
        assert runtime.execute(req).status == "failed"
        assert runtime.ledger.verify(req.request_id)
        events = runtime.ledger.events(run_id=req.request_id)
        assert events[0]["event_type"] == "request.received"
        assert events[-1]["event_type"] == "request.completed"
        if name == "broken":
            assert events[-2]["event_type"] == "adapter.observation"
    for i in range(2):
        req = RequestEnvelope(
            operation="context.list",
            target={"eda": "fake"},
            payload={"mutating": True},
            idempotency_key="poll-override",
        )
        response = runtime.execute(req)
        assert response.ok and bool(response.data.get("deduplicated")) == bool(i)
        assert runtime.ledger.verify(req.request_id)
