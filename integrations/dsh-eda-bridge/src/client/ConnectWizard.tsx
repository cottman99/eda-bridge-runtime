import React, { useState } from "react";
import type { EdaLocalApiClient } from "../client_api.ts";

const box = { border: "1px solid var(--border, #334155)", borderRadius: 8, padding: "8px 10px", background: "var(--surface, #0f172a)", fontSize: 12, display: "flex", flexDirection: "column", gap: 6 };
const btnLocal = { borderRadius: 6, padding: "4px 10px", border: "1px solid #38bdf8", background: "transparent", color: "#38bdf8", cursor: "pointer" };
const btnSsh = { borderRadius: 6, padding: "4px 10px", border: "none", background: "#2563eb", color: "#fff", cursor: "pointer" };
const inp = { flex: 1, minWidth: 150, padding: "4px 8px", borderRadius: 6, border: "1px solid #475569", background: "#020617", color: "#e2e8f0" };

export function ConnectWizard({ client, onConnected }: { client: EdaLocalApiClient; onConnected: () => void }) {
  const [host, setHost] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  const connect = async (kind: "local" | "ssh") => {
    setBusy(true);
    setMsg(null);
    try {
      const res = await client.connectTarget(kind === "ssh" ? { kind: "ssh", host: host.trim() } : { kind: "local" });
      const count = Array.isArray(res.registered) ? res.registered.length : 0;
      setMsg(count > 0 ? `已自动连接 ${count} 个 EDA 环境` : String(res.status || "未检测到 EDA 安装"));
      if (count > 0) onConnected();
    } catch (err) {
      setMsg(String(err instanceof Error ? err.message : err));
    } finally {
      setBusy(false);
    }
  };

  return React.createElement(
    "div",
    { style: box },
    React.createElement("strong", null, "连接你的 EDA 环境（ADS / HFSS）"),
    React.createElement(
      "div",
      { style: { display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" } },
      React.createElement("button", { disabled: busy, onClick: () => void connect("local"), style: btnLocal }, "连接本机 EDA"),
      React.createElement("input", { value: host, onChange: (e: React.ChangeEvent<HTMLInputElement>) => setHost(e.target.value), placeholder: "user@eda-server", style: inp }),
      React.createElement("button", { disabled: busy || !host.trim(), onClick: () => void connect("ssh"), style: btnSsh }, busy ? "自动部署中..." : "一键连接远程服务器"),
    ),
    msg && React.createElement("div", { style: { fontSize: 11, opacity: 0.85 } }, msg),
  );
}
