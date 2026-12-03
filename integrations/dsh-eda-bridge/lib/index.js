import { spawn } from "node:child_process";
import fs from "node:fs";
import fsp from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const name = "eda-bridge";
export const inject = ["tools"];

export function toPublicToolName(rawName) {
  return String(rawName).replace(/[^A-Za-z0-9_-]/g, "_").slice(0, 64);
}

function resolvePythonBin(config) {
  const execDir = path.dirname(process.execPath);
  const pyName = process.platform === "win32" ? "python.exe" : "bin/python3";
  const bundledCands = [
    path.join(execDir, "..", "python", pyName),
    path.join(execDir, "..", "..", "dependencies", "python", pyName),
    path.join(execDir, "resources", "runtime", "primary-runtime", "dependencies", "python", pyName),
  ];
  const cands = [
    config.pythonBin,
    process.env.EDA_RUNTIME_PYTHON,
    ...bundledCands.filter((p) => fs.existsSync(p)),
    process.env.PYTHON,
    process.platform === "win32" ? "python" : "python3",
    "python",
  ];
  return cands.find((v) => Boolean(v && String(v).trim())) || "python";
}

function resolveDefaultPythonPath(config) {
  if (config.pythonPath) return config.pythonPath;
  const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..", "..");
  const extra = [
    path.join(repoRoot, "src"),
    path.resolve(repoRoot, "..", "..", "ADS_code", "ads-agent-bridge", "src"),
    path.resolve(repoRoot, "..", "..", "AnsysEM", "ansysem-agent-bridge", "src"),
  ].filter((p) => fs.existsSync(p));
  if (extra.length === 0) return process.env.PYTHONPATH;
  return process.env.PYTHONPATH ? `${extra.join(path.delimiter)}${path.delimiter}${process.env.PYTHONPATH}` : extra.join(path.delimiter);
}

async function discoverLocalServer(statePath, runtimeHome) {
  try {
    const home = runtimeHome || process.env.EDA_RUNTIME_HOME || path.join(os.homedir(), ".eda-bridge-runtime");
    const info = JSON.parse(await fsp.readFile(statePath || path.join(home, "vnext-server.json"), "utf8"));
    if (!info?.api_url || !info?.token) return null;
    const probe = await fetch(`${info.api_url.replace(/\/+$/, "")}/v1/health`).catch(() => null);
    return probe?.ok ? info : null;
  } catch {
    return null;
  }
}

async function startManagedRuntime(config = {}, timeoutMs = 15000) {
  const args = ["-m", "eda_bridge_runtime.cli", "serve", "--port", "0", "--sync-interval", String(config.syncInterval ?? 1.5)];
  if (config.registryPath) args.push("--registry", config.registryPath);
  const env = { ...process.env };
  const pyPath = resolveDefaultPythonPath(config);
  if (pyPath) env.PYTHONPATH = pyPath;
  if (config.runtimeHome) env.EDA_RUNTIME_HOME = config.runtimeHome;

  const child = spawn(resolvePythonBin(config), args, { env, stdio: ["ignore", "pipe", "pipe"] });
  const info = await new Promise((resolve, reject) => {
    let stdoutBuf = "", stderrBuf = "";
    const fail = (err) => { clearTimeout(timer); reject(err); };
    const timer = setTimeout(() => { child.kill(); reject(new Error(`eda-runtime timed out: ${stderrBuf.trim()}`)); }, timeoutMs);
    child.stderr?.on("data", (c) => { stderrBuf += c.toString("utf8"); });
    child.stdout?.on("data", (c) => {
      stdoutBuf += c.toString("utf8");
      const nl = stdoutBuf.indexOf("\n");
      if (nl >= 0) {
        clearTimeout(timer);
        try { resolve(JSON.parse(stdoutBuf.slice(0, nl))); } catch (e) { reject(e); }
      }
    });
    child.on("error", fail);
    child.on("exit", (code) => fail(new Error(`eda-runtime exited (${code}): ${stderrBuf.trim()}`)));
  });
  return { info, process: child, stop: () => { if (!child.killed) child.kill(); } };
}

