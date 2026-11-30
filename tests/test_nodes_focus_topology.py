"""Tests for Node-first multi-version registry, 5-level routing, Soft/Locked Focus, and Web UI."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from eda_bridge_runtime.connections import ConnectionRegistry, ConnectionSpec
from eda_bridge_runtime.local_api import VNextHTTPServer
from eda_bridge_runtime.protocol import RequestEnvelope, ResponseEnvelope
from eda_bridge_runtime.provisioner import _resolve_provision_connection_id
from eda_bridge_runtime.vnext_core import VNextControlPlane


class _FakeTransport:
    def __init__(self, spec: ConnectionSpec) -> None:
        self.spec = spec
        self.calls: list[RequestEnvelope] = []

    def request(self, envelope: RequestEnvelope) -> ResponseEnvelope:
        self.calls.append(envelope)

        def _ok(data: dict[str, Any]) -> ResponseEnvelope:
            return ResponseEnvelope(
                request_id=envelope.request_id,
                run_id="run-test",
                status="passed",
                result={"data": data},
            )

        if envelope.operation == "vnext.context":
            return _ok(
                {
                    "version": self.spec.version or "ADS 2026 Update 2.1",
                    "active_session": {
                        "display": self.spec.display or ":3",
                        "workspace": f"/work/{self.spec.connection_id}_wrk",
                    },
                    "fingerprints": {},
                }
            )
        if envelope.operation in {"docs.query", "docs.symbol"}:
            return _ok(
                {"version": self.spec.version or "ADS 2026", "results": [{"title": "Transaction"}]}
            )
        if envelope.operation == "vnext.run":
            return _ok(
                {
                    "diff_summary": f"ran on {self.spec.connection_id}",
                    "rollback_mode": "ads_revert_design",
                    "rollback_ready": True,
                    "program_result": {
                        "connection_id": self.spec.connection_id,
                        "workspace": envelope.payload.get("workspace"),
                    },
                }
            )
        return _ok({})

    def close(self) -> None:
        return None


def _http_json(
    url: str,
    *,
    token: str,
    method: str = "GET",
    body: dict[str, Any] | None = None,
) -> tuple[int, Any]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Authorization": f"Bearer {token}"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with opener.open(req, timeout=5) as resp:
            raw = resp.read().decode("utf-8")
            ctype = resp.headers.get("Content-Type", "")
            return resp.status, (json.loads(raw) if "json" in ctype else raw)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        return exc.code, json.loads(raw) if raw.startswith("{") else raw


def test_sequential_multiversion_never_overwrites_same_node(tmp_path: Path) -> None:
    registry = ConnectionRegistry(tmp_path / "connections.json")
    cid1 = _resolve_provision_connection_id(
        registry,
        prefix="eda-server",
        node_id="eda-server",
        vendor_eda="keysight-ads",
        default_suffix="ads",
        version_suffix="ADS2026_Update2.1",
        install_root="/opt/keysight/ADS2026_Update2.1",
        multi_in_call=False,
    )
    assert cid1 == "eda-server-ads"
    registry.upsert(
        ConnectionSpec(
            connection_id=cid1,
            eda="keysight-ads",
            kind="ssh",
            host="eda-server",
            command=("echo", "ads26"),
            node_id="eda-server",
            label="ADS 2026 Update 2.1",
            version="ADS 2026 Update 2.1",
            install_root="/opt/keysight/ADS2026_Update2.1",
        )
    )

    # Adding a second, different version in a separate later call must NOT overwrite cid1!
    cid2 = _resolve_provision_connection_id(
        registry,
        prefix="eda-server",
        node_id="eda-server",
        vendor_eda="keysight-ads",
        default_suffix="ads",
        version_suffix="ADS2027",
        install_root="/opt/keysight/ADS2027",
        multi_in_call=False,
    )
    assert cid2 == "eda-server-ads2027"
    assert cid2 != cid1
    registry.upsert(
        ConnectionSpec(
            connection_id=cid2,
            eda="keysight-ads",
            kind="ssh",
            host="eda-server",
            command=("echo", "ads27"),
            node_id="eda-server",
            label="ADS 2027",
            version="ADS 2027",
            install_root="/opt/keysight/ADS2027",
        )
    )

    # Re-adding the first install_root reuses cid1 idempotently.
    cid1_again = _resolve_provision_connection_id(
        registry,
        prefix="eda-server",
        node_id="eda-server",
        vendor_eda="keysight-ads",
        default_suffix="ads",
        version_suffix="ADS2026_Update2.1",
        install_root="/opt/keysight/ADS2026_Update2.1",
        multi_in_call=False,
    )
    assert cid1_again == cid1

    nodes = registry.list_nodes()
    assert len(nodes) == 1
    assert nodes[0]["node_id"] == "eda-server"
    assert {i["connection_id"] for i in nodes[0]["installs"]} == {cid1, cid2}


def test_five_level_routing_soft_focus_locked_focus_and_workspace_pin(tmp_path: Path) -> None:
    registry = ConnectionRegistry(tmp_path / "connections.json")
    s1 = ConnectionSpec(
        connection_id="eda-server-ads",
        eda="keysight-ads",
        kind="ssh",
        host="eda-server",
        command=("echo", "1"),
        node_id="eda-server",
        version="ADS 2026 Update 2.1",
        install_root="/opt/ADS2026",
    )
    s2 = ConnectionSpec(
        connection_id="sim-gpu-ads",
        eda="keysight-ads",
        kind="ssh",
        host="sim-gpu-02",
        command=("echo", "2"),
        node_id="sim-gpu-02",
        version="ADS 2027",
        install_root="/opt/ADS2027",
    )
    registry.upsert(s1)
    registry.upsert(s2)

    control = VNextControlPlane(
        registry=registry,
        state_dir=tmp_path,
        transport_factory=lambda spec: _FakeTransport(spec),
    )
    try:
        sample_code = "def run(api, context):\n    return {'ok': True}\n"

        # 1. Auto mode with 2 ADS nodes & no explicit target -> structured ambiguous_target!
        res_amb = control.run(
            eda="ads", code=sample_code, mode="live_patch", summary="ambiguous check"
        )
        assert res_amb["status"] == "failed"
        assert res_amb["error"]["code"] == "ambiguous_target"
        assert len(res_amb["error"]["candidates"]) == 2

        # 2. Explicit cross-node routing works even in Auto mode
        res_node = control.run(
            eda="ads",
            node="sim-gpu-02",
            code=sample_code,
            mode="live_patch",
            summary="explicit node route",
        )
        assert res_node["connection_id"] == "sim-gpu-ads"

        # 3. Workspace .eda-target.json pins a project directory to s2
        proj = tmp_path / "pa_2027_wrk"
        proj.mkdir()
        (proj / ".eda-target.json").write_text(
            json.dumps({"ads": "sim-gpu-ads"}), encoding="utf-8"
        )
        res_ws = control.run(
            eda="ads",
            workspace=str(proj),
            code=sample_code,
            mode="live_patch",
            summary="workspace pinned route",
        )
        assert res_ws["connection_id"] == "sim-gpu-ads"

        # 4. Soft Focus -> implicit hits s1, explicit cross-node to sim-gpu-02 STILL allowed!
        control.set_focus(mode="focus", connection_id="eda-server-ads", locked=False)
        res_soft = control.run(
            eda="ads", code=sample_code, mode="live_patch", summary="soft focus implicit"
        )
        assert res_soft["connection_id"] == "eda-server-ads"

        res_cross = control.run(
            eda="ads",
            node="sim-gpu-02",
            code="def run(api, context):\n    return {'cross': 1}\n",
            mode="live_patch",
            summary="soft focus explicit cross node",
        )
        assert res_cross["connection_id"] == "sim-gpu-ads"

        # 5. Locked Focus -> mutating OTHER target blocked with focus_locked, read-only docs ok!
        control.set_focus(mode="focus", connection_id="eda-server-ads", locked=True)
        res_locked = control.run(
            eda="ads",
            connection="sim-gpu-ads",
            code="def run(api, context):\n    return {'blocked': 1}\n",
            mode="live_patch",
            summary="should block under lock",
        )
        assert res_locked["status"] == "failed"
        assert res_locked["error"]["code"] == "focus_locked"
        assert res_locked["error"]["locked_connection_id"] == "eda-server-ads"

        res_docs = control.docs(eda="ads", query="Transaction", connection="sim-gpu-ads")
        assert res_docs["status"] == "ok"
        assert res_docs["connection_id"] == "sim-gpu-ads"
    finally:
        control.close()


def test_http_topology_focus_delete_node_and_web_ui(tmp_path: Path) -> None:
    registry = ConnectionRegistry(tmp_path / "connections.json")
    registry.upsert(
        ConnectionSpec(
            connection_id="eda-server-ads",
            eda="keysight-ads",
            kind="ssh",
            host="eda-server",
            command=("echo", "ads"),
            node_id="eda-server",
            version="ADS 2026 Update 2.1",
            install_root="/opt/ADS2026",
        )
    )
    registry.upsert(
        ConnectionSpec(
            connection_id="eda-server-ansysem",
            eda="ansys-electronics-desktop",
            kind="ssh",
            host="eda-server",
            command=("echo", "hfss"),
            node_id="eda-server",
            version="2026.1",
            install_root="/opt/v261/AnsysEM",
        )
    )
    control = VNextControlPlane(
        registry=registry,
        state_dir=tmp_path,
        transport_factory=lambda spec: _FakeTransport(spec),
    )
    server = VNextHTTPServer(
        control,
        port=0,
        token="test-tok-123",
        state_path=tmp_path / "server.json",
        sync_interval_seconds=0.0,
    )
    info = server.start(write_state=False)
    try:
        base = info["api_url"]
        tok = info["token"]

        # GET /v1/topology?refresh=1 populates live sessions
        st, topo = _http_json(f"{base}/v1/topology?refresh=1", token=tok)
        assert st == 200
        assert topo["summary"]["node_count"] == 1
        assert topo["summary"]["install_count"] == 2
        assert topo["summary"]["reachable_count"] == 2
        assert topo["focus"]["mode"] == "auto"

        # POST /v1/focus sets locked focus
        st, f_res = _http_json(
            f"{base}/v1/focus",
            token=tok,
            method="POST",
            body={"mode": "focus", "connection_id": "eda-server-ads", "locked": True},
        )
        assert st == 200
        assert f_res["focus"]["connection_id"] == "eda-server-ads"
        assert f_res["focus"]["locked"] is True

        # GET /ui returns built-in Control Console HTML
        st, html = _http_json(f"{base}/ui?token={tok}", token=tok)
        assert st == 200
        assert "EDA BRIDGE // CONTROL CONSOLE" in html

        # Unauthorized /ui returns 401
        st_unauth, _ = _http_json(f"{base}/ui", token="wrong-token")
        assert st_unauth == 401

        # DELETE /v1/nodes/eda-server removes both installs AND auto-heals focus back to auto
        st, del_res = _http_json(f"{base}/v1/nodes/eda-server", token=tok, method="DELETE")
        assert st == 200
        assert del_res["removed"] is True
        assert set(del_res["removed_connections"]) == {"eda-server-ads", "eda-server-ansysem"}

        st, topo_after = _http_json(f"{base}/v1/topology", token=tok)
        assert st == 200
        assert topo_after["summary"]["node_count"] == 0
        assert topo_after["focus"]["mode"] == "auto"
    finally:
        server.stop()
        control.close()
