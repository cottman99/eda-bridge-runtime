import React, { useState } from "react";
import type { EdaLocalApiClient } from "../client_api.ts";
import type { StagedBatch } from "../types.ts";

export interface StagingBarProps {
  batch: StagedBatch | null;
  client: EdaLocalApiClient;
  onDispatched?: (batch: StagedBatch) => void;
}

const BOX = { display: "flex", flexDirection: "column", gap: 6, padding: "8px 10px", borderRadius: 8, border: "1px solid rgba(99,102,241,0.35)", background: "rgba(99,102,241,0.06)", fontSize: 12 } as const;
const CHIP = { display: "inline-flex", alignItems: "center", gap: 6, padding: "2px 8px", borderRadius: 12, background: "#eef2ff", color: "#312e81" } as const;
const SUBMIT = { padding: "4px 10px", borderRadius: 6, border: "none", background: "#4f46e5", color: "#fff", cursor: "pointer" } as const;

export function StagingBar({ batch, client, onDispatched }: StagingBarProps) {
  const [globalNote, setGlobalNote] = useState(batch?.global_note ?? "");
  const [busy, setBusy] = useState(false);
  const groups = batch?.groups ?? [];
  if (groups.length === 0) return null;

  const del = async (id: string) => {
    setBusy(true);
    try { await client.deleteGroup(id); } finally { setBusy(false); }
  };
  const submit = async () => {
    setBusy(true);
    try { onDispatched?.((await client.dispatchBatch(globalNote)).batch); } finally { setBusy(false); }
  };

  return React.createElement(
    "div",
    { className: "eda-staging-bar", style: BOX },
    React.createElement(
      "div",
      { style: { display: "flex", flexWrap: "wrap", gap: 6, alignItems: "center" } },
      ...groups.map((g) =>
        React.createElement(
          "span",
          { key: g.group_id, style: CHIP },
          React.createElement("strong", null, g.label),
          React.createElement("span", null, `${g.selection.length} obj · ${g.note || g.cellview}`),
          React.createElement("button", { type: "button", disabled: busy, onClick: () => void del(g.group_id), style: { border: "none", background: "transparent", cursor: "pointer" }, title: "删除此组" }, "×"),
        ),
      ),
    ),
    React.createElement(
      "div",
      { style: { display: "flex", gap: 6 } },
      React.createElement("input", {
        type: "text",
        value: globalNote,
        placeholder: "全局约束（可选，如：保持 50 Ohm 匹配，暂不跑全波 EM）",
        onChange: (e: React.ChangeEvent<HTMLInputElement>) => setGlobalNote(e.target.value),
        style: { flex: 1, padding: "4px 8px", borderRadius: 6, border: "1px solid #cbd5e1" },
      }),
      React.createElement("button", { type: "button", disabled: busy, onClick: () => void submit(), style: SUBMIT }, batch?.state === "dispatched" ? "已提交" : `提交全部 (${groups.length}组)`),
    ),
  );
}
