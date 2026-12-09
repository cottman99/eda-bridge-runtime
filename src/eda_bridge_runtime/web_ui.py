# ruff: noqa: E501
"""Minimal standalone /ui console: Connections, Active Jobs, and Recent Context Copies."""

from __future__ import annotations

import json

from .clipboard import copy_html_enabled
from .context_store import default_mcp_server_name


def render_console_ui(*, api_url: str, token: str) -> str:
    """Return a clean, zero-dependency HTML console strictly for Connections, Jobs, and Copies."""
    boot = json.dumps(
        {
            "api_url": api_url.rstrip("/"),
            "token": token,
            "copy_html": copy_html_enabled(),
            "server_name": default_mcp_server_name(),
        },
        ensure_ascii=False,
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>EDA Bridge Runtime</title>
<style>
  :root {{
    --bg: #f4f5f7; --card: #fff; --line: #d7dce3; --ink: #111827; --muted: #6b7280;
    --accent: #0284c7; --pass: #15803d; --warn: #b45309; --fail: #b91c1c;
    --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    --sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ background: var(--bg); color: var(--ink); font: 13px/1.45 var(--sans); padding: 24px; }}
  .wrap {{ max-width: 980px; margin: 0 auto; display: flex; flex-direction: column; gap: 16px; }}
  header {{ display: flex; align-items: center; justify-content: space-between; border-bottom: 2px solid var(--ink); padding-bottom: 10px; }}
  h1 {{ font-size: 18px; font-weight: 800; }} .sub {{ font: 11px var(--mono); color: var(--muted); }}
  .card {{ background: var(--card); border: 1px solid var(--line); }}
  .card-hd {{ display: flex; justify-content: space-between; padding: 10px 14px; border-bottom: 1px solid var(--line); background: #fafafa; font-weight: 700; }}
  .row {{ display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 10px 14px; border-bottom: 1px solid var(--line); }}
  .row:last-child {{ border-bottom: 0; }} .meta {{ font: 11.5px var(--mono); color: var(--muted); word-break: break-all; margin-top: 2px; }}
  .tag {{ font: 700 10.5px var(--mono); padding: 2px 6px; border: 1px solid var(--line); text-transform: uppercase; }}
  .tag.ok {{ color: var(--pass); border-color: var(--pass); }} .tag.run {{ color: var(--accent); border-color: var(--accent); }} .tag.err {{ color: var(--fail); border-color: var(--fail); }}
  .btn {{ height: 28px; padding: 0 10px; border: 1px solid var(--ink); background: #fff; color: var(--ink); font: 700 11px var(--mono); cursor: pointer; }}
  .btn:hover {{ background: #eef2f6; }} .btn.solid {{ background: var(--ink); color: #fff; }} .btn.danger {{ border-color: #e5b4b4; color: var(--fail); }}
  .bar {{ display: flex; gap: 8px; flex-wrap: wrap; padding: 10px 14px; border-bottom: 1px solid var(--line); background: #fbfcfd; }}
  .inp {{ flex: 1; min-width: 180px; height: 28px; padding: 0 8px; border: 1px solid var(--line); font: 12px var(--mono); }}
  .ctrls {{ display: flex; gap: 6px; flex: none; align-items: center; }}
  .empty {{ padding: 18px 14px; color: var(--muted); font: 12px var(--mono); }}
  .msg {{ padding: 8px 12px; font: 12px var(--mono); border: 1px solid var(--line); background: #fff; display: none; }} .msg.show {{ display: block; }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1>EDA Bridge Runtime</h1>
      <div class="sub">Protocol v2 · Connections · Active Jobs · Recent Copies</div>
    </div>
    <button class="btn" id="btn-refresh">REFRESH</button>
  </header>

  <div class="msg" id="banner"></div>

  <section class="card">
    <div class="card-hd"><span>CONNECTIONS</span><span class="sub" id="conn-count">0</span></div>
    <div class="bar">
      <input class="inp" id="inp-host" placeholder="user@host (SSH remote) or leave empty for Local" />
      <input class="inp" id="inp-display" style="max-width:120px" placeholder="DISPLAY :0" />
      <button class="btn solid" id="btn-add-ssh">+ ADD SSH</button>
      <button class="btn" id="btn-add-local">+ ADD LOCAL</button>
    </div>
    <div id="conn-list"></div>
  </section>

  <section class="card">
    <div class="card-hd"><span>ACTIVE JOBS &amp; PATCHES</span><span class="sub" id="job-count">0</span></div>
    <div id="job-list"></div>
  </section>

  <section class="card">
    <div class="card-hd"><span>RECENT COPIES</span><span class="sub" id="ctx-count">0</span></div>
    <div id="ctx-list"></div>
  </section>
</div>

<script>
(() => {{
  const BOOT = {boot};
  const state = {{ connections: [], jobs: [], contexts: [] }};

  const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({{ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }}[c]));
  const buildMentionHtml = (link) => {{
    if (!BOOT.copy_html) return null;
    const raw = String(link || "").trim();
    let title = "", server = BOOT.server_name || "eda-bridge-runtime", uri = "";
    const mcp = /^\\[([^\\]\\n]+)\\]\\(mcp-resource:\\/\\/([^/\\s)]+)\\/([^\\s)?]+)(?:\\?[^\\s)]*)?\\)$/.exec(raw);
    if (mcp) {{
      title = mcp[1].trim();
      try {{ server = decodeURIComponent(mcp[2]).trim() || server; uri = decodeURIComponent(mcp[3]).trim(); }} catch {{ return null; }}
    }} else {{
      const eda = /^\\[([^\\]\\n]+)\\]\\((eda:\\/\\/(?:c\\/[a-z0-9]{{6,16}}|live\\/[A-Za-z0-9._-]+))\\)$/.exec(raw);
      if (!eda) return null;
      title = eda[1].trim(); uri = eda[2].trim();
    }}
    if (!title || !uri.startsWith("eda://")) return null;
    return `<span resource-mention-resource-uri="${{esc(uri)}}" resource-mention-server="${{esc(server)}}" resource-mention-title="${{esc(title)}}">${{esc(raw)}}</span>`;
  }};
  const copyEdaLink = async (link) => {{
    const html = buildMentionHtml(link);
    if (html && typeof ClipboardItem !== "undefined" && navigator.clipboard?.write) {{
      try {{
        await navigator.clipboard.write([new ClipboardItem({{
          "text/plain": new Blob([link], {{ type: "text/plain" }}),
          "text/html": new Blob([html], {{ type: "text/html" }}),
        }})]);
        return;
      }} catch {{}}
    }}
    await navigator.clipboard.writeText(link);
  }};
  const note = (text) => {{
    const el = document.getElementById("banner");
    el.textContent = text || "";
    el.classList.toggle("show", Boolean(text));
  }};

  async function api(path, init = {{}}) {{
    const headers = {{ Authorization: "Bearer " + BOOT.token, ...(init.headers || {{}}) }};
    if (init.body !== undefined && !headers["Content-Type"]) headers["Content-Type"] = "application/json";
    const resp = await fetch(BOOT.api_url + path, {{ ...init, headers }});
    const text = await resp.text();
    const data = text ? JSON.parse(text) : {{}};
    if (!resp.ok) throw new Error(data?.error?.message || data?.error || ("HTTP " + resp.status));
    return data;
  }}

  async function loadAll(refresh = false) {{
    try {{
      const [c, j, x] = await Promise.all([
        api("/v1/connections" + (refresh ? "?probe=1" : "")),
        api("/v1/jobs?limit=25"),
        api("/v1/contexts?limit=25" + (refresh ? "&refresh=1" : "")),
      ]);
      state.connections = c.connections || [];
      state.jobs = j.jobs || [];
      state.contexts = x.contexts || [];
      render();
    }} catch (err) {{
      note("ERR: " + err.message);
    }}
  }}

  function render() {{
    document.getElementById("conn-count").textContent = String(state.connections.length);
    const cEl = document.getElementById("conn-list");
    cEl.innerHTML = state.connections.length ? state.connections.map((c) => {{
      const tag = c.reachable === true ? '<span class="tag ok">ONLINE</span>'
        : c.reachable === false ? '<span class="tag err">OFFLINE</span>'
        : '<span class="tag">' + esc(c.kind) + '</span>';
      return `<div class="row">
        <div>
          <div>${{tag}} <strong>${{esc(c.connection_id)}}</strong> · ${{esc(c.label || c.eda)}}</div>
          <div class="meta">${{esc(c.kind)}}${{c.host ? " · " + esc(c.host) : ""}}${{c.install_root ? " · " + esc(c.install_root) : ""}}</div>
        </div>
        <div class="ctrls">
          ${{c.live_copy_link ? `<button class="btn" data-copy="${{esc(c.live_copy_link)}}">COPY LIVE</button>` : ""}}
          <label>Save policy <select data-policy="${{esc(c.connection_id)}}" aria-label="Save policy">
            ${{["user_approval", "agent_decided", "auto_save"].map(p => `<option value="${{p}}" ${{p === c.save_policy ? "selected" : ""}}>${{p}}</option>`).join("")}}
            <option value="">Inherit global</option>
          </select> (${{esc(c.save_policy_source)}})</label>
          <button class="btn" data-test="${{esc(c.connection_id)}}">TEST</button>
          <button class="btn danger" data-del="${{esc(c.connection_id)}}">REMOVE</button>
        </div>
      </div>`;
    }}).join("") : '<div class="empty">No connections registered yet.</div>';

    cEl.querySelectorAll("[data-copy]").forEach((b) => {{
      b.onclick = async () => {{
        await copyEdaLink(b.dataset.copy);
        b.textContent = "COPIED";
        setTimeout(() => {{ b.textContent = "COPY LIVE"; }}, 900);
      }};
    }});

    cEl.querySelectorAll("[data-policy]").forEach((b) => {{
      b.onchange = async () => {{
        try {{
          await api("/v1/connections/" + encodeURIComponent(b.dataset.policy) + "/policy", {{ method: "POST", body: JSON.stringify({{ save_policy: b.value || null }}) }});
          await loadAll(false);
        }} catch (e) {{ note("ERR: " + e.message); await loadAll(false); }}
      }};
    }});
    cEl.querySelectorAll("[data-test]").forEach((b) => {{
      b.onclick = async () => {{
        note("Testing " + b.dataset.test + "...");
        try {{
          const r = await api("/v1/connections/test", {{ method: "POST", body: JSON.stringify({{ connection_id: b.dataset.test }}) }});
          note(r.reachable ? ("ONLINE: " + b.dataset.test) : ("OFFLINE: " + (r.error?.message || "unreachable")));
          await loadAll(false);
        }} catch (e) {{ note("ERR: " + e.message); }}
      }};
    }});
    cEl.querySelectorAll("[data-del]").forEach((b) => {{
      b.onclick = async () => {{
        await api("/v1/connections/" + encodeURIComponent(b.dataset.del), {{ method: "DELETE" }});
        await loadAll(false);
      }};
    }});

    document.getElementById("job-count").textContent = String(state.jobs.length);
    const jEl = document.getElementById("job-list");
    jEl.innerHTML = state.jobs.length ? state.jobs.map((j) => {{
      const st = String(j.status || "");
      const active = ["accepted", "queued", "running", "cancellation_requested"].includes(st);
      const cls = st === "completed" ? "ok" : active ? "run" : st === "failed" ? "err" : "";
      const pct = typeof j.percent === "number" ? (" " + Math.round(j.percent) + "%") : "";
      return `<div class="row">
        <div>
          <div><span class="tag ${{cls}}">${{esc(st)}}${{pct}}</span> <strong>${{esc(j.job_id)}}</strong> · ${{esc(j.mode)}} · ${{esc(j.connection_id)}}</div>
          <div class="meta">${{j.stage ? "stage: " + esc(j.stage) + " · " : ""}}${{j.patch_id ? "patch: " + esc(j.patch_id) : ""}}</div>
        </div>
        <div class="ctrls">
          ${{active ? `<button class="btn danger" data-cancel="${{esc(j.job_id)}}">CANCEL</button>` : ""}}
        </div>
      </div>`;
    }}).join("") : '<div class="empty">No active jobs or recent patches.</div>';

    jEl.querySelectorAll("[data-cancel]").forEach((b) => {{
      b.onclick = async () => {{
        await api("/v1/jobs/" + encodeURIComponent(b.dataset.cancel) + "/cancel", {{ method: "POST", body: "{{}}" }});
        await loadAll(false);
      }};
    }});
    document.getElementById("ctx-count").textContent = String(state.contexts.length);
    const xEl = document.getElementById("ctx-list");
    xEl.innerHTML = state.contexts.length ? state.contexts.map((x) => {{
      const copyLink = x.copy_link || x.markdown || ("[" + (x.label || x.id) + "](" + (x.uri || ("eda://c/" + x.id)) + ")");
      const uriPreview = x.uri || ("eda://c/" + x.id);
      return `<div class="row">
        <div>
          <div><strong>${{esc(x.label || x.id)}}</strong></div>
          <div class="meta">${{esc(uriPreview)}}</div>
        </div>
        <div class="ctrls">
          <button class="btn" data-copy="${{esc(copyLink)}}">COPY</button>
        </div>
      </div>`;
    }}).join("") : '<div class="empty">No captured contexts yet.</div>';

    xEl.querySelectorAll("[data-copy]").forEach((b) => {{
      b.onclick = async () => {{
        await copyEdaLink(b.dataset.copy);
        b.textContent = "COPIED";
        setTimeout(() => {{ b.textContent = "COPY"; }}, 900);
      }};
    }});
  }}

  document.getElementById("btn-refresh").onclick = () => loadAll(true);
  document.getElementById("btn-add-local").onclick = async () => {{
    note("Connecting local EDA targets...");
    try {{
      await api("/v1/connections/connect", {{ method: "POST", body: JSON.stringify({{ kind: "local" }}) }});
      note("Local targets connected.");
      await loadAll(true);
    }} catch (e) {{ note("ERR: " + e.message); }}
  }};
  document.getElementById("btn-add-ssh").onclick = async () => {{
    const host = document.getElementById("inp-host").value.trim();
    const display = document.getElementById("inp-display").value.trim();
    if (!host) return note("Enter an SSH host (e.g. user@server).");
    note("Provisioning " + host + "...");
    try {{
      await api("/v1/connections/connect", {{ method: "POST", body: JSON.stringify({{ kind: "ssh", host, display: display || undefined }}) }});
      note("Connected " + host + ".");
      await loadAll(true);
    }} catch (e) {{ note("ERR: " + e.message); }}
  }};

  const es = new EventSource(BOOT.api_url + "/v1/events?token=" + encodeURIComponent(BOOT.token));
  for (const ev of ["snapshot", "connections.updated", "job.created", "job.updated", "job.completed", "patch.rolled_back", "context.captured"]) {{
    es.addEventListener(ev, () => loadAll(false));
  }}
  loadAll(false);
}})();
</script>
</body>
</html>
"""
