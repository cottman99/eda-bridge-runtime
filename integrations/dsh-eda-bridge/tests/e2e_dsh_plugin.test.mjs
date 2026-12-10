import assert from "node:assert/strict";
import fs from "node:fs/promises";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import {
  DEFAULT_VERSION,
  EDA_SYSTEM_HINT,
  VNEXT_TOOLS,
  apply as applyServerPlugin,
  discoverLocalServer,
  inject as serverInject,
  name as serverPluginName,
  toPublicToolName,
} from "../lib/index.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PLUGIN_ROOT = path.resolve(__dirname, "..");
const GOLDEN_PATH = path.resolve(PLUGIN_ROOT, "..", "..", "docs", "contracts", "golden_v2_fixtures.json");

async function loadClientModule({ fetchImpl, reactImpl, windowExtra } = {}) {
  const code = await fs.readFile(path.join(PLUGIN_ROOT, "lib", "client.js"), "utf8");
  let loadedDef = null;
  const listeners = new Map();
  const openedUrls = [];
  const headChildren = [];
  const styleById = new Map();

  const mockReact = reactImpl || {
    createElement(type, props, ...children) {
      return { type, props: props || {}, children };
    },
    useEffect() {},
    useRef(init) {
      return { current: init };
    },
    useState(init) {
      return [init, () => {}];
    },
  };

  const mockWindow = {
    __ModuleLoader__: {
      load(def) {
        loadedDef = def;
      },
    },
    addEventListener(ev, fn) {
      if (!listeners.has(ev)) listeners.set(ev, new Set());
      listeners.get(ev).add(fn);
    },
    removeEventListener(ev, fn) {
      listeners.get(ev)?.delete(fn);
    },
    open(url, target, features) {
      openedUrls.push({ url, target, features });
    },
    ...(windowExtra || {}),
  };

  const mockDocument = {
    getElementById(id) {
      return styleById.get(id) || null;
    },
    createElement(tag) {
      return { tag, id: "", textContent: "" };
    },
    head: {
      appendChild(el) {
        headChildren.push(el);
        if (el.id) styleById.set(el.id, el);
      },
    },
  };

  const mockFetch = fetchImpl || (async () => ({ ok: false, status: 503, json: async () => ({}) }));
  const runner = new Function("window", "document", "fetch", "setInterval", "clearInterval", code);
  runner(mockWindow, mockDocument, mockFetch, () => 1, () => {});

  assert.ok(loadedDef, "Expected lib/client.js to call window.__ModuleLoader__.load()");
  assert.equal(loadedDef.id, "@eda-bridge-runtime/dsh-eda-bridge");

  const exportsObj = loadedDef.factory((modId) => {
    if (modId === "react") return mockReact;
    throw new Error(`Unexpected require(${modId})`);
  });

  return { exportsObj, listeners, openedUrls, headChildren };
}

function createMockClientCtx() {
  const userTextRules = [];
  const slots = new Map();
  const triggerSources = [];
  const disposers = [];
  const insertedRefs = [];
  const ctx = {
    effect(fn) {
      const dispose = fn();
      if (typeof dispose === "function") disposers.push(dispose);
    },
    uiConversation: {
      userText: {
        register(rule) {
          userTextRules.push(rule);
          return () => {};
        },
      },
    },
    slots: {
      inject(_slotName, fn) {
        fn();
      },
      register(meta, component) {
        slots.set(meta.name, { meta, component });
        return () => slots.delete(meta.name);
      },
    },
    inputTriggers: {
      registerSource(src) {
        triggerSources.push(src);
        return () => {};
      },
    },
    sessions: {
      binding(sessionId) {
        return { ctx: { sessionId } };
      },
    },
    conversation: {
      input: {
        for(sessionCtx) {
          return {
            insertReference(refObj, range) {
              insertedRefs.push({ sessionCtx, refObj, range });
            },
          };
        },
      },
    },
  };
  return { ctx, userTextRules, slots, triggerSources, disposers, insertedRefs };
}

