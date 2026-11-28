import { EdaLocalApiClient, discoverLocalServer, type RuntimeEvent } from "./client_api.ts";
import { formatTurnContextInjection, recordSessionEvent, type SessionLike } from "./hooks.ts";
import type { DshPluginConfig, StagedBatch, VNextJob } from "./types.ts";

export const name = "eda-bridge";

export interface CordisContextLike {
  effect?: (fn: () => (() => void) | void, label?: string) => void;
  on?: (event: string, listener: (...args: any[]) => any) => () => void;
  emit?: (event: string, ...args: any[]) => void;
  sessions?: { active?: () => SessionLike | undefined };
  logger?: { info: (msg: string) => void; warn: (msg: string) => void };
}

export interface EdaBridgeService {
  getBatch: () => StagedBatch | null;
  getJobs: () => VNextJob[];
  getTurnContext: () => string | null;
  client: EdaLocalApiClient | null;
}

export async function apply(
  ctx: CordisContextLike,
  config: DshPluginConfig = {},
): Promise<EdaBridgeService> {
  const serverInfo =
    config.apiUrl && config.token
      ? { api_url: config.apiUrl, token: config.token }
      : await discoverLocalServer(config.serverStatePath);

  let latestBatch: StagedBatch | null = null;
  let latestJobs: VNextJob[] = [];
  const client = serverInfo ? new EdaLocalApiClient(serverInfo.api_url, serverInfo.token) : null;

  const service: EdaBridgeService = {
    getBatch: () => latestBatch,
    getJobs: () => latestJobs,
    getTurnContext: () =>
      config.autoInjectContext === false
        ? null
        : formatTurnContextInjection(latestBatch, latestJobs),
    client,
  };

  if (!client) {
    ctx.logger?.warn("eda-bridge-runtime vNext server not discovered; plugin running idle.");
    return service;
  }

  const handleEvent = (ev: RuntimeEvent) => {
    const activeSession = ctx.sessions?.active?.();
    if (ev.event === "snapshot") {
      latestBatch = (ev.data.batch as StagedBatch) ?? latestBatch;
      latestJobs = (ev.data.jobs as VNextJob[]) ?? latestJobs;
    } else if (ev.event === "staging.updated" || ev.event === "staging.dispatched") {
      latestBatch = (ev.data.batch as StagedBatch) ?? latestBatch;
      if (ev.event === "staging.dispatched") {
        void recordSessionEvent(activeSession, "staging.dispatched", ev.data);
        ctx.emit?.("eda/staging-dispatched", latestBatch);
      }
    } else if (
      ev.event === "job.progress" ||
      ev.event === "patch.ready" ||
      ev.event === "patch.accepted" ||
      ev.event === "patch.rolled_back"
    ) {
      void client.fetchJobs().then((r) => {
        latestJobs = r.jobs;
      });
      void recordSessionEvent(activeSession, ev.event, ev.data);
      ctx.emit?.(`eda/${ev.event}`, ev.data);
    }
  };

  const startSubscription = () =>
    client.subscribeEvents(handleEvent, (err) => {
      ctx.logger?.warn(`EDA Runtime SSE disconnected: ${String(err)}`);
    });

  if (typeof ctx.effect === "function") {
    ctx.effect(startSubscription, "eda-bridge-sse");
  } else {
    startSubscription();
  }

  // Inject staged multi-group context before each agent turn when hook exists.
  if (typeof ctx.on === "function") {
    ctx.on("agent/before-turn", (turnCtx: { systemHints?: string[] }) => {
      const hint = service.getTurnContext();
      if (hint && Array.isArray(turnCtx?.systemHints)) {
        turnCtx.systemHints.push(hint);
      }
    });
  }

  return service;
}