function createApiClient(getInfo, refreshInfo) {
  let mcpSessionId = null;
  let rpcSeq = 1;
  const currentBase = () => String(getInfo()?.api_url || "").replace(/\/+$/, "");
  const currentToken = () => String(getInfo()?.token || "");

  const req = async (p, init = {}, retried = false) => {
    const base = currentBase();
    const token = currentToken();
    const headers = { Authorization: `Bearer ${token}`, ...(init.headers || {}) };
    if (init.body !== undefined && !headers["Content-Type"]) headers["Content-Type"] = "application/json";
    try {
      const resp = await fetch(`${base}${p}`, { ...init, headers });
      if ((resp.status === 401 || resp.status === 403) && !retried && typeof refreshInfo === "function") {
        await refreshInfo();
        return req(p, init, true);
      }
      const text = await resp.text();
      const parsed = text ? JSON.parse(text) : {};
      if (!resp.ok) throw new Error(String(parsed?.error?.message || parsed?.error || `HTTP ${resp.status}`));
      return parsed;
    } catch (err) {
      if (!retried && typeof refreshInfo === "function" && await refreshInfo()) {
        return req(p, init, true);
      }
      throw err;
    }
  };

  const rawMcpFetch = async (method, params = {}) => {
    const base = currentBase();
    const token = currentToken();
    const headers = { Authorization: `Bearer ${token}`, "Content-Type": "application/json" };
    if (mcpSessionId) headers["Mcp-Session-Id"] = mcpSessionId;
    const resp = await fetch(`${base}/mcp`, {
      method: "POST",
      headers,
      body: JSON.stringify({ jsonrpc: "2.0", id: rpcSeq++, method, params }),
    });
    const sid = resp.headers.get("mcp-session-id");
    if (sid) mcpSessionId = sid;
    const payload = await resp.json();
    return { resp, payload };
  };

  return {
    get apiUrl() { return currentBase(); },
    get token() { return currentToken(); },
    fetchTargets: () => req("/v1/targets"),
    fetchTopology: (refresh = false) => req(`/v1/topology${refresh ? "?refresh=1" : ""}`),
    fetchStaging: () => req("/v1/staging"),
    fetchJobs: (limit = 15) => req(`/v1/jobs?limit=${limit}`),
    async mcpRequest(method, params = {}, retried = false) {
      try {
        const { resp, payload } = await rawMcpFetch(method, params);
        if ((resp.status === 401 || resp.status === 404 || payload?.error) && !retried) {
          const msg = String(payload?.error?.message || "");
          if (resp.status === 401 || resp.status === 404 || /session|unauthorized/i.test(msg)) {
            mcpSessionId = null;
            if (resp.status === 401 && typeof refreshInfo === "function") await refreshInfo();
            if (method !== "initialize") await rawMcpFetch("initialize", { protocolVersion: "2025-11-25" });
            return this.mcpRequest(method, params, true);
          }
        }
        if (!resp.ok || payload.error) throw new Error(String(payload?.error?.message || `MCP HTTP ${resp.status}`));
        return payload.result ?? {};
      } catch (err) {
        if (!retried && typeof refreshInfo === "function" && await refreshInfo()) {
          mcpSessionId = null;
          if (method !== "initialize") await rawMcpFetch("initialize", { protocolVersion: "2025-11-25" }).catch(() => {});
          return this.mcpRequest(method, params, true);
        }
        throw err;
      }
    },
    subscribeEvents(onEvent, onError) {
      const controller = new AbortController();
      (async () => {
        while (!controller.signal.aborted) {
          try {
            if (typeof refreshInfo === "function") await refreshInfo().catch(() => null);
            const base = currentBase();
            const token = currentToken();
            const resp = await fetch(`${base}/v1/events?token=${encodeURIComponent(token)}`, {
              headers: { Authorization: `Bearer ${token}`, Accept: "text/event-stream" },
              signal: controller.signal,
            });
            if (!resp.ok || !resp.body) throw new Error(`SSE HTTP ${resp.status}`);
            const reader = resp.body.getReader();
            const decoder = new TextDecoder();
            let buffer = "", currentEvent = "message";
            while (!controller.signal.aborted) {
              const { done, value } = await reader.read();
              if (done) break;
              buffer += decoder.decode(value, { stream: true });
              const lines = buffer.split(/\r?\n/);
              buffer = lines.pop() ?? "";
              for (const line of lines) {
                if (line.startsWith("event:")) currentEvent = line.slice(6).trim();
                else if (line.startsWith("data:")) {
                  const raw = line.slice(5).trim();
                  if (raw) { try { onEvent({ event: currentEvent, data: JSON.parse(raw) }); } catch {} }
                }
              }
            }
          } catch (err) {
            if (!controller.signal.aborted && onError) onError(err);
          }
          if (!controller.signal.aborted) {
            await new Promise((res) => setTimeout(res, 1500));
          }
        }
      })();
      return () => controller.abort();
    },
  };
}

