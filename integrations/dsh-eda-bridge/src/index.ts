import { EdaLocalApiClient, discoverLocalServer, type RuntimeEvent } from "./client_api.ts";
import { formatTurnContextInjection, recordSessionEvent, type SessionLike } from "./hooks.ts";
import { startManagedRuntime, type ManagedRuntime } from "./runtime_supervisor.ts";
import type { DshPluginConfig, EdaTarget, StagedBatch, VNextJob, VNextServerInfo } from "./types.ts";

export const name = "eda-bridge";
export const inject = ["tools"];

export function toPublicToolName(rawName: string): string {
  return rawName.replace(/[^A-Za-z0-9_-]/g, "_").slice(0, 64);
}

export interface RegisteredToolDef {
  name: string;
  description: string;
  parameters: Record<string, unknown>;
  inputSchema?: Record<string, unknown>;
  output?: {
    schema: Record<string, unknown>;
    render: (args: unknown, value: { content?: Array<{ type?: string; text?: string }>; structuredContent?: unknown }) => Array<{ type: string; text: string }>;
  };
  execute: (args: Record<string, unknown>) => Promise<Record<string, unknown>>;
}

export interface CordisContextLike {
  effect?: (fn: () => (() => void) | void, label?: string) => void;
  inject?: (deps: string[], callback: (inner: any) => (() => void) | void) => void;
  on?: (event: string, listener: (...args: any[]) => any) => () => void;
  emit?: (event: string, ...args: any[]) => void;
  tools?: { register: (tool: RegisteredToolDef) => (() => void) | void };
  sessions?: { active?: () => SessionLike | undefined };
  logger?: { info: (msg: string) => void; warn: (msg: string) => void };
}

export interface EdaBridgeService {
  serverInfo: VNextServerInfo | null;
  registeredTools: string[];
  getBatch: () => StagedBatch | null;
  getJobs: () => VNextJob[];
  getTargets: () => EdaTarget[];
  getTurnContext: () => string | null;
  client: EdaLocalApiClient | null;
}