async function startMockRuntimeServer({ token = "test-tok-v2", version = "0.5.0a1" } = {}) {
  const calls = [];
  let sessionCounter = 1;
  let activeSession = null;
  let failNextCall = false;

  const toolDefs = [
    { name: "eda.context", description: "Resolve eda://c/<id> contexts", inputSchema: { type: "object", properties: { action: { type: "string" }, refs: { type: "array" } } } },
    { name: "eda.docs", description: "Search EDA docs", inputSchema: { type: "object", properties: { query: { type: "string" } } } },
    { name: "eda.inspect", description: "Inspect live EDA target", inputSchema: { type: "object", properties: { code: { type: "string" } }, required: ["code"] } },
    { name: "eda.run", description: "Run live_patch or copy_solve", inputSchema: { type: "object", properties: { mode: { type: "string" }, code: { type: "string" } }, required: ["mode", "code"] } },
    { name: "eda.job", description: "Manage EDA jobs", inputSchema: { type: "object", properties: { action: { type: "string" } }, required: ["action"] } },
    { name: "eda.legacy_ignored", description: "Must be filtered out", inputSchema: { type: "object", properties: {} } },
  ];

  const server = http.createServer((req, res) => {
    if (req.method === "GET" && req.url === "/v1/health") {
      res.writeHead(200, { "Content-Type": "application/json" });
      res.end(JSON.stringify({ ok: true, version }));
      return;
    }
    if (req.method === "POST" && req.url === "/mcp") {
      if (token && req.headers.authorization !== `Bearer ${token}`) {
        res.writeHead(401, { "Content-Type": "application/json" });
        res.end(JSON.stringify({ error: { message: "unauthorized" } }));
        return;
      }
      let raw = "";
      req.on("data", (c) => { raw += c.toString("utf8"); });
      req.on("end", () => {
        const body = JSON.parse(raw || "{}");
        calls.push({ method: body.method, params: body.params, sessionId: req.headers["mcp-session-id"] || null });
        if (body.method === "initialize") {
          activeSession = `sess-${sessionCounter++}`;
          res.writeHead(200, { "Content-Type": "application/json", "Mcp-Session-Id": activeSession });
          res.end(JSON.stringify({ jsonrpc: "2.0", id: body.id, result: { protocolVersion: "2025-11-25", serverInfo: { name: "eda-bridge-runtime", version } } }));
          return;
        }
        if (body.method === "tools/list") {
          res.writeHead(200, { "Content-Type": "application/json", ...(activeSession ? { "Mcp-Session-Id": activeSession } : {}) });
          res.end(JSON.stringify({ jsonrpc: "2.0", id: body.id, result: { tools: toolDefs } }));
          return;
        }
        if (body.method === "tools/call") {
          if (failNextCall) {
            failNextCall = false;
            res.writeHead(200, { "Content-Type": "application/json" });
            res.end(JSON.stringify({ jsonrpc: "2.0", id: body.id, result: { isError: true, content: [{ type: "text", text: "mock tool failure" }] } }));
            return;
          }
          res.writeHead(200, { "Content-Type": "application/json" });
          res.end(JSON.stringify({
            jsonrpc: "2.0",
            id: body.id,
            result: {
              content: [{ type: "text", text: `ok:${body.params.name}` }],
              structuredContent: { tool: body.params.name, args: body.params.arguments },
            },
          }));
          return;
        }
        res.writeHead(400, { "Content-Type": "application/json" });
        res.end(JSON.stringify({ jsonrpc: "2.0", id: body.id, error: { code: -32601, message: "method not found" } }));
      });
      return;
    }
    res.writeHead(404);
    res.end();
  });

  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const { port } = server.address();
  return {
    url: `http://127.0.0.1:${port}`,
    token,
    calls,
    setFailNextCall(v) { failNextCall = v; },
    close: () => new Promise((resolve) => server.close(resolve)),
  };
}

test("findNextUnchippedEdaLink handles single, multi-link sequential, already-chipped, claimed /cmd, quotes, and remote @host", async () => {
  const { exportsObj } = await loadClientModule();
  const { findNextUnchippedEdaLink } = exportsObj;
  assert.deepEqual(exportsObj.inject, ["slots", "uiConversation", "inputTriggers", "conversation", "sessions"]);

  // 1. Single local link
  const singleLink = "[ADS · LNA_Stage1 · R1,C2](eda://c/7f3a9c)";
  const singleDraft = `Inspect ${singleLink} now`;
  const hit1 = findNextUnchippedEdaLink({ phase: "plain", draft: singleDraft, occurrences: [], draftRev: 1 });
  assert.deepEqual(hit1, {
    label: "ADS · LNA_Stage1 · R1,C2",
    uri: "eda://c/7f3a9c",
    id: "7f3a9c",
    full: singleLink,
    detectStart: 8,
    detectEnd: 8 + singleLink.length,
    draftRev: 1,
  });

  // 2. Multi-link sequential promotion
  const linkA = "[ADS · LNA_Stage1 · R1,C2](eda://c/7f3a9c)";
  const linkB = "[HFSS@lab-gpu · PatchAnt · Excitations](eda://c/9b4e10)";
  const multiDraft = `Compare ${linkA} and ${linkB}`;
  const occA = { offset: 8, length: linkA.length };
  const occB = { offset: 8 + linkA.length + 5, length: linkB.length };

  const seq1 = findNextUnchippedEdaLink({ phase: "plain", draft: multiDraft, occurrences: [], draftRev: 10 });
  assert.equal(seq1.id, "7f3a9c");
  assert.equal(seq1.detectStart, 8);
  assert.equal(seq1.detectEnd, 8 + linkA.length);

  // After linkA becomes a 1-char Lexical ReferenceChipNode, linkB shifts by (linkA.length - 1).
  const seq2 = findNextUnchippedEdaLink({ phase: "plain", draft: multiDraft, occurrences: [occA], draftRev: 11 });
  assert.equal(seq2.id, "9b4e10");
  assert.equal(seq2.label, "HFSS@lab-gpu · PatchAnt · Excitations");
  assert.equal(seq2.detectStart, 8 + 1 + 5);
  assert.equal(seq2.detectEnd, 8 + 1 + 5 + linkB.length);

  // 3. Already-chipped skip
  assert.equal(
    findNextUnchippedEdaLink({ phase: "plain", draft: multiDraft, occurrences: [occA, occB], draftRev: 12 }),
    null,
  );

  // 4. Claimed /command offset shift
  const cmdDraft = `/review ${linkA}`;
  const cmdHit = findNextUnchippedEdaLink({
    phase: "claimed",
    claim: { token: "/review " },
    draft: cmdDraft,
    occurrences: [],
    draftRev: 20,
  });
  assert.equal(cmdHit.detectStart, 2);
  assert.equal(cmdHit.detectEnd, 2 + linkA.length);

  // 5. Quote safety skip (leading and mid-draft)
  assert.equal(findNextUnchippedEdaLink({ phase: "plain", draft: `> ${linkA}`, occurrences: [], draftRev: 1 }), null);
  assert.equal(findNextUnchippedEdaLink({ phase: "plain", draft: `Note:\n> ${linkA}`, occurrences: [], draftRev: 1 }), null);

  // 6. Remote @host label standalone
  const remoteHit = findNextUnchippedEdaLink({ phase: "plain", draft: `Check ${linkB}`, occurrences: [], draftRev: 3 });
  assert.equal(remoteHit.label, "HFSS@lab-gpu · PatchAnt · Excitations");
  assert.equal(remoteHit.uri, "eda://c/9b4e10");
  assert.equal(remoteHit.id, "9b4e10");

  // 7. Non-editable phase ignored
  assert.equal(findNextUnchippedEdaLink({ phase: "submitting", draft: singleDraft, occurrences: [], draftRev: 4 }), null);
});

