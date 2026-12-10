import { randomUUID } from "node:crypto";
import { spawn } from "node:child_process";
import fs from "node:fs";
import fsp from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const name = "eda-bridge";
export const inject = ["tools"];
export const DEFAULT_VERSION = "0.6.0a1";

export const VNEXT_TOOLS = Object.freeze({
  "eda.context": "eda_context",
  "eda.docs": "eda_docs",
  "eda.inspect": "eda_inspect",
  "eda.run": "eda_run",
  "eda.job": "eda_job",
});

export const EDA_SYSTEM_HINT = [
  "EDA context links formatted as [label](eda://c/<id>), [label](eda://live/<conn>), or [label](mcp-resource://eda-bridge-runtime/eda%3A%2F%2F...) in user messages resolve via eda_context(action=\"resolve\", refs=[...]).",
  "Use eda_context, eda_docs, eda_inspect, eda_run, and eda_job directly for EDA inspection, docs lookup, and execution.",
].join("\n");

const REPO_SRC = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..", "..", "src");
const TOOL_OUTPUT_SCHEMA = {
  type: "object",
  properties: { content: { type: "array", items: {} }, structuredContent: {} },
  required: ["content"],
  additionalProperties: false,
};

export function toPublicToolName(rawName) {
  const key = String(rawName || "");
  return VNEXT_TOOLS[key] || key.replace(/[^A-Za-z0-9_-]/g, "_").slice(0, 64);
}

function normalizeServerInfo(raw, fallbackVersion = DEFAULT_VERSION) {
  const base = raw && typeof raw === "object" ? String(raw.url || raw.api_url || "").replace(/\/+$/, "") : "";
  if (!base) return null;
  return { ...raw, url: base, api_url: base, token: String(raw.token || ""), version: String(raw.version || fallbackVersion) };
}

async function probeHealth(baseUrl) {
  try {
    const res = await fetch(`${baseUrl}/v1/health`);
    return res.ok ? await res.json().catch(() => ({ ok: true })) : null;
  } catch {
    return null;
  }
}

export async function discoverLocalServer(statePath, runtimeHome) {
  try {
    const home = runtimeHome || process.env.EDA_RUNTIME_HOME || path.join(os.homedir(), ".eda-bridge-runtime");
    const raw = JSON.parse(await fsp.readFile(statePath || path.join(home, "vnext-server.json"), "utf8"));
    const info = normalizeServerInfo(raw);
    if (!info || !info.token) return null;
    const health = await probeHealth(info.url);
    return health ? normalizeServerInfo({ ...info, version: raw.version || health.version }) : null;
  } catch {
    return null;
  }
}

function resolvePythonBin(config) {
  const execDir = path.dirname(process.execPath);
  const py = process.platform === "win32" ? "python.exe" : "bin/python3";
  const bundled = [
    path.join(execDir, "..", "python", py),
    path.join(execDir, "..", "..", "dependencies", "python", py),
    path.join(execDir, "resources", "runtime", "primary-runtime", "dependencies", "python", py),
  ].filter((p) => fs.existsSync(p));
  return [config.pythonBin, process.env.EDA_RUNTIME_PYTHON, ...bundled, process.env.PYTHON, process.platform === "win32" ? "python" : "python3", "python"].find((v) => Boolean(v && String(v).trim())) || "python";
}

function spawnRuntime(cmd, args, env, timeoutMs) {
  const child = spawn(cmd, args, { env, stdio: ["ignore", "pipe", "pipe"] });
  return new Promise((resolve, reject) => {
    let stdout = "", stderr = "";
    const timer = setTimeout(() => { child.kill(); reject(new Error(`eda-runtime timed out: ${stderr.trim()}`)); }, timeoutMs);
    const fail = (err) => { clearTimeout(timer); reject(err); };
    child.stderr?.on("data", (c) => { stderr += c.toString("utf8"); });
    child.stdout?.on("data", (c) => {
      stdout += c.toString("utf8");
      const nl = stdout.indexOf("\n");
      if (nl < 0) return;
      clearTimeout(timer);
      try {
        const info = normalizeServerInfo(JSON.parse(stdout.slice(0, nl)));
        if (!info) throw new Error("eda-runtime returned invalid server info");
        resolve({ info, process: child, stop: () => { if (!child.killed) child.kill(); } });
      } catch (err) {
        child.kill();
        reject(err);
      }
    });
    child.on("error", fail);
    child.on("exit", (code) => fail(new Error(`eda-runtime exited (${code}): ${stderr.trim()}`)));
  });
}

