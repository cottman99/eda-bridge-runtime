import React, { useState } from "react";
import type { EdaLocalApiClient } from "../client_api.ts";
import type { VNextJob } from "../types.ts";

export interface PatchCardProps {
  job: VNextJob;
  client: EdaLocalApiClient;
}

const CARD = { padding: "8px 10px", borderRadius: 8, border: "1px solid rgba(15,23,42,0.14)", background: "#fff", fontSize: 12, display: "flex", flexDirection: "column", gap: 6 } as const;
const BTN = (bg: string) => ({ padding: "3px 10px", borderRadius: 6, background: bg, color: "#fff", border: "none", cursor: "pointer" }) as const;

export function PatchCard({ job, client }: PatchCardProps) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const act = async (action: "accept" | "rollback" | "cancel") => {
    setBusy(true);
    setError(null);
    try { await client.jobAction(job.job_id, action); } catch (err) { setError(String(err)); } finally { setBusy(false); }
  };

  const pct = typeof job.metrics?.progress_pct === "number" ? job.metrics.progress_pct : null;
  const canRollback = job.rollback_ready && job.rollback_mode !== "none" && !job.rolled_back;

  return React.createElement(
    "div",
    { className: "eda-patch-card", style: CARD },
    React.createElement(
      "div",
      { style: { display: "flex", justifyContent: "space-between", alignItems: "center" } },
      React.createElement("strong", null, `${job.eda.toUpperCase()} · ${job.mode} · ${job.state}`),
      React.createElement("span", { style: { color: "#475569", fontSize: 11 } }, `rollback: ${job.rollback_mode}`),
    ),
    React.createElement("div", null, job.diff_summary || job.summary),
    pct !== null && job.state === "running"
      ? React.createElement("div", { style: { height: 6, background: "#e2e8f0", borderRadius: 3, overflow: "hidden" } }, React.createElement("div", { style: { width: `${Math.min(100, Math.max(0, pct))}%`, height: "100%", background: "#2563eb" } }))
      : null,
    error ? React.createElement("div", { style: { color: "#dc2626" } }, error) : null,
    React.createElement(
      "div",
      { style: { display: "flex", gap: 6 } },
      job.mode === "live_patch" && job.state === "passed" && !job.accepted && !job.rolled_back
        ? React.createElement("button", { type: "button", disabled: busy, onClick: () => void act("accept"), style: BTN("#16a34a") }, "Accept (不隐式保存)")
        : null,
      job.mode === "live_patch" && !job.rolled_back
        ? React.createElement(
            "button",
            { type: "button", disabled: busy || !canRollback, title: canRollback ? `按 ${job.rollback_mode} 撤回` : "当前操作不支持自动回滚", onClick: () => void act("rollback"), style: BTN(canRollback ? "#dc2626" : "#cbd5e1") },
            job.rollback_mode === "revert_unsaved" ? "Revert Unsaved" : "Rollback",
          )
        : null,
      job.state === "running"
        ? React.createElement("button", { type: "button", disabled: busy, onClick: () => void act("cancel"), style: BTN("#64748b") }, "Cancel")
        : null,
    ),
  );
}