test("edaUserTextRule.match parses multiple eda://c/<id> links, ignores non-matching URLs, and renders chips", async () => {
  const { exportsObj } = await loadClientModule();
  const { edaUserTextRule } = exportsObj;
  assert.equal(edaUserTextRule.id, "eda");

  const text = [
    "See [Docs](https://example.com) and [Bad](eda://c/12345)",
    "then [ADS · LNA_Stage1 · R1,C2](eda://c/7f3a9c)",
    "and [HFSS@lab-gpu · PatchAnt · Excitations](eda://c/9b4e10)",
    "not [Upper](eda://c/ABCDEF).",
  ].join(" ");

  const matches = [];
  let cursor = 0;
  while (cursor < text.length) {
    const m = edaUserTextRule.match(text, cursor);
    if (!m) break;
    matches.push(m);
    cursor = m.end;
  }
  assert.equal(matches.length, 2);
  assert.deepEqual(matches[0].data, {
    label: "ADS · LNA_Stage1 · R1,C2",
    uri: "eda://c/7f3a9c",
    contextId: "7f3a9c",
  });
  assert.deepEqual(matches[1].data, {
    label: "HFSS@lab-gpu · PatchAnt · Excitations",
    uri: "eda://c/9b4e10",
    contextId: "9b4e10",
  });
  assert.equal(edaUserTextRule.match("Only [web](https://eda.local/c/7f3a9c) here", 0), undefined);

  // Verify EdaInlineUserChip rendering for both local and remote @host labels
  const mock = createMockClientCtx();
  exportsObj.apply(mock.ctx);
  const Chip = mock.slots.get("conversation.user.text.node").component;
  const localEl = Chip({ node: { data: matches[0].data } });
  assert.equal(localEl.props["data-eda-uri"], "eda://c/7f3a9c");
  assert.equal(localEl.children[0].children[0], "ADS");
  assert.equal(localEl.children[1].children[0], "LNA_Stage1 · R1,C2");

  const remoteEl = Chip({ node: { data: matches[1].data } });
  assert.equal(remoteEl.children[0].children[0], "HFSS@lab-gpu");
  assert.equal(remoteEl.children[1].children[0], "PatchAnt · Excitations");
});

test("edaTriggerSource filters candidates, supports info.url and info.api_url, and roundtrips onPick + codec", async () => {
  const golden = JSON.parse(await fs.readFile(GOLDEN_PATH, "utf8"));
  const fetchCalls = [];
  const fetchImpl = async (url, init) => {
    fetchCalls.push({ url: String(url), headers: init?.headers || {} });
    if (String(url) === "/api/eda-bridge/info") {
      // Omit `url` and return only `api_url` to verify Wave 0.1 fallback fix
      return { ok: true, json: async () => ({ api_url: "http://127.0.0.1:41234", token: "tok-fallback" }) };
    }
    if (String(url).startsWith("http://127.0.0.1:41234/v1/contexts")) {
      return { ok: true, json: async () => ({ contexts: golden.context_refs }) };
    }
    if (String(url).startsWith("http://127.0.0.1:41235/v1/contexts")) {
      return { ok: true, json: async () => ({ contexts: [golden.context_refs[0]] }) };
    }
    return { ok: false, status: 404, json: async () => ({}) };
  };

  const { exportsObj } = await loadClientModule({ fetchImpl });
  const mock = createMockClientCtx();
  exportsObj.apply(mock.ctx);

  assert.equal(mock.userTextRules.length, 1);
  assert.equal(mock.triggerSources.length, 1);
  assert.ok(mock.slots.has("conversation.user.text.node"));
  assert.ok(mock.slots.has("conversation.input.left"));

  // Verify fetchRecentContexts supports both info.url and info.api_url
  const viaUrl = await exportsObj.fetchRecentContexts({ url: "http://127.0.0.1:41235", token: "t1" });
  assert.equal(viaUrl.length, 1);
  const viaApiUrl = await exportsObj.fetchRecentContexts({ api_url: "http://127.0.0.1:41234", token: "t2" });
  assert.equal(viaApiUrl.length, 2);

  // Verify @ trigger source candidates filtering
  const source = mock.triggerSources[0];
  assert.equal(source.trigger, "@");
  assert.equal(source.name, "eda");

  const allCands = await source.candidates(null, { query: "" });
  assert.equal(allCands.length, 2);
  assert.equal(allCands[0].section, "EDA");

  const filtered = await source.candidates(null, { query: "lab-gpu" });
  assert.equal(filtered.length, 1);
  assert.equal(filtered[0].name, "HFSS@lab-gpu · PatchAnt · Excitations");
  assert.ok(fetchCalls.some((c) => c.headers.Authorization === "Bearer tok-fallback"));

  // Verify onPick -> ReferenceChipNode payload + codec
  const picked = source.onPick({ candidate: filtered[0] });
  assert.deepEqual(picked, {
    insert: {
      source: "eda",
      ref: "[HFSS@lab-gpu · PatchAnt · Excitations](eda://c/9b4e10)",
      label: "HFSS@lab-gpu · PatchAnt · Excitations",
      clipboardText: "[HFSS@lab-gpu · PatchAnt · Excitations](eda://c/9b4e10)",
    },
  });
  assert.equal(source.onPick({ candidate: { value: "{bad-json" } }), undefined);
  assert.equal(source.codec.clipboardText(picked.insert.ref), picked.insert.ref);
  assert.equal(await source.codec.serialize(picked.insert.ref), picked.insert.ref);
});

