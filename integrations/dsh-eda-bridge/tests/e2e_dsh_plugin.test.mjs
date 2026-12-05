import assert from "node:assert/strict";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import { EdaLocalApiClient } from "../src/client_api.ts";
import { formatTurnContextInjection } from "../src/hooks.ts";
import { formatTurnContext as formatLibTurnContext } from "../lib/index.js";
import { apply } from "../src/index.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PLUGIN_ROOT = path.resolve(__dirname, "..");
const RUNTIME_SRC = path.resolve(PLUGIN_ROOT, "..", "..", "src");

test("dsh-eda-bridge remains a thin frontend shell without EDA or SSH business logic", async () => {
  const srcFiles = [
    "src/types.ts",
    "src/runtime_supervisor.ts",
    "src/client_api.ts",
    "src/hooks.ts",
    "src/index.ts",
    "src/client/ConnectWizard.tsx",
    "src/client/StagingBar.tsx",
    "src/client/PatchCard.tsx",
    "src/client/index.tsx",
  ];
  let total = 0;
  for (const rel of srcFiles) {
    const text = await fs.readFile(path.join(PLUGIN_ROOT, rel), "utf8");
    const nonEmpty = text.split(/\r?\n/).filter((l) => l.trim().length > 0).length;
    total += nonEmpty;
    assert.ok(!text.includes("ssh -o"), `${rel} must not contain raw SSH transport logic`);
  }
  assert.ok(total < 750, `Expected < 750 non-empty thin-shell TS lines, got ${total}`);
});

