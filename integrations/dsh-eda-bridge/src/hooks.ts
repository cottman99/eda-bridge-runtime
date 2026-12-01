import type { StagedBatch, VNextJob } from "./types.ts";

/**
 * Compact turn-pre context block injected into DSH turns whenever active
 * multi-group EDA annotations or pending live patches exist.
 */
export function formatTurnContextInjection(
  batch: StagedBatch | null,
  jobs: VNextJob[] = [],
): string | null {
  const groups = batch?.groups ?? [];
  const activeJobs = jobs.filter(
    (j) =>
      j.state === "running" ||
      (j.mode === "live_patch" && j.state === "passed" && !j.accepted && !j.rolled_back),
  );
  if (groups.length === 0 && activeJobs.length === 0) {
    return null;
  }

  const lines: string[] = ["[EDA Bridge vNext Active Context]"];
  if (groups.length > 0 && batch) {
    lines.push(`Batch: ${batch.batch_id} (state=${batch.state}, groups=${groups.length})`);
    if (batch.global_note) {
      lines.push(`Global instruction: ${batch.global_note}`);
    }
    for (const g of groups) {
      const layers = [...new Set(g.selection.map((s) => s.layer).filter(Boolean))];
      const nets = [...new Set(g.selection.map((s) => s.net).filter(Boolean))];
      const meta = [
        g.eda,
        g.connection_id ? `conn=${g.connection_id}` : "",
        g.cellview || g.workspace,
        `${g.selection.length} obj`,
        layers.length ? `layers=${layers.join(",")}` : "",
        nets.length ? `nets=${nets.join(",")}` : "",
      ]
        .filter(Boolean)
        .join(" | ");
      lines.push(`- ${g.label} (${g.group_id}): [${meta}] Note: ${g.note || "(none)"}`);
    }
    lines.push("Staged items are ready immediately (no dispatch step needed). Use eda.inspect for read-only multi-cellview/live extraction with consume_staging=true on the final call.");
  }
  if (activeJobs.length > 0) {
    lines.push("Pending EDA jobs/patches:");
    for (const j of activeJobs) {
      lines.push(
        `- ${j.job_id} (${j.eda}/${j.mode}, state=${j.state}, rollback=${j.rollback_mode}): ${j.diff_summary || j.summary}`,
      );
    }
  }
  return lines.join("\n");
}

export interface SessionLike {
  appendEvent?: (event: Record<string, unknown>) => void | Promise<void>;
}

/**
 * Append EDA lifecycle facts into DSH dsh-session append-only trajectory when available.
 */
export async function recordSessionEvent(
  session: SessionLike | undefined,
  kind: string,
  payload: Record<string, unknown>,
): Promise<void> {
  if (!session || typeof session.appendEvent !== "function") {
    return;
  }
  await session.appendEvent({
    type: `eda.${kind}`,
    timestamp: new Date().toISOString(),
    payload,
  });
}