test("EdaComposerBridge promotes pasted links via insertReference and flips status dot on focus refresh", async () => {
  let infoOnline = false;
  const effects = [];
  let stateVal = null;
  const setState = (next) => { stateVal = typeof next === "function" ? next(stateVal) : next; };
  const refBox = { current: "" };

  const reactImpl = {
    createElement(type, props, ...children) {
      return { type, props: props || {}, children };
    },
    useEffect(fn) {
      effects.push(fn);
    },
    useRef(init) {
      if (refBox.current === "") refBox.current = init;
      return refBox;
    },
    useState(init) {
      if (stateVal === null) stateVal = init;
      return [stateVal, setState];
    },
  };

  const fetchImpl = async (url) => {
    if (String(url) === "/api/eda-bridge/info") {
      return {
        ok: true,
        json: async () =>
          infoOnline
            ? { api_url: "http://127.0.0.1:45555", token: "live-tok", version: "0.5.0a1" }
            : { url: null, api_url: null, token: "", version: "0.5.0a1" },
      };
    }
    return { ok: false, status: 404, json: async () => ({}) };
  };

  const { exportsObj, listeners, openedUrls } = await loadClientModule({ fetchImpl, reactImpl });
  const mock = createMockClientCtx();
  exportsObj.apply(mock.ctx);

  const ComposerBridge = mock.slots.get("conversation.input.left").component;
  const link = "[ADS · LNA_Stage1 · R1,C2](eda://c/7f3a9c)";
  const inputState = { phase: "plain", draft: `Tune ${link}`, occurrences: [], draftRev: 7 };

  const offlineTree = ComposerBridge({ sessionId: "s-1", useInput: (sel) => sel(inputState) });
  assert.equal(offlineTree.children[0].props.className, "eda-ui-dot offline");

  // Run mount + promoter effects
  const cleanups = effects.splice(0).map((fn) => fn()).filter((c) => typeof c === "function");
  await new Promise((r) => setTimeout(r, 10));

  // Verify paste-to-chip called official SessionInput.insertReference()
  assert.equal(mock.insertedRefs.length, 1);
  assert.deepEqual(mock.insertedRefs[0].refObj, {
    source: "eda",
    ref: link,
    label: "ADS · LNA_Stage1 · R1,C2",
    clipboardText: link,
  });
  assert.deepEqual(mock.insertedRefs[0].range, { start: 5, end: 5 + link.length, draftRev: 7 });

  // Simulate runtime coming online + window focus refresh
  infoOnline = true;
  for (const fn of listeners.get("focus") || []) fn();
  await new Promise((r) => setTimeout(r, 10));

  const onlineTree = ComposerBridge({ sessionId: "s-1", useInput: (sel) => sel(inputState) });
  assert.equal(onlineTree.children[0].props.className, "eda-ui-dot");
  await onlineTree.props.onClick();
  assert.equal(openedUrls.length, 1);
  assert.equal(openedUrls[0].url, "http://127.0.0.1:45555/ui?token=live-tok");

  for (const c of cleanups) c();
});