export function formatTurnContext(batch, jobs, topology, focus) {
  const lines = [];
  const nodes = Array.isArray(topology?.nodes) ? topology.nodes : [];
  if (nodes.length > 0) {
    const f = focus || topology?.focus || {};
    const editPolicy = f.edit_policy || "in_place";
    let focusNote = "mode=auto (choose autonomously from prompt or ask if ambiguous)";
    if (f.mode === "focus" && f.connection_id) {
      focusNote = f.locked
        ? `LOCKED focus=${f.connection_id}${f.workspace ? ` workspace=${f.workspace}` : ""} (mutating eda_run restricted to this target)`
        : `soft focus=${f.connection_id}${f.workspace ? ` workspace=${f.workspace}` : ""} (default for implicit requests; explicit cross-node/project routing allowed)`;
    }
    lines.push(`[EDA Environment | ${focusNote} | edit_policy=${editPolicy}]`);
    lines.push(
      editPolicy === "branch_design"
        ? "Edit policy=branch_design: for mutating edits, pass branch_name on eda_run(mode='live_patch') to create/modify a sibling design inside the SAME open workspace/project (never auto-save)."
        : editPolicy === "isolated_copy"
          ? "Edit policy=isolated_copy: for mutating edits, prefer eda_run(mode='copy_solve') on a protected sibling disk copy."
          : "Edit policy=in_place (default): for mutating edits, call eda_run(mode='live_patch') directly on the current open design without creating new windows/branches/copies (never auto-save; honest rollback via ADS revert_unsaved or AEDT single-step Undo). Only use branch_name or copy_solve if explicitly asked or for heavy EM solves.",
    );
    lines.push(
      "Direct MCP runtime: use eda_context, eda_docs, eda_inspect, eda_run, eda_job directly — do NOT load legacy CLI skills or run shell commands. For routine parameter/property edits, make at most 1 eda_inspect (skip if target/names are already clear) + 1 eda_run(mode='live_patch') that reads back and returns plain JSON values directly (omit redundant validate_code).",
    );
    lines.push(
      "Long solves (copy_solve): runs in an isolated sibling copy without locking the live window, provides context['helpers'] (AnsysEM: configure_discrete_sweep / solve_and_extract_sparams / preflight_summary; ADS: run_schematic_sim), and promotes context['artifact_root'] (summary.json / sparams.json / .sNp) for fast readback. Pass wait_seconds=20 only for quick circuit sims; if eda_run returns state='running' (detached=true), report job_id and progress and END the turn — never spin-loop eda_job(action='wait').",
    );
    for (const node of nodes.slice(0, 6)) {
      const instText = (node.installs || [])
        .slice(0, 6)
        .map((inst) => {
          const ver = inst.version || inst.label || inst.eda;
          const active = inst.active_session;
          const activeDesc = active
            ? `, active=${active.display || active.workspace || active.project || "live"}`
            : inst.reachable === true
              ? ", ready"
              : inst.reachable === false
                ? ", offline"
                : "";
          return `${inst.connection_id}(${inst.eda} ${ver}${activeDesc})`;
        })
        .join(", ");
      lines.push(`- node=${node.node_id} (${node.kind}${node.host ? `:${node.host}` : ""}): ${instText}`);
    }
  }
  if (batch && batch.state !== "consumed" && Array.isArray(batch.groups) && batch.groups.length > 0) {
    lines.push(`[EDA Staged Batch ${batch.batch_id} | state=${batch.state}]`);
    for (const g of batch.groups) {
      const ids = (g.selection || []).slice(0, 6).map((s) => s.id || s.name || s.type).join(",");
      const refTag = g.ref_id || g.label;
      const handleDesc = g.handle ? ` ${g.handle}` : "";
      lines.push(`- ${refTag}${handleDesc} (${g.eda} ${g.cellview}): [${ids || "cellview"}] ${g.note}`);
    }
    if (batch.global_note) lines.push(`- Global note: ${batch.global_note}`);
    lines.push(
      "Workflow: Staged items (and any [@eda:S1 ...] inline handles via eda_context(refs=[...])) are ready immediately. Use eda_inspect for read-only extraction across all open ADS cellviews (context['designs'], no window switch) and live AEDT sessions (api.modeler.geometries[name].obounding_box, no copy_solve needed). Pass consume_staging=true on each EDA's eda_inspect call (consumes only that EDA's groups on success, safe in parallel; skip unnecessary eda_docs calls when api/context hints suffice).",
    );
  }
  const active = (jobs || []).filter(
    (j) =>
      ["running", "queued", "accepted"].includes(j.state) ||
      (j.mode === "live_patch" && j.state === "passed" && !j.accepted && !j.rolled_back) ||
      (j.mode === "copy_solve" && ["passed", "failed", "cancelled"].includes(j.state) && !j.accepted),
  );
  for (const j of active.slice(0, 4)) {
    const p = j.payload || {};
    const prog = j.progress || p.progress;
    const progText = prog && (prog.detail || prog.phase) ? ` progress=${prog.detail || prog.phase}` : "";
    const elapsed = j.elapsed_seconds ?? p.elapsed_seconds;
    const elapsedText = typeof elapsed === "number" ? ` elapsed=${elapsed}s` : "";
    const artRoot = j.artifact_root || p.artifact_root;
    const artText = artRoot ? ` artifacts=${artRoot}` : "";
    lines.push(
      `[EDA Job ${j.job_id} | ${j.eda}/${j.mode} | ${j.state} | rollback=${j.rollback_mode}${progText}${elapsedText}${artText}] ${j.summary}`,
    );
  }
  return lines.length > 0 ? lines.join("\n") : "";
}

