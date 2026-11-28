import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import { EdaLocalApiClient } from "../src/client_api.ts";
import { formatTurnContextInjection } from "../src/hooks.ts";
import { apply } from "../src/index.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PLUGIN_ROOT = path.resolve(__dirname, "..");
const RUNTIME_SRC = path.resolve(PLUGIN_ROOT, "..", "..", "src");

async function startRuntimeServer(tmpDir, { useRemoteEdaServer = false } = {}) {
  const regPath = path.join(tmpDir, "connections.json");
  const statePath = path.join(tmpDir, "vnext-server.json");
  const connections = useRemoteEdaServer
    ? [
        {
          connection_id: "ads-vnext-d4",
          eda: "keysight-ads",
          kind: "ssh",
          host: "eda-server",
          ssh_options: [],
          timeout_seconds: 180.0,
          origin_id: null,
          command: [
            "/usr/bin/env",
            "DISPLAY=:4.0",
            "ADS_AGENT_SLOT=vnext_d4",
            "LD_LIBRARY_PATH=/home/pfli/eda/cadence/IC25.1/tools.lnx86/TPtools/gcclib-12.4.0/lib64",
            "/home/pfli/eda/bridge-runtime/versions/vnext-dev/bin/python",
            "-m",
            "ads_agent_bridge",
            "runtime",
            "serve",
          ],
        },
      ]
    : [];
  await fs.writeFile(
    regPath,
    JSON.stringify({ schema_version: 1, connections }, null, 2),
    "utf8",
  );

  const pythonBin =
    process.env.EDA_TEST_PYTHON ||
    "F:\\pfli\\Tools\\eda-bridge-runtime\\versions\\0.2.0a1-local-20261023\\Scripts\\python.exe";
  const child = spawn(
    pythonBin,
    [
      "-m",
      "eda_bridge_runtime.cli",
      "serve",
      "--registry",
      regPath,
      "--port",
      "0",
      "--sync-interval",
      "0",
    ],
    {
      env: {
        ...process.env,
        PYTHONPATH: RUNTIME_SRC,
        EDA_RUNTIME_HOME: tmpDir,
      },
      stdio: ["ignore", "pipe", "pipe"],
    },
  );

  const info = await new Promise((resolve, reject) => {
    let buf = "";
    const timer = setTimeout(() => reject(new Error("Runtime server start timed out")), 10000);
    child.stdout.on("data", (chunk) => {
      buf += chunk.toString("utf8");
      const nl = buf.indexOf("\n");
      if (nl >= 0) {
        clearTimeout(timer);
        try {
          resolve(JSON.parse(buf.slice(0, nl)));
        } catch (err) {
          reject(err);
        }
      }
    });
    child.on("exit", (code) => {
      clearTimeout(timer);
      reject(new Error(`Runtime exited early with code ${code}`));
    });
  });

  return {
    info,
    statePath,
    stop: () => {
      child.kill();
    },
  };
}

test("dsh-eda-bridge core TS stays strictly under 500 lines", async () => {
  const srcFiles = [
    "src/types.ts",
    "src/client_api.ts",
    "src/hooks.ts",
    "src/index.ts",
    "src/client/StagingBar.tsx",
    "src/client/PatchCard.tsx",
    "src/client/index.tsx",
  ];
  let total = 0;
  for (const rel of srcFiles) {
    const text = await fs.readFile(path.join(PLUGIN_ROOT, rel), "utf8");
    const nonEmpty = text.split(/\r?\n/).filter((l) => l.trim().length > 0).length;
    total += nonEmpty;
  }
  assert.ok(total < 500, `Expected < 500 non-empty core TS lines, got ${total}`);
});

