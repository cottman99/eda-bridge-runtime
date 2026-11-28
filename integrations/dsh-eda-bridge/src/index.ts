import { EdaLocalApiClient, discoverLocalServer, type RuntimeEvent } from "./client_api.ts";
import { formatTurnContextInjection, recordSessionEvent, type SessionLike } from "./hooks.ts";
import { startManagedRuntime, type ManagedRuntime } from "./runtime_supervisor.ts";
import type { DshPluginConfig, EdaTarget, StagedBatch, VNextJob, VNextServerInfo } from "./types.ts";

export const name = "eda-bridge";

export interface RegisteredToolDef {
  name: string;
  description: string;
  inputSchema: Record<string, unknown>;
  execute: (args: Record<string, unknown>) => Promise<Record<string, unknown>>;
}

export interface CordisContextLike {
  effect?: (fn: () => (() => void) | void, label?: string) => void;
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
  if (!client) {
    ctx.logger?.warn("eda-bridge-runtime vNext server unavailable; plugin running idle.");
    return service;
  }

  await client.mcpRequest("initialize", { protocolVersion: "2025-11-25" });
  const toolsList = await client.mcpRequest("tools/list", {});
  for (const def of (Array.isArray(toolsList.tools) ? toolsList.tools : []) as Array<Record<string, any>>) {
    const toolName = String(def.name || "");
    if (!toolName) continue;
    registeredTools.push(toolName);
    if (typeof ctx.tools?.register === "function") {
      const reg = () =>
        ctx.tools!.register({
          name: toolName,
          description: String(def.description || ""),
          inputSchema: (def.inputSchema as Record<string, unknown>) || { type: "object" },
          execute: async (args) => {
            const res = await client.mcpRequest("tools/call", { name: toolName, arguments: args });
            return (res.structuredContent as Record<string, unknown>) ?? res;
          },
        });
      if (typeof ctx.effect === "function") ctx.effect(reg, `eda-tool:${toolName}`);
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
