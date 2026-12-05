"""Tests for eda.context-ref/v1 parsing, formatting, validation, and SQLite ContextStore."""

from __future__ import annotations

from pathlib import Path

import pytest

from eda_bridge_runtime.context_store import (
    CONTEXT_REF_SCHEMA,
    EDA_LINK_RE,
    EDA_URI_RE,
    ContextStore,
    extract_eda_ids,
    extract_live_connections,
    format_copy_link,
    format_live_copy_link,
    format_markdown_link,
    format_selection_summary,
    mint_context_id,
    parse_eda_resource_uri,
    validate_context_ref,
)


def _sample(cid: str, *, captured_at: str, host: str = "local-win", eda: str = "ads") -> dict:
    label = f"ADS · Cell_{cid} · R1"
    return {
        "schema": CONTEXT_REF_SCHEMA,
        "id": cid,
        "uri": f"eda://c/{cid}",
        "label": label,
        "markdown": f"[{label}](eda://c/{cid})",
        "eda": eda,
        "eda_version": "2026.20",
        "hostname": host,
        "captured_at": captured_at,
        "scope": "selection",
        "workspace_or_project": "/work/demo_wrk",
        "design_or_cellview": f"demo_lib:Cell_{cid}:schematic",
        "editor": "schematic",
        "session": {"pid": 1001, "port": 51001, "display": None, "session_id": "ads-1001"},
        "selection": [{"name": "R1", "kind": "instance"}],
        "branch_items": [],
        "bbox_uu": None,
        "revision": {"kind": "stat_revision", "value": "mtime:1", "stat_mtime_ns": 1},
    }


def test_markdown_link_and_uri_extraction_and_deduplication() -> None:
    text = (
        "Compare [ADS · LNA · R1,C2](eda://c/7f3a9c) with "
        "[HFSS@lab-gpu · Patch · Port1](eda://c/9b4e10) and revisit eda://c/7f3a9c."
    )
    assert extract_eda_ids(text) == ["7f3a9c", "9b4e10"]
    assert extract_eda_ids(["7f3a9c", "eda://c/9b4e10", "[x](eda://c/7f3a9c)"]) == [
        "7f3a9c",
        "9b4e10",
    ]
    assert extract_eda_ids("plain prose mentioning design without uris") == []
    assert EDA_LINK_RE.findall(text)[0][2] == "7f3a9c"
    assert EDA_URI_RE.findall(text) == ["7f3a9c", "9b4e10", "7f3a9c"]


def test_format_markdown_link_local_and_ssh_and_selection_summary() -> None:
    cid = mint_context_id()
    assert len(cid) == 6
    assert format_selection_summary(["R1", "C2", "L1"]) == "R1,C2,L1"
    assert format_selection_summary(["R1", "C2", "L1", "M1"]) == "R1,C2 +2"

    local_md = format_markdown_link(
        "7f3a9c", eda_prefix="ADS", design_or_cell="LNA_Stage1", selection_summary="R1,C2"
    )
    assert local_md == "[ADS · LNA_Stage1 · R1,C2](eda://c/7f3a9c)"

    whole_md = format_markdown_link("7f3a9c", eda_prefix="ADS", design_or_cell="LNA_Stage1")
    assert whole_md == "[ADS · LNA_Stage1](eda://c/7f3a9c)"

    ssh_md = format_markdown_link(
        "9b4e10",
        eda_prefix="HFSS",
        host="lab-gpu",
        design_or_cell="PatchAnt",
        selection_summary="Excitations",
    )
    assert ssh_md == "[HFSS@lab-gpu · PatchAnt · Excitations](eda://c/9b4e10)"


def test_validate_context_ref_rejects_mismatched_uri_or_bad_scope() -> None:
    bad = _sample("7f3a9c", captured_at="2026-12-05T08:00:00Z")
    bad["uri"] = "eda://c/000000"
    with pytest.raises(ValueError, match="uri"):
        validate_context_ref(bad)

    bad2 = _sample("7f3a9c", captured_at="2026-12-05T08:00:00Z")
    bad2["scope"] = "invalid_scope"
    with pytest.raises(ValueError, match="scope"):
        validate_context_ref(bad2)


def test_sqlite_context_store_crud_latest_and_prune(tmp_path: Path) -> None:
    store = ContextStore(tmp_path / "contexts.sqlite3")
    try:
        c1 = _sample("aa1101", captured_at="2026-12-05T08:00:00Z")
        c2 = _sample("aa1102", captured_at="2026-12-05T08:01:00Z")
        c3 = _sample("aa1103", captured_at="2026-12-05T08:02:00Z", eda="hfss")

        store.upsert(c1, connection_id="local-ads")
        store.upsert(c2, connection_id="local-ads")
        store.upsert(c3, connection_id="ssh-hfss")

        got = store.get("eda://c/aa1102")
        assert got is not None
        assert got["id"] == "aa1102"
        assert got["connection_id"] == "local-ads"

        recent = store.list_recent(limit=10)
        assert [r["id"] for r in recent] == ["aa1103", "aa1102", "aa1101"]

        latest = store.latest_for_connection("local-ads")
        assert latest is not None and latest["id"] == "aa1102"

        removed = store.prune(keep=2)
        assert removed == 1
        assert store.get("aa1101") is None
        assert store.get("aa1102") is not None
    finally:
        store.close()


def test_multiformat_copy_link_and_reference_normalization(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EDA_COPY_LINK_FORMAT", raising=False)
    monkeypatch.delenv("EDA_MCP_SERVER_NAME", raising=False)

    mcp_link = format_copy_link("7f3a9c", "ADS · LNA_Stage1 · R1,C2")
    assert mcp_link == (
        "[ADS · LNA_Stage1 · R1,C2](mcp-resource://eda-bridge-runtime/eda%3A%2F%2Fc%2F7f3a9c)"
    )
    assert format_copy_link("7f3a9c", "ADS · LNA_Stage1 · R1,C2", fmt="eda") == (
        "[ADS · LNA_Stage1 · R1,C2](eda://c/7f3a9c)"
    )
    assert format_copy_link("7f3a9c", "ADS · LNA_Stage1 · R1,C2", fmt="at") == (
        "@eda-bridge-runtime:eda://c/7f3a9c"
    )
    live_link = format_live_copy_link("local-ads", "ADS · Live (local-ads)")
    assert live_link == (
        "[ADS · Live (local-ads)](mcp-resource://eda-bridge-runtime/eda%3A%2F%2Flive%2Flocal-ads)"
    )

    mixed = (
        f"检查 {mcp_link}，对比 @eda-bridge-runtime:eda://c/9b4e10 与 "
        f"[ADS · Live](eda://live/local-ads) 及 {live_link}"
    )
    assert extract_eda_ids(mixed) == ["7f3a9c", "9b4e10"]
    assert extract_live_connections(mixed) == ["local-ads"]
    assert parse_eda_resource_uri(mcp_link) == ("context", "7f3a9c")
    assert parse_eda_resource_uri("@eda-bridge-runtime:eda://c/9b4e10") == ("context", "9b4e10")
    assert parse_eda_resource_uri(live_link) == ("live", "local-ads")
    assert parse_eda_resource_uri("eda://live/ssh-hfss") == ("live", "ssh-hfss")

    ref = _sample("7f3a9c", captured_at="2026-12-05T08:00:00Z")
    ref["markdown"] = mcp_link
    assert validate_context_ref(ref)["id"] == "7f3a9c"