export async function apply(ctx, config = {}) {
  let managed = null;
  const staticEndpoint = Boolean(config.apiUrl && config.token);
  let serverInfo = staticEndpoint
    ? { host: "127.0.0.1", port: Number(new URL(config.apiUrl).port || 80), api_url: config.apiUrl, mcp_url: `${config.apiUrl.replace(/\/+$/, "")}/mcp`, sse_url: `${config.apiUrl.replace(/\/+$/, "")}/v1/events`, token: config.token }
    : await discoverLocalServer(config.serverStatePath, config.runtimeHome);

  if (!serverInfo && config.autoStartRuntime !== false) {
    managed = await startManagedRuntime(config);
    serverInfo = managed.info;
    ctx.logger?.info?.(`eda-bridge: self-hosted eda-runtime listening on ${serverInfo.api_url}`);
  }

  let latestBatch = null, latestJobs = [], latestTargets = [], latestTopology = null, latestFocus = null;
  const registeredTools = [];
  const refreshServerInfo = async () => {
    if (staticEndpoint) return false;
    const fresh = await discoverLocalServer(config.serverStatePath, config.runtimeHome);
    if (!fresh) return false;
    const changed = fresh.api_url !== serverInfo?.api_url || fresh.token !== serverInfo?.token;
    serverInfo = fresh;
    return changed;
  };
  const client = serverInfo ? createApiClient(() => serverInfo, refreshServerInfo) : null;

  if (managed && typeof ctx.effect === "function") {
    ctx.effect(() => () => managed.stop(), "eda-runtime-supervisor");
  }
  if (!client || !serverInfo) return;

  // 1. Expose live runtime endpoint to browser client (refreshing dynamically on runtime restart).
  if (typeof ctx.inject === "function") {
    ctx.inject(["webServer"], (inner) => {
      const dispose = inner.webServer.register({
        kind: "exact",
        path: "/api/eda-bridge/info",
        async handler(_req, res) {
          await refreshServerInfo().catch(() => null);
          res.writeHead(200, { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" });
          res.end(JSON.stringify({ api_url: serverInfo.api_url, token: serverInfo.token }));
        },
      });
      if (typeof dispose === "function") inner.effect(() => dispose, "eda-bridge-webserver-info");
    });

    // 2. Inject live Node topology, Soft/Locked Focus, and staged annotations into DeepSeek system prompt.
    ctx.inject(["systemPrompt"], (inner) => {
      inner.systemPrompt.section({
        name: "eda-bridge",
        order: inner.systemPrompt.getSectionOrder("MCP_SERVERS"),
        interpolate: false,
        text: () =>
          config.autoInjectContext === false
            ? ""
            : formatTurnContext(latestBatch, latestJobs, latestTopology, latestFocus),
      });
    });
  }

  // 3. Register the 4 vNext tools directly onto DSH ToolRuntime.
  await client.mcpRequest("initialize", { protocolVersion: "2025-11-25" });
  const toolsList = await client.mcpRequest("tools/list", {});
  for (const def of Array.isArray(toolsList.tools) ? toolsList.tools : []) {
    const rawName = String(def.name || "");
    if (!rawName) continue;
    const pubName = toPublicToolName(rawName);
    registeredTools.push(pubName);
    const schema = def.inputSchema || { type: "object", properties: {} };
    const registerOne = () =>
      ctx.tools.register({
        name: pubName,
        description: String(def.description || ""),
        parameters: schema,
        output: {
          schema: {
            type: "object",
            properties: { content: { type: "array", items: {} }, structuredContent: {} },
            required: ["content"],
            additionalProperties: false,
          },
          render(_args, value) {
            const text = Array.isArray(value?.content)
              ? value.content.map((c) => (typeof c?.text === "string" ? c.text : JSON.stringify(c))).join("\n")
              : JSON.stringify(value?.structuredContent ?? value);
            return [{ type: "text", text }];
          },
        },
        async execute(args) {
          const res = await client.mcpRequest("tools/call", { name: rawName, arguments: args ?? {} });
          if (res.isError === true) {
            const errText = Array.isArray(res.content) ? res.content.map((c) => c?.text || "").join("\n") : `Tool ${rawName} failed`;
            throw new Error(errText || `Tool ${rawName} failed`);
          }
          if (rawName === "eda.context" && res.structuredContent?.staged_batch) {
            latestBatch = res.structuredContent.staged_batch;
          }
          if (res.structuredContent?.staging_consumed) {
            latestBatch = await client.fetchStaging().catch(() => null);
          }
          return {
            content: Array.isArray(res.content) ? res.content : [{ type: "text", text: JSON.stringify(res.structuredContent ?? res) }],
            ...(res.structuredContent !== undefined ? { structuredContent: res.structuredContent } : {}),
          };
        },
      });
    if (typeof ctx.effect === "function") ctx.effect(registerOne, `eda-tool:${pubName}`);
    else registerOne();
  }

  latestTopology = await client.fetchTopology(false).catch(() => null);
  latestFocus = latestTopology?.focus ?? null;
  latestBatch = await client.fetchStaging().catch(() => null);
  latestTargets = (await client.fetchTargets().catch(() => ({ targets: [] }))).targets;

  const startSub = () =>
    client.subscribeEvents(
      (ev) => {
        if (ev.event === "snapshot") {
          latestBatch = ev.data.batch ?? latestBatch;
          latestJobs = ev.data.jobs ?? latestJobs;
          latestTopology = ev.data.topology ?? latestTopology;
          latestFocus = ev.data.focus ?? latestTopology?.focus ?? latestFocus;
        } else if (ev.event === "topology.updated") {
          latestTopology = ev.data ?? latestTopology;
          latestFocus = ev.data?.focus ?? latestFocus;
        } else if (ev.event === "focus.updated") {
          latestFocus = ev.data?.focus ?? latestFocus;
          if (latestTopology) latestTopology = { ...latestTopology, focus: latestFocus };
        } else if (ev.event === "targets.updated") {
          latestTargets = ev.data.targets ?? latestTargets;
          if (ev.data.nodes) {
            latestTopology = {
              ...(latestTopology || {}),
              nodes: ev.data.nodes,
              focus: ev.data.focus ?? latestFocus,
            };
          }
        } else if (ev.event === "staging.updated" || ev.event === "staging.dispatched") {
          latestBatch = ev.data.batch ?? latestBatch;
        } else {
          void client.fetchJobs().then((r) => { latestJobs = r.jobs; }).catch(() => {});
        }
      },
      (err) => ctx.logger?.warn?.(`eda-bridge SSE: ${String(err)}`),
    );

  if (typeof ctx.effect === "function") ctx.effect(startSub, "eda-bridge-sse");
  else startSub();
}
