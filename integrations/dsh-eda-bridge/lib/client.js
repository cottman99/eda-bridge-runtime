window.__ModuleLoader__.load({
  id: "@eda-bridge-runtime/dsh-eda-bridge",
  factory: (require) => {
    var module = { exports: {} };
    var exports = module.exports;
    Object.defineProperty(exports, Symbol.toStringTag, { value: "Module" });
    const React = require("react");
    const { useEffect, useState } = React;

    const inject = ["slots"];

    function makeClient(apiUrl, token) {
      const base = apiUrl.replace(/\/+$/, "");
      const req = async (p, init = {}) => {
        const headers = { Authorization: `Bearer ${token}`, ...(init.headers || {}) };
        if (init.body !== undefined && !headers["Content-Type"]) headers["Content-Type"] = "application/json";
        const resp = await fetch(`${base}${p}`, { ...init, headers });
        const text = await resp.text();
        const parsed = text ? JSON.parse(text) : {};
        if (!resp.ok) throw new Error(String(parsed?.error?.message || parsed?.error || `HTTP ${resp.status}`));
        return parsed;
      };
      return {
        fetchTargets: () => req("/v1/targets"),
        connectTarget: (body) => req("/v1/targets/connect", { method: "POST", body: JSON.stringify(body) }),
        removeTarget: (id) => req(`/v1/targets/${encodeURIComponent(id)}`, { method: "DELETE" }),
        deleteGroup: (id) => req(`/v1/staging/groups/${encodeURIComponent(id)}`, { method: "DELETE" }),
        clearStaging: () => req("/v1/staging", { method: "DELETE" }),
        dispatchBatch: (note) => req("/v1/staging/dispatch", { method: "POST", body: JSON.stringify(note ? { global_note: note } : {}) }),
        fetchJobs: (limit = 8) => req(`/v1/jobs?limit=${limit}`),
        jobAction: (id, action) => req(`/v1/jobs/${encodeURIComponent(id)}/action`, { method: "POST", body: JSON.stringify({ action }) }),
        subscribeEvents(onEvent) {
          const ac = new AbortController();
          (async () => {
            try {
              const resp = await fetch(`${base}/v1/events?token=${encodeURIComponent(token)}`, {
                headers: { Authorization: `Bearer ${token}`, Accept: "text/event-stream" },
                signal: ac.signal,
              });
              if (!resp.ok || !resp.body) return;
              const reader = resp.body.getReader();
              const dec = new TextDecoder();
              let buf = "", evName = "message";
              while (true) {
                const { done, value } = await reader.read();
                if (done) break;
                buf += dec.decode(value, { stream: true });
                const lines = buf.split(/\r?\n/);
                buf = lines.pop() ?? "";
                for (const line of lines) {
                  if (line.startsWith("event:")) evName = line.slice(6).trim();
                  else if (line.startsWith("data:")) {
                    const raw = line.slice(5).trim();
                    if (raw) { try { onEvent({ event: evName, data: JSON.parse(raw) }); } catch {} }
                  }
                }
              }
            } catch {}
          })();
          return () => ac.abort();
        },
      };
    }

    function EdaDock() {
      const [client, setClient] = useState(null);
      const [targets, setTargets] = useState(null);
      const [batch, setBatch] = useState(null);
      const [jobs, setJobs] = useState([]);
      const [host, setHost] = useState("");
      const [showConnect, setShowConnect] = useState(false);
      const [busy, setBusy] = useState(false);
      const [msg, setMsg] = useState(null);

      useEffect(() => {
        let stopSse = null;
        let cancelled = false;
        (async () => {
          try {
            const resp = await fetch("/api/eda-bridge/info", { cache: "no-store" });
            if (!resp.ok || cancelled) return;
            const info = await resp.json();
            if (!info?.api_url || !info?.token || cancelled) return;
            const c = makeClient(info.api_url, info.token);
            setClient(c);
            const t = await c.fetchTargets().catch(() => ({ targets: [] }));
            if (!cancelled) setTargets(t.targets || []);
            stopSse = c.subscribeEvents((ev) => {
              if (ev.event === "snapshot") {
                setBatch(ev.data.batch ?? null);
                setJobs(ev.data.jobs ?? []);
              } else if (ev.event === "targets.updated") {
                setTargets(ev.data.targets ?? []);
              } else if (ev.event === "staging.updated" || ev.event === "staging.dispatched") {
                setBatch(ev.data.batch ?? null);
              } else {
                void c.fetchJobs(8).then((r) => setJobs(r.jobs || [])).catch(() => {});
              }
            });
          } catch {}
        })();
        return () => { cancelled = true; if (stopSse) stopSse(); };
      }, []);

      if (!client || targets === null) return null;

      const doConnect = async (kind) => {
        setBusy(true);
        setMsg(null);
        try {
          const res = await client.connectTarget(kind === "ssh" ? { kind: "ssh", host: host.trim() } : { kind: "local" });
          const n = Array.isArray(res.registered) ? res.registered.length : 0;
          setMsg(n > 0 ? `已自动部署并连接 ${n} 个 EDA 环境` : String(res.status || "未检测到 EDA 安装"));
          const t = await client.fetchTargets().catch(() => ({ targets: [] }));
          setTargets(t.targets || []);
          if (n > 0) setShowConnect(false);
        } catch (err) {
          setMsg(String(err instanceof Error ? err.message : err));
        } finally {
          setBusy(false);
        }
      };

      const activeJobs = jobs.filter(
        (j) => j.state === "running" || (j.mode === "live_patch" && j.state === "passed" && !j.accepted && !j.rolled_back),
      );
      const hasGroups = Boolean(batch && batch.groups && batch.groups.length > 0);
      const needsWizard = targets.length === 0 || showConnect;

      const pillStyle = { fontSize: 11, padding: "2px 8px", borderRadius: 999, border: "1px solid rgba(148,163,184,0.35)", background: "rgba(15,23,42,0.45)", color: "inherit", display: "inline-flex", alignItems: "center", gap: 6 };
      const btnGhost = { fontSize: 11, padding: "2px 8px", borderRadius: 6, border: "1px solid rgba(148,163,184,0.4)", background: "transparent", color: "inherit", cursor: "pointer" };
      const btnPrimary = { fontSize: 11, padding: "3px 10px", borderRadius: 6, border: "none", background: "#2563eb", color: "#fff", cursor: "pointer" };

      return React.createElement(
        "div",
        { style: { display: "flex", flexDirection: "column", gap: 6, marginBottom: 6, fontSize: 12 } },
        // Compact status bar when targets are connected
        targets.length > 0 && React.createElement(
          "div",
          { style: { display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" } },
          React.createElement(
            "span",
            { style: pillStyle },
            React.createElement("span", { style: { width: 7, height: 7, borderRadius: "50%", background: "#22c55e", display: "inline-block" } }),
            `EDA Bridge (${targets.map((t) => t.connection_id).join(" · ")})`,
          ),
          React.createElement(
            "button",
            { type: "button", style: btnGhost, onClick: () => setShowConnect((v) => !v) },
            showConnect ? "收起" : "+ 添加/管理服务器",
          ),
        ),
        // ConnectWizard (empty state or expanded)
        needsWizard && React.createElement(
          "div",
          { style: { border: "1px solid rgba(148,163,184,0.35)", borderRadius: 8, padding: "8px 10px", display: "flex", flexDirection: "column", gap: 6 } },
          React.createElement("strong", null, "连接你的 EDA 环境（ADS / HFSS）"),
          React.createElement(
            "div",
            { style: { display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" } },
            React.createElement("button", { type: "button", disabled: busy, style: btnGhost, onClick: () => void doConnect("local") }, "连接本机 EDA"),
            React.createElement("input", {
              value: host,
              onChange: (e) => setHost(e.target.value),
              placeholder: "user@eda-server",
              style: { flex: 1, minWidth: 150, padding: "3px 8px", borderRadius: 6, border: "1px solid rgba(148,163,184,0.4)", background: "transparent", color: "inherit" },
            }),
            React.createElement("button", { type: "button", disabled: busy || !host.trim(), style: btnPrimary, onClick: () => void doConnect("ssh") }, busy ? "自动部署中..." : "一键连接远程服务器"),
          ),
          msg && React.createElement("div", { style: { fontSize: 11, opacity: 0.85 } }, msg),
        ),
        // Staged multi-group bar
        hasGroups && React.createElement(
          "div",
          { style: { border: "1px solid rgba(56,189,248,0.4)", borderRadius: 8, padding: "6px 10px", display: "flex", flexWrap: "wrap", alignItems: "center", gap: 6 } },
          React.createElement("strong", null, `已暂存 ${batch.groups.length} 组`),
          ...batch.groups.map((g) => React.createElement(
            "span",
            { key: g.group_id, style: pillStyle },
            `${g.label}: ${g.note || g.cellview}`,
            React.createElement("button", { type: "button", style: { background: "none", border: "none", color: "inherit", cursor: "pointer", padding: 0 }, onClick: () => void client.deleteGroup(g.group_id) }, "×"),
          )),
          React.createElement("button", { type: "button", style: btnPrimary, onClick: () => void client.dispatchBatch() }, "发给 Agent"),
          React.createElement("button", { type: "button", style: btnGhost, onClick: () => void client.clearStaging() }, "清空"),
        ),
        // Active Patch / Solve cards
        ...activeJobs.slice(0, 2).map((job) => React.createElement(
          "div",
          { key: job.job_id, style: { border: "1px solid rgba(34,197,94,0.4)", borderRadius: 8, padding: "6px 10px", display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 } },
          React.createElement("span", null, `${job.eda.toUpperCase()} ${job.mode} [${job.state}]: ${job.diff_summary || job.summary}`),
          React.createElement(
            "span",
            { style: { display: "inline-flex", gap: 6 } },
            job.state === "running" && React.createElement("button", { type: "button", style: btnGhost, onClick: () => void client.jobAction(job.job_id, "cancel") }, "取消"),
            job.mode === "live_patch" && job.state === "passed" && React.createElement("button", { type: "button", style: btnPrimary, onClick: () => void client.jobAction(job.job_id, "accept") }, "接受"),
            job.mode === "live_patch" && job.rollback_ready && React.createElement("button", { type: "button", style: btnGhost, onClick: () => void client.jobAction(job.job_id, "rollback") }, "回滚"),
          ),
        )),
      );
    }

    function apply(ctx) {
      ctx.slots.inject("conversation.input.dock", () =>
        ctx.slots.register(
          {
            name: "conversation.input.dock",
            id: "eda-bridge",
            order: 5,
            inject: () => ({}),
          },
          EdaDock,
        ),
      );
    }

    exports.apply = apply;
    exports.inject = inject;
    exports.EdaDock = EdaDock;
    return module.exports;
  },
});