test("single-entry self-hosted DSH plugin auto-provisions zero-dep eda-server and registers 4 tools", async () => {
  const tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), "dsh-eda-zero-cfg-"));
  const regPath = path.join(tmpDir, "connections.json");
  const statePath = path.join(tmpDir, "vnext-server.json");
  const pythonBin =
    process.env.EDA_TEST_PYTHON || (process.platform === "win32" ? "python" : "python3");
  const extraPyPaths = process.env.EDA_TEST_PYTHONPATH
    ? process.env.EDA_TEST_PYTHONPATH.split(path.delimiter).filter(Boolean)
    : [];

  const disposers = [];
  const emitted = [];
  const sessionEvents = [];
  const beforeTurnListeners = [];
  const registeredTools = new Map();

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
    tools: {
      register(toolDef) {
        registeredTools.set(toolDef.name, toolDef);
        return () => registeredTools.delete(toolDef.name);
      },
    },
    sessions: {
      active: () => ({
        appendEvent: (ev) => {
          sessionEvents.push(ev);
        },
      }),
    },
  };

  let serverUrl = null;
  try {
    // 1. Start DSH plugin with NO pre-running Runtime, NO fixed port, NO token, NO connections.json!
    const service = await apply(ctx, {
      serverStatePath: statePath,
      registryPath: regPath,
      runtimeHome: tmpDir,
      pythonBin,
      pythonPath: [RUNTIME_SRC, ...extraPyPaths].join(path.delimiter),
      syncInterval: 0,
    });

    assert.ok(service.serverInfo?.api_url);
    assert.ok(service.serverInfo?.port > 0);
    assert.ok(service.client instanceof EdaLocalApiClient);
    serverUrl = service.serverInfo.api_url;

    // 2. All 5 vNext tools registered directly onto DSH ctx.tools (DeepSeek [A-Za-z0-9_-] naming!)
    assert.deepEqual(
      [...registeredTools.keys()].sort(),
      ["eda_context", "eda_docs", "eda_inspect", "eda_job", "eda_run"],
    );
    assert.deepEqual(service.getTargets(), []);

    // Offline tool check (empty topology is valid and responsive)
    const emptyCtxRes = await registeredTools.get("eda_context").execute({});
    assert.equal(emptyCtxRes.structuredContent.status, "ok");

    // 3. Optional live SSH auto-provisioning verification when EDA_LIVE_SSH_HOST is provided
    const liveSshHost = process.env.EDA_LIVE_SSH_HOST || "";
    const targetConnId = liveSshHost ? "dsh-e2e-ads" : "demo-ads";
    if (liveSshHost) {
      const prov = await service.client.connectTarget({
        kind: "ssh",
        host: liveSshHost,
        remote_dir: process.env.EDA_LIVE_REMOTE_DIR || "/tmp/eda-vnext-auto-provisioned",
        connection_prefix: "dsh-e2e",
        verify: true,
      });
      assert.equal(prov.status, "connected");
      assert.ok(Array.isArray(prov.registered) && prov.registered.length >= 2);
      assert.ok(
        prov.verification.every((v) => v.reachable === true),
        `Expected all auto-provisioned targets reachable: ${JSON.stringify(prov.verification)}`,
      );

      for (let i = 0; i < 30 && service.getTargets().length < 2; i++) {
        await new Promise((r) => setTimeout(r, 50));
      }
      assert.ok(service.getTargets().some((t) => t.connection_id === "dsh-e2e-ads"));
      assert.ok(service.getTargets().some((t) => t.connection_id === "dsh-e2e-ansysem"));

      const adsCtxRes = await registeredTools.get("eda_context").execute({
        eda: "ads",
        connection: "dsh-e2e-ads",
      });
      assert.equal(adsCtxRes.structuredContent.connections[0].reachable, true);

      const ansysCtxRes = await registeredTools.get("eda_context").execute({
        eda: "ansysem",
        connection: "dsh-e2e-ansysem",
      });
      assert.equal(ansysCtxRes.structuredContent.connections[0].reachable, true);

      const adsDocsRes = await registeredTools.get("eda_docs").execute({
        eda: "ads",
        connection: "dsh-e2e-ads",
        query: "Transaction",
        limit: 2,
      });
      const adsDocs = adsDocsRes.structuredContent;
      assert.equal(adsDocs.status, "ok");
      assert.ok(adsDocs.hits.length > 0);
      assert.ok(adsDocs.symbols.length > 0);
    }

    // 4. Verify multi-group S1/S2 staging + dispatch + Turn-pre context injection
    const postGroup = async (body) => {
      const resp = await fetch(`${service.serverInfo.api_url}/v1/staging/groups`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${service.serverInfo.token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify(body),
      });
      assert.equal(resp.status, 200);
      return resp.json();
    };
    await postGroup({
      eda: "ads",
      connection_id: targetConnId,
      workspace: "/tmp/demo-eda/sample_tx_wrk",
      cellview: "tx_lib:tx_cell:schematic",
      selection: [{ id: "R1", type: "Instance", layer: "cond", net: "N1" }],
      note: "调整 R1 阻值",
    });
    await postGroup({
      eda: "ads",
      connection_id: targetConnId,
      workspace: "/tmp/demo-eda/sample_tx_wrk",
      cellview: "tx_lib:tx_cell:schematic",
      selection: [{ id: "R2", type: "Instance", layer: "cond", net: "N2" }],
      note: "保持匹配拓扑",
    });

    const disp = await service.client.dispatchBatch("仅做参数微调，不隐式保存");
    assert.equal(disp.batch.state, "dispatched");
    for (let i = 0; i < 30 && !emitted.some((e) => e.event === "eda/staging-dispatched"); i++) {
      await new Promise((r) => setTimeout(r, 50));
    }
    assert.ok(emitted.some((e) => e.event === "eda/staging-dispatched"));
    assert.ok(sessionEvents.some((e) => e.type === "eda.staging.dispatched"));

    const turnCtx = { systemHints: [] };
    for (const fn of beforeTurnListeners) fn(turnCtx);
    assert.equal(turnCtx.systemHints.length, 1);
    assert.match(turnCtx.systemHints[0], /#1/);
    assert.match(turnCtx.systemHints[0], /#2/);
    assert.ok(formatTurnContextInjection(null, []) === null);

    // Failed/cancelled live_patch jobs must NOT stay stuck in context injection or UI bars
    const failedJob = {
      job_id: "vj_failed_1",
      eda: "ads",
      mode: "live_patch",
      state: "failed",
      accepted: false,
      rolled_back: false,
      rollback_mode: "none",
      summary: "stale failed patch",
    };
    const passedJob = { ...failedJob, job_id: "vj_passed_1", state: "passed", summary: "passed live patch" };
    assert.equal(formatTurnContextInjection(null, [failedJob]), null);
    const libCtx = formatLibTurnContext(null, [failedJob, passedJob], {
      nodes: [{ node_id: "remote-eda", kind: "ssh", host: "remote-eda", installs: [] }],
      focus: { mode: "auto", edit_policy: "in_place" },
    }, null);
    assert.ok(!libCtx.includes("vj_failed_1"));
    assert.ok(libCtx.includes("vj_passed_1"));
    assert.match(libCtx, /edit_policy=in_place/);
  } finally {
    for (const d of disposers) d();
    assert.equal(registeredTools.size, 0);
    // Verify self-hosted eda-runtime terminated cleanly
    if (serverUrl) {
      await new Promise((r) => setTimeout(r, 300));
      const alive = await fetch(`${serverUrl}/v1/health`).then((r) => r.ok).catch(() => false);
      assert.equal(alive, false, "Expected self-hosted eda-runtime to stop on plugin dispose");
    }
    await fs.rm(tmpDir, { recursive: true, force: true }).catch(() => {});
  }
});
