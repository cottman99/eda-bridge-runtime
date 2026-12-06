(function () {
  const mod = {
    id: "@eda-bridge-runtime/dsh-eda-bridge",
    factory: (require) => {
      var module = { exports: {} };
      var exports = module.exports;
      Object.defineProperty(exports, Symbol.toStringTag, { value: "Module" });

      const React = require("react");
      const { useEffect, useRef, useState } = React;

      const inject = ["slots", "uiConversation", "inputTriggers", "conversation", "sessions"];
      const EDA_LINK_RE = /\[([^\]\n]+)\]\(((?:eda:\/\/(?:c\/[a-z0-9]{6,16}|live\/[A-Za-z0-9._-]+)|mcp-resource:\/\/[^/\s)]+\/[^\s)]+))\)/g;
      const EDA_CHIP_STYLE_ID = "eda-bridge-vnext-chip-css";
      const INFO_REFRESH_MS = 8000;
      const EDA_CHIP_CSS = [
        ".eda-inline-chip{display:inline-flex;align-items:center;gap:5px;padding:1px 8px;margin:0 2px;border-radius:999px;font-size:.88em;line-height:1.45;font-weight:500;vertical-align:baseline;color:var(--dsw-alias-label-primary,#111315);background:var(--dsw-alias-bg-layer-2,rgba(59,130,246,.12));border:1px solid var(--dsw-alias-border-l2,rgba(59,130,246,.28));max-width:340px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}",
        ".eda-inline-chip-tag{font-size:.78em;font-weight:700;letter-spacing:.03em;color:var(--dsw-alias-brand-primary,#2563eb);flex:0 0 auto;}",
        ".eda-inline-chip-label{overflow:hidden;text-overflow:ellipsis;}",
        ".eda-ui-launcher{display:inline-flex;align-items:center;gap:5px;height:28px;padding:0 9px;border-radius:999px;border:1px solid var(--dsw-alias-border-l1,rgba(15,23,42,.12));background:transparent;color:var(--dsw-alias-label-secondary,#475569);font-size:12px;font-weight:500;cursor:pointer;transition:background 120ms ease,color 120ms ease,border-color 120ms ease;}",
        ".eda-ui-launcher:hover{background:var(--dsw-alias-bg-layer-2,rgba(15,23,42,.06));color:var(--dsw-alias-label-primary,#111315);border-color:var(--dsw-alias-border-l2,rgba(15,23,42,.22));}",
        ".eda-ui-dot{width:6px;height:6px;border-radius:50%;background:#22c55e;flex:0 0 auto;}",
        ".eda-ui-dot.offline{background:#94a3b8;}",
      ].join("\n");

      function injectCssOnce() {
        if (typeof document === "undefined") return;
        if (document.getElementById(EDA_CHIP_STYLE_ID)) return;
        const style = document.createElement("style");
        style.id = EDA_CHIP_STYLE_ID;
        style.textContent = EDA_CHIP_CSS;
        document.head.appendChild(style);
      }

      function getInfoUrl(info) {
        const raw = info?.url || info?.api_url || "";
        return String(raw).replace(/\/+$/, "");
      }

      function buildUiUrl(info) {
        const base = getInfoUrl(info);
        if (!base) return null;
        return `${base}/ui${info?.token ? `?token=${encodeURIComponent(info.token)}` : ""}`;
      }

      function parseEdaTag(label) {
        const first = String(label || "").split("·")[0].trim();
        return /^(ADS|DDS|HFSS|AEDT|Virtuoso|Maestro|ViVA)/i.test(first) ? first : "EDA";
      }

      function stripEdaTag(label) {
        const parts = String(label || "").split("·").map((s) => s.trim()).filter(Boolean);
        if (parts.length > 1 && /^(ADS|DDS|HFSS|AEDT|Virtuoso|Maestro|ViVA)/i.test(parts[0])) {
          return parts.slice(1).join(" · ");
        }
        return String(label || "");
      }

      function parseEdaHref(rawHref) {
        let href = String(rawHref || "").trim();
        if (href.startsWith("mcp-resource://")) {
          const slash = href.indexOf("/", 15);
          if (slash < 16) return null;
          let enc = href.slice(slash + 1);
          const q = enc.indexOf("?");
          if (q >= 0) enc = enc.slice(0, q);
          try { href = decodeURIComponent(enc).trim(); } catch { return null; }
        }
        const m = /^eda:\/\/(c\/([a-z0-9]{6,16})|live\/([A-Za-z0-9._-]+))$/.exec(href);
        return m ? { uri: href, id: m[2] || m[3] } : null;
      }

      function findNextUnchippedEdaLink(state) {
        if (!state || typeof state.draft !== "string") return null;
        if (state.phase !== "plain" && state.phase !== "claimed") return null;
        const draft = state.draft;
        if (!draft.includes("](eda://") && !draft.includes("](mcp-resource://")) return null;
        // Avoid coordinate skew if a Lexical QuoteNode is present in the draft.
        if (draft.startsWith("> ") || draft.includes("\n> ")) return null;

        const occs = Array.isArray(state.occurrences)
          ? [...state.occurrences].sort((a, b) => a.offset - b.offset)
          : [];
        const claimToken =
          state.phase === "claimed" && state.claim && typeof state.claim.token === "string"
            ? state.claim.token.trimEnd()
            : "";

        EDA_LINK_RE.lastIndex = 0;
        let m;
        while ((m = EDA_LINK_RE.exec(draft)) !== null) {
          const parsed = parseEdaHref(m[2]);
          if (!parsed) continue;
          const mStart = m.index;
          const mEnd = mStart + m[0].length;
          const covered = occs.some((o) => mStart < o.offset + o.length && mEnd > o.offset);
          if (covered) continue;

          let delta = 0;
          if (claimToken.length > 1 && mStart >= claimToken.length && draft.startsWith(claimToken)) {
            delta += claimToken.length - 1;
          }
          for (const o of occs) {
            if (o.offset + o.length <= mStart) delta += o.length - 1;
          }
          return {
            label: m[1],
            uri: parsed.uri,
            id: parsed.id,
            full: m[0],
            detectStart: mStart - delta,
            detectEnd: mEnd - delta,
            draftRev: state.draftRev,
          };
        }
        return null;
      }

      async function fetchRuntimeInfo() {
        try {
          const res = await fetch("/api/eda-bridge/info", { cache: "no-store" });
          if (!res.ok) return null;
          return await res.json();
        } catch {
          return null;
        }
      }

      async function fetchJson(info, path) {
        const base = getInfoUrl(info);
        if (!base) return { status: 0, data: null };
        const headers = info?.token ? { Authorization: `Bearer ${info.token}` } : {};
        try {
          const res = await fetch(`${base}${path}`, { headers, cache: "no-store" });
          return { status: res.status, data: res.ok ? await res.json() : null };
        } catch {
          return { status: 0, data: null };
        }
      }

      async function fetchRecentContexts(info, limit = 20) {
        const { data } = await fetchJson(info, `/v1/contexts?limit=${limit}`);
        return Array.isArray(data?.contexts) ? data.contexts : [];
      }

      const edaUserTextRule = {
        id: "eda",
        order: 15,
        match(text, from) {
          const re = new RegExp(EDA_LINK_RE.source, "g");
          re.lastIndex = from;
          let m;
          while ((m = re.exec(text)) !== null) {
            const parsed = parseEdaHref(m[2]);
            if (!parsed) continue;
            return {
              id: "eda",
              start: m.index,
              end: m.index + m[0].length,
              data: { label: m[1], uri: parsed.uri, contextId: parsed.id },
            };
          }
          return undefined;
        },
      };

      function EdaInlineUserChip({ node, raw }) {
        const label = node?.data?.label || raw || "EDA";
        const uri = node?.data?.uri || "";
        return React.createElement(
          "span",
          { className: "eda-inline-chip", title: `${label} (${uri})`, "data-eda-uri": uri },
          React.createElement("span", { className: "eda-inline-chip-tag" }, parseEdaTag(label)),
          React.createElement("span", { className: "eda-inline-chip-label" }, stripEdaTag(label)),
        );
      }

      function createComposerBridge(ctx) {
        return function EdaComposerBridge({ sessionId, useInput }) {
          const inputState = typeof useInput === "function" ? useInput((s) => s) : null;
          const attemptedRef = useRef("");
          const [info, setInfo] = useState(null);

          useEffect(() => {
            let active = true;
            const refresh = () => {
              fetchRuntimeInfo().then((data) => {
                if (!active) return;
                const next = data && getInfoUrl(data) ? data : null;
                setInfo((prev) =>
                  getInfoUrl(prev) === getInfoUrl(next) && (prev?.token || "") === (next?.token || "") ? prev : next,
                );
              });
            };
            refresh();
            const timer = setInterval(refresh, INFO_REFRESH_MS);
            if (typeof window !== "undefined") window.addEventListener("focus", refresh);
            return () => {
              active = false;
              clearInterval(timer);
              if (typeof window !== "undefined") window.removeEventListener("focus", refresh);
            };
          }, []);

          useEffect(() => {
            if (!sessionId || !inputState) return;
            const hit = findNextUnchippedEdaLink(inputState);
            if (!hit) return;
            const attemptKey = `${sessionId}:${hit.draftRev}:${hit.detectStart}:${hit.uri}`;
            if (attemptedRef.current === attemptKey) return;
            attemptedRef.current = attemptKey;

            try {
              const binding = ctx.sessions?.binding?.(sessionId);
              if (!binding?.ctx) return;
              const sessionInput = ctx.conversation?.input?.for?.(binding.ctx);
              if (!sessionInput || typeof sessionInput.insertReference !== "function") return;
              sessionInput.insertReference(
                { source: "eda", ref: hit.full, label: hit.label, clipboardText: hit.full },
                { start: hit.detectStart, end: hit.detectEnd, draftRev: hit.draftRev },
              );
            } catch (err) {
              console.warn("[dsh-eda-bridge] insertReference skipped:", err);
            }
          }, [sessionId, inputState?.draftRev, inputState?.draft, inputState?.phase]);

          const uiUrl = buildUiUrl(info);
          const onClick = async () => {
            if (uiUrl && typeof window !== "undefined") {
              window.open(uiUrl, "_blank", "noopener,noreferrer");
              return;
            }
            const fresh = await fetchRuntimeInfo();
            const nextUrl = buildUiUrl(fresh);
            if (nextUrl) {
              setInfo(fresh);
              if (typeof window !== "undefined") window.open(nextUrl, "_blank", "noopener,noreferrer");
            }
          };

          return React.createElement(
            "button",
            {
              type: "button",
              className: "eda-ui-launcher",
              title: uiUrl ? "Open EDA Runtime Console (Connections & Jobs)" : "EDA Runtime starting...",
              onClick,
            },
            React.createElement("span", { className: `eda-ui-dot${uiUrl ? "" : " offline"}` }),
            React.createElement("span", null, "EDA"),
          );
        };
      }

      function createEdaTriggerSource() {
        let cachedInfo = null;
        return {
          trigger: "@",
          name: "eda",
          order: -5,
          async candidates(_session, req) {
            if (!getInfoUrl(cachedInfo)) cachedInfo = await fetchRuntimeInfo();
            const rawQuery = String(req?.query || "").trim();
            const mPath = `/v1/mentions?query=${encodeURIComponent(rawQuery)}&limit=15`;
            let mRes = await fetchJson(cachedInfo, mPath);
            if (!mRes.data && mRes.status !== 404) {
              cachedInfo = await fetchRuntimeInfo();
              mRes = await fetchJson(cachedInfo, mPath);
            }
            if (Array.isArray(mRes.data?.items)) {
              return mRes.data.items.slice(0, 15).map((item) => {
                const label = item.title || item.label || item.resourceUri || "EDA";
                const uri = item.resourceUri || item.uri || "";
                const markdown = item.copy_link || item.markdown || `[${label}](${uri})`;
                const desc = String(item.subtitle || "").trim();
                return {
                  name: label,
                  ...(desc ? { description: desc } : {}),
                  section: "EDA",
                  value: JSON.stringify({ label, uri, markdown }),
                };
              });
            }
            let cRes = await fetchJson(cachedInfo, "/v1/contexts?limit=25");
            if (!cRes.data) {
              cachedInfo = await fetchRuntimeInfo();
              cRes = await fetchJson(cachedInfo, "/v1/contexts?limit=25");
            }
            const q = rawQuery.toLowerCase();
            return (Array.isArray(cRes.data?.contexts) ? cRes.data.contexts : [])
              .filter((item) => !q || `${item.label || ""} ${item.eda || ""} ${item.hostname || ""} ${item.design_or_cellview || ""} ${item.id || ""}`.toLowerCase().includes(q))
              .slice(0, 15)
              .map((item) => {
                const label = item.label || `${item.eda || "EDA"} · ${item.id}`;
                const uri = item.uri || `eda://c/${item.id}`;
                const markdown = item.copy_link || item.markdown || `[${label}](${uri})`;
                const desc = [item.eda_version, item.design_or_cellview, item.hostname].filter(Boolean).join(" · ");
                return { name: label, ...(desc ? { description: desc } : {}), section: "EDA", value: JSON.stringify({ label, uri, markdown }) };
              });
          },
          onPick({ candidate }) {
            try {
              const parsed = JSON.parse(candidate.value);
              if (!parsed?.markdown || !parsed?.label) return undefined;
              return {
                insert: {
                  source: "eda",
                  ref: parsed.markdown,
                  label: parsed.label,
                  clipboardText: parsed.markdown,
                },
              };
            } catch {
              return undefined;
            }
          },
          codec: {
            clipboardText: (ref) => ref,
            serialize: (ref) => Promise.resolve(ref),
          },
        };
      }

      function apply(ctx) {
        injectCssOnce();

        ctx.effect(() => ctx.uiConversation.userText.register(edaUserTextRule), "eda-bridge: user-text rule");
        ctx.slots.inject("conversation.user.text.node", () =>
          ctx.slots.register(
            { name: "conversation.user.text.node", key: "eda", priority: 100 },
            EdaInlineUserChip,
          ),
        );

        ctx.effect(() => ctx.inputTriggers.registerSource(createEdaTriggerSource()), "eda-bridge: @ trigger source");

        const EdaComposerBridge = createComposerBridge(ctx);
        ctx.slots.inject("conversation.input.left", () =>
          ctx.slots.register(
            { name: "conversation.input.left", id: "eda-bridge", order: 80, inject: () => ({}) },
            EdaComposerBridge,
          ),
        );
      }

      exports.apply = apply;
      exports.inject = inject;
      exports.parseEdaHref = parseEdaHref;
      exports.findNextUnchippedEdaLink = findNextUnchippedEdaLink;
      exports.edaUserTextRule = edaUserTextRule;
      exports.createEdaTriggerSource = createEdaTriggerSource;
      exports.fetchRecentContexts = fetchRecentContexts;
      exports.getInfoUrl = getInfoUrl;
      return module.exports;
    },
  };

  if (typeof window !== "undefined" && window.__ModuleLoader__) {
    window.__ModuleLoader__.load(mod);
  } else if (typeof module !== "undefined" && module.exports) {
    module.exports = mod;
  }
})();
