import pytest

import eda_bridge_runtime.protocol as protocol
from eda_bridge_runtime.protocol import (
    FAST_OPS,
    HANDSHAKE_PROTOCOL,
    REQUEST_PROTOCOL,
    RESPONSE_PROTOCOL,
    HandshakeRequest,
    HandshakeResponse,
    RequestEnvelope,
    ResponseEnvelope,
    RuntimeFacts,
    make_error,
)


def test_protocol_v2_constants_and_no_legacy_actor_types():
    assert HANDSHAKE_PROTOCOL == "eda-runtime.handshake/v2"
    assert REQUEST_PROTOCOL == "eda-runtime.request/v2"
    assert RESPONSE_PROTOCOL == "eda-runtime.response/v2"
    assert not hasattr(protocol, "ActorIdentity")
    assert not hasattr(protocol, "SourcedValue")
    assert {
        "bridge.info",
        "context.list",
        "context.get",
        "docs.status",
        "docs.query",
        "docs.get",
        "docs.symbol",
        "job.status",
        "job.cancel",
    } == set(FAST_OPS)


def test_operation_is_required_and_empty_target_is_valid():
    with pytest.raises(ValueError, match="operation"):
        RequestEnvelope(operation=" ")
    req = RequestEnvelope(operation="context.list", target={})
    assert req.protocol == REQUEST_PROTOCOL
    assert req.is_fast_op is True
    assert req.is_mutating is False


def test_bridge_info_include_manifest_routes_to_exec_lane():
    fast = RequestEnvelope(operation="bridge.info", payload={"include_manifest": False})
    exec_req = RequestEnvelope(operation="bridge.info", payload={"include_manifest": True})
    assert fast.is_fast_op is True
    assert exec_req.is_fast_op is False


def test_mutation_requires_idempotency():
    request = RequestEnvelope(operation="eda.live_patch", target={"eda": "ads"})
    assert request.is_mutating is True
    with pytest.raises(ValueError, match="idempotency"):
        request.require_idempotency()


def test_response_failed_requires_error_and_validates_ok_flag():
    with pytest.raises(ValueError, match="requires error"):
        ResponseEnvelope(request_id="r", status="failed")
    with pytest.raises(ValueError, match="conflicts"):
        ResponseEnvelope(request_id="r", status="completed", ok=False)
    failed = ResponseEnvelope(
        request_id="r", status="failed", error=make_error("boom", "failed cleanly")
    )
    assert failed.ok is False
    assert failed.protocol == RESPONSE_PROTOCOL


def test_round_trip_request_response_and_handshake():
    original = RequestEnvelope(
        operation="eda.inspect",
        target={"workspace_or_project": "/work/demo"},
        payload={"code": "result = {}"},
        timeout_seconds=45,
    )
    assert RequestEnvelope.from_dict(original.to_dict()) == original

    resp = ResponseEnvelope(
        request_id=original.request_id,
        status="completed",
        data={"stdout": "", "result": {"ok": True}},
        duration_ms=7,
    )
    assert ResponseEnvelope.from_dict(resp.to_dict()) == resp

    hs_req = HandshakeRequest()
    assert HandshakeRequest.from_dict(hs_req.to_dict()) == hs_req

    hs_resp = HandshakeResponse(bridge="ads", bridge_version="0.5.0a1")
    assert HandshakeResponse.from_dict(hs_resp.to_dict()) == hs_resp


def test_runtime_facts_capture_display(monkeypatch):
    monkeypatch.setenv("DISPLAY", ":4.0")
    assert RuntimeFacts("0.5.0a1").display == ":4.0"