test("lib/index.js integrates with loopback /v1/health + /mcp, exposes /api/eda-bridge/info, registers exact 5 tools, and injects concise 2-line prompt", async () => {
  assert.equal(serverPluginName, "eda-bridge");
  assert.deepEqual(serverInject, ["tools"]);
  assert.equal(toPublicToolName("eda.context"), "eda_context");

  const golden = JSON.parse(await fs.readFile(GOLDEN_PATH, "utf8"));
  assert.deepEqual(Object.keys(VNEXT_TOOLS).sort(), [...golden.mcp_tools].sort());

  const mockServer = await startMockRuntimeServer();
  const tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), "dsh-eda-v2-"));
  const statePath = path.join(tmpDir, "vnext-server.json");

  const registeredTools = new Map();
  const webRoutes = new Map();
  const promptSections = [];
  const disposers = [];

  const ctx = {
    effect(fn) {
      const dispose = fn();
      if (typeof dispose === "function") disposers.push(dispose);
    },
    tools: {
      register(def) {
        registeredTools.set(def.name, def);
        return () => registeredTools.delete(def.name);
      },
    },
    webServer: {
      register(route) {
        webRoutes.set(route.path, route);
        return () => webRoutes.delete(route.path);
      },
    },
    systemPrompt: {
      getSectionOrder: () => 50,
      section(sec) {
        promptSections.push(sec);
      },
    },
    inject(deps, cb) {
      if (deps.every((d) => ctx[d])) cb(ctx);
    },
  };

  try {
    // Write vnext-server.json with only api_url + token (no `url` field) to verify normalization.
    await fs.writeFile(statePath, JSON.stringify({ api_url: mockServer.url, token: mockServer.token }), "utf8");

    const discovered = await discoverLocalServer(statePath, tmpDir);
    assert.equal(discovered.url, mockServer.url);
    assert.equal(discovered.api_url, mockServer.url);
    assert.equal(discovered.version, "0.5.0a1");

    const res = await applyServerPlugin(ctx, { serverStatePath: statePath, autoStartRuntime: false });
    assert.equal(res, undefined, "Cordis 4 apply() must return void/undefined (not a plain object)");
    assert.deepEqual(
      [...registeredTools.keys()].sort(),
      ["eda_context", "eda_docs", "eda_inspect", "eda_job", "eda_run"],
    );

    // Verify GET /api/eda-bridge/info returns {url, api_url, token, version}
    const infoRoute = webRoutes.get("/api/eda-bridge/info");
    assert.ok(infoRoute, "Expected /api/eda-bridge/info route");
    let statusCode = 0;
    let infoPayload = "";
    await infoRoute.handler({}, {
      writeHead(code) { statusCode = code; },
      end(body) { infoPayload = body; },
    });
    assert.equal(statusCode, 200);
    assert.deepEqual(JSON.parse(infoPayload), {
      url: mockServer.url,
      api_url: mockServer.url,
      token: mockServer.token,
      version: "0.5.0a1",
    });

    // Verify concise <= 2-line systemPrompt hint referencing eda://c/<id> and eda_context
    assert.equal(promptSections.length, 1);
    const hintText = promptSections[0].text();
    assert.equal(hintText, EDA_SYSTEM_HINT);
    assert.ok(hintText.split(/\r?\n/).length <= 2);
    assert.match(hintText, /\[label\]\(eda:\/\/c\/<id>\)/);
    assert.match(hintText, /eda_context/);

    // Verify all 5 tools forward JSON-RPC tools/call to canonical MCP names
    for (const [mcpName, pubName] of Object.entries(VNEXT_TOOLS)) {
      const tool = registeredTools.get(pubName);
      const out = await tool.execute({ probe: pubName });
      const expectedArgs = { probe: pubName };
      if (mcpName === "eda.run") {
        assert.match(out.structuredContent.args.idempotency_key, /^dsh_/);
        expectedArgs.idempotency_key = out.structuredContent.args.idempotency_key;
      }
      assert.deepEqual(out.structuredContent, { tool: mcpName, args: expectedArgs });
      assert.deepEqual(tool.output.render({}, out), [{ type: "text", text: `ok:${mcpName}` }]);
    }

    // Verify isError: true surfaces an Error
    mockServer.setFailNextCall(true);
    await assert.rejects(() => registeredTools.get("eda_inspect").execute({ code: "1/0" }), /mock tool failure/);
  } finally {
    for (const d of disposers) d();
    assert.equal(registeredTools.size, 0);
    assert.equal(webRoutes.size, 0);
    await mockServer.close();
    await fs.rm(tmpDir, { recursive: true, force: true });
  }
});

test("lib/index.js omits systemPrompt when runtime is unreachable and auto-discovers once server appears", async () => {
  const tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), "dsh-eda-offline-"));
  const statePath = path.join(tmpDir, "vnext-server.json");
  const webRoutes = new Map();
  const promptSections = [];
  const ctx = {
    effect() {},
    tools: { register() { return () => {}; } },
    webServer: { register(r) { webRoutes.set(r.path, r); return () => {}; } },
    systemPrompt: { getSectionOrder: () => 50, section(s) { promptSections.push(s); } },
    inject(_deps, cb) { cb(ctx); },
  };
  const mockServer = await startMockRuntimeServer({ token: "late-tok" });
  try {
    const out = await applyServerPlugin(ctx, { serverStatePath: statePath, autoStartRuntime: false });
    assert.equal(out, undefined);
    assert.equal(promptSections.length, 0, "Must not inject systemPrompt when runtime is unreachable");

    const infoRoute = webRoutes.get("/api/eda-bridge/info");
    let body = "";
    await infoRoute.handler({}, { writeHead() {}, end(b) { body = b; } });
    assert.deepEqual(JSON.parse(body), { url: null, api_url: null, token: "", version: DEFAULT_VERSION });

    // Once runtime writes vnext-server.json, /api/eda-bridge/info automatically flips online
    await fs.writeFile(statePath, JSON.stringify({ api_url: mockServer.url, token: mockServer.token }), "utf8");
    await infoRoute.handler({}, { writeHead() {}, end(b) { body = b; } });
    assert.deepEqual(JSON.parse(body), {
      url: mockServer.url,
      api_url: mockServer.url,
      token: mockServer.token,
      version: "0.5.0a1",
    });
  } finally {
    await mockServer.close();
    await fs.rm(tmpDir, { recursive: true, force: true });
  }
});