export async function apply(ctx: CordisContextLike, config: DshPluginConfig = {}): Promise<EdaBridgeService> {
  let managed: ManagedRuntime | null = null;
  let serverInfo: VNextServerInfo | null =
    config.apiUrl && config.token
      ? { host: "127.0.0.1", port: Number(new URL(config.apiUrl).port || 80), api_url: config.apiUrl, mcp_url: `${config.apiUrl.replace(/\/+$/, "")}/mcp`, sse_url: `${config.apiUrl.replace(/\/+$/, "")}/v1/events`, token: config.token }
      : await discoverLocalServer(config.serverStatePath);

  if (!serverInfo && config.autoStartRuntime !== false) {
    try {
      managed = await startManagedRuntime(config);
      serverInfo = managed.info;
      ctx.logger?.info(`Self-hosted eda-runtime started on ${serverInfo.api_url}`);
    } catch (err) {
      ctx.logger?.warn(`Failed to auto-start eda-runtime: ${String(err)}`);
    }
  }

  let latestBatch: StagedBatch | null = null, latestJobs: VNextJob[] = [], latestTargets: EdaTarget[] = [];
  const registeredTools: string[] = [];
  const client = serverInfo ? new EdaLocalApiClient(serverInfo.api_url, serverInfo.token) : null;
  const service: EdaBridgeService = {
    serverInfo,
    registeredTools,
    getBatch: () => latestBatch,
    getJobs: () => latestJobs,
    getTargets: () => latestTargets,
    getTurnContext: () => (config.autoInjectContext === false ? null : formatTurnContextInjection(latestBatch, latestJobs)),
    client,
  };

  if (managed && typeof ctx.effect === "function") ctx.effect(() => () => managed?.stop(), "eda-runtime-supervisor");
  if (!client || !serverInfo) {
    ctx.logger?.warn("eda-bridge-runtime vNext server unavailable; plugin running idle.");
    return service;
  }

  // Expose live {api_url, token} to DSH browser client via same-origin webServer route.
  ctx.inject?.(["webServer"], (inner: any) =>
    inner.webServer.register({
      kind: "exact",
      path: "/api/eda-bridge/info",
      handler(_req: unknown, res: any) {
        res.writeHead(200, { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" });
        res.end(JSON.stringify({ api_url: serverInfo!.api_url, token: serverInfo!.token }));
      },
    }),
  );

  // Inject staged A/B context into real DSH systemPrompt service when present.
  ctx.inject?.(["systemPrompt"], (inner: any) => {
    inner.systemPrompt.section({
      name: "eda-bridge",
      order: inner.systemPrompt.getSectionOrder("MCP_SERVERS"),
      interpolate: false,
      text: () => service.getTurnContext() || "",
    });
  });

  await client.mcpRequest("initialize", { protocolVersion: "2025-11-25" });
  const toolsList = await client.mcpRequest("tools/list", {});
  for (const def of (Array.isArray(toolsList.tools) ? toolsList.tools : []) as Array<Record<string, any>>) {
    const rawName = String(def.name || "");
    if (!rawName) continue;
    const pubName = toPublicToolName(rawName);
    registeredTools.push(pubName);
    if (typeof ctx.tools?.register === "function") {
      const schema = (def.inputSchema as Record<string, unknown>) || { type: "object", properties: {} };
      const reg = () =>
        ctx.tools!.register({
          name: pubName,
          description: String(def.description || ""),
          parameters: schema,
          output: {
            schema: { type: "object", properties: { content: { type: "array", items: {} }, structuredContent: {} }, required: ["content"], additionalProperties: false },
            render: (_args, value) => [{
              type: "text",
              text: Array.isArray(value?.content)
                ? value.content.map((c) => (typeof c?.text === "string" ? c.text : JSON.stringify(c))).join("\n")
                : JSON.stringify(value?.structuredContent ?? value),
            }],
          },
          execute: async (args) => {
            const res = await client.mcpRequest("tools/call", { name: rawName, arguments: args ?? {} });
            if (res.isError === true) {
              const errText = Array.isArray(res.content) ? res.content.map((c: any) => c?.text || "").join("\n") : "EDA tool error";
              throw new Error(errText || `Tool ${rawName} failed`);
            }
            return { content: Array.isArray(res.content) ? res.content : [{ type: "text", text: JSON.stringify(res.structuredContent ?? res) }], ...(res.structuredContent !== undefined ? { structuredContent: res.structuredContent } : {}) };
          },
        });
      if (typeof ctx.effect === "function") ctx.effect(reg, `eda-tool:${pubName}`);
      else reg();
    }
  }

  latestTargets = (await client.fetchTargets().catch(() => ({ targets: [] }))).targets;

  const handleEvent = (ev: RuntimeEvent) => {
    const activeSession = ctx.sessions?.active?.();
    if (ev.event === "snapshot") {
      latestBatch = (ev.data.batch as StagedBatch) ?? latestBatch;
      latestJobs = (ev.data.jobs as VNextJob[]) ?? latestJobs;
    } else if (ev.event === "targets.updated") {
      latestTargets = (ev.data.targets as EdaTarget[]) ?? latestTargets;
      ctx.emit?.("eda/targets-updated", latestTargets);
    } else if (ev.event === "staging.updated" || ev.event === "staging.dispatched") {
      latestBatch = (ev.data.batch as StagedBatch) ?? latestBatch;
      if (ev.event === "staging.dispatched") {
        void recordSessionEvent(activeSession, "staging.dispatched", ev.data);
        ctx.emit?.("eda/staging-dispatched", latestBatch);
      }
    } else if (["job.progress", "patch.ready", "patch.accepted", "patch.rolled_back"].includes(ev.event)) {
      void client.fetchJobs().then((r) => { latestJobs = r.jobs; });
      void recordSessionEvent(activeSession, ev.event, ev.data);
      ctx.emit?.(`eda/${ev.event}`, ev.data);
    }
  };

  const startSub = () => client.subscribeEvents(handleEvent, (err) => ctx.logger?.warn(`EDA Runtime SSE disconnected: ${String(err)}`));
  if (typeof ctx.effect === "function") ctx.effect(startSub, "eda-bridge-sse");
  else startSub();

  ctx.on?.("agent/before-turn", (turnCtx: { systemHints?: string[] }) => {
    const hint = service.getTurnContext();
    if (hint && Array.isArray(turnCtx?.systemHints)) turnCtx.systemHints.push(hint);
  });

  ctx.emit?.("eda/runtime-ready", serverInfo);
  return service;
}
