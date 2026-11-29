window.__ModuleLoader__.load({
  id: "@eda-bridge-runtime/dsh-eda-bridge",
  factory: (require) => {
    var module = { exports: {} };
    var exports = module.exports;
    Object.defineProperty(exports, Symbol.toStringTag, { value: "Module" });
    const React = require("react");
    const { useEffect, useRef, useState } = React;

    const inject = ["slots"];

    const DOCK_CSS = `
.eda-dock {
  --eda-bg: var(--dsw-alias-bg-layer-1, rgba(248, 250, 252, 0.92));
  --eda-bg-2: var(--dsw-alias-bg-layer-2, rgba(241, 245, 249, 0.85));
  --eda-border: var(--dsw-alias-border-l1, rgba(148, 163, 184, 0.24));
  --eda-border-2: var(--dsw-alias-border-l2, rgba(148, 163, 184, 0.36));
  --eda-fg: var(--dsw-alias-label-primary, #0f172a);
  --eda-fg-2: var(--dsw-alias-label-secondary, #475569);
  --eda-fg-3: var(--dsw-alias-label-tertiary, #64748b);
  --eda-hover: var(--dsw-alias-interactive-bg-hover, rgba(148, 163, 184, 0.14));
  --eda-brand: var(--dsw-alias-button-primary-fill, #2563eb);
  --eda-brand-hover: var(--dsw-alias-button-primary-hover, #1d4ed8);
  --eda-err: var(--dsw-alias-state-error-primary, #dc2626);
  --eda-ok: #16a34a;
  --eda-warn: #d97706;
  --eda-font: var(--dsw-font-family, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif);
  --eda-mono: var(--ds-font-family-code, ui-monospace, SFMono-Regular, Menlo, monospace);
  --eda-ease: cubic-bezier(0.2, 0.8, 0.2, 1);
  font-family: var(--eda-font);
  font-size: 12px;
  line-height: 1.35;
  color: var(--eda-fg);
  width: 100%;
  max-width: var(--dsh-composer-card-max-width, 100%);
  padding-inline: var(--dsh-composer-dock-inset, 14px);
  margin: 0 auto 6px;
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  gap: 6px;
  container-type: inline-size;
}
.eda-dock *, .eda-dock *::before, .eda-dock *::after { box-sizing: border-box; }
.eda-strip {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  min-height: 34px;
  padding: 4px 6px;
  border-radius: var(--dsw-radius-lg, 12px);
  background: var(--eda-bg);
  border: 1px solid var(--eda-border);
  transition: border-color 180ms var(--eda-ease), background 180ms var(--eda-ease);
}
.eda-strip:focus-within { border-color: var(--eda-border-2); }
.eda-mark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border-radius: 7px;
  color: var(--eda-fg-2);
  flex: 0 0 auto;
}
.eda-div {
  width: 1px;
  height: 16px;
  background: var(--eda-border);
  flex: 0 0 auto;
}
.eda-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  height: 26px;
  padding: 0 8px;
  border-radius: 7px;
  border: 1px solid transparent;
  background: transparent;
  color: var(--eda-fg-2);
  font: inherit;
  font-weight: 500;
  white-space: nowrap;
  cursor: pointer;
  transition: background 150ms var(--eda-ease), color 150ms var(--eda-ease), border-color 150ms var(--eda-ease);
}
.eda-btn:hover:not(:disabled) { background: var(--eda-hover); color: var(--eda-fg); }
.eda-btn:focus-visible { outline: 2px solid var(--eda-brand); outline-offset: 1px; }
.eda-btn:disabled { opacity: 0.45; cursor: not-allowed; }
.eda-btn-icon { width: 26px; padding: 0; }
.eda-btn-active { background: var(--eda-hover); color: var(--eda-fg); border-color: var(--eda-border-2); }
.eda-btn-primary {
  background: var(--eda-brand);
  color: #ffffff;
  padding: 0 10px;
}
.eda-btn-primary:hover:not(:disabled) { background: var(--eda-brand-hover); color: #ffffff; }
.eda-btn-danger { color: var(--eda-err); }
.eda-btn-danger:hover:not(:disabled) { background: rgba(220, 38, 38, 0.1); color: var(--eda-err); }
.eda-input-wrap {
  display: flex;
  align-items: center;
  gap: 5px;
  flex: 1 1 160px;
  min-width: 120px;
  height: 26px;
  padding: 0 4px 0 8px;
  border-radius: 7px;
  background: var(--eda-bg-2);
  border: 1px solid var(--eda-border);
  transition: border-color 150ms var(--eda-ease);
}
.eda-input-wrap:focus-within { border-color: var(--eda-brand); }
.eda-input {
  flex: 1 1 auto;
  min-width: 0;
  border: none;
  outline: none;
  background: transparent;
  color: var(--eda-fg);
  font-family: var(--eda-mono);
  font-size: 11.5px;
}
.eda-input::placeholder { color: var(--eda-fg-3); }
.eda-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 24px;
  padding: 0 8px;
  border-radius: 999px;
  border: 1px solid var(--eda-border);
  background: var(--eda-bg-2);
  color: var(--eda-fg);
  font-size: 11.5px;
  font-weight: 500;
  max-width: 100%;
  transition: border-color 150ms var(--eda-ease), background 150ms var(--eda-ease);
}
.eda-chip-toggle { cursor: pointer; user-select: none; }
.eda-chip-toggle:hover { border-color: var(--eda-border-2); }
.eda-chip-selected {
  border-color: var(--eda-brand);
  background: color-mix(in srgb, var(--eda-brand) 12%, transparent);
}
.eda-chip-x {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 15px;
  height: 15px;
  border-radius: 999px;
  border: none;
  background: transparent;
  color: var(--eda-fg-3);
  cursor: pointer;
  padding: 0;
  margin-right: -3px;
}
.eda-chip-x:hover { background: var(--eda-hover); color: var(--eda-fg); }
.eda-dot {
  width: 6px;
  height: 6px;
  border-radius: 999px;
  background: var(--eda-ok);
  flex: 0 0 auto;
}
.eda-dot-busy { background: var(--eda-brand); animation: eda-pulse 1.1s ease-in-out infinite; }
.eda-dot-err { background: var(--eda-err); }
.eda-dot-warn { background: var(--eda-warn); }
.eda-tag {
  font-family: var(--eda-mono);
  font-size: 10.5px;
  color: var(--eda-fg-3);
  font-variant-numeric: tabular-nums;
}
.eda-drawer {
  padding: 8px 10px;
  border-radius: var(--dsw-radius-lg, 12px);
  background: var(--eda-bg);
  border: 1px solid var(--eda-border);
  display: flex;
  flex-direction: column;
  gap: 8px;
  animation: eda-reveal 180ms var(--eda-ease);
}
.eda-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px;
}
.eda-field {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}
.eda-field > .eda-input-wrap {
  flex: 0 0 auto;
  width: 100%;
  height: 28px;
}
.eda-field-label {
  font-size: 10.5px;
  font-weight: 500;
  color: var(--eda-fg-3);
  display: flex;
  align-items: center;
  gap: 4px;
}
.eda-err-strip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  padding: 5px 8px;
  border-radius: 10px;
  border: 1px solid color-mix(in srgb, var(--eda-err) 35%, transparent);
  background: color-mix(in srgb, var(--eda-err) 7%, var(--eda-bg));
  color: var(--eda-err);
  animation: eda-reveal 160ms var(--eda-ease);
}
.eda-spacer { flex: 1 1 auto; }
.eda-trunc { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 220px; }
@container (max-width: 460px) {
  .eda-grid { grid-template-columns: 1fr; }
  .eda-hide-sm { display: none; }
  .eda-trunc { max-width: 112px; }
}
.eda-connected-strip { flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; }
.eda-connected-strip::-webkit-scrollbar { display: none; }
.eda-picker-actions { display: inline-flex; align-items: center; gap: 4px; margin-left: auto; flex: 0 0 auto; }
@keyframes eda-pulse { 0%, 100% { opacity: 1; transform: scale(1); } 50% { opacity: 0.4; transform: scale(0.82); } }
@keyframes eda-reveal { from { opacity: 0; transform: translateY(3px); } to { opacity: 1; transform: translateY(0); } }
`;

    function ensureStyle() {
      if (typeof document === "undefined" || document.getElementById("dsh-eda-dock-css")) return;
      const el = document.createElement("style");
      el.id = "dsh-eda-dock-css";
      el.textContent = DOCK_CSS;
      document.head.appendChild(el);
    }

    function Svg({ d, size = 14, viewBox = "0 0 16 16" }) {
      const paths = Array.isArray(d) ? d : [d];
      return React.createElement(
        "svg",
        {
          width: size,
          height: size,
          viewBox,
          fill: "none",
          stroke: "currentColor",
          strokeWidth: 1.55,
          strokeLinecap: "round",
          strokeLinejoin: "round",
          "aria-hidden": "true",
          style: { flexShrink: 0 },
        },
        ...paths.map((p, i) => React.createElement("path", { key: i, d: p })),
      );
    }

    const ICONS = {
      chip: ["M5 5h6v6H5z", "M6.5 2v3", "M9.5 2v3", "M6.5 11v3", "M9.5 11v3", "M2 6.5h3", "M2 9.5h3", "M11 6.5h3", "M11 9.5h3"],
      laptop: ["M3 4.5a1 1 0 0 1 1-1h8a1 1 0 0 1 1 1v5.5H3V4.5z", "M1.5 12h13"],
      server: ["M2.5 3.5h11v3.5h-11z", "M2.5 9h11v3.5h-11z", "M5 5.25h.01", "M5 10.75h.01"],
      arrow: ["M3.5 8h9", "M9 4.5L12.5 8 9 11.5"],
      sliders: ["M2.5 4.5h11", "M2.5 11.5h11", "M6 2.75v3.5", "M10.5 9.75v3.5"],
      copy: ["M5.5 5.5h7v8h-7z", "M3.5 10.5v-7h7"],
      check: ["M3.5 8.5l3 3 6-6.5"],
      undo: ["M4.5 6.5H10a3 3 0 1 1 0 6H7", "M6.5 4L4 6.5 6.5 9"],
      plus: ["M8 3.5v9", "M3.5 8h9"],
      x: ["M4.5 4.5l7 7", "M11.5 4.5l-7 7"],
      alert: ["M8 2.5L14 13H2L8 2.5z", "M8 6.5v3", "M8 11.2h.01"],
      send: ["M2.5 8l11-5-3 10-2.5-3.5L2.5 8z"],
    };

    function shortTargetLabel(t) {
      const eda = String(t.eda || "").includes("ads") ? "ADS" : "HFSS";
      const id = String(t.connection_id || "");
      const host = t.kind === "local" ? "local" : (t.host || id);
      return { eda, host, id };
    }

    async function copyToClipboard(text) {
      try {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          await navigator.clipboard.writeText(text);
          return true;
        }
      } catch {}
      try {
        const ta = document.createElement("textarea");
        ta.value = text;
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
        return true;
      } catch {
        return false;
      }
    }

    function makeClient(apiUrl, token) {
      const base = apiUrl.replace(/\/+$/, "");
      const req = async (p, init = {}) => {
        const headers = { Authorization: `Bearer ${token}`, ...(init.headers || {}) };
        if (init.body !== undefined && !headers["Content-Type"]) headers["Content-Type"] = "application/json";
        const resp = await fetch(`${base}${p}`, { ...init, headers });
        const text = await resp.text();
        const parsed = text ? JSON.parse(text) : {};
        if (!resp.ok) {
          const err = new Error(String(parsed?.error?.message || parsed?.error || `HTTP ${resp.status}`));
          err.code = parsed?.error_code || `http_${resp.status}`;
          err.diagnostics = parsed?.diagnostics || null;
          throw err;
        }
        return parsed;
      };
      return {
        fetchTargets: () => req("/v1/targets"),
        probeTarget: (body) => req("/v1/targets/probe", { method: "POST", body: JSON.stringify(body) }),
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
      const [showAdv, setShowAdv] = useState(false);
      const [probeData, setProbeData] = useState(null);
      const [probeKind, setProbeKind] = useState("ssh");
      const [selAds, setSelAds] = useState([]);
      const [selAnsys, setSelAnsys] = useState([]);
      const [advAds, setAdvAds] = useState("");
      const [advAnsys, setAdvAnsys] = useState("");
      const [advPy, setAdvPy] = useState("");
      const [advDisplay, setAdvDisplay] = useState("");
      const [advSshOpts, setAdvSshOpts] = useState("");
      const [busyPhase, setBusyPhase] = useState(null);
      const [errState, setErrState] = useState(null);
      const [copied, setCopied] = useState(false);
      const copyTimer = useRef(null);

      useEffect(() => {
        ensureStyle();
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
        return () => {
          cancelled = true;
          if (stopSse) stopSse();
          if (copyTimer.current) clearTimeout(copyTimer.current);
        };
      }, []);

      if (!client || targets === null) return null;

      const parseOpts = () => advSshOpts.trim() ? advSshOpts.trim().split(/\s+/) : [];

      const handleError = (err, fallbackHost) => {
        const msg = err instanceof Error ? err.message : String(err);
        const diag = err?.diagnostics || {
          host: fallbackHost || host || "localhost",
          stderr: msg,
          agent_prompt: `请帮我排查并配置 EDA Bridge 连接：\n- 目标: ${fallbackHost || host || "localhost"}\n- 错误: ${msg}`,
        };
        setErrState({ message: msg, code: err?.code || "error", diagnostics: diag });
        if (err?.code === "no_eda_found" || err?.code === "no_local_eda") setShowAdv(true);
      };

      const executeConnect = async (kind, overrides = {}) => {
        setBusyPhase("deploy");
        setErrState(null);
        try {
          const adsList = overrides.ads_roots ?? [
            ...selAds,
            ...(advAds.trim() ? [advAds.trim()] : []),
          ];
          const ansysList = overrides.ansysem_roots ?? [
            ...selAnsys,
            ...(advAnsys.trim() ? [advAnsys.trim()] : []),
          ];
          const payload = kind === "local"
            ? { kind: "local", ads_roots: adsList, ansysem_roots: ansysList }
            : {
                kind: "ssh",
                host: host.trim(),
                ssh_options: parseOpts(),
                ads_roots: adsList,
                ansysem_roots: ansysList,
                remote_python: advPy.trim() || undefined,
                display: advDisplay.trim() || undefined,
              };
          await client.connectTarget(payload);
          const t = await client.fetchTargets().catch(() => ({ targets: [] }));
          setTargets(t.targets || []);
          setProbeData(null);
          setShowConnect(false);
          setShowAdv(false);
        } catch (err) {
          handleError(err, kind === "local" ? "localhost" : host.trim());
        } finally {
          setBusyPhase(null);
        }
      };

      const handleSshSubmit = async () => {
        const targetHost = host.trim();
        if (!targetHost || busyPhase) return;
        if (advAds.trim() || advAnsys.trim()) {
          await executeConnect("ssh");
          return;
        }
        setBusyPhase("probe");
        setErrState(null);
        try {
          const res = await client.probeTarget({ kind: "ssh", host: targetHost, ssh_options: parseOpts() });
          const p = res.probe || {};
          const ads = p.ads || [];
          const ansys = p.ansysem || [];
          const totalFound = ads.length + ansys.length;
          if (totalFound === 0) {
            setProbeData(p);
            setShowAdv(true);
            handleError(
              Object.assign(new Error(`No ADS/AEDT found on ${targetHost}`), {
                code: "no_eda_found",
                diagnostics: {
                  host: targetHost,
                  probed: p,
                  agent_prompt: `请帮我配置 ${targetHost} 的 EDA Bridge：SSH 已连通 (Python ${p.python_version || "?"})，但默认路径未找到 ADS/AEDT，请帮我查找真实安装路径并配置。`,
                },
              }),
              targetHost,
            );
            return;
          }
          // Multi-version picker when >1 ADS or >1 AEDT exists so user chooses explicitly!
          if (ads.length > 1 || ansys.length > 1) {
            setProbeKind("ssh");
            setProbeData(p);
            setSelAds(ads.length ? [ads[0].root] : []);
            setSelAnsys(ansys.length ? [ansys[0].root] : []);
            if (!advDisplay && p.displays && p.displays.length === 1) setAdvDisplay(p.displays[0]);
            return;
          }
          await executeConnect("ssh", {
            ads_roots: ads.map((a) => a.root),
            ansysem_roots: ansys.map((a) => a.root),
          });
        } catch (err) {
          handleError(err, targetHost);
        } finally {
          setBusyPhase(null);
        }
      };

      const handleLocalSubmit = async () => {
        if (busyPhase) return;
        if (advAds.trim() || advAnsys.trim()) {
          await executeConnect("local");
          return;
        }
        setBusyPhase("probe");
        setErrState(null);
        try {
          const res = await client.probeTarget({ kind: "local" });
          const p = res.probe || {};
          const ads = p.ads || [];
          const ansys = p.ansysem || [];
          if (ads.length + ansys.length === 0) {
            await executeConnect("local");
            return;
          }
          if (ads.length > 1 || ansys.length > 1) {
            setProbeKind("local");
            setProbeData({ ...p, hostname: "localhost" });
            setSelAds(ads.length ? [ads[0].root] : []);
            setSelAnsys(ansys.length ? [ansys[0].root] : []);
            return;
          }
          await executeConnect("local", {
            ads_roots: ads.map((a) => a.root),
            ansysem_roots: ansys.map((a) => a.root),
          });
        } catch (err) {
          handleError(err, "localhost");
        } finally {
          setBusyPhase(null);
        }
      };

      const copyDiagnosticsForAgent = async () => {
        const prompt = errState?.diagnostics?.agent_prompt || errState?.message || "";
        if (!prompt) return;
        await copyToClipboard(prompt);
        setCopied(true);
        if (copyTimer.current) clearTimeout(copyTimer.current);
        copyTimer.current = setTimeout(() => setCopied(false), 2000);
      };

      const togglePick = (list, setter, root) => {
        setter(list.includes(root) ? list.filter((x) => x !== root) : [...list, root]);
      };

      const activeJobs = jobs.filter(
        (j) => j.state === "running" || (j.mode === "live_patch" && j.state === "passed" && !j.accepted && !j.rolled_back),
      );
      const hasGroups = Boolean(batch && batch.groups && batch.groups.length > 0);
      const showComposerStrip = targets.length === 0 || showConnect;

      return React.createElement(
        "div",
        { className: "eda-dock", "data-eda-dock": "vnext" },
        // 1. Connected whisper-quiet status bar
        targets.length > 0 && React.createElement(
          "div",
          { className: "eda-strip eda-connected-strip", "data-eda-state": "connected" },
          React.createElement("span", { className: "eda-mark", title: "EDA Bridge" }, React.createElement(Svg, { d: ICONS.chip })),
          ...targets.map((t) => {
            const meta = shortTargetLabel(t);
            return React.createElement(
              "span",
              { key: t.connection_id, className: "eda-chip", title: `${meta.id} (${meta.host})` },
              React.createElement("span", { className: "eda-dot" }),
              React.createElement("span", null, meta.eda),
              React.createElement("span", { className: "eda-tag eda-trunc" }, meta.host),
              React.createElement(
                "button",
                {
                  type: "button",
                  className: "eda-chip-x",
                  title: `Remove ${meta.id}`,
                  "aria-label": `Remove ${meta.id}`,
                  onClick: () => void client.removeTarget(t.connection_id),
                },
                React.createElement(Svg, { d: ICONS.x, size: 11 }),
              ),
            );
          }),
          React.createElement("span", { className: "eda-spacer" }),
          React.createElement(
            "button",
            {
              type: "button",
              className: `eda-btn eda-btn-icon${showConnect ? " eda-btn-active" : ""}`,
              title: "Add target",
              "aria-label": "Add target",
              onClick: () => { setShowConnect((v) => !v); setProbeData(null); },
            },
            React.createElement(Svg, { d: showConnect ? ICONS.x : ICONS.plus, size: 14 }),
          ),
        ),

        // 2. Single-row icon-first connect strip (empty state or + expanded)
        showComposerStrip && React.createElement(
          "div",
          { className: "eda-strip", "data-eda-state": busyPhase ? "busy" : "connect" },
          React.createElement(
            "span",
            { className: "eda-mark", title: "EDA Bridge" },
            busyPhase ? React.createElement("span", { className: "eda-dot eda-dot-busy" }) : React.createElement(Svg, { d: ICONS.chip }),
          ),
          React.createElement(
            "button",
            {
              type: "button",
              className: "eda-btn",
              disabled: Boolean(busyPhase),
              title: "Connect local ADS / AEDT",
              onClick: () => void handleLocalSubmit(),
            },
            React.createElement(Svg, { d: ICONS.laptop }),
            React.createElement("span", { className: "eda-hide-sm" }, "Local"),
          ),
          React.createElement("span", { className: "eda-div" }),
          React.createElement(
            "div",
            { className: "eda-input-wrap" },
            React.createElement(Svg, { d: ICONS.server, size: 13 }),
            React.createElement("input", {
              className: "eda-input",
              value: host,
              disabled: Boolean(busyPhase),
              placeholder: "user@eda-server",
              "aria-label": "SSH host",
              onChange: (e) => setHost(e.target.value),
              onKeyDown: (e) => { if (e.key === "Enter") { e.preventDefault(); void handleSshSubmit(); } },
            }),
            React.createElement(
              "button",
              {
                type: "button",
                className: "eda-btn eda-btn-primary",
                style: { height: 20, padding: "0 7px", borderRadius: 5 },
                disabled: Boolean(busyPhase) || !host.trim(),
                title: busyPhase === "probe" ? "Probing…" : busyPhase === "deploy" ? "Deploying…" : "Probe & Connect",
                "aria-label": "Connect SSH host",
                onClick: () => void handleSshSubmit(),
              },
              busyPhase
                ? React.createElement("span", { className: "eda-tag", style: { color: "#fff" } }, busyPhase === "probe" ? "…" : "↗")
                : React.createElement(Svg, { d: ICONS.arrow, size: 13 }),
            ),
          ),
          React.createElement(
            "button",
            {
              type: "button",
              className: `eda-btn eda-btn-icon${showAdv ? " eda-btn-active" : ""}`,
              title: "Advanced paths & SSH options",
              "aria-label": "Advanced settings",
              onClick: () => setShowAdv((v) => !v),
            },
            React.createElement(Svg, { d: ICONS.sliders, size: 14 }),
          ),
        ),

        // 3. Multi-version inline picker (shown when probe finds >1 ADS or >1 AEDT)
        probeData && ((probeData.ads?.length || 0) + (probeData.ansysem?.length || 0) > 0) && React.createElement(
          "div",
          { className: "eda-drawer", "data-eda-picker": "multi" },
          React.createElement(
            "div",
            { style: { display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" } },
            React.createElement(Svg, { d: ICONS.server, size: 13 }),
            React.createElement("span", { style: { fontWeight: 600 } }, probeData.hostname || host),
            React.createElement("span", { className: "eda-tag" }, `Py ${probeData.python_version || ""}`),
            ...(probeData.displays || []).slice(0, 3).map((d) => React.createElement(
              "button",
              {
                key: d,
                type: "button",
                className: `eda-chip eda-chip-toggle${advDisplay === d ? " eda-chip-selected" : ""}`,
                title: `X11 DISPLAY ${d}`,
                onClick: () => setAdvDisplay(advDisplay === d ? "" : d),
              },
              React.createElement("span", { className: "eda-tag" }, d),
            )),
            React.createElement(
              "span",
              { className: "eda-picker-actions" },
              React.createElement(
                "button",
                {
                  type: "button",
                  className: "eda-btn eda-btn-primary",
                  disabled: Boolean(busyPhase) || (selAds.length === 0 && selAnsys.length === 0 && !advAds.trim() && !advAnsys.trim()),
                  onClick: () => void executeConnect(probeKind),
                },
                React.createElement(Svg, { d: ICONS.check, size: 13 }),
                React.createElement("span", null, busyPhase === "deploy" ? "…" : `${selAds.length + selAnsys.length}`),
              ),
              React.createElement(
                "button",
                { type: "button", className: "eda-btn eda-btn-icon", onClick: () => setProbeData(null), "aria-label": "Dismiss picker" },
                React.createElement(Svg, { d: ICONS.x, size: 13 }),
              ),
            ),
          ),
          React.createElement(
            "div",
            { style: { display: "flex", gap: 6, flexWrap: "wrap" } },
            ...(probeData.ads || []).map((a) => {
              const on = selAds.includes(a.root);
              return React.createElement(
                "button",
                {
                  key: a.root,
                  type: "button",
                  className: `eda-chip eda-chip-toggle${on ? " eda-chip-selected" : ""}`,
                  title: a.root,
                  onClick: () => togglePick(selAds, setSelAds, a.root),
                },
                on ? React.createElement(Svg, { d: ICONS.check, size: 11 }) : React.createElement("span", { style: { width: 11 } }),
                React.createElement("span", null, a.name),
              );
            }),
            ...(probeData.ansysem || []).map((a) => {
              const on = selAnsys.includes(a.root);
              return React.createElement(
                "button",
                {
                  key: a.root,
                  type: "button",
                  className: `eda-chip eda-chip-toggle${on ? " eda-chip-selected" : ""}`,
                  title: a.root,
                  onClick: () => togglePick(selAnsys, setSelAnsys, a.root),
                },
                on ? React.createElement(Svg, { d: ICONS.check, size: 11 }) : React.createElement("span", { style: { width: 11 } }),
                React.createElement("span", null, a.name || a.env_var),
              );
            }),
          ),
        ),

        // 4. Advanced manual override drawer (HPEESOF_DIR / ANSYSEM_ROOT / Python / SSH opts)
        showAdv && React.createElement(
          "div",
          { className: "eda-drawer", "data-eda-drawer": "advanced" },
          React.createElement(
            "div",
            { className: "eda-grid" },
            React.createElement(
              "label",
              { className: "eda-field" },
              React.createElement("span", { className: "eda-field-label" }, "ADS (HPEESOF_DIR)"),
              React.createElement("div", { className: "eda-input-wrap" }, React.createElement("input", { className: "eda-input", value: advAds, onChange: (e) => setAdvAds(e.target.value), placeholder: "/opt/keysight/ADS2026" })),
            ),
            React.createElement(
              "label",
              { className: "eda-field" },
              React.createElement("span", { className: "eda-field-label" }, "AEDT (ANSYSEM_ROOT)"),
              React.createElement("div", { className: "eda-input-wrap" }, React.createElement("input", { className: "eda-input", value: advAnsys, onChange: (e) => setAdvAnsys(e.target.value), placeholder: "/opt/AnsysEM/v261/AnsysEM" })),
            ),
            React.createElement(
              "label",
              { className: "eda-field" },
              React.createElement("span", { className: "eda-field-label" }, "Python ≥3.10"),
              React.createElement("div", { className: "eda-input-wrap" }, React.createElement("input", { className: "eda-input", value: advPy, onChange: (e) => setAdvPy(e.target.value), placeholder: "/usr/bin/python3.11" })),
            ),
            React.createElement(
              "label",
              { className: "eda-field" },
              React.createElement("span", { className: "eda-field-label" }, "SSH Options / DISPLAY"),
              React.createElement(
                "div",
                { style: { display: "flex", gap: 4 } },
                React.createElement("div", { className: "eda-input-wrap", style: { flex: 2 } }, React.createElement("input", { className: "eda-input", value: advSshOpts, onChange: (e) => setAdvSshOpts(e.target.value), placeholder: "-p 22 -J jump" })),
                React.createElement("div", { className: "eda-input-wrap", style: { flex: 1, minWidth: 54 } }, React.createElement("input", { className: "eda-input", value: advDisplay, onChange: (e) => setAdvDisplay(e.target.value), placeholder: ":4" })),
              ),
            ),
          ),
        ),

        // 5. Failure strip with 1-click Copy-to-Agent diagnostic handoff
        errState && React.createElement(
          "div",
          { className: "eda-err-strip", role: "alert", "data-eda-error": errState.code },
          React.createElement(
            "span",
            { style: { display: "inline-flex", alignItems: "center", gap: 6, minWidth: 0 } },
            React.createElement(Svg, { d: ICONS.alert, size: 14 }),
            React.createElement("span", { className: "eda-trunc", style: { maxWidth: 280 }, title: errState.diagnostics?.stderr || errState.message }, errState.message),
          ),
          React.createElement(
            "span",
            { style: { display: "inline-flex", alignItems: "center", gap: 4 } },
            React.createElement(
              "button",
              {
                type: "button",
                className: "eda-btn",
                style: { color: "inherit", borderColor: "currentColor", height: 22, padding: "0 7px", fontSize: 11 },
                title: "Copy full diagnostics prompt for Agent",
                onClick: () => void copyDiagnosticsForAgent(),
              },
              React.createElement(Svg, { d: copied ? ICONS.check : ICONS.copy, size: 12 }),
              React.createElement("span", null, copied ? "Copied" : "Agent"),
            ),
            React.createElement(
              "button",
              { type: "button", className: "eda-btn eda-btn-icon", style: { color: "inherit", height: 22, width: 22 }, onClick: () => setShowAdv(true), title: "Manual paths" },
              React.createElement(Svg, { d: ICONS.sliders, size: 12 }),
            ),
            React.createElement(
              "button",
              { type: "button", className: "eda-btn eda-btn-icon", style: { color: "inherit", height: 22, width: 22 }, onClick: () => setErrState(null), "aria-label": "Dismiss error" },
              React.createElement(Svg, { d: ICONS.x, size: 12 }),
            ),
          ),
        ),

        // 6. Multi-group StagingBar (when ADS popover pushes A/B groups)
        hasGroups && React.createElement(
          "div",
          { className: "eda-strip", "data-eda-staging": "active" },
          React.createElement("span", { className: "eda-dot eda-dot-warn" }),
          ...batch.groups.map((g) => React.createElement(
            "span",
            { key: g.group_id, className: "eda-chip", title: `${g.cellview} — ${g.note}` },
            React.createElement("strong", null, g.label),
            React.createElement("span", { className: "eda-trunc" }, g.note || g.cellview),
            React.createElement(
              "button",
              { type: "button", className: "eda-chip-x", onClick: () => void client.deleteGroup(g.group_id), "aria-label": `Delete ${g.label}` },
              React.createElement(Svg, { d: ICONS.x, size: 11 }),
            ),
          )),
          React.createElement("span", { className: "eda-spacer" }),
          React.createElement(
            "button",
            { type: "button", className: "eda-btn eda-btn-primary", onClick: () => void client.dispatchBatch(), title: "Dispatch batch to Agent" },
            React.createElement(Svg, { d: ICONS.send, size: 12 }),
            React.createElement("span", { className: "eda-hide-sm" }, "Send"),
          ),
          React.createElement(
            "button",
            { type: "button", className: "eda-btn eda-btn-icon", onClick: () => void client.clearStaging(), title: "Clear staged groups" },
            React.createElement(Svg, { d: ICONS.x, size: 13 }),
          ),
        ),

        // 7. Live Patch / Solve action bar
        ...activeJobs.slice(0, 2).map((job) => React.createElement(
          "div",
          { key: job.job_id, className: "eda-strip", "data-eda-job": job.state },
          React.createElement("span", { className: `eda-dot${job.state === "running" ? " eda-dot-busy" : ""}` }),
          React.createElement("span", { className: "eda-tag" }, `${String(job.eda || "").toUpperCase()}·${job.mode === "live_patch" ? "PATCH" : "SOLVE"}`),
          React.createElement("span", { className: "eda-trunc", style: { maxWidth: 320 } }, job.diff_summary || job.summary),
          React.createElement("span", { className: "eda-spacer" }),
          job.state === "running" && React.createElement(
            "button",
            { type: "button", className: "eda-btn eda-btn-danger", onClick: () => void client.jobAction(job.job_id, "cancel") },
            React.createElement(Svg, { d: ICONS.x, size: 12 }),
          ),
          job.mode === "live_patch" && job.state === "passed" && React.createElement(
            "button",
            { type: "button", className: "eda-btn eda-btn-primary", onClick: () => void client.jobAction(job.job_id, "accept"), title: "Accept live patch (does not auto-save)" },
            React.createElement(Svg, { d: ICONS.check, size: 12 }),
            React.createElement("span", { className: "eda-hide-sm" }, "Accept"),
          ),
          job.mode === "live_patch" && job.rollback_ready && React.createElement(
            "button",
            { type: "button", className: "eda-btn", onClick: () => void client.jobAction(job.job_id, "rollback"), title: `Rollback (${job.rollback_mode})` },
            React.createElement(Svg, { d: ICONS.undo, size: 12 }),
            React.createElement("span", { className: "eda-hide-sm" }, "Revert"),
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