test("lib/index.js self-hosted supervisor spawns serve --port 0 cleanly and stops child on dispose", async () => {
  const tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), "dsh-eda-spawn-"));
  const pkgDir = path.join(tmpDir, "eda_bridge_runtime");
  await fs.mkdir(pkgDir, { recursive: true });
  const argvLogPath = path.join(tmpDir, "argv.json");
  await fs.writeFile(path.join(pkgDir, "__init__.py"), "", "utf8");
  await fs.writeFile(
    path.join(pkgDir, "cli.py"),
    [
      "import json, sys",
      "from http.server import BaseHTTPRequestHandler, HTTPServer",
      `open(${JSON.stringify(argvLogPath)}, "w", encoding="utf-8").write(json.dumps(sys.argv[1:]))`,
      "TOOLS = [{'name': n, 'description': n, 'inputSchema': {'type': 'object', 'properties': {}}} for n in ['eda.context', 'eda.docs', 'eda.inspect', 'eda.run', 'eda.job']]",
      "class H(BaseHTTPRequestHandler):",
      "    def log_message(self, *a): pass",
      "    def do_GET(self):",
      "        self.send_response(200); self.send_header('Content-Type', 'application/json'); self.end_headers()",
      "        self.wfile.write(json.dumps({'ok': True, 'version': '0.5.0a1'}).encode())",
      "    def do_POST(self):",
      "        req = json.loads(self.rfile.read(int(self.headers.get('Content-Length', '0'))).decode())",
      "        res = {'tools': TOOLS} if req['method'] == 'tools/list' else {'protocolVersion': '2025-11-25'}",
      "        self.send_response(200); self.send_header('Content-Type', 'application/json'); self.end_headers()",
      "        self.wfile.write(json.dumps({'jsonrpc': '2.0', 'id': req['id'], 'result': res}).encode())",
      "srv = HTTPServer(('127.0.0.1', 0), H)",
      "port = srv.server_address[1]",
      "print(json.dumps({'api_url': f'http://127.0.0.1:{port}', 'token': 'spawn-tok', 'version': '0.5.0a1'}), flush=True)",
      "srv.serve_forever()",
    ].join("\n"),
    "utf8",
  );

  const disposers = [];
  const registeredTools = new Map();
  const webRoutes = new Map();
  const ctx = {
    effect(fn) {
      const dispose = fn();
      if (typeof dispose === "function") disposers.push(dispose);
    },
    tools: {
      register(def) {
        registeredTools.set(def.name, def);
        return () => registeredTools.delete(def.name);
      },
    },
    webServer: {
      register(route) {
        webRoutes.set(route.path, route);
        return () => webRoutes.delete(route.path);
      },
    },
    inject(deps, cb) {
      if (deps.every((d) => ctx[d])) cb(ctx);
    },
  };

  let spawnedUrl = null;
  try {
    const out = await applyServerPlugin(ctx, {
      serverStatePath: path.join(tmpDir, "missing-server.json"),
      runtimeHome: tmpDir,
      pythonPath: tmpDir,
      autoInjectContext: false,
    });
    assert.equal(out, undefined);
    let infoJson = "";
    await webRoutes.get("/api/eda-bridge/info").handler({}, { writeHead() {}, end(b) { infoJson = b; } });
    const info = JSON.parse(infoJson);
    spawnedUrl = info.url;
    assert.equal(info.api_url, spawnedUrl);
    assert.equal(info.token, "spawn-tok");
    assert.deepEqual(
      [...registeredTools.keys()].sort(),
      ["eda_context", "eda_docs", "eda_inspect", "eda_job", "eda_run"],
    );
    const argv = JSON.parse(await fs.readFile(argvLogPath, "utf8"));
    assert.deepEqual(argv, ["serve", "--port", "0"]);
  } finally {
    for (const d of disposers) d();
    if (spawnedUrl) {
      await new Promise((r) => setTimeout(r, 250));
      const alive = await fetch(`${spawnedUrl}/v1/health`).then((r) => r.ok).catch(() => false);
      assert.equal(alive, false, "Expected self-hosted eda-runtime child to stop on dispose");
    }
    await fs.rm(tmpDir, { recursive: true, force: true });
  }
});

test("hard anti-regression guards: LOC limits, deleted src/, zero forbidden identifiers", async () => {
  // 1. Assert abandoned integrations/dsh-eda-bridge/src/ directory does NOT exist
  await assert.rejects(() => fs.access(path.join(PLUGIN_ROOT, "src")), /ENOENT/);

  // 2. Assert LOC limits on canonical lib/ files
  const countNonEmpty = async (rel) => {
    const text = await fs.readFile(path.join(PLUGIN_ROOT, rel), "utf8");
    return text.split(/\r?\n/).filter((l) => l.trim().length > 0).length;
  };
  const clientLoc = await countNonEmpty("lib/client.js");
  const indexLoc = await countNonEmpty("lib/index.js");
  assert.ok(clientLoc < 350, `lib/client.js non-empty LOC must be < 350, got ${clientLoc}`);
  assert.ok(indexLoc < 260, `lib/index.js non-empty LOC must be < 260, got ${indexLoc}`);

  // 3. Assert zero forbidden identifiers across all files in integrations/dsh-eda-bridge/
  const forbidden = [
    [".GRg", "SLq_"].join(""),
    ["exec", "Command"].join(""),
    ["stag", "ing"].join(""),
    ["ADS", "_code"].join(""),
    ["Ansys", "EM"].join(""),
    ["pf", "li"].join(""),
    ["100", ".65."].join(""),
    ["--sync", "-interval"].join(""),
  ];

  const allFiles = [];
  async function walk(dir) {
    const entries = await fs.readdir(dir, { withFileTypes: true });
    for (const ent of entries) {
      if (ent.name === "node_modules") continue;
      const full = path.join(dir, ent.name);
      if (ent.isDirectory()) await walk(full);
      else if (ent.isFile()) allFiles.push(full);
    }
  }
  await walk(PLUGIN_ROOT);
  assert.ok(allFiles.length >= 5, "Expected plugin files to be scanned");

  for (const file of allFiles) {
    const text = await fs.readFile(file, "utf8");
    const rel = path.relative(PLUGIN_ROOT, file);
    for (const bad of forbidden) {
      assert.equal(text.includes(bad), false, `Forbidden pattern found in ${rel}`);
    }
  }
});

