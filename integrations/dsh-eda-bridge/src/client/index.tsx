import React, { useEffect, useState } from "react";
import { EdaLocalApiClient } from "../client_api.ts";
import type { DshPluginConfig, EdaTarget, StagedBatch, VNextJob, VNextServerInfo } from "../types.ts";
import { ConnectWizard } from "./ConnectWizard.tsx";
import { PatchCard } from "./PatchCard.tsx";
import { StagingBar } from "./StagingBar.tsx";

export const inject = ["slots"];

export interface ClientContextLike {
  effect: (fn: () => (() => void) | void, label?: string) => void;
  edaBridge?: { serverInfo?: VNextServerInfo | null };
  slots: {
    inject: (slotName: string, factory: () => () => void) => () => void;
    register: (meta: { name: string; key: string }, component: React.ComponentType<any>) => () => void;
  };
}

export function createEdaActivityWidget(apiUrl: string, token: string): React.ComponentType {
  const client = new EdaLocalApiClient(apiUrl, token);

  return function EdaActivityWidget() {
    const [batch, setBatch] = useState<StagedBatch | null>(null);
    const [jobs, setJobs] = useState<VNextJob[]>([]);
    const [targets, setTargets] = useState<EdaTarget[] | null>(null);

    const refreshTargets = () => {
      void client.fetchTargets().then((res) => setTargets(res.targets)).catch(() => setTargets([]));
    };

    useEffect(() => {
      refreshTargets();
      const stop = client.subscribeEvents((ev) => {
        if (ev.event === "snapshot") {
          setBatch((ev.data.batch as StagedBatch) ?? null);
          setJobs((ev.data.jobs as VNextJob[]) ?? []);
        } else if (ev.event === "targets.updated") {
          setTargets((ev.data.targets as EdaTarget[]) ?? []);
        } else if (ev.event === "staging.updated" || ev.event === "staging.dispatched") {
          setBatch((ev.data.batch as StagedBatch) ?? null);
        } else {
          void client.fetchJobs(5).then((res) => setJobs(res.jobs));
        }
      });
      return stop;
    }, []);

    if (targets !== null && targets.length === 0) {
      return React.createElement(ConnectWizard, { client, onConnected: refreshTargets });
    }

    const activeJobs = jobs.filter(
      (j) =>
        j.state === "running" ||
        (j.mode === "live_patch" && j.state === "passed" && !j.accepted && !j.rolled_back),
    );
    if ((!batch || batch.groups.length === 0) && activeJobs.length === 0) return null;

    return React.createElement(
      "div",
      { style: { display: "flex", flexDirection: "column", gap: 6, marginBottom: 6 } },
      React.createElement(StagingBar, { batch, client }),
      ...activeJobs.slice(0, 2).map((job) => React.createElement(PatchCard, { key: job.job_id, job, client })),
    );
  };
}

export function apply(ctx: ClientContextLike, config: DshPluginConfig = {}): void {
  const apiUrl = config.apiUrl || ctx.edaBridge?.serverInfo?.api_url;
  const token = config.token || ctx.edaBridge?.serverInfo?.token;
  if (!apiUrl || !token) return;
  const Widget = createEdaActivityWidget(apiUrl, token);
  ctx.effect(() => {
    return ctx.slots.inject("conversation.input.activity", () =>
      ctx.slots.register(
        { name: "conversation.input.activity", key: "@eda-bridge-runtime/dsh-eda-bridge/activity" },
        Widget,
      ),
    );
  }, "register-eda-bridge-slots");
}