async function startManagedRuntime(config = {}, timeoutMs = 15000) {
  const env = { ...process.env };
  const hasRepoPkg = fs.existsSync(path.join(REPO_SRC, "eda_bridge_runtime"));
  const pyPath = config.pythonPath || (hasRepoPkg ? [REPO_SRC, process.env.PYTHONPATH].filter(Boolean).join(path.delimiter) : process.env.PYTHONPATH);
  if (pyPath) env.PYTHONPATH = pyPath;
  if (config.runtimeHome) env.EDA_RUNTIME_HOME = config.runtimeHome;

  const serveArgs = ["serve", "--port", "0", ...(config.registryPath ? ["--registry", config.registryPath] : [])];
  const explicitBin = config.runtimeBin || process.env.EDA_RUNTIME_BIN;
  if (explicitBin) return spawnRuntime(explicitBin, serveArgs, env, timeoutMs);
  if (config.pythonBin || process.env.EDA_RUNTIME_PYTHON || config.pythonPath || hasRepoPkg) {
    return spawnRuntime(resolvePythonBin(config), ["-m", "eda_bridge_runtime.cli", ...serveArgs], env, timeoutMs);
  }
  try {
    return await spawnRuntime("eda-runtime", serveArgs, env, timeoutMs);
  } catch (err) {
    if (err?.code === "ENOENT") return spawnRuntime(resolvePythonBin(config), ["-m", "eda_bridge_runtime.cli", ...serveArgs], env, timeoutMs);
    throw err;
  }
}

export function createMcpClient(getInfo, refreshInfo) {
  let sessionId = null, rpcId = 1;
  const post = async (method, params = {}) => {
    const info = getInfo();
    const base = String(info?.url || info?.api_url || "").replace(/\/+$/, "");
    if (!base) throw new Error("EDA Runtime is not connected");
    const headers = { "Content-Type": "application/json", ...(info?.token ? { Authorization: `Bearer ${info.token}` } : {}), ...(sessionId ? { "Mcp-Session-Id": sessionId } : {}) };
    const resp = await fetch(`${base}/mcp`, { method: "POST", headers, body: JSON.stringify({ jsonrpc: "2.0", id: rpcId++, method, params }) });
    const sid = resp.headers.get("mcp-session-id");
    if (sid) sessionId = sid;
    return { resp, payload: await resp.json().catch(() => ({})) };
  };

  return {
    async request(method, params = {}, retried = false) {
      // Allocate once before dispatch: recovery retries retain this exact key.
      if (method === "tools/call" && ["eda.run", "eda_run"].includes(params.name) && params.arguments?.idempotency_key == null) {
        params = { ...params, arguments: { ...params.arguments, idempotency_key: `dsh_${randomUUID()}` } };
      }
      try {
        const { resp, payload } = await post(method, params);
        const msg = String(payload?.error?.message || "");
        if (!retried && (resp.status === 401 || resp.status === 404 || /session|unauthorized/i.test(msg))) {
          sessionId = null;
          if (resp.status === 401 && refreshInfo) await refreshInfo();
          if (method !== "initialize") await post("initialize", { protocolVersion: "2025-11-25" });
          return this.request(method, params, true);
        }
        if (!resp.ok || payload?.error) throw new Error(msg || `MCP HTTP ${resp.status}`);
        return payload.result ?? {};
      } catch (err) {
        if (!retried && refreshInfo && (await refreshInfo())) {
          sessionId = null;
          if (method !== "initialize") await post("initialize", { protocolVersion: "2025-11-25" }).catch(() => {});
          return this.request(method, params, true);
        }
        throw err;
      }
    },
  };
}

function renderToolOutput(_args, value) {
  const text = Array.isArray(value?.content)
    ? value.content.map((c) => (typeof c?.text === "string" ? c.text : JSON.stringify(c))).join("\n")
    : JSON.stringify(value?.structuredContent ?? value);
  return [{ type: "text", text }];
}