test("mcp-resource:// capture & eda://live links chip seamlessly and @ trigger reads /v1/mentions", async () => {
  const mcpCapture = "[ADS · LNA_Stage1 · R1,C2](mcp-resource://eda-bridge-runtime/eda%3A%2F%2Fc%2F7f3a9c)";
  const mcpLive = "[ADS · Live (local-ads)](mcp-resource://eda-bridge-runtime/eda%3A%2F%2Flive%2Flocal-ads)";
  const mockFetch = async (url) => {
    if (url === "/api/eda-bridge/info") {
      return { ok: true, status: 200, json: async () => ({ api_url: "http://127.0.0.1:18765", token: "tok" }) };
    }
    if (String(url).includes("/v1/mentions?")) {
      return {
        ok: true,
        status: 200,
        json: async () => ({
          items: [
            {
              type: "resource",
              kind: "capture",
              resourceUri: "eda://c/7f3a9c",
              title: "ADS · LNA_Stage1 · R1,C2",
              subtitle: "rf_demo_lib:LNA_Stage1:schematic · local",
              copy_link: mcpCapture,
            },
            {
              type: "resource",
              kind: "live",
              resourceUri: "eda://live/local-ads",
              title: "ADS · Live (local-ads)",
              subtitle: "2026.20 · local · live session",
              copy_link: mcpLive,
            },
          ],
        }),
      };
    }
    return { ok: false, status: 404, json: async () => ({}) };
  };

  const { exportsObj } = await loadClientModule({ fetchImpl: mockFetch });
  const { findNextUnchippedEdaLink, edaUserTextRule, createEdaTriggerSource } = exportsObj;

  const hitCapture = findNextUnchippedEdaLink({
    phase: "plain",
    draft: `Check ${mcpCapture} and ${mcpLive}`,
    occurrences: [],
    draftRev: 4,
  });
  assert.equal(hitCapture.uri, "eda://c/7f3a9c");
  assert.equal(hitCapture.id, "7f3a9c");
  assert.equal(hitCapture.full, mcpCapture);

  const hitLive = findNextUnchippedEdaLink({
    phase: "plain",
    draft: `Check ${mcpCapture} and ${mcpLive}`,
    occurrences: [{ offset: 6, length: mcpCapture.length }],
    draftRev: 5,
  });
  assert.equal(hitLive.uri, "eda://live/local-ads");
  assert.equal(hitLive.id, "local-ads");
  assert.equal(hitLive.full, mcpLive);

  const m1 = edaUserTextRule.match(`Look at ${mcpCapture}`, 0);
  assert.deepEqual(m1.data, { label: "ADS · LNA_Stage1 · R1,C2", uri: "eda://c/7f3a9c", contextId: "7f3a9c" });
  const m2 = edaUserTextRule.match(`Look at ${mcpLive}`, 0);
  assert.deepEqual(m2.data, { label: "ADS · Live (local-ads)", uri: "eda://live/local-ads", contextId: "local-ads" });

  const src = createEdaTriggerSource();
  const cands = await src.candidates({}, { query: "" });
  assert.equal(cands.length, 2);
  assert.equal(cands[1].name, "ADS · Live (local-ads)");
  const picked = src.onPick({ candidate: cands[0] });
  assert.equal(picked.insert.ref, mcpCapture);
});

test("Virtuoso, Maestro, and ViVA capsules parse cleanly and render parseEdaTag chips", async () => {
  const { exportsObj } = await loadClientModule();
  const { findNextUnchippedEdaLink, edaUserTextRule } = exportsObj;
  const mock = createMockClientCtx();
  exportsObj.apply(mock.ctx);
  const Chip = mock.slots.get("conversation.user.text.node").component;

  const cases = [
    {
      link: "[Virtuoso · ota_top/schematic (M0, M1) · #v9a3f10bc4d2](eda://c/v9a3f10bc4d2)",
      uri: "eda://c/v9a3f10bc4d2",
      id: "v9a3f10bc4d2",
      tag: "Virtuoso",
      rest: "ota_top/schematic (M0, M1) · #v9a3f10bc4d2",
    },
    {
      link: "[Maestro@compute-01 · amp/maestro (tran_ac) · #m1a2b3](mcp-resource://eda-bridge-runtime/eda%3A%2F%2Fc%2Fm1a2b3)",
      uri: "eda://c/m1a2b3",
      id: "m1a2b3",
      tag: "Maestro@compute-01",
      rest: "amp/maestro (tran_ac) · #m1a2b3",
    },
    {
      link: "[ViVA@lab-host · tran_out (Vout)](eda://c/v1v2a3)",
      uri: "eda://c/v1v2a3",
      id: "v1v2a3",
      tag: "ViVA@lab-host",
      rest: "tran_out (Vout)",
    },
    {
      link: "[ViVA · Live (local-virtuoso)](mcp-resource://eda-bridge-runtime/eda%3A%2F%2Flive%2Flocal-virtuoso)",
      uri: "eda://live/local-virtuoso",
      id: "local-virtuoso",
      tag: "ViVA",
      rest: "Live (local-virtuoso)",
    },
  ];

  for (const item of cases) {
    const hit = findNextUnchippedEdaLink({
      phase: "plain",
      draft: `Inspect ${item.link}`,
      occurrences: [],
      draftRev: 1,
    });
    assert.ok(hit, `Expected link match for ${item.link}`);
    assert.equal(hit.uri, item.uri);
    assert.equal(hit.id, item.id);

    const matched = edaUserTextRule.match(`See ${item.link}`, 0);
    assert.ok(matched, `Expected userText match for ${item.link}`);
    assert.equal(matched.data.uri, item.uri);
    assert.equal(matched.data.contextId, item.id);

    const chip = Chip({ node: { data: matched.data } });
    assert.equal(chip.props["data-eda-uri"], item.uri);
    assert.equal(chip.children[0].children[0], item.tag);
    assert.equal(chip.children[1].children[0], item.rest);
  }

  const unknownChip = Chip({ node: { data: { label: "CustomTool · Cell1", uri: "eda://c/abc123" } } });
  assert.equal(unknownChip.children[0].children[0], "EDA");
  assert.equal(unknownChip.children[1].children[0], "CustomTool · Cell1");
});

