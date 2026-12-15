"""Golden contract verification against docs/contracts/golden_v2_fixtures.json."""

from __future__ import annotations

import json
from pathlib import Path

from eda_bridge_runtime import __version__
from eda_bridge_runtime.context_store import (
    EDA_LINK_RE,
    EDA_URI_RE,
    extract_eda_ids,
    validate_context_ref,
)
from eda_bridge_runtime.kernel import KERNEL_VENDORED_FILES
from eda_bridge_runtime.mcp import MCP_RESOURCE_TEMPLATES, MCP_TOOLS
from eda_bridge_runtime.protocol import (
    FAST_OPS_LIST,
    HandshakeRequest,
    HandshakeResponse,
    RequestEnvelope,
    ResponseEnvelope,
)

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = json.loads(
    (ROOT / "docs" / "contracts" / "golden_v2_fixtures.json").read_text(encoding="utf-8")
)


def test_golden_contract_version_matches_package() -> None:
    assert FIXTURES["contract_version"] == __version__ == "0.6.0a7.post1"


def test_golden_handshake_roundtrip() -> None:
    req = HandshakeRequest.from_dict(FIXTURES["handshake"]["request"])
    assert req.to_dict() == FIXTURES["handshake"]["request"]

    resp = HandshakeResponse.from_dict(FIXTURES["handshake"]["response"])
    assert resp.to_dict() == FIXTURES["handshake"]["response"]
    assert list(FAST_OPS_LIST) == FIXTURES["handshake"]["response"]["fast_ops"]


def test_golden_context_refs_validate_and_match_regexes() -> None:
    for item in FIXTURES["context_refs"]:
        validated = validate_context_ref(item)
        assert validated == item
        link_match = EDA_LINK_RE.fullmatch(item["markdown"])
        assert link_match is not None
        assert link_match.group(1) == item["label"]
        assert link_match.group(2) == item["uri"]
        assert link_match.group(3) == item["id"]
        assert EDA_URI_RE.search(item["uri"]).group(1) == item["id"]
        assert extract_eda_ids(item["markdown"]) == [item["id"]]
        assert extract_eda_ids(item["uri"]) == [item["id"]]
        assert extract_eda_ids(item["id"]) == [item["id"]]


def test_golden_requests_and_responses_roundtrip() -> None:
    for raw_req in FIXTURES["requests"].values():
        env = RequestEnvelope.from_dict(raw_req)
        assert env.to_dict() == raw_req

    for raw_resp in FIXTURES["responses"].values():
        env = ResponseEnvelope.from_dict(raw_resp)
        assert env.to_dict() == raw_resp


def test_golden_mcp_tools_templates_and_kernel_vendored_files() -> None:
    assert [tool["name"] for tool in MCP_TOOLS] == FIXTURES["mcp_tools"]

    for expected in FIXTURES["mcp_resource_templates"]:
        matched = [
            tpl
            for tpl in MCP_RESOURCE_TEMPLATES
            if tpl["uriTemplate"] == expected["uriTemplate"]
            and tpl["name"] == expected["name"]
            and tpl["mimeType"] == expected["mimeType"]
        ]
        assert len(matched) == 1

    assert list(KERNEL_VENDORED_FILES) == FIXTURES["kernel_vendored_files"]


def test_public_v2_json_schemas_are_valid_json() -> None:
    for name in (
        "context-ref-v1.schema.json",
        "handshake-v2.schema.json",
        "request-v2.schema.json",
        "response-v2.schema.json",
    ):
        data = json.loads((ROOT / "docs" / "schemas" / name).read_text(encoding="utf-8"))
        assert "$schema" in data
