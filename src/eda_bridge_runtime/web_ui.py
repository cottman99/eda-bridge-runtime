# ruff: noqa: E501
"""Zero-dependency local Web Control Console served at /ui (Arknights-inspired light form UI)."""

from __future__ import annotations

import json


def render_environment_ui(*, api_url: str, token: str) -> str:
    """Return a self-contained HTML console managing Targets, Active Queue, and Last Action."""
    boot = json.dumps({"api_url": api_url.rstrip("/"), "token": token}, ensure_ascii=False)
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>EDA BRIDGE // CONTROL CONSOLE</title>
<style>
  :root {{
    --bg: #f3f4f6;
    --surface: #ffffff;
    --surface-2: #eceef1;
    --line: #d4d8df;
    --line-strong: #111315;
    --ink: #111315;
    --ink-2: #4b5058;
    --ink-3: #7c828c;
    --accent: #0098dc;
    --accent-soft: #eef8fd;
    --pass: #15803d;
    --warn: #b45309;
    --fail: #b91c1c;
    --font: -apple-system, BlinkMacSystemFont, "PingFang SC", "Noto Sans SC", "Segoe UI", "Microsoft YaHei", sans-serif;
    --mono: "JetBrains Mono", "Cascadia Code", "SF Mono", Consolas, monospace;
  }}

  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    background: var(--bg);
    color: var(--ink);
    font-family: var(--font);
    font-size: 13px;
    line-height: 1.45;
    -webkit-font-smoothing: antialiased;
  }}

  .shell {{
    max-width: 1120px;
    margin: 0 auto;
    padding: 28px 24px 56px;
  }}

  /* Top System Bar — Flat Industrial Header */
  .sys-bar {{
    display: flex;
    align-items: flex-end;
    justify-content: space-between;
    gap: 16px;
    padding-bottom: 14px;
    border-bottom: 2px solid var(--ink);
    margin-bottom: 20px;
  }}
  .sys-title-block {{ display: flex; flex-direction: column; gap: 3px; }}
  .sys-code {{
    font-family: var(--mono);
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.14em;
    color: var(--ink-3);
    text-transform: uppercase;
  }}
  .sys-title {{
    font-size: 20px;
    font-weight: 800;
    letter-spacing: 0.02em;
    color: var(--ink);
    display: flex;
    align-items: center;
    gap: 12px;
  }}
  .sys-tag {{
    font-family: var(--mono);
    font-size: 11px;
    font-weight: 700;
    padding: 2px 7px;
    background: var(--ink);
    color: #ffffff;
    letter-spacing: 0.08em;
  }}
  .sys-actions {{ display: flex; align-items: center; gap: 8px; }}

  /* Flat Status Strip */
  .focus-strip {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    flex-wrap: wrap;
    background: var(--surface);
    border: 1px solid var(--line);
    border-left: 4px solid var(--ink);
    padding: 11px 16px;
    margin-bottom: 20px;
  }}
  .focus-strip.is-soft {{ border-left-color: var(--accent); }}
  .focus-strip.is-locked {{ border-left-color: var(--ink); background: #fafbfc; }}
  .focus-info {{ display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }}
  .kv-code {{
    font-family: var(--mono);
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.08em;
    padding: 2px 7px;
    border: 1px solid var(--ink);
    color: var(--ink);
    text-transform: uppercase;
  }}
  .kv-code.solid {{ background: var(--ink); color: #ffffff; }}
  .kv-code.cyan {{ background: var(--accent); border-color: var(--accent); color: #ffffff; }}
  .kv-code.pass {{ border-color: var(--pass); color: var(--pass); }}
  .kv-code.warn {{ border-color: var(--warn); color: var(--warn); }}
  .kv-code.fail {{ border-color: var(--fail); color: var(--fail); }}

  /* Main 2-Column Settings Grid */
  .workspace {{
    display: grid;
    grid-template-columns: 248px 1fr;
    gap: 20px;
    align-items: start;
  }}
  @media (max-width: 820px) {{ .workspace {{ grid-template-columns: 1fr; }} }}

  /* Left Navigation Form Index */
  .nav-panel {{
    background: var(--surface);
    border: 1px solid var(--line);
  }}
  .nav-section-hd {{
    font-family: var(--mono);
    font-size: 10.5px;
    font-weight: 700;
    letter-spacing: 0.12em;
    color: var(--ink-3);
    padding: 10px 14px 6px;
    border-bottom: 1px solid var(--line);
    background: #fafafa;
    display: flex;
    justify-content: space-between;
  }}
  .nav-item {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    padding: 11px 14px;
    border-bottom: 1px solid var(--line);
    border-left: 3px solid transparent;
    cursor: pointer;
    background: var(--surface);
  }}
  .nav-item:last-child {{ border-bottom: 0; }}
  .nav-item:hover {{ background: #f8f9fa; }}
  .nav-item.active {{
    border-left-color: var(--accent);
    background: var(--accent-soft);
  }}
  .nav-name {{ font-weight: 700; color: var(--ink); font-size: 13px; }}
  .nav-meta {{ font-family: var(--mono); font-size: 11px; color: var(--ink-3); margin-top: 2px; }}
  .nav-item > div {{ min-width: 0; flex: 1; }}
  .nav-item .nav-meta {{ overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}

  /* Right Flat Form Table */
  .form-panel {{
    background: var(--surface);
    border: 1px solid var(--line);
  }}
  .form-hd {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 12px 18px;
    border-bottom: 1px solid var(--ink);
    background: #fafafa;
  }}
  .form-hd-left {{ display: flex; align-items: baseline; gap: 10px; }}
  .sec-idx {{
    font-family: var(--mono);
    font-size: 11px;
    font-weight: 800;
    color: var(--accent);
    letter-spacing: 0.1em;
  }}
  .sec-title {{ font-size: 14px; font-weight: 800; color: var(--ink); }}
  .form-body {{ display: flex; flex-direction: column; }}

  /* Flat Horizontal Form Row (Arknights Settings Signature) */
  .f-row {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    padding: 14px 18px;
    border-bottom: 1px solid var(--line);
    border-left: 3px solid transparent;
  }}
  .f-row:last-child {{ border-bottom: 0; }}
  .f-row.state-active {{ border-left-color: var(--accent); background: #fafdff; }}
  .f-row.state-locked {{ border-left-color: var(--ink); background: #f9fafb; }}
  .f-row.state-staged {{ border-left-color: var(--warn); }}
  .f-row.state-pass {{ border-left-color: var(--pass); }}
  .f-row.state-fail {{ border-left-color: var(--fail); background: #fffafa; }}

  .f-main {{ flex: 1; min-width: 0; }}
  .f-label {{
    font-weight: 700;
    font-size: 13.5px;
    color: var(--ink);
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
  }}
  .f-sub {{
    font-family: var(--mono);
    font-size: 11.5px;
    color: var(--ink-3);
    margin-top: 3px;
    word-break: break-all;
  }}
  .f-note {{
    margin-top: 5px;
    font-size: 12.5px;
    color: var(--ink-2);
  }}
  .f-ctrl {{ display: flex; align-items: center; gap: 6px; flex: none; }}

  /* Crisp Sharp Buttons & Segmented Controls */
  .btn {{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 6px;
    height: 30px;
    padding: 0 12px;
    border: 1px solid var(--line-strong);
    border-radius: 1px;
    background: var(--surface);
    color: var(--ink);
    font-family: var(--mono);
    font-size: 11.5px;
    font-weight: 700;
    letter-spacing: 0.04em;
    cursor: pointer;
    white-space: nowrap;
  }}
  .btn:hover:not(:disabled) {{ background: var(--surface-2); }}
  .btn:disabled {{ opacity: 0.38; cursor: not-allowed; }}
  .btn.solid {{ background: var(--ink); color: #ffffff; border-color: var(--ink); }}
  .btn.solid:hover:not(:disabled) {{ background: #272b30; }}
  .btn.cyan {{ background: var(--accent); color: #ffffff; border-color: var(--accent); }}
  .btn.cyan:hover:not(:disabled) {{ background: #0082be; }}
  .btn.subtle {{ border-color: var(--line); color: var(--ink-2); }}
  .btn.danger {{ border-color: #e5b4b4; color: var(--fail); }}
  .btn.danger:hover:not(:disabled) {{ background: #fef2f2; }}
  .btn.sm {{ height: 26px; padding: 0 9px; font-size: 11px; }}

  .seg {{
    display: inline-flex;
    border: 1px solid var(--ink);
  }}
  .seg button {{
    border: 0;
    border-right: 1px solid var(--line);
    background: var(--surface);
    color: var(--ink-2);
    padding: 5px 12px;
    font-family: var(--mono);
    font-size: 11.5px;
    font-weight: 700;
    cursor: pointer;
  }}
  .seg button:last-child {{ border-right: 0; }}
  .seg button.on {{ background: var(--ink); color: #ffffff; }}

  .inp {{
    flex: 1;
    height: 32px;
    padding: 0 10px;
    border: 1px solid var(--line);
    border-radius: 1px;
    font-family: var(--mono);
    font-size: 12px;
    color: var(--ink);
    background: var(--surface);
    outline: none;
  }}
  .inp:focus {{ border-color: var(--accent); }}

  .form-block {{ padding: 16px 18px; }}
  .input-row {{ display: flex; gap: 8px; margin-bottom: 10px; align-items: center; }}
  .err-strip {{
    margin-top: 10px;
    padding: 10px 12px;
    border: 1px solid #e5b4b4;
    border-left: 3px solid var(--fail);
    background: #fffafa;
    color: var(--fail);
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    font-size: 12px;
  }}
  .empty {{
    padding: 32px 18px;
    text-align: center;
    font-family: var(--mono);
    font-size: 12px;
    color: var(--ink-3);
  }}
</style>
</head>
<body>
<div class="shell">
  <header class="sys-bar">
    <div class="sys-title-block">
      <div class="sys-code">SYS // EDA-BRIDGE-RUNTIME · UNIFIED CONTROL PLANE</div>
      <div class="sys-title">
        <span>EDA Bridge 控制终端</span>
        <span class="sys-tag">LOCALHOST</span>
      </div>
    </div>
    <div class="sys-actions">
      <button class="btn subtle" id="btn-refresh">SYNC</button>
      <button class="btn solid" id="btn-add-mode">+ ADD NODE</button>
    </div>
  </header>

  <section class="focus-strip" id="focus-bar"></section>

  <div class="workspace">
    <aside class="nav-panel">
      <div class="nav-section-hd"><span>01 // NODES</span><span id="node-count">00</span></div>
      <div id="node-list"></div>
      <div class="nav-section-hd"><span>02 // RUNTIME</span><span>LIVE</span></div>
      <div class="nav-item" id="nav-queue">
        <div>
          <div class="nav-name">选区队列 · QUEUE</div>
          <div class="nav-meta" id="nav-queue-meta">00 STAGED</div>
        </div>
        <span class="kv-code" id="nav-queue-tag">IDLE</span>
      </div>
      <div class="nav-item" id="nav-last">
        <div>
          <div class="nav-name">最近执行 · LAST RUN</div>
          <div class="nav-meta" id="nav-last-meta">NO RECENT JOB</div>
        </div>
        <span class="kv-code" id="nav-last-tag">IDLE</span>
      </div>
    </aside>

    <main class="form-panel">
      <div class="form-hd" id="detail-hd"></div>
      <div class="form-body" id="detail-bd"></div>
    </main>
  </div>
</div>

<script>
(() => {{
  const BOOT = {boot};
  let topo = {{ focus: {{ mode: "auto", locked: false }}, nodes: [], summary: {{}} }};
  let staging = {{ state: "collecting", groups: [] }};
  let jobs = [];
  let view = "node"; // "node" | "add" | "queue" | "last"
  let selectedNodeId = null;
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

  async function loadAll(refresh = false) {{
    busy = true; render();
    try {{
      const [tRes, sRes, jRes] = await Promise.all([
        api("/v1/topology" + (refresh ? "?refresh=1" : "")),
        api("/v1/staging").catch(() => ({{ batch: {{ state: "collecting", groups: [] }} }})),
        api("/v1/jobs").catch(() => ({{ jobs: [] }})),
      ]);
      topo = tRes;
      staging = sRes.batch || sRes || {{ state: "collecting", groups: [] }};
      jobs = Array.isArray(jRes.jobs) ? jRes.jobs : [];
      if (view === "node") {{
        const ids = (topo.nodes || []).map(n => n.node_id);
        if (!selectedNodeId || !ids.includes(selectedNodeId)) selectedNodeId = ids[0] || null;
        if (ids.length === 0) view = "add";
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
      await loadAll(false);
    }} catch (e) {{
      errObj = {{ message: e.message, payload: e.payload }};
      render();
    }}
  }}

  async function deleteInstall(cid) {{
    await api("/v1/targets/" + encodeURIComponent(cid), {{ method: "DELETE" }});
    await loadAll(false);
  }}

  async function deleteNode(nid) {{
    await api("/v1/nodes/" + encodeURIComponent(nid), {{ method: "DELETE" }});
    selectedNodeId = null;
    await loadAll(false);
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
      view = "node"; probeState = null; errObj = null;
      selectedNodeId = addKind === "local" ? "local" : null;
      await loadAll(false);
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
      return c ? "Keysight ADS " + c : "Keysight ADS";
    }}
    if (inst?.eda === "ansysem") {{
      const c = raw.replace(/^(AEDT|AnsysEM|HFSS)[\\s._-]*/i, "");
      return c ? "Ansys AEDT " + c : "Ansys AEDT";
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
    const groups = staging?.groups || [];
    const lastJob = jobs[0] || null;

    // Top Focus Strip
    const focusBar = document.getElementById("focus-bar");
    focusBar.className = "focus-strip" + (f.mode === "focus" ? (f.locked ? " is-locked" : " is-soft") : "");
    if (f.mode === "focus" && f.connection_id) {{
      focusBar.innerHTML = `
        <div class="focus-info">
          <span class="kv-code ${{f.locked ? "solid" : "cyan"}}">${{f.locked ? "LOCKED" : "SOFT FOCUS"}}</span>
          <strong>${{esc(f.label || f.connection_id)}}</strong>
          <span class="nav-meta">@ ${{esc(f.node_id || "")}} · ${{f.locked ? "严格锁定：写操作仅允许命中当前目标" : "默认焦点：未指明目标时自动命中"}}</span>
        </div>
        <div class="f-ctrl">
          <button class="btn sm" id="btn-toggle-lock">${{f.locked ? "UNLOCK" : "LOCK TARGET"}}</button>
          <button class="btn sm subtle" id="btn-set-auto">AUTO</button>
        </div>`;
      document.getElementById("btn-toggle-lock").onclick = () =>
        setFocus({{ mode: "focus", connection_id: f.connection_id, workspace: f.workspace, locked: !f.locked }});
      document.getElementById("btn-set-auto").onclick = () => setFocus({{ mode: "auto" }});
    }} else {{
      focusBar.innerHTML = `
        <div class="focus-info">
          <span class="kv-code">AUTO ROUTING</span>
          <span>在线节点 ${{sum.node_count || 0}} · 已注册 EDA ${{sum.install_count || 0}} · Agent 按需自动路由</span>
        </div>
        <span class="nav-meta">可在下方任一版本点击 SOFT 或 LOCK 固定目标</span>`;
    }}

    // Left Nav — Nodes + Queue + Last Action
    document.getElementById("node-count").textContent = String(nodes.length).padStart(2, "0");
    const listEl = document.getElementById("node-list");
    if (nodes.length === 0) {{
      listEl.innerHTML = `<div class="empty">NO NODES</div>`;
    }} else {{
      listEl.innerHTML = nodes.map(n => `
        <div class="nav-item ${{view === "node" && selectedNodeId === n.node_id ? "active" : ""}}" data-nid="${{esc(n.node_id)}}">
          <div>
            <div class="nav-name">${{esc(n.node_id)}}</div>
            <div class="nav-meta">${{esc(n.kind).toUpperCase()}}${{n.host ? " · " + esc(n.host) : ""}}</div>
          </div>
          <span class="kv-code ${{n.reachable ? "pass" : ""}}">${{String((n.installs || []).length).padStart(2, "0")}}</span>
        </div>`).join("");
      listEl.querySelectorAll("[data-nid]").forEach(el => {{
        el.onclick = () => {{ view = "node"; selectedNodeId = el.dataset.nid; errObj = null; render(); }};
      }});
    }}

    const qNav = document.getElementById("nav-queue");
    qNav.classList.toggle("active", view === "queue");
    qNav.onclick = () => {{ view = "queue"; render(); }};
    document.getElementById("nav-queue-meta").textContent = String(groups.length).padStart(2, "0") + " ITEMS";
    const qTag = document.getElementById("nav-queue-tag");
    qTag.textContent = groups.length ? "READY" : "IDLE";
    qTag.className = "kv-code " + (groups.length ? "cyan" : "");

    const lNav = document.getElementById("nav-last");
    lNav.classList.toggle("active", view === "last");
    lNav.onclick = () => {{ view = "last"; render(); }};
    const lTag = document.getElementById("nav-last-tag");
    if (lastJob) {{
      const st = String(lastJob.state || lastJob.status || "passed").toUpperCase();
      document.getElementById("nav-last-meta").textContent = String(lastJob.summary || lastJob.job_id || "");
      lTag.textContent = st === "PASSED" ? "PASS" : st === "FAILED" ? "FAIL" : st;
      lTag.className = "kv-code " + (st === "FAILED" ? "fail" : (st === "RUNNING" || st === "QUEUED") ? "cyan" : st === "REVERTED" ? "warn" : "pass");
    }} else {{
      document.getElementById("nav-last-meta").textContent = "NO RECENT JOB";
      lTag.textContent = "IDLE";
      lTag.className = "kv-code";
    }}

    // Right Form Table
    const hd = document.getElementById("detail-hd");
    const bd = document.getElementById("detail-bd");

    if (view === "queue") {{
      hd.innerHTML = `
        <div class="form-hd-left"><span class="sec-idx">02 //</span><span class="sec-title">ACTIVE QUEUE · 跨 EDA 选区队列（加入即就绪，直接对 Agent 说话）</span></div>
        <div class="f-ctrl">
          <button class="btn sm subtle" id="btn-q-copy" ${{groups.length ? "" : "disabled"}}>COPY SUMMARY</button>
          <button class="btn sm danger" id="btn-q-clear" ${{groups.length ? "" : "disabled"}}>CLEAR</button>
        </div>`;
      if (!groups.length) {{
        bd.innerHTML = `<div class="empty">当前队列为空。在 ADS 右键或 AEDT 按 Alt+Shift+A 添加选区，按 Enter 即时进入此列表并自动注入 DeepSeek Harness。</div>`;
      }} else {{
        bd.innerHTML = groups.map((g, idx) => {{
          const sel = (g.selection || []).map(s => s.id || s.name || s.type || "").filter(Boolean).slice(0, 5).join(", ") || "active design";
          const lbl = g.ref_id || g.label || ("S" + (idx + 1));
          const handle = g.handle || ("[@eda:" + lbl + " " + (g.cellview || "design") + "]");
          return `
            <div class="f-row state-active">
              <div class="f-main">
                <div class="f-label">
                  <span class="kv-code solid">${{esc(lbl)}}</span>
                  <span>${{esc(g.cellview || "design")}}</span>
                  <span class="nav-meta">[${{esc(sel)}}]</span>
                </div>
                ${{g.note ? `<div class="f-note">${{esc(g.note)}}</div>` : ""}}
              </div>
              <div class="f-ctrl">
                <button class="btn sm subtle" data-qcopy="${{esc(handle + (g.note ? " " + g.note : ""))}}">COPY</button>
                <span class="kv-code cyan">READY</span>
                <button class="btn sm danger" data-qdel="${{esc(g.group_id)}}">×</button>
              </div>
            </div>`;
        }}).join("");
      }}
      const btnClear = document.getElementById("btn-q-clear");
      if (btnClear) btnClear.onclick = async () => {{ await api("/v1/staging", {{ method: "DELETE" }}); await loadAll(false); }};
      bd.querySelectorAll("[data-qdel]").forEach(btn => {{
        btn.onclick = async () => {{
          await api("/v1/staging/groups/" + encodeURIComponent(btn.dataset.qdel), {{ method: "DELETE" }});
          await loadAll(false);
        }};
      }});
      bd.querySelectorAll("[data-qcopy]").forEach(btn => {{
        btn.onclick = async () => {{
          await navigator.clipboard.writeText(btn.dataset.qcopy);
          btn.textContent = "COPIED";
          setTimeout(() => {{ btn.textContent = "COPY"; }}, 1000);
        }};
      }});
      const btnCopy = document.getElementById("btn-q-copy");
      if (btnCopy) btnCopy.onclick = async () => {{
        const refs = groups.map((g, i) => g.ref_id || ("S" + (i + 1)));
        const lines = groups.map((g, i) => {{
          const r = g.ref_id || g.label || ("S" + (i + 1));
          const h = g.handle || ("[@eda:" + r + " " + (g.cellview || "design") + "]");
          return g.note ? (h + " " + g.note) : h;
        }});
        lines.push("(Use eda.context(refs=" + JSON.stringify(refs) + ") to resolve exact paths and objects.)");
        await navigator.clipboard.writeText(lines.join("\\n"));
        btnCopy.textContent = "COPIED";
      }};
      return;
    }}

    if (view === "last") {{
      hd.innerHTML = `<div class="form-hd-left"><span class="sec-idx">03 //</span><span class="sec-title">LAST ACTION · 最近一次执行状态</span></div>`;
      if (!lastJob) {{
        bd.innerHTML = `<div class="empty">暂无运行记录。不保存冗余历史日志，完整会话记录保留在主控机 Agent 中。</div>`;
      }} else {{
        const st = String(lastJob.state || lastJob.status || "passed").toLowerCase();
        const cls = st === "failed" ? "state-fail" : (st === "running" || st === "queued") ? "state-active" : st === "reverted" ? "state-staged" : "state-pass";
        const tagCls = st === "failed" ? "fail" : (st === "running" || st === "queued") ? "cyan" : st === "reverted" ? "warn" : "pass";
        const tagText = st === "passed" ? "PASS" : st === "failed" ? "FAIL" : st.toUpperCase();
        const errMsg = lastJob.error || lastJob.payload?.error || "";
        const diffMsg = lastJob.payload?.diff_summary || "";
        const canRevert = Boolean((lastJob.rollback_ready || lastJob.can_revert) && !lastJob.rolled_back && st !== "reverted");
        bd.innerHTML = `
          <div class="f-row ${{cls}}">
            <div class="f-main">
              <div class="f-label">
                <span class="kv-code ${{tagCls}}">${{esc(tagText)}}</span>
                ${{lastJob.mode ? `<span class="kv-code">${{esc(String(lastJob.mode).toUpperCase())}}</span>` : ""}}
                <span>${{esc(lastJob.summary || lastJob.job_id || "EDA Job")}}</span>
              </div>
              <div class="f-sub">job_id: ${{esc(lastJob.job_id || "-")}} · target: ${{esc(lastJob.connection_id || "-")}}${{lastJob.rollback_mode ? " · rollback: " + esc(lastJob.rollback_mode) : ""}}</div>
              ${{diffMsg ? `<div class="f-note">${{esc(diffMsg)}}</div>` : ""}}
              ${{errMsg ? `<div class="f-note" style="color:var(--fail);">${{esc(errMsg)}}</div>` : ""}}
            </div>
            <div class="f-ctrl">
              ${{canRevert ? `<button class="btn sm solid" id="btn-revert">REVERT</button>` : ""}}
            </div>
          </div>`;
        const rb = document.getElementById("btn-revert");
        if (rb) rb.onclick = async () => {{
          await api("/v1/jobs/" + encodeURIComponent(lastJob.job_id) + "/action", {{ method: "POST", body: JSON.stringify({{ action: "revert" }}) }});
          await loadAll(false);
        }};
      }}
      return;
    }}

    if (view === "add") {{
      hd.innerHTML = `<div class="form-hd-left"><span class="sec-idx">ADD //</span><span class="sec-title">连接新节点 · CONNECT MACHINE</span></div>`;
      const adsList = probeState?.ads || [];
      const ansysList = probeState?.ansysem || [];
      bd.innerHTML = `<div class="form-block">
        <div class="input-row">
          <div class="seg">
            <button id="tab-ssh" class="${{addKind === "ssh" ? "on" : ""}}">SSH REMOTE</button>
            <button id="tab-local" class="${{addKind === "local" ? "on" : ""}}">LOCAL HOST</button>
          </div>
        </div>
        ${{addKind === "ssh" ? `
          <div class="input-row">
            <input class="inp" id="inp-host" placeholder="user@eda-server 或 ssh 别名" value="${{esc(addHost)}}" />
            <button class="btn solid" id="btn-probe" ${{busy || !addHost.trim() ? "disabled" : ""}}>${{busy ? "PROBING..." : "PROBE"}}</button>
          </div>` : `
          <div class="input-row">
            <span class="nav-meta" style="flex:1;">自动扫描本机已安装的 Keysight ADS 与 Ansys AEDT</span>
            <button class="btn solid" id="btn-probe" ${{busy ? "disabled" : ""}}>${{busy ? "SCANNING..." : "SCAN LOCAL"}}</button>
          </div>`}}
        <div style="margin-bottom:10px;">
          <button class="btn sm subtle" id="btn-adv">${{showAdv ? "HIDE ADVANCED" : "ADVANCED OPTIONS"}}</button>
        </div>
        ${{showAdv ? `
          <div style="padding:12px;background:#fafafa;border:1px solid var(--line);margin-bottom:12px;">
            ${{addKind === "ssh" ? `
              <div class="input-row">
                <input class="inp" id="inp-sshopts" placeholder="SSH 参数，如 -p 22 -J jump" value="${{esc(addSshOpts)}}" />
                <input class="inp" id="inp-disp" style="max-width:120px;" placeholder="DISPLAY :3" value="${{esc(addDisplay)}}" />
              </div>` : ""}}
            <div class="input-row"><input class="inp" id="inp-adspath" placeholder="手动指定 ADS 根目录 (HPEESOF_DIR)" value="${{esc(addAdsPath)}}" /></div>
            <div class="input-row" style="margin-bottom:0;"><input class="inp" id="inp-ansyspath" placeholder="手动指定 AEDT 根目录 (v261/AnsysEM)" value="${{esc(addAnsysPath)}}" /></div>
          </div>` : ""}}
        ${{probeState ? `
          <div style="border-top:1px solid var(--line);margin-top:12px;padding-top:12px;">
            <div class="sys-code" style="margin-bottom:8px;">DETECTED INSTALLATIONS · 支持同机多版本共存</div>
            ${{adsList.map(a => `
              <div class="f-row ${{chosenAds.has(a.root) ? "state-active" : ""}}" style="padding:10px 12px;border:1px solid var(--line);margin-bottom:6px;cursor:pointer;" data-ads="${{esc(a.root)}}">
                <div class="f-main"><div class="f-label"><span>Keysight ADS · ${{esc(a.name)}}</span></div><div class="f-sub">${{esc(a.root)}}</div></div>
                <span class="kv-code ${{chosenAds.has(a.root) ? "solid" : ""}}">${{chosenAds.has(a.root) ? "ON" : "OFF"}}</span>
              </div>`).join("")}}
            ${{ansysList.map(a => `
              <div class="f-row ${{chosenAnsys.has(a.root) ? "state-active" : ""}}" style="padding:10px 12px;border:1px solid var(--line);margin-bottom:6px;cursor:pointer;" data-ansys="${{esc(a.root)}}">
                <div class="f-main"><div class="f-label"><span>Ansys AEDT · ${{esc(a.name)}}</span></div><div class="f-sub">${{esc(a.root)}}</div></div>
                <span class="kv-code ${{chosenAnsys.has(a.root) ? "solid" : ""}}">${{chosenAnsys.has(a.root) ? "ON" : "OFF"}}</span>
              </div>`).join("")}}
            <div style="margin-top:12px;display:flex;justify-content:flex-end;">
              <button class="btn cyan" id="btn-connect" ${{busy ? "disabled" : ""}}>${{busy ? "CONNECTING..." : "CONNECT SELECTED"}}</button>
            </div>
          </div>` : (showAdv && (addAdsPath.trim() || addAnsysPath.trim()) ? `
          <div style="margin-top:12px;display:flex;justify-content:flex-end;">
            <button class="btn cyan" id="btn-connect" ${{busy ? "disabled" : ""}}>CONNECT MANUAL PATH</button>
          </div>` : "")}}
        ${{errObj ? `
          <div class="err-strip">
            <span>ERR // ${{esc(errObj.message)}}</span>
            ${{errObj.payload?.diagnostics?.agent_prompt ? `<button class="btn sm" id="btn-copy-err">COPY DIAGNOSTICS</button>` : ""}}
          </div>` : ""}}
      </div>`;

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
      bd.querySelectorAll("[data-ads]").forEach(el => {{ el.onclick = () => {{ const r = el.dataset.ads; chosenAds.has(r) ? chosenAds.delete(r) : chosenAds.add(r); render(); }}; }});
      bd.querySelectorAll("[data-ansys]").forEach(el => {{ el.onclick = () => {{ const r = el.dataset.ansys; chosenAnsys.has(r) ? chosenAnsys.delete(r) : chosenAnsys.add(r); render(); }}; }});
      const connBtn = document.getElementById("btn-connect"); if (connBtn) connBtn.onclick = doConnect;
      const copyBtn = document.getElementById("btn-copy-err");
      if (copyBtn) copyBtn.onclick = async () => {{ await navigator.clipboard.writeText(errObj.payload.diagnostics.agent_prompt); copyBtn.textContent = "COPIED"; }};
      return;
    }}

    // Default: Node Installations Form Table
    const node = nodes.find(n => n.node_id === selectedNodeId);
    if (!node) {{
      hd.innerHTML = `<div class="form-hd-left"><span class="sec-idx">01 //</span><span class="sec-title">未选择节点</span></div>`;
      bd.innerHTML = `<div class="empty">点击右上角 + ADD NODE 连接本机或远端 SSH 服务器。</div>`;
      return;
    }}
    hd.innerHTML = `
      <div class="form-hd-left">
        <span class="sec-idx">01 //</span>
        <span class="sec-title">${{esc(node.node_id)}}</span>
        <span class="nav-meta">${{esc(node.kind).toUpperCase()}}${{node.host ? " · " + esc(node.host) : ""}}</span>
      </div>
      <div class="f-ctrl">
        <button class="btn sm" id="btn-add-ver">+ VERSION</button>
        <button class="btn sm danger" id="btn-del-node">REMOVE NODE</button>
      </div>`;
    bd.innerHTML = (node.installs || []).map(inst => {{
      const isF = f.mode === "focus" && f.connection_id === inst.connection_id;
      const isL = isF && f.locked;
      const active = inst.active_session;
      const stCode = active ? "LIVE" : (inst.reachable === true ? "READY" : inst.reachable === false ? "OFFLINE" : "REG");
      const stCls = active ? "pass" : (inst.reachable === false ? "fail" : "");
      const detail = active ? ("SESSION: " + (active.display || active.workspace || active.project || "live")) : (inst.reachable === false ? ("ERR: " + (inst.error || "unreachable")) : "STANDBY");
      return `
        <div class="f-row ${{isL ? "state-locked" : isF ? "state-active" : ""}}">
          <div class="f-main">
            <div class="f-label">
              <span class="kv-code ${{stCls}}">${{stCode}}</span>
              <span>${{esc(fmtInst(inst))}}</span>
              ${{isF ? `<span class="kv-code ${{isL ? "solid" : "cyan"}}">${{isL ? "LOCKED" : "SOFT"}}</span>` : ""}}
            </div>
            <div class="f-sub">${{esc(inst.connection_id)}}${{inst.install_root ? " // " + esc(inst.install_root) : ""}}</div>
            <div class="f-sub">${{esc(detail)}}</div>
          </div>
          <div class="f-ctrl">
            <button class="btn sm ${{isF && !isL ? "cyan" : "subtle"}}" data-soft="${{esc(inst.connection_id)}}">SOFT</button>
            <button class="btn sm ${{isL ? "solid" : "subtle"}}" data-lock="${{esc(inst.connection_id)}}">LOCK</button>
            <button class="btn sm danger" data-del="${{esc(inst.connection_id)}}">×</button>
          </div>
        </div>`;
    }}).join("");

    document.getElementById("btn-add-ver").onclick = () => {{
      view = "add"; addKind = node.kind; addHost = node.host || ""; probeState = null; render();
      doProbe();
    }};
    document.getElementById("btn-del-node").onclick = () => deleteNode(node.node_id);
    bd.querySelectorAll("[data-soft]").forEach(btn => {{
      btn.onclick = () => {{
        const cid = btn.dataset.soft;
        if (f.mode === "focus" && f.connection_id === cid && !f.locked) setFocus({{ mode: "auto" }});
        else setFocus({{ mode: "focus", connection_id: cid, locked: false }});
      }};
    }});
    bd.querySelectorAll("[data-lock]").forEach(btn => {{
      btn.onclick = () => {{
        const cid = btn.dataset.lock;
        if (f.mode === "focus" && f.connection_id === cid && f.locked) setFocus({{ mode: "focus", connection_id: cid, locked: false }});
        else setFocus({{ mode: "focus", connection_id: cid, locked: true }});
      }};
    }});
    bd.querySelectorAll("[data-del]").forEach(btn => {{
      btn.onclick = () => deleteInstall(btn.dataset.del);
    }});
  }}

  document.getElementById("btn-refresh").onclick = () => loadAll(true);
  document.getElementById("btn-add-mode").onclick = () => {{ view = "add"; errObj = null; render(); }};

  const es = new EventSource(BOOT.api_url + "/v1/events?token=" + encodeURIComponent(BOOT.token));
  es.addEventListener("topology.updated", ev => {{ try {{ topo = JSON.parse(ev.data); render(); }} catch {{}} }});
  es.addEventListener("focus.updated", ev => {{ try {{ topo.focus = JSON.parse(ev.data).focus; render(); }} catch {{}} }});
  es.addEventListener("staging.updated", ev => {{ try {{ const d = JSON.parse(ev.data); staging = d.batch || d; render(); }} catch {{}} }});
  es.addEventListener("staging.dispatched", ev => {{ try {{ const d = JSON.parse(ev.data); staging = d.batch || d; render(); }} catch {{}} }});
  es.addEventListener("job.progress", () => loadAll(false));
  es.addEventListener("patch.ready", () => loadAll(false));

  loadAll(false);
}})();
</script>
</body>
</html>
"""