export async function apply(ctx, config = {}) {
  let managed = null, serverInfo = null, respawnInFlight = null, lastRespawnFailAt = 0;
  const staticUrl = String(config.url || config.apiUrl || "").replace(/\/+$/, "");
  const respawnCooldownMs = Number(config.respawnCooldownMs ?? 1500);

  const probeEndpoint = async () => {
    if (!staticUrl) return discoverLocalServer(config.serverStatePath, config.runtimeHome);
    const health = await probeHealth(staticUrl);
    return health ? normalizeServerInfo({ url: staticUrl, api_url: staticUrl, token: config.token || "", version: config.version || health.version }) : null;
  };
  const spawnManaged = async () => {
    managed?.stop?.();
    const next = await startManagedRuntime(config);
    next.process?.once?.("exit", () => { if (managed?.process === next.process) { managed = null; serverInfo = null; } });
    managed = next;
    serverInfo = next.info;
    return serverInfo;
  };
  const refreshServerInfo = async () => {
    const fresh = await probeEndpoint();
    if (fresh) {
      const changed = fresh.url !== serverInfo?.url || fresh.token !== serverInfo?.token;
      serverInfo = fresh;
      return changed;
    }
    if (serverInfo && (await probeHealth(serverInfo.url))) return false;
    serverInfo = null;
    if (staticUrl || config.autoStartRuntime === false || Date.now() - lastRespawnFailAt < respawnCooldownMs) return false;
    if (!respawnInFlight) {
      respawnInFlight = spawnManaged()
        .then((info) => { ctx.logger?.info?.(`eda-bridge: recovered eda-runtime on ${info.url}`); return true; })
        .catch((err) => { lastRespawnFailAt = Date.now(); ctx.logger?.warn?.(`eda-bridge: respawn failed: ${err?.message || err}`); return false; })
        .finally(() => { respawnInFlight = null; });
    }
    return respawnInFlight;
  };

  serverInfo = await probeEndpoint();
  if (!serverInfo && !staticUrl && config.autoStartRuntime !== false) {
    await spawnManaged();
    ctx.logger?.info?.(`eda-bridge: self-hosted eda-runtime listening on ${serverInfo.url}`);
  }
  if (!staticUrl && config.autoStartRuntime !== false && typeof ctx.effect === "function") {
    ctx.effect(() => () => { managed?.stop?.(); managed = null; }, "eda-runtime-supervisor");
  }

  if (typeof ctx.inject === "function") {
    ctx.inject(["webServer"], (inner) => {
      const dispose = inner.webServer.register({
        kind: "exact",
        path: "/api/eda-bridge/info",
        async handler(_req, res) {
          await refreshServerInfo().catch(() => null);
          const body = serverInfo
            ? { url: serverInfo.url, api_url: serverInfo.api_url, token: serverInfo.token, version: serverInfo.version }
            : { url: null, api_url: null, token: "", version: DEFAULT_VERSION };
          res.writeHead(200, { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" });
          res.end(JSON.stringify(body));
        },
      });
      if (typeof dispose === "function" && typeof inner.effect === "function") inner.effect(() => () => dispose(), "eda-bridge-webserver-info");
    });
  }

  if (!serverInfo) return;

  const client = createMcpClient(() => serverInfo, refreshServerInfo);
  await client.request("initialize", { protocolVersion: "2025-11-25" });
  const toolsList = await client.request("tools/list", {});

  for (const def of Array.isArray(toolsList.tools) ? toolsList.tools : []) {
    const rawName = String(def?.name || "");
    if (!Object.hasOwn(VNEXT_TOOLS, rawName)) continue;
    const pubName = VNEXT_TOOLS[rawName];
    const registerOne = () => {
      const dispose = ctx.tools.register({
        name: pubName,
        description: String(def.description || ""),
        parameters: def.inputSchema || { type: "object", properties: {} },
        output: { schema: TOOL_OUTPUT_SCHEMA, render: renderToolOutput },
        async execute(args) {
          const res = await client.request("tools/call", { name: rawName, arguments: args ?? {} });
          if (res.isError === true) {
            const errText = Array.isArray(res.content) ? res.content.map((c) => c?.text || "").join("\n") : "";
            throw new Error(errText || `Tool ${rawName} failed`);
          }
          return {
            content: Array.isArray(res.content) ? res.content : [{ type: "text", text: JSON.stringify(res.structuredContent ?? res) }],
            ...(res.structuredContent !== undefined ? { structuredContent: res.structuredContent } : {}),
          };
        },
      });
      return typeof dispose === "function" ? dispose : undefined;
    };
    if (typeof ctx.effect === "function") ctx.effect(registerOne, `eda-tool:${pubName}`);
    else registerOne();
  }

  if (typeof ctx.inject === "function") {
    ctx.inject(["systemPrompt"], (inner) => {
      inner.systemPrompt.section({
        name: "eda-bridge",
        order: inner.systemPrompt.getSectionOrder("MCP_SERVERS"),
        interpolate: false,
        text: () => (config.autoInjectContext === false || !serverInfo ? "" : EDA_SYSTEM_HINT),
      });
    });
  }
}