test("lib/index.js self-heals by respawning a dead managed runtime on tool call and /api/eda-bridge/info", async () => {
  const tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), "dsh-eda-respawn-"));
  const pkgDir = path.join(tmpDir, "eda_bridge_runtime");
  await fs.mkdir(pkgDir, { recursive: true });
  const spawnCountPath = path.join(tmpDir, "spawns.txt");
  await fs.writeFile(path.join(pkgDir, "__init__.py"), "", "utf8");
  await fs.writeFile(
    path.join(pkgDir, "cli.py"),
    [
      "import json, os, threading",
      "from http.server import BaseHTTPRequestHandler, HTTPServer",
      `with open(${JSON.stringify(spawnCountPath)}, 'a', encoding='utf-8') as f: f.write(f'{os.getpid()}\\n')`,
      "TOOLS = [{'name': n, 'description': n, 'inputSchema': {'type': 'object', 'properties': {}}} for n in ['eda.context', 'eda.docs', 'eda.inspect', 'eda.run', 'eda.job']]",
      "class H(BaseHTTPRequestHandler):",
      "    def log_message(self, *a): pass",
      "    def do_GET(self):",
      "        if self.path == '/die':",
      "            self.send_response(200); self.end_headers(); self.wfile.write(b'bye')",
      "            threading.Timer(0.02, lambda: os._exit(1)).start(); return",
      "        self.send_response(200); self.send_header('Content-Type', 'application/json'); self.end_headers()",
      "        self.wfile.write(json.dumps({'ok': True, 'version': '0.6.0a1', 'pid': os.getpid()}).encode())",
      "    def do_POST(self):",
      "        req = json.loads(self.rfile.read(int(self.headers.get('Content-Length', '0'))).decode())",
      "        m = req['method']",
      "        if m == 'tools/list': res = {'tools': TOOLS}",
      "        elif m == 'tools/call': res = {'content': [{'type': 'text', 'text': f'pid:{os.getpid()}'}], 'structuredContent': {'pid': os.getpid()}}",
      "        else: res = {'protocolVersion': '2025-11-25'}",
      "        self.send_response(200); self.send_header('Content-Type', 'application/json'); self.end_headers()",
      "        self.wfile.write(json.dumps({'jsonrpc': '2.0', 'id': req['id'], 'result': res}).encode())",
      "srv = HTTPServer(('127.0.0.1', 0), H)",
      "port = srv.server_address[1]",
      "print(json.dumps({'api_url': f'http://127.0.0.1:{port}', 'token': f'tok-{os.getpid()}', 'version': '0.6.0a1'}), flush=True)",
      "srv.serve_forever()",
    ].join("\n"),
    "utf8",
  );

  const disposers = [];
  const registeredTools = new Map();
  const webRoutes = new Map();
  const ctx = {
    effect(fn) {
      const dispose = fn();
      if (typeof dispose === "function") disposers.push(dispose);
    },
    tools: { register(def) { registeredTools.set(def.name, def); return () => registeredTools.delete(def.name); } },
    webServer: { register(route) { webRoutes.set(route.path, route); return () => webRoutes.delete(route.path); } },
    inject(deps, cb) { if (deps.every((d) => ctx[d])) cb(ctx); },
  };

  let url2 = null;
  try {
    await applyServerPlugin(ctx, {
      serverStatePath: path.join(tmpDir, "missing-server.json"),
      runtimeHome: tmpDir,
      pythonPath: tmpDir,
      autoInjectContext: false,
      respawnCooldownMs: 100,
    });
    const getInfo = async () => {
      let raw = "";
      await webRoutes.get("/api/eda-bridge/info").handler({}, { writeHead() {}, end(b) { raw = b; } });
      return JSON.parse(raw);
    };
    const info1 = await getInfo();
    const res1 = await registeredTools.get("eda_inspect").execute({ code: "1+1" });
    const pid1 = res1.structuredContent.pid;
    assert.ok(pid1 > 0);

    // Crash the managed runtime child mid-session
    await fetch(`${info1.url}/die`).catch(() => {});
    await new Promise((r) => setTimeout(r, 200));

    // Next tool call MUST transparently respawn a new runtime and succeed on the same call
    const res2 = await registeredTools.get("eda_inspect").execute({ code: "2+2" });
    const pid2 = res2.structuredContent.pid;
    assert.ok(pid2 > 0 && pid2 !== pid1, `Expected respawned PID != ${pid1}, got ${pid2}`);

    const info2 = await getInfo();
    url2 = info2.url;
    assert.notEqual(info2.url, info1.url);
    assert.equal(info2.token, `tok-${pid2}`);

    const pids = (await fs.readFile(spawnCountPath, "utf8")).trim().split(/\r?\n/);
    assert.equal(pids.length, 2);
  } finally {
    for (const d of disposers) d();
    if (url2) {
      await new Promise((r) => setTimeout(r, 250));
      const alive = await fetch(`${url2}/v1/health`).then((r) => r.ok).catch(() => false);
      assert.equal(alive, false, "Expected respawned eda-runtime child to stop on dispose");
    }
    await fs.rm(tmpDir, { recursive: true, force: true });
  }
});
