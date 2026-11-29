# ruff: noqa: E501
"""Zero-dependency local Web Environment Center served at /ui for CLI & desktop users."""

from __future__ import annotations

import json


def render_environment_ui(*, api_url: str, token: str) -> str:
    """Return a self-contained HTML page managing Nodes, multi-version EDAs, and Focus/Lock."""
    boot = json.dumps({"api_url": api_url.rstrip("/"), "token": token}, ensure_ascii=False)
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>EDA Bridge — Environment Center</title>
<style>
  :root {{
    --bg: #f8fafc; --card: #ffffff; --sub: #f1f5f9; --border: #e2e8f0; --border-2: #cbd5e1;
    --fg: #0f172a; --fg-2: #475569; --fg-3: #64748b;
    --brand: #2563eb; --brand-h: #1d4ed8; --ok: #16a34a; --warn: #d97706; --err: #dc2626;
    --font: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
    --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ background: var(--bg); color: var(--fg); font-family: var(--font); font-size: 13px; line-height: 1.45; }}
  .wrap {{ max-width: 1020px; margin: 0 auto; padding: 24px 20px 48px; }}
  .topbar {{
    display: flex; align-items: center; justify-content: space-between; gap: 12px;
    padding-bottom: 16px; border-bottom: 1px solid var(--border); margin-bottom: 18px;
  }}
  .brand {{ display: flex; align-items: center; gap: 10px; font-weight: 700; font-size: 16px; }}
  .badge {{ font-family: var(--mono); font-size: 11px; padding: 2px 7px; border-radius: 999px; background: #eff6ff; color: var(--brand); font-weight: 600; }}
  .focus-bar {{
    display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 10px;
    padding: 12px 14px; border-radius: 12px; background: var(--card); border: 1px solid var(--border);
    margin-bottom: 18px; box-shadow: 0 2px 8px rgba(15,23,42,0.03);
  }}
  .focus-left {{ display: flex; align-items: center; gap: 9px; flex-wrap: wrap; }}
  .dot {{ width: 8px; height: 8px; border-radius: 50%; background: var(--ok); display: inline-block; flex: none; }}
  .dot.off {{ background: #94a3b8; }}
  .dot.warn {{ background: var(--warn); }}
  .dot.err {{ background: var(--err); }}
  .grid {{ display: grid; grid-template-columns: 270px 1fr; gap: 16px; align-items: start; }}
  @media (max-width: 780px) {{ .grid {{ grid-template-columns: 1fr; }} }}
  .panel {{
    background: var(--card); border: 1px solid var(--border); border-radius: 12px;
    overflow: hidden; box-shadow: 0 2px 8px rgba(15,23,42,0.03);
  }}
  .panel-hd {{
    display: flex; align-items: center; justify-content: space-between;
    padding: 11px 14px; border-bottom: 1px solid var(--border); font-weight: 600; font-size: 13px;
  }}
  .panel-bd {{ padding: 12px 14px; }}
  .node-item {{
    display: flex; align-items: center; justify-content: space-between; gap: 8px;
    padding: 9px 11px; border-radius: 9px; cursor: pointer; border: 1px solid transparent;
    margin-bottom: 5px;
  }}
  .node-item:hover {{ background: var(--sub); }}
  .node-item.sel {{ background: #eff6ff; border-color: #bfdbfe; }}
  .node-meta {{ font-size: 11.5px; color: var(--fg-3); font-family: var(--mono); }}
  .btn {{
    display: inline-flex; align-items: center; justify-content: center; gap: 5px;
    height: 30px; padding: 0 11px; border-radius: 8px; border: 1px solid var(--border-2);
    background: var(--card); color: var(--fg); font: inherit; font-size: 12px; font-weight: 600;
    cursor: pointer; white-space: nowrap;
  }}
  .btn:hover:not(:disabled) {{ background: var(--sub); }}
  .btn:disabled {{ opacity: 0.45; cursor: not-allowed; }}
  .btn.pri {{ background: var(--brand); border-color: var(--brand); color: #fff; }}
  .btn.pri:hover:not(:disabled) {{ background: var(--brand-h); }}
  .btn.danger {{ color: var(--err); border-color: #fecaca; }}
  .btn.danger:hover:not(:disabled) {{ background: #fef2f2; }}
  .btn.sm {{ height: 25px; padding: 0 8px; font-size: 11.5px; }}
  .inst-card {{
    display: flex; align-items: center; justify-content: space-between; gap: 10px;
    padding: 10px 12px; border: 1px solid var(--border); border-radius: 10px; margin-bottom: 8px;
  }}
  .inst-card.focused {{ border-color: var(--brand); background: #f8fbff; }}
  .inst-title {{ font-weight: 600; display: flex; align-items: center; gap: 7px; }}
  .inst-sub {{ font-size: 11.5px; color: var(--fg-3); font-family: var(--mono); margin-top: 2px; word-break: break-all; }}
  .seg {{ display: inline-flex; background: var(--sub); padding: 3px; border-radius: 9px; gap: 3px; margin-bottom: 12px; }}
  .seg button {{ border: 0; background: transparent; padding: 5px 12px; border-radius: 7px; font: inherit; font-weight: 600; color: var(--fg-2); cursor: pointer; }}
  .seg button.on {{ background: var(--card); color: var(--fg); box-shadow: 0 1px 3px rgba(0,0,0,0.08); }}
  .row {{ display: flex; gap: 8px; margin-bottom: 10px; align-items: center; }}
  .inp {{
    flex: 1; height: 32px; padding: 0 10px; border: 1px solid var(--border-2); border-radius: 8px;
    font-family: var(--mono); font-size: 12px; color: var(--fg); background: var(--card); outline: none;
  }}
  .inp:focus {{ border-color: var(--brand); }}
  .chk-row {{
    display: flex; align-items: center; justify-content: space-between; gap: 8px;
    padding: 8px 10px; border: 1px solid var(--border); border-radius: 8px; margin-bottom: 6px; cursor: pointer;
  }}
  .chk-row.on {{ border-color: var(--brand); background: #eff6ff; }}
  .err-box {{
    margin-top: 10px; padding: 10px 12px; border-radius: 9px;
    background: #fef2f2; border: 1px solid #fecaca; color: #991b1b;
    display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;
  }}
  .empty {{ padding: 26px 12px; text-align: center; color: var(--fg-3); }}
</style>
</head>
<body>
<div class="wrap">
  <header class="topbar">
    <div class="brand">
      <span>⚡ EDA Bridge</span>
      <span class="badge">Environment Center</span>
    </div>
    <div style="display:flex;gap:8px;">
      <button class="btn" id="btn-refresh">⟳ Refresh Live Status</button>
      <button class="btn pri" id="btn-add-mode">+ Add Machine</button>
    </div>
  </header>

  <section class="focus-bar" id="focus-bar"></section>

  <div class="grid">
    <aside class="panel">
      <div class="panel-hd"><span>Machines (Nodes)</span><span class="node-meta" id="node-count">0</span></div>
      <div class="panel-bd" id="node-list"></div>
    </aside>
    <main class="panel">
      <div class="panel-hd" id="detail-hd"><span>Select a machine</span></div>
      <div class="panel-bd" id="detail-bd"></div>
    </main>
  </div>
</div>

<script>
(() => {{
  const BOOT = {boot};
  let topo = {{ focus: {{ mode: "auto", locked: false }}, nodes: [], summary: {{}} }};
  let selectedNodeId = null;
  let addMode = false;
  let addKind = "ssh";
  let addHost = "";
  let addSshOpts = "";
  let addDisplay = "";
  let addAdsPath = "";
  let addAnsysPath = "";
  let showAdv = false;
  let probeState = null;
  let chosenAds = new Set();
  let chosenAnsys = new Set();
  let busy = false;
  let errObj = null;

  async function api(path, init = {{}}) {{
    const headers = {{ Authorization: "Bearer " + BOOT.token, ...(init.headers || {{}}) }};
    if (init.body !== undefined && !headers["Content-Type"]) headers["Content-Type"] = "application/json";
    const r = await fetch(BOOT.api_url + path, {{ ...init, headers }});
    const text = await r.text();
    const data = text ? JSON.parse(text) : {{}};
    if (!r.ok) {{
      const err = new Error(data?.error?.message || data?.error || ("HTTP " + r.status));
      err.payload = data;
      throw err;
    }}
    return data;
  }}

  async function loadTopo(refresh = false) {{
    busy = true; render();
    try {{
      topo = await api("/v1/topology" + (refresh ? "?refresh=1" : ""));
      if (!addMode) {{
        const ids = (topo.nodes || []).map(n => n.node_id);
        if (!selectedNodeId || !ids.includes(selectedNodeId)) selectedNodeId = ids[0] || null;
        if (ids.length === 0) addMode = true;
      }}
    }} catch (e) {{
      errObj = {{ message: e.message, payload: e.payload }};
    }} finally {{
      busy = false; render();
    }}
  }}

  async function setFocus(payload) {{
    try {{
      await api("/v1/focus", {{ method: "POST", body: JSON.stringify(payload) }});
      await loadTopo(false);
    }} catch (e) {{
      errObj = {{ message: e.message, payload: e.payload }};
      render();
    }}
  }}

  async function deleteInstall(cid) {{
    await api("/v1/targets/" + encodeURIComponent(cid), {{ method: "DELETE" }});
    await loadTopo(false);
  }}

  async function deleteNode(nid) {{
    await api("/v1/nodes/" + encodeURIComponent(nid), {{ method: "DELETE" }});
    selectedNodeId = null;
    await loadTopo(false);
  }}

  async function doProbe() {{
    busy = true; errObj = null; probeState = null; render();
    try {{
      const opts = addSshOpts.trim() ? addSshOpts.trim().split(/\\s+/) : [];
      const body = addKind === "local" ? {{ kind: "local" }} : {{ kind: "ssh", host: addHost.trim(), ssh_options: opts }};
      const res = await api("/v1/targets/probe", {{ method: "POST", body: JSON.stringify(body) }});
      probeState = res.probe || {{}};
      chosenAds = new Set((probeState.ads || []).slice(0, 1).map(x => x.root));
      chosenAnsys = new Set((probeState.ansysem || []).slice(0, 1).map(x => x.root));
    }} catch (e) {{
      errObj = {{ message: e.message, payload: e.payload }};
    }} finally {{
      busy = false; render();
    }}
  }}

  async function doConnect() {{
    busy = true; errObj = null; render();
    try {{
      const opts = addSshOpts.trim() ? addSshOpts.trim().split(/\\s+/) : [];
      const adsRoots = [...chosenAds];
      const ansysRoots = [...chosenAnsys];
      if (addAdsPath.trim()) adsRoots.push(addAdsPath.trim());
      if (addAnsysPath.trim()) ansysRoots.push(addAnsysPath.trim());
      const body = addKind === "local"
        ? {{ kind: "local", ads_roots: adsRoots, ansysem_roots: ansysRoots, verify: true }}
        : {{
            kind: "ssh", host: addHost.trim(), ssh_options: opts,
            ads_roots: adsRoots, ansysem_roots: ansysRoots,
            display: addDisplay.trim() || undefined, verify: true,
          }};
      await api("/v1/targets/connect", {{ method: "POST", body: JSON.stringify(body) }});
      addMode = false; probeState = null; errObj = null;
      selectedNodeId = addKind === "local" ? "local" : null;
      await loadTopo(false);
    }} catch (e) {{
      errObj = {{ message: e.message, payload: e.payload }};
    }} finally {{
      busy = false; render();
    }}
  }}

  function fmtInst(inst) {{
    const raw = String(inst?.version || inst?.label || inst?.connection_id || "").trim();
    if (inst?.eda === "ads") {{
      const c = raw.replace(/^ADS[\\s._-]*/i, "");
      return c ? "ADS " + c : "ADS";
    }}
    if (inst?.eda === "ansysem") {{
      const c = raw.replace(/^(AEDT|AnsysEM|HFSS)[\\s._-]*/i, "");
      return c ? "AEDT " + c : "AEDT";
    }}
    return raw || String(inst?.eda || "EDA").toUpperCase();
  }}

  function esc(s) {{
    return String(s ?? "").replace(/[&<>"]/g, c => ({{ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }}[c]));
  }}

  function render() {{
    const f = topo.focus || {{ mode: "auto", locked: false }};
    const nodes = topo.nodes || [];
    const sum = topo.summary || {{}};
    const focusBar = document.getElementById("focus-bar");
    if (f.mode === "focus" && f.connection_id) {{
      focusBar.innerHTML = `
        <div class="focus-left">
          <span class="dot ${{f.locked ? "warn" : ""}}"></span>
          <strong>${{f.locked ? "🔒 Locked Focus" : "Default Focus (Soft)"}}:</strong>
          <span class="badge">${{esc(f.label || f.connection_id)}} @ ${{esc(f.node_id || "")}}</span>
          <span class="node-meta">${{f.locked ? "Mutating eda.run restricted to this target" : "Implicit requests hit here · Prompt can still route cross-node"}}</span>
        </div>
        <div style="display:flex;gap:6px;">
          <button class="btn sm" id="btn-toggle-lock">${{f.locked ? "🔓 Unlock (Soft)" : "🔒 Lock Target"}}</button>
          <button class="btn sm" id="btn-set-auto">✦ Switch to Auto</button>
        </div>`;
      document.getElementById("btn-toggle-lock").onclick = () =>
        setFocus({{ mode: "focus", connection_id: f.connection_id, workspace: f.workspace, locked: !f.locked }});
      document.getElementById("btn-set-auto").onclick = () => setFocus({{ mode: "auto" }});
    }} else {{
      focusBar.innerHTML = `
        <div class="focus-left">
          <span class="dot"></span>
          <strong>✦ Auto Mode:</strong>
          <span>Agent sees all ${{sum.node_count || 0}} machine(s) / ${{sum.install_count || 0}} EDA install(s) and routes autonomously.</span>
        </div>
        <span class="node-meta">Click "Set Focus" on any install below to pin a soft default</span>`;
    }}

    document.getElementById("node-count").textContent = String(nodes.length);
    const listEl = document.getElementById("node-list");
    if (nodes.length === 0) {{
      listEl.innerHTML = `<div class="empty">No machines connected yet.</div>`;
    }} else {{
      listEl.innerHTML = nodes.map(n => `
        <div class="node-item ${{!addMode && selectedNodeId === n.node_id ? "sel" : ""}}" data-nid="${{esc(n.node_id)}}">
          <div>
            <div style="font-weight:600;display:flex;align-items:center;gap:6px;">
              <span class="dot ${{n.reachable ? "" : "off"}}"></span>
              <span>${{esc(n.node_id)}}</span>
            </div>
            <div class="node-meta">${{esc(n.kind)}}${{n.host ? " · " + esc(n.host) : ""}} · ${{(n.installs || []).length}} EDA</div>
          </div>
        </div>`).join("");
      listEl.querySelectorAll(".node-item").forEach(el => {{
        el.onclick = () => {{ addMode = false; selectedNodeId = el.dataset.nid; errObj = null; render(); }};
      }});
    }}

    const hd = document.getElementById("detail-hd");
    const bd = document.getElementById("detail-bd");
    if (addMode) {{
      hd.innerHTML = `<span>Connect Machine (Local or SSH)</span>`;
      const adsList = probeState?.ads || [];
      const ansysList = probeState?.ansysem || [];
      bd.innerHTML = `
        <div class="seg">
          <button id="tab-ssh" class="${{addKind === "ssh" ? "on" : ""}}">SSH Remote</button>
          <button id="tab-local" class="${{addKind === "local" ? "on" : ""}}">Local Machine</button>
        </div>
        ${{addKind === "ssh" ? `
          <div class="row">
            <input class="inp" id="inp-host" placeholder="user@eda-server or ssh-alias" value="${{esc(addHost)}}" />
            <button class="btn pri" id="btn-probe" ${{busy || !addHost.trim() ? "disabled" : ""}}>${{busy ? "Probing…" : "Probe →"}}</button>
          </div>` : `
          <div class="row">
            <span class="node-meta">Auto-discover locally installed Keysight ADS &amp; Ansys AEDT (registry + env)</span>
            <button class="btn pri" id="btn-probe" ${{busy ? "disabled" : ""}}>${{busy ? "Scanning…" : "Scan Local →"}}</button>
          </div>`}}
        <div style="margin-bottom:10px;">
          <button class="btn sm" id="btn-adv">${{showAdv ? "▾ Hide Advanced" : "▸ Advanced (SSH options / Display / Manual paths)"}}</button>
        </div>
        ${{showAdv ? `
          <div style="padding:10px;background:var(--sub);border-radius:9px;margin-bottom:12px;">
            ${{addKind === "ssh" ? `
              <div class="row">
                <input class="inp" id="inp-sshopts" placeholder="SSH options e.g. -p 22 -J jump" value="${{esc(addSshOpts)}}" />
                <input class="inp" id="inp-disp" style="max-width:110px;" placeholder="DISPLAY :3" value="${{esc(addDisplay)}}" />
              </div>` : ""}}
            <div class="row"><input class="inp" id="inp-adspath" placeholder="Manual ADS root (HPEESOF_DIR)" value="${{esc(addAdsPath)}}" /></div>
            <div class="row" style="margin-bottom:0;"><input class="inp" id="inp-ansyspath" placeholder="Manual AEDT root (v261/AnsysEM)" value="${{esc(addAnsysPath)}}" /></div>
          </div>` : ""}}
        ${{probeState ? `
          <div style="margin-top:8px;">
            <div style="font-weight:600;margin-bottom:6px;">Detected EDA Versions (select one or multiple to coexist)</div>
            ${{adsList.map(a => `
              <div class="chk-row ${{chosenAds.has(a.root) ? "on" : ""}}" data-ads="${{esc(a.root)}}">
                <span><strong>${{chosenAds.has(a.root) ? "✓" : "○"}} Keysight ADS</strong> · ${{esc(a.name)}}</span>
                <span class="node-meta">${{esc(a.root)}}</span>
              </div>`).join("")}}
            ${{ansysList.map(a => `
              <div class="chk-row ${{chosenAnsys.has(a.root) ? "on" : ""}}" data-ansys="${{esc(a.root)}}">
                <span><strong>${{chosenAnsys.has(a.root) ? "✓" : "○"}} Ansys AEDT</strong> · ${{esc(a.name)}}</span>
                <span class="node-meta">${{esc(a.root)}}</span>
              </div>`).join("")}}
            ${{(adsList.length + ansysList.length === 0) ? `<div class="node-meta" style="margin:8px 0;">No default paths found — use Advanced manual paths above.</div>` : ""}}
            <div style="margin-top:10px;display:flex;justify-content:flex-end;">
              <button class="btn pri" id="btn-connect" ${{busy ? "disabled" : ""}}>${{busy ? "Connecting…" : "✓ Connect Selected"}}</button>
            </div>
          </div>` : (showAdv && (addAdsPath.trim() || addAnsysPath.trim()) ? `
          <div style="margin-top:10px;display:flex;justify-content:flex-end;">
            <button class="btn pri" id="btn-connect" ${{busy ? "disabled" : ""}}>✓ Connect Manual Path</button>
          </div>` : "")}}
        ${{errObj ? `
          <div class="err-box">
            <span>⚠ ${{esc(errObj.message)}}</span>
            ${{errObj.payload?.diagnostics?.agent_prompt ? `<button class="btn sm" id="btn-copy-err">Copy Diagnostics for Agent</button>` : ""}}
          </div>` : ""}}`;

      document.getElementById("tab-ssh").onclick = () => {{ addKind = "ssh"; probeState = null; render(); }};
      document.getElementById("tab-local").onclick = () => {{ addKind = "local"; probeState = null; render(); }};
      const hostInp = document.getElementById("inp-host");
      if (hostInp) hostInp.oninput = e => {{ addHost = e.target.value; document.getElementById("btn-probe").disabled = busy || !addHost.trim(); }};
      document.getElementById("btn-probe").onclick = doProbe;
      document.getElementById("btn-adv").onclick = () => {{ showAdv = !showAdv; render(); }};
      const sInp = document.getElementById("inp-sshopts"); if (sInp) sInp.oninput = e => addSshOpts = e.target.value;
      const dInp = document.getElementById("inp-disp"); if (dInp) dInp.oninput = e => addDisplay = e.target.value;
      const aInp = document.getElementById("inp-adspath"); if (aInp) aInp.oninput = e => addAdsPath = e.target.value;
      const eInp = document.getElementById("inp-ansyspath"); if (eInp) eInp.oninput = e => addAnsysPath = e.target.value;
      bd.querySelectorAll("[data-ads]").forEach(el => {{
        el.onclick = () => {{ const r = el.dataset.ads; chosenAds.has(r) ? chosenAds.delete(r) : chosenAds.add(r); render(); }};
      }});
      bd.querySelectorAll("[data-ansys]").forEach(el => {{
        el.onclick = () => {{ const r = el.dataset.ansys; chosenAnsys.has(r) ? chosenAnsys.delete(r) : chosenAnsys.add(r); render(); }};
      }});
      const connBtn = document.getElementById("btn-connect");
      if (connBtn) connBtn.onclick = doConnect;
      const copyBtn = document.getElementById("btn-copy-err");
      if (copyBtn) copyBtn.onclick = async () => {{
        await navigator.clipboard.writeText(errObj.payload.diagnostics.agent_prompt);
        copyBtn.textContent = "✓ Copied";
      }};
    }} else {{
      const node = nodes.find(n => n.node_id === selectedNodeId);
      if (!node) {{
        hd.innerHTML = `<span>No Machine Selected</span>`;
        bd.innerHTML = `<div class="empty">Click "+ Add Machine" to connect Local or SSH EDA environments.</div>`;
        return;
      }}
      hd.innerHTML = `
        <span>${{esc(node.node_id)}} <span class="node-meta">(${{esc(node.kind)}}${{node.host ? " · " + esc(node.host) : ""}})</span></span>
        <div style="display:flex;gap:6px;">
          <button class="btn sm" id="btn-add-ver">+ Add Version</button>
          <button class="btn sm danger" id="btn-del-node">Remove Node</button>
        </div>`;
      bd.innerHTML = (node.installs || []).map(inst => {{
        const isF = f.mode === "focus" && f.connection_id === inst.connection_id;
        const active = inst.active_session;
        const activeText = active ? ("Active: " + (active.display || active.workspace || active.project || "live")) : (inst.reachable === true ? "Reachable · Ready" : inst.reachable === false ? ("Offline: " + (inst.error || "unreachable")) : "Registered");
        return `
          <div class="inst-card ${{isF ? "focused" : ""}}">
            <div>
              <div class="inst-title">
                <span class="dot ${{inst.reachable === false ? "err" : inst.reachable === true ? "" : "off"}}"></span>
                <span>${{esc(fmtInst(inst))}}</span>
                ${{isF ? `<span class="badge">${{f.locked ? "🔒 Locked" : "Default Focus"}}</span>` : ""}}
              </div>
              <div class="inst-sub">id: ${{esc(inst.connection_id)}}${{inst.install_root ? " · " + esc(inst.install_root) : ""}}</div>
              <div class="inst-sub">${{esc(activeText)}}</div>
            </div>
            <div style="display:flex;gap:6px;flex:none;">
              <button class="btn sm ${{isF ? "" : "pri"}}" data-focus="${{esc(inst.connection_id)}}">${{isF ? "Unfocus" : "Set Focus"}}</button>
              <button class="btn sm danger" data-del="${{esc(inst.connection_id)}}">×</button>
            </div>
          </div>`;
      }}).join("");
      document.getElementById("btn-add-ver").onclick = () => {{
        addMode = true; addKind = node.kind; addHost = node.host || ""; probeState = null; render();
        doProbe();
      }};
      document.getElementById("btn-del-node").onclick = () => deleteNode(node.node_id);
      bd.querySelectorAll("[data-focus]").forEach(btn => {{
        btn.onclick = () => {{
          const cid = btn.dataset.focus;
          if (f.mode === "focus" && f.connection_id === cid) setFocus({{ mode: "auto" }});
          else setFocus({{ mode: "focus", connection_id: cid, locked: false }});
        }};
      }});
      bd.querySelectorAll("[data-del]").forEach(btn => {{
        btn.onclick = () => deleteInstall(btn.dataset.del);
      }});
    }}
  }}

  document.getElementById("btn-refresh").onclick = () => loadTopo(true);
  document.getElementById("btn-add-mode").onclick = () => {{ addMode = true; errObj = null; render(); }};

  // Live SSE sync so DSH / CLI / Web UI stay instantaneously synchronized
  const es = new EventSource(BOOT.api_url + "/v1/events?token=" + encodeURIComponent(BOOT.token));
  es.addEventListener("topology.updated", ev => {{
    try {{ topo = JSON.parse(ev.data); render(); }} catch {{}}
  }});
  es.addEventListener("focus.updated", ev => {{
    try {{ topo.focus = JSON.parse(ev.data).focus; render(); }} catch {{}}
  }});

  loadTopo(false);
}})();
</script>
</body>
</html>
"""