test("dsh-eda-bridge end-to-end SSE, Turn hook, dsh-session, and remote eda-server MCP", async () => {
  const tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), "dsh-eda-e2e-"));
  const srv = await startRuntimeServer(tmpDir, { useRemoteEdaServer: true });
  const disposers = [];
  const emitted = [];
  const sessionEvents = [];
  const beforeTurnListeners = [];

  const ctx = {
    effect(fn) {
      const dispose = fn();
      if (typeof dispose === "function") disposers.push(dispose);
    },
    on(event, fn) {
      if (event === "agent/before-turn") beforeTurnListeners.push(fn);
      return () => {};
    },
    emit(event, data) {
      emitted.push({ event, data });
    },
    sessions: {
      active: () => ({
        appendEvent: (ev) => {
          sessionEvents.push(ev);
        },
      }),
    },
  };

  try {
    const service = await apply(ctx, { serverStatePath: srv.statePath });
    assert.ok(service.client instanceof EdaLocalApiClient);

    // Stage Group A & B via HTTP (simulating ADS popover push)
    const postGroup = async (body) => {
      const resp = await fetch(`${srv.info.api_url}/v1/staging/groups`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${srv.info.token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify(body),
      });
      assert.equal(resp.status, 200);
      return resp.json();
    };

    await postGroup({
      eda: "ads",
      connection_id: "ads-vnext-d4",
      workspace: "/home/pfli/eda/vnext-sandbox/ws_tx_verify_wrk",
      cellview: "tx_lib:tx_cell:schematic",
      selection: [{ id: "R1", type: "Instance", layer: "cond", net: "N1" }],
      note: "调整 R1 阻值",
    });
    await postGroup({
      eda: "ads",
      connection_id: "ads-vnext-d4",
      workspace: "/home/pfli/eda/vnext-sandbox/ws_tx_verify_wrk",
      cellview: "tx_lib:tx_cell:schematic",
      selection: [{ id: "R2", type: "Instance", layer: "cond", net: "N2" }],
      note: "保持匹配拓扑",
    });

    // Dispatch from DSH StagingBar client API
    const disp = await service.client.dispatchBatch("仅做参数微调，不隐式保存");
    assert.equal(disp.batch.state, "dispatched");
    assert.equal(disp.batch.groups.length, 2);

    // Wait briefly for SSE delivery into Cordis plugin
    for (let i = 0; i < 30 && emitted.length === 0; i++) {
      await new Promise((r) => setTimeout(r, 50));
    }
    assert.ok(emitted.some((e) => e.event === "eda/staging-dispatched"));
    assert.ok(sessionEvents.some((e) => e.type === "eda.staging.dispatched"));

    // Verify Turn-pre context injection hook produces compact A/B summary
    const turnCtx = { systemHints: [] };
    for (const fn of beforeTurnListeners) fn(turnCtx);
    assert.equal(turnCtx.systemHints.length, 1);
    assert.match(turnCtx.systemHints[0], /A组/);
    assert.match(turnCtx.systemHints[0], /B组/);
    assert.match(turnCtx.systemHints[0], /仅做参数微调/);
    assert.ok(formatTurnContextInjection(null, []) === null);

    // Call real Streamable HTTP MCP against remote Linux eda-server (ads-vnext-d4)
    const mcpCall = async (id, method, params, sessionId) => {
      const headers = {
        Authorization: `Bearer ${srv.info.token}`,
        "Content-Type": "application/json",
      };
      if (sessionId) headers["Mcp-Session-Id"] = sessionId;
      const resp = await fetch(srv.info.mcp_url, {
        method: "POST",
        headers,
        body: JSON.stringify({ jsonrpc: "2.0", id, method, params }),
      });
      assert.equal(resp.status, 200);
      return {
        sessionId: resp.headers.get("mcp-session-id"),
        body: await resp.json(),
      };
    };

    const init = await mcpCall(1, "initialize", { protocolVersion: "2025-11-25" });
    assert.ok(init.sessionId);

    const ctxRes = await mcpCall(
      2,
      "tools/call",
      { name: "eda.context", arguments: { eda: "ads", connection: "ads-vnext-d4" } },
      init.sessionId,
    );
    const structured = ctxRes.body.result.structuredContent;
    assert.equal(structured.connections[0].reachable, true);
    assert.equal(structured.connections[0].version, "ADS 2026 Update 2.1");
    assert.equal(structured.staged_batch.groups.length, 2);

    const docsRes = await mcpCall(
      3,
      "tools/call",
      { name: "eda.docs", arguments: { eda: "ads", query: "Transaction", limit: 2 } },
      init.sessionId,
    );
    const docsData = docsRes.body.result.structuredContent;
    assert.equal(docsData.status, "ok");
    assert.ok(docsData.hits.length > 0);
    assert.ok(docsData.symbols.length > 0);
  } finally {
    for (const d of disposers) d();
    srv.stop();
    await fs.rm(tmpDir, { recursive: true, force: true }).catch(() => {});
  }
});
