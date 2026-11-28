import type { StagedBatch, VNextJob, VNextServerInfo } from "./types.ts";

export interface RuntimeEvent {
  event: string;
  data: Record<string, unknown>;
}

export class EdaLocalApiClient {
  readonly apiUrl: string;
  readonly token: string;

  constructor(apiUrl: string, token: string) {
    this.apiUrl = apiUrl.replace(/\/+$/, "");
    this.token = token;
  }

  private async req<T>(path: string, init: RequestInit = {}): Promise<T> {
    const headers: Record<string, string> = {
      Authorization: `Bearer ${this.token}`,
      ...(init.headers as Record<string, string> | undefined),
    };
    if (init.body !== undefined && !headers["Content-Type"]) headers["Content-Type"] = "application/json";
    const resp = await fetch(`${this.apiUrl}${path}`, { ...init, headers });
    const text = await resp.text();
    const parsed = text ? JSON.parse(text) : {};
    if (!resp.ok) throw new Error(String(parsed?.error?.message || parsed?.error || `HTTP ${resp.status}`));
    return parsed as T;
  }

  fetchStaging(sync = false): Promise<StagedBatch> {
    return this.req(`/v1/staging${sync ? "?sync=1" : ""}`);
  }
  deleteGroup(groupId: string): Promise<{ removed: boolean; batch: StagedBatch }> {
    return this.req(`/v1/staging/groups/${encodeURIComponent(groupId)}`, { method: "DELETE" });
  }
  clearStaging(): Promise<{ status: string; batch: StagedBatch }> {
    return this.req("/v1/staging", { method: "DELETE" });
  }
  dispatchBatch(globalNote?: string): Promise<{ status: string; batch: StagedBatch }> {
    return this.req("/v1/staging/dispatch", {
      method: "POST",
      body: JSON.stringify(globalNote !== undefined ? { global_note: globalNote } : {}),
    });
  }
  fetchJobs(limit = 15): Promise<{ jobs: VNextJob[] }> {
    return this.req(`/v1/jobs?limit=${limit}`);
  }
  jobAction(jobId: string, action: "status" | "accept" | "rollback" | "cancel"): Promise<VNextJob> {
    return this.req(`/v1/jobs/${encodeURIComponent(jobId)}/action`, {
      method: "POST",
      body: JSON.stringify({ action }),
    });
  }
  sseUrl(): string {
    return `${this.apiUrl}/v1/events?token=${encodeURIComponent(this.token)}`;
  }

  subscribeEvents(onEvent: (ev: RuntimeEvent) => void, onError?: (err: unknown) => void): () => void {
    const controller = new AbortController();
    (async () => {
      try {
        const resp = await fetch(this.sseUrl(), {
          headers: { Authorization: `Bearer ${this.token}`, Accept: "text/event-stream" },
          signal: controller.signal,
        });
        if (!resp.ok || !resp.body) throw new Error(`SSE connect failed: HTTP ${resp.status}`);
        const reader = resp.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";
        let currentEvent = "message";
        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const lines = buffer.split(/\r?\n/);
          buffer = lines.pop() ?? "";
          for (const line of lines) {
            if (line.startsWith("event:")) currentEvent = line.slice(6).trim();
            else if (line.startsWith("data:")) {
              const raw = line.slice(5).trim();
              if (raw) {
                try { onEvent({ event: currentEvent, data: JSON.parse(raw) }); } catch {}
              }
            }
          }
        }
      } catch (err) {
        if (!controller.signal.aborted && onError) onError(err);
      }
    })();
    return () => controller.abort();
  }
}

export async function discoverLocalServer(statePath?: string): Promise<VNextServerInfo | null> {
  try {
    const [fs, os, path] = await Promise.all([import("node:fs/promises"), import("node:os"), import("node:path")]);
    const home = process.env.EDA_RUNTIME_HOME || path.join(os.homedir(), ".eda-bridge-runtime");
    const info = JSON.parse(await fs.readFile(statePath || path.join(home, "vnext-server.json"), "utf8")) as VNextServerInfo;
    return info?.api_url && info?.token ? info : null;
  } catch {
    return null;
  }
}
