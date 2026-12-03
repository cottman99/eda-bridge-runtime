window.__ModuleLoader__.load({
  id: "@eda-bridge-runtime/dsh-eda-bridge",
  factory: (require) => {
    var module = { exports: {} };
    var exports = module.exports;
    Object.defineProperty(exports, Symbol.toStringTag, { value: "Module" });
    const React = require("react");
    const { useEffect, useRef, useState } = React;
    let createPortal = null;
    try {
      const ReactDOM = require("react-dom");
      createPortal = ReactDOM?.createPortal || ReactDOM?.default?.createPortal || null;
    } catch {}

    const inject = ["slots"];

    const DOCK_CSS = `
.eda-dock {
  --eda-bg: var(--dsw-alias-bg-layer-1, #f8fafc);
  --eda-bg-2: var(--dsw-alias-bg-layer-2, #f1f5f9);
  --eda-card: var(--dsw-alias-bg-base, #ffffff);
  --eda-border: var(--dsw-alias-border-l1, rgba(15, 23, 42, 0.12));
  --eda-border-2: var(--dsw-alias-border-l2, rgba(15, 23, 42, 0.22));
  --eda-fg: var(--dsw-alias-label-primary, #111315);
  --eda-fg-2: var(--dsw-alias-label-secondary, #475569);
  --eda-fg-3: var(--dsw-alias-label-tertiary, #64748b);
  --eda-hover: var(--dsw-alias-interactive-bg-hover, rgba(15, 23, 42, 0.06));
  --eda-brand: #111315;
  --eda-brand-h: #272b30;
  --eda-accent: #0098dc;
  --eda-ok: #16a34a;
  --eda-warn: #d97706;
  --eda-err: #dc2626;
  --eda-font: var(--dsw-font-family, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif);
  --eda-mono: var(--ds-font-family-code, ui-monospace, SFMono-Regular, Menlo, monospace);
  --eda-ease: cubic-bezier(0.2, 0.8, 0.2, 1);
}
/* Self-contained guaranteed-opaque modal palette (never depends on #root CSS vars when portaled to body) */
.eda-backdrop {
  --eda-bg: #f3f4f6;
  --eda-bg-2: #e5e7eb;
  --eda-card: #ffffff;
  --eda-border: #d4d8df;
  --eda-border-2: #b8bec9;
  --eda-fg: #111315;
  --eda-fg-2: #374151;
  --eda-fg-3: #6b7280;
  --eda-hover: #eceef1;
  --eda-brand: #111315;
  --eda-brand-h: #272b30;
  --eda-accent: #0098dc;
  --eda-ok: #16a34a;
  --eda-warn: #b45309;
  --eda-err: #b91c1c;
  --eda-font: -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif;
  --eda-mono: ui-monospace, SFMono-Regular, "JetBrains Mono", Consolas, monospace;
  --eda-ease: cubic-bezier(0.2, 0.8, 0.2, 1);
}
.eda-backdrop.eda-dark {
  --eda-bg: #181b20;
  --eda-bg-2: #22262e;
  --eda-card: #111317;
  --eda-border: #2a2f38;
  --eda-border-2: #3b4250;
  --eda-fg: #f3f4f6;
  --eda-fg-2: #cbd5e1;
  --eda-fg-3: #94a3b8;
  --eda-hover: #242933;
  --eda-brand: #0098dc;
  --eda-brand-h: #0284c7;
  --eda-accent: #38bdf8;
}
.eda-dock {
  position: relative;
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
}
.eda-dock *, .eda-dock *::before, .eda-dock *::after,
.eda-backdrop *, .eda-backdrop *::before, .eda-backdrop *::after { box-sizing: border-box; }

/* L0: Whisper-quiet single-line composer bar */
.eda-l0 {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  min-height: 30px;
  container-type: inline-size;
}
.eda-pill {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  height: 28px;
  max-width: calc(100% - 36px);
  padding: 0 10px;
  border-radius: 999px;
  border: 1px solid var(--eda-border);
  background: var(--eda-bg);
  color: var(--eda-fg);
  font: inherit;
  font-weight: 500;
  cursor: pointer;
  transition: border-color 150ms var(--eda-ease), background 150ms var(--eda-ease);
}
.eda-pill:hover, .eda-pill[aria-expanded="true"] {
  border-color: var(--eda-border-2);
  background: var(--eda-card);
}
.eda-pill-locked {
  border-color: color-mix(in srgb, var(--eda-warn) 55%, var(--eda-border));
}
.eda-dot {
  width: 6px; height: 6px; border-radius: 999px; flex: 0 0 auto;
  background: var(--eda-ok);
}
.eda-dot-off { background: var(--eda-fg-3); opacity: 0.55; }
.eda-dot-warn { background: var(--eda-warn); }
.eda-dot-err { background: var(--eda-err); }
.eda-dot-busy { background: var(--eda-brand); animation: eda-pulse 1.1s ease-in-out infinite; }
.eda-trunc { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; }
.eda-muted { color: var(--eda-fg-3); font-family: var(--eda-mono); font-size: 11px; }
.eda-btn {
  display: inline-flex; align-items: center; justify-content: center; gap: 5px;
  height: 26px; padding: 0 9px; border-radius: 7px;
  border: 1px solid transparent; background: transparent;
  color: var(--eda-fg-2); font: inherit; font-weight: 500; white-space: nowrap;
  text-decoration: none;
  cursor: pointer; transition: background 140ms var(--eda-ease), color 140ms var(--eda-ease), border-color 140ms var(--eda-ease);
}
.eda-btn:hover:not(:disabled) { background: var(--eda-hover); color: var(--eda-fg); }
.eda-btn:disabled { opacity: 0.45; cursor: not-allowed; }
.eda-btn-icon { width: 26px; padding: 0; }
.eda-btn-out { border-color: var(--eda-border-2, #b8bec9); background: var(--eda-card, #ffffff); color: var(--eda-fg, #111315); }
.eda-btn-pri { background: var(--eda-brand, #111315); color: #ffffff; border-color: var(--eda-brand, #111315); }
.eda-btn-pri:hover:not(:disabled) { background: var(--eda-brand-h, #272b30); color: #ffffff; }
.eda-btn-danger { color: var(--eda-err, #b91c1c); }
.eda-btn-danger:hover:not(:disabled) { background: rgba(220,38,38,0.10); color: var(--eda-err, #b91c1c); }
.eda-btn-active { background: color-mix(in srgb, var(--eda-brand, #111315) 12%, transparent); color: var(--eda-brand, #111315); border-color: color-mix(in srgb, var(--eda-brand, #111315) 35%, transparent); }

/* Transient strips (StagingBar / PatchCard) */
.eda-strip {
  display: flex; align-items: center; gap: 6px; flex-wrap: wrap;
  min-height: 34px; padding: 4px 8px;
  border-radius: var(--dsw-radius-lg, 11px);
  background: var(--eda-bg); border: 1px solid var(--eda-border);
}
.eda-chip {
  display: inline-flex; align-items: center; gap: 5px;
  height: 23px; padding: 0 8px; border-radius: 999px;
  border: 1px solid var(--eda-border); background: var(--eda-card);
  color: var(--eda-fg); font-size: 11.5px; font-weight: 500; max-width: 100%;
}
.eda-chip-x {
  display: inline-flex; align-items: center; justify-content: center;
  width: 15px; height: 15px; border-radius: 999px; border: none;
  background: transparent; color: var(--eda-fg-3); cursor: pointer; padding: 0; margin-right: -3px;
}
.eda-chip-x:hover { background: var(--eda-hover); color: var(--eda-fg); }
.eda-tag { font-family: var(--eda-mono); font-size: 10.5px; color: var(--eda-fg-3); }
.eda-spacer { flex: 1 1 auto; }

/* L1: Floating Topology & Focus Popover */
.eda-pop {
  position: absolute;
  left: var(--dsh-composer-dock-inset, 14px);
  bottom: calc(100% + 6px);
  width: min(410px, calc(100% - 28px));
  background: var(--eda-card);
  border: 1px solid var(--eda-border-2);
  border-radius: 13px;
  box-shadow: 0 18px 46px rgba(15, 23, 42, 0.16), 0 4px 12px rgba(15, 23, 42, 0.06);
  z-index: 60;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}
.eda-pop-hd {
  display: flex; align-items: center; justify-content: space-between; gap: 6px;
  padding: 8px 10px; border-bottom: 1px solid var(--eda-border);
  background: var(--eda-bg);
}
.eda-pop-body {
  max-height: 268px; overflow-y: auto; padding: 8px;
  display: flex; flex-direction: column; gap: 8px;
}
.eda-node-grp { display: flex; flex-direction: column; gap: 3px; }
.eda-node-hd {
  display: flex; align-items: center; justify-content: space-between; gap: 6px;
  padding: 2px 6px; font-size: 11px; font-weight: 700; color: var(--eda-fg-3);
  text-transform: uppercase; letter-spacing: 0.04em;
}
.eda-inst-row {
  display: flex; align-items: center; justify-content: space-between; gap: 8px;
  width: 100%; padding: 6px 8px; border-radius: 8px;
  border: 1px solid transparent; background: transparent;
  color: var(--eda-fg); font: inherit; text-align: left; cursor: pointer;
}
.eda-inst-row:hover { background: var(--eda-hover); }
.eda-inst-row.sel {
  background: color-mix(in srgb, var(--eda-brand) 10%, transparent);
  border-color: color-mix(in srgb, var(--eda-brand) 36%, transparent);
}
.eda-pop-ft {
  display: flex; align-items: center; justify-content: space-between; gap: 6px;
  padding: 7px 10px; border-top: 1px solid var(--eda-border); background: var(--eda-bg);
}

/* L2: Dedicated Environment Center Modal */
.eda-backdrop {
  position: fixed; inset: 0; z-index: 2147483640;
  background: rgba(15, 23, 42, 0.45);
  backdrop-filter: blur(4px);
  display: flex; align-items: center; justify-content: center;
  padding: 20px;
  font-family: var(--eda-font);
  font-size: 12.5px;
  line-height: 1.4;
  color: var(--eda-fg);
}
.eda-modal {
  width: min(740px, 100%);
  max-height: min(560px, calc(100vh - 40px));
  background: var(--eda-card, #ffffff);
  color: var(--eda-fg, #111315);
  border: 1px solid var(--eda-border-2, #b8bec9);
  border-radius: 12px;
  box-shadow: 0 24px 64px rgba(15, 23, 42, 0.28), 0 4px 16px rgba(15, 23, 42, 0.10);
  display: flex; flex-direction: column; overflow: hidden;
}
.eda-modal-hd {
  display: flex; align-items: center; justify-content: space-between; gap: 10px;
  padding: 12px 16px; border-bottom: 1px solid var(--eda-border, #d4d8df);
  background: var(--eda-bg, #f3f4f6);
}
.eda-modal-bd {
  flex: 1; min-height: 0; display: grid; grid-template-columns: 210px 1fr; overflow: hidden;
  background: var(--eda-card, #ffffff);
}
@media (max-width: 620px) {
  .eda-modal-bd { grid-template-columns: 1fr; overflow-y: auto; }
}
.eda-modal-nav {
  border-right: 1px solid var(--eda-border, #d4d8df);
  background: var(--eda-bg, #f3f4f6);
  padding: 10px; display: flex; flex-direction: column; gap: 6px; overflow-y: auto;
}
.eda-modal-main {
  padding: 14px 16px; overflow-y: auto; display: flex; flex-direction: column; gap: 10px;
  background: var(--eda-card, #ffffff);
}
.eda-nav-btn {
  display: flex; align-items: center; justify-content: space-between; gap: 6px;
  width: 100%; padding: 8px 9px; border-radius: 8px;
  border: 1px solid transparent; background: transparent;
  color: var(--eda-fg); font: inherit; text-align: left; cursor: pointer;
}
.eda-nav-btn:hover { background: var(--eda-hover); }
.eda-nav-btn.on {
  background: var(--eda-card, #ffffff); border-color: var(--eda-border-2, #b8bec9);
  box-shadow: 0 1px 3px rgba(0,0,0,0.06); font-weight: 600;
}
.eda-seg {
  display: inline-flex; gap: 3px; padding: 3px; border-radius: 9px;
  background: var(--eda-bg-2, #e5e7eb); width: fit-content;
}
.eda-seg button {
  border: 0; background: transparent; padding: 5px 11px; border-radius: 7px;
  font: inherit; font-weight: 600; color: var(--eda-fg-2, #374151); cursor: pointer;
}
.eda-seg button.on { background: var(--eda-card, #ffffff); color: var(--eda-fg, #111315); box-shadow: 0 1px 2px rgba(0,0,0,0.08); }
.eda-inp-row { display: flex; gap: 6px; align-items: center; }
.eda-inp {
  flex: 1; min-width: 0; height: 30px; padding: 0 10px;
  border-radius: 8px; border: 1px solid var(--eda-border-2, #b8bec9);
  background: var(--eda-card, #ffffff); color: var(--eda-fg, #111315);
  font-family: var(--eda-mono); font-size: 12px; outline: none;
}
.eda-inp:focus { border-color: var(--eda-brand, #111315); }
.eda-card {
  display: flex; align-items: center; justify-content: space-between; gap: 10px;
  padding: 10px 12px; border: 1px solid var(--eda-border, #d4d8df); border-radius: 10px;
  background: var(--eda-bg, #f3f4f6);
}
.eda-card.sel {
  border-color: var(--eda-brand, #111315);
  background: color-mix(in srgb, var(--eda-brand, #111315) 8%, var(--eda-card, #ffffff));
}
.eda-err-strip {
  display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap;
  padding: 8px 10px; border-radius: 9px;
  background: rgba(220, 38, 38, 0.08); border: 1px solid rgba(220, 38, 38, 0.28);
  color: var(--eda-err); font-size: 11.5px;
}
@container (max-width: 440px) { .eda-hide-sm { display: none; } }
@keyframes eda-pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.35; } }
`;

    const MODAL_SHADOW_CSS = `
:host { all: initial; }
.eda-backdrop {
  --eda-bg: #f3f4f6;
  --eda-bg-2: #e5e7eb;
  --eda-card: #ffffff;
  --eda-border: #d4d8df;
  --eda-border-2: #b8bec9;
  --eda-fg: #111315;
  --eda-fg-2: #374151;
  --eda-fg-3: #6b7280;
  --eda-hover: #eceef1;
  --eda-brand: #111315;
  --eda-brand-h: #272b30;
  --eda-accent: #0098dc;
  --eda-ok: #16a34a;
  --eda-warn: #b45309;
  --eda-err: #b91c1c;
  --eda-font: -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif;
  --eda-mono: ui-monospace, SFMono-Regular, "JetBrains Mono", Consolas, monospace;
  --eda-ease: cubic-bezier(0.2, 0.8, 0.2, 1);
  position: fixed; inset: 0; z-index: 2147483640;
  background: rgba(15, 23, 42, 0.45);
  backdrop-filter: blur(4px);
  display: flex; align-items: center; justify-content: center;
  padding: 20px;
  font-family: var(--eda-font);
  font-size: 12.5px;
  line-height: 1.4;
  color: var(--eda-fg);
}
.eda-backdrop.eda-dark {
  --eda-bg: #181b20;
  --eda-bg-2: #22262e;
  --eda-card: #111317;
  --eda-border: #2a2f38;
  --eda-border-2: #3b4250;
  --eda-fg: #f3f4f6;
  --eda-fg-2: #cbd5e1;
  --eda-fg-3: #94a3b8;
  --eda-hover: #242933;
  --eda-brand: #0098dc;
  --eda-brand-h: #0284c7;
  --eda-accent: #38bdf8;
}
.eda-backdrop *, .eda-backdrop *::before, .eda-backdrop *::after { box-sizing: border-box; }
.eda-dot { width: 6px; height: 6px; border-radius: 999px; flex: 0 0 auto; background: var(--eda-ok); }
.eda-dot-off { background: var(--eda-fg-3); opacity: 0.55; }
.eda-dot-warn { background: var(--eda-warn); }
.eda-dot-err { background: var(--eda-err); }
.eda-trunc { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; }
.eda-muted { color: var(--eda-fg-3); font-family: var(--eda-mono); font-size: 11px; }
.eda-tag { font-family: var(--eda-mono); font-size: 10.5px; color: var(--eda-fg-3); }
.eda-btn {
  display: inline-flex; align-items: center; justify-content: center; gap: 5px;
  height: 26px; padding: 0 9px; border-radius: 7px;
  border: 1px solid transparent; background: transparent;
  color: var(--eda-fg-2); font: inherit; font-weight: 500; white-space: nowrap;
  text-decoration: none; cursor: pointer;
  transition: background 140ms var(--eda-ease), color 140ms var(--eda-ease), border-color 140ms var(--eda-ease);
}
.eda-btn:hover:not(:disabled) { background: var(--eda-hover); color: var(--eda-fg); }
.eda-btn:disabled { opacity: 0.45; cursor: not-allowed; }
.eda-btn-icon { width: 26px; padding: 0; }
.eda-btn-out { border-color: var(--eda-border-2); background: var(--eda-card); color: var(--eda-fg); }
.eda-btn-pri { background: var(--eda-brand); color: #ffffff; border-color: var(--eda-brand); }
.eda-btn-pri:hover:not(:disabled) { background: var(--eda-brand-h); color: #ffffff; }
.eda-btn-danger { color: var(--eda-err); }
.eda-btn-danger:hover:not(:disabled) { background: rgba(220,38,38,0.10); color: var(--eda-err); }
.eda-modal {
  width: min(740px, 100%);
  max-height: min(560px, calc(100vh - 40px));
  background: var(--eda-card);
  color: var(--eda-fg);
  border: 1px solid var(--eda-border-2);
  border-radius: 12px;
  box-shadow: 0 24px 64px rgba(15, 23, 42, 0.28), 0 4px 16px rgba(15, 23, 42, 0.10);
  display: flex; flex-direction: column; overflow: hidden;
}
.eda-modal-hd {
  display: flex; align-items: center; justify-content: space-between; gap: 10px;
  padding: 12px 16px; border-bottom: 1px solid var(--eda-border); background: var(--eda-bg);
}
.eda-modal-bd {
  flex: 1; min-height: 0; display: grid; grid-template-columns: 210px 1fr; overflow: hidden;
  background: var(--eda-card);
}
@media (max-width: 620px) { .eda-modal-bd { grid-template-columns: 1fr; overflow-y: auto; } }
.eda-modal-nav {
  border-right: 1px solid var(--eda-border); background: var(--eda-bg);
  padding: 10px; display: flex; flex-direction: column; gap: 6px; overflow-y: auto;
}
.eda-modal-main {
  padding: 14px 16px; overflow-y: auto; display: flex; flex-direction: column; gap: 10px;
  background: var(--eda-card);
}
.eda-nav-btn {
  display: flex; align-items: center; justify-content: space-between; gap: 6px;
  width: 100%; padding: 8px 9px; border-radius: 8px;
  border: 1px solid transparent; background: transparent;
  color: var(--eda-fg); font: inherit; text-align: left; cursor: pointer;
}
.eda-nav-btn:hover { background: var(--eda-hover); }
.eda-nav-btn.on {
  background: var(--eda-card); border-color: var(--eda-border-2);
  box-shadow: 0 1px 3px rgba(0,0,0,0.06); font-weight: 600;
}
.eda-seg {
  display: inline-flex; gap: 3px; padding: 3px; border-radius: 9px;
  background: var(--eda-bg-2); width: fit-content;
}
.eda-seg button {
  border: 0; background: transparent; padding: 5px 11px; border-radius: 7px;
  font: inherit; font-weight: 600; color: var(--eda-fg-2); cursor: pointer;
}
.eda-seg button.on { background: var(--eda-card); color: var(--eda-fg); box-shadow: 0 1px 2px rgba(0,0,0,0.08); }
.eda-inp-row { display: flex; gap: 6px; align-items: center; }
.eda-inp {
  flex: 1; min-width: 0; height: 30px; padding: 0 10px;
  border-radius: 8px; border: 1px solid var(--eda-border-2);
  background: var(--eda-card); color: var(--eda-fg);
  font-family: var(--eda-mono); font-size: 12px; outline: none;
}
.eda-inp:focus { border-color: var(--eda-brand); }
.eda-card {
  display: flex; align-items: center; justify-content: space-between; gap: 10px;
  padding: 10px 12px; border: 1px solid var(--eda-border); border-radius: 10px;
  background: var(--eda-bg); color: var(--eda-fg);
}
.eda-card.sel {
  border-color: var(--eda-brand);
  background: color-mix(in srgb, var(--eda-brand) 8%, var(--eda-card));
}
.eda-err-strip {
  display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap;
  padding: 8px 10px; border-radius: 9px;
  background: rgba(220, 38, 38, 0.08); border: 1px solid rgba(220, 38, 38, 0.28);
  color: var(--eda-err); font-size: 11.5px;
}
@media (max-width: 440px) { .eda-hide-sm { display: none; } }
`;

    function getModalShadowMount() {
      if (typeof document === "undefined" || !document.body) return null;
      let host = document.getElementById("eda-bridge-modal-host");
      if (!host) {
        host = document.createElement("div");
        host.id = "eda-bridge-modal-host";
        document.body.appendChild(host);
      }
      if (typeof host.attachShadow === "function") {
        const root = host.shadowRoot || host.attachShadow({ mode: "open" });
        let styleEl = root.getElementById("eda-modal-shadow-css");
        if (!styleEl) {
          styleEl = document.createElement("style");
          styleEl.id = "eda-modal-shadow-css";
          root.appendChild(styleEl);
        }
        if (styleEl.textContent !== MODAL_SHADOW_CSS) styleEl.textContent = MODAL_SHADOW_CSS;
        let mount = root.querySelector(".eda-shadow-mount");
        if (!mount) {
          mount = document.createElement("div");
          mount.className = "eda-shadow-mount";
          root.appendChild(mount);
        }
        return mount;
      }
      return host;
    }

    function injectCssOnce() {
      if (typeof document === "undefined") return;
      let el = document.getElementById("eda-dock-css");
      if (!el) {
        el = document.createElement("style");
        el.id = "eda-dock-css";
      }
      if (el.textContent !== DOCK_CSS) el.textContent = DOCK_CSS;
      if (el.parentNode !== document.head || document.head.lastElementChild !== el) {
        document.head.appendChild(el);
      }
    }

    function isDarkThemeHost() {
      if (typeof document === "undefined") return false;
      const root = document.documentElement;
      const body = document.body;
      const attr = `${root?.getAttribute("data-theme") || ""} ${body?.getAttribute("data-theme") || ""} ${root?.className || ""} ${body?.className || ""}`.toLowerCase();
      if (attr.includes("dark")) return true;
      if (attr.includes("light")) return false;
      try {
        const bg = getComputedStyle(body).backgroundColor || "";
        const m = bg.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/);
        if (m) {
          const lum = 0.2126 * Number(m[1]) + 0.7152 * Number(m[2]) + 0.0722 * Number(m[3]);
          return lum < 110;
        }
      } catch {}
      return false;
    }

    function Svg({ d, size = 14 }) {
      return React.createElement(
        "svg",
        {
          width: size, height: size, viewBox: "0 0 24 24", fill: "none",
          stroke: "currentColor", strokeWidth: 1.85, strokeLinecap: "round", strokeLinejoin: "round",
          style: { flex: "0 0 auto", display: "block" },
        },
        ...(Array.isArray(d) ? d : [d]).map((p, i) => React.createElement("path", { key: i, d: p })),
      );
    }

    const ICONS = {
      chip: ["M9 9h6v6H9z", "M5 5h14v14H5z", "M9 2v3", "M15 2v3", "M9 19v3", "M15 19v3", "M2 9h3", "M2 15h3", "M19 9h3", "M19 15h3"],
      chevDown: "M6 9l6 6 6-6",
      gear: ["M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z", "M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"],
      lock: ["M7 11V7a5 5 0 0 1 10 0v4", "M5 11h14v10H5z"],
      unlock: ["M7 11V7a5 5 0 0 1 9.9-1", "M5 11h14v10H5z"],
      refresh: ["M21 12a9 9 0 1 1-2.64-6.36", "M21 3v6h-6"],
      plus: ["M12 5v14", "M5 12h14"],
      x: ["M18 6L6 18", "M6 6l12 12"],
      check: "M20 6L9 17l-5-5",
      send: ["M22 2L11 13", "M22 2l-7 20-4-9-9-4 20-7z"],
      undo: ["M3 7v6h6", "M21 17a9 9 0 0 0-15-6.7L3 13"],
      spark: "M12 3l2.2 6.2L20 12l-5.8 2.8L12 21l-2.2-6.2L4 12l5.8-2.8z",
      copy: ["M9 9h11v11H9z", "M5 15H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v1"],
      alert: ["M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z", "M12 9v4", "M12 17h.01"],
      sliders: ["M4 21v-7", "M4 10V3", "M12 21v-9", "M12 8V3", "M20 21v-5", "M20 12V3", "M1 14h6", "M9 8h6", "M17 16h6"],
      arrow: ["M5 12h14", "M13 6l6 6-6 6"],
      trash: ["M3 6h18", "M8 6V4h8v2", "M6 6l1 14h10l1-14"],
      ext: ["M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6", "M15 3h6v6", "M10 14L21 3"],
    };

    function createBrowserClient(apiUrl, token) {
      const base = apiUrl.replace(/\/+$/, "");
      const req = async (p, init = {}) => {
        const headers = { Authorization: `Bearer ${token}`, ...(init.headers || {}) };
        if (init.body !== undefined && !headers["Content-Type"]) headers["Content-Type"] = "application/json";
        const resp = await fetch(`${base}${p}`, { ...init, headers });
        const text = await resp.text();
        let data = {};
        try { data = text ? JSON.parse(text) : {}; } catch { data = { error: text }; }
        if (!resp.ok) {
          const err = new Error(String(data?.error?.message || data?.error || `HTTP ${resp.status}`));
          err.code = data?.error?.code || `http_${resp.status}`;
          err.diagnostics = data?.diagnostics || null;
          throw err;
        }
        return data;
      };
      return {
        apiUrl: base,
        token,
        uiUrl: `${base}/ui?token=${encodeURIComponent(token)}`,
        fetchTopology: (refresh = false) => req(`/v1/topology${refresh ? "?refresh=1" : ""}`),
        fetchStaging: () => req("/v1/staging"),
        fetchJobs: () => req("/v1/jobs?limit=10"),
        probeTarget: (body) => req("/v1/targets/probe", { method: "POST", body: JSON.stringify(body) }),
        connectTarget: (body) => req("/v1/targets/connect", { method: "POST", body: JSON.stringify(body) }),
        removeTarget: (cid) => req(`/v1/targets/${encodeURIComponent(cid)}`, { method: "DELETE" }),
        removeNode: (nid) => req(`/v1/nodes/${encodeURIComponent(nid)}`, { method: "DELETE" }),
        setFocus: (body) => req("/v1/focus", { method: "POST", body: JSON.stringify(body) }),
        deleteGroup: (gid) => req(`/v1/staging/groups/${encodeURIComponent(gid)}`, { method: "DELETE" }),
        clearStaging: () => req("/v1/staging", { method: "DELETE" }),
        dispatchBatch: () => req("/v1/staging/dispatch", { method: "POST", body: "{}" }),
        jobAction: (jid, action) => req(`/v1/jobs/${encodeURIComponent(jid)}/action`, { method: "POST", body: JSON.stringify({ action }) }),
        subscribe(onEv, onError) {
          const es = new EventSource(`${base}/v1/events?token=${encodeURIComponent(token)}`);
          const bind = (name) => es.addEventListener(name, (e) => { try { onEv(name, JSON.parse(e.data)); } catch {} });
          ["snapshot", "topology.updated", "focus.updated", "targets.updated", "staging.updated", "staging.dispatched", "job.progress", "job.done", "job.accepted", "job.rolled_back", "patch.ready", "patch.accepted", "patch.rolled_back"].forEach(bind);
          if (typeof onError === "function") es.onerror = () => onError();
          return () => es.close();
        },
      };
    }

    function formatInstallTitle(inst) {
      const raw = String(inst?.version || inst?.label || inst?.connection_id || "").trim();
      if (inst?.eda === "ads") {
        const clean = raw.replace(/^ADS[\s._-]*/i, "");
        return clean ? `ADS ${clean}` : "ADS";
      }
      if (inst?.eda === "ansysem") {
        const clean = raw.replace(/^(AEDT|AnsysEM|HFSS)[\s._-]*/i, "");
        return clean ? `AEDT ${clean}` : "AEDT";
      }
      return raw || String(inst?.eda || "EDA").toUpperCase();
    }

    function formatDuration(seconds) {
      const s = Math.max(0, Math.floor(Number(seconds) || 0));
      const h = Math.floor(s / 3600);
      const m = Math.floor((s % 3600) / 60);
      const rem = s % 60;
      if (h > 0) return `${h}:${String(m).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
      return `${String(m).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
    }

    function jobElapsedSeconds(job, nowMsVal) {
      if (job && ["running", "queued", "accepted"].includes(job.state) && job.created_at) {
        const start = Date.parse(job.created_at);
        if (!Number.isNaN(start)) return Math.max(0, Math.floor((nowMsVal - start) / 1000));
      }
      const raw = job?.elapsed_seconds ?? job?.payload?.elapsed_seconds;
      return typeof raw === "number" ? Math.max(0, Math.round(raw)) : null;
    }

    function dispatchChatPrompt(promptText, dockEl) {
      if (typeof document === "undefined") return false;
      const root = dockEl?.closest("form, .GRgSLq_root, .GRgSLq_card, [data-testid*='composer'], main, body") || document.body;
      const isVisibleComposer = (el) => !el.closest("[data-eda-modal]") && !el.disabled && el.getClientRects().length > 0;
      const ceSelectors = [
        "[data-composer-input='true'][contenteditable='true']",
        "[data-lexical-editor='true'][contenteditable='true']",
        "[role='textbox'][contenteditable='true']",
        "[contenteditable='true']",
      ];
      let ceTarget = null;
      for (const sel of ceSelectors) {
        const hit = Array.from(root.querySelectorAll(sel)).find(isVisibleComposer)
          || Array.from(document.querySelectorAll(sel)).find(isVisibleComposer);
        if (hit) { ceTarget = hit; break; }
      }
      const clickSendWhenReady = (editorEl, boxRoot, isTextarea = false) => {
        const sendSelector = [
          "button[aria-label='发送消息']:not(:disabled)",
          "button[aria-label*='发送']:not(:disabled)",
          "button[aria-label*='Send' i]:not(:disabled)",
          "button.GRgSLq_primary:not(:disabled)",
          "button[type='submit']:not(:disabled)",
        ].join(", ");
        let tries = 0;
        const attempt = () => {
          tries += 1;
          const box = editorEl.closest(".GRgSLq_card, .GRgSLq_root, form, main") || boxRoot || document.body;
          const sendBtn = box.querySelector(sendSelector) || document.querySelector(sendSelector);
          if (sendBtn) {
            sendBtn.click();
            return;
          }
          if (tries < 10) {
            setTimeout(attempt, 45);
            return;
          }
          if (!isTextarea) {
            editorEl.dispatchEvent(
              new KeyboardEvent("keydown", { key: "Enter", code: "Enter", keyCode: 13, which: 13, bubbles: true, cancelable: true }),
            );
          } else {
            editorEl.dispatchEvent(
              new KeyboardEvent("keydown", { key: "Enter", code: "Enter", keyCode: 13, which: 13, bubbles: true }),
            );
          }
        };
        setTimeout(attempt, 45);
      };

      if (ceTarget) {
        ceTarget.focus();
        try {
          const sel = window.getSelection();
          if (sel) {
            const range = document.createRange();
            range.selectNodeContents(ceTarget);
            sel.removeAllRanges();
            sel.addRange(range);
          }
        } catch {}
        let pasted = false;
        try {
          if (typeof DataTransfer !== "undefined" && typeof ClipboardEvent !== "undefined") {
            const dt = new DataTransfer();
            dt.setData("text/plain", promptText);
            ceTarget.dispatchEvent(new ClipboardEvent("paste", { clipboardData: dt, bubbles: true, cancelable: true }));
            pasted = true;
          }
        } catch {}
        setTimeout(() => {
          const curText = (ceTarget.textContent || "").trim();
          if (!curText || !pasted) {
            try {
              if (!curText && typeof document.execCommand === "function") {
                document.execCommand("selectAll", false, null);
                document.execCommand("insertText", false, promptText);
              }
            } catch {}
            if (!(ceTarget.textContent || "").trim()) {
              ceTarget.textContent = promptText;
              ceTarget.dispatchEvent(new InputEvent("input", { inputType: "insertText", data: promptText, bubbles: true }));
            }
          }
          clickSendWhenReady(ceTarget, root, false);
        }, 35);
        return true;
      }

      const textareas = Array.from(root.querySelectorAll("textarea")).filter(
        (el) => !el.closest("[data-eda-modal]") && !el.disabled && el.offsetParent !== null,
      );
      const target = textareas[0] || Array.from(document.querySelectorAll("textarea")).find(
        (el) => !el.closest("[data-eda-modal]") && !el.disabled && el.offsetParent !== null,
      );
      if (target) {
        const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")?.set;
        if (setter) setter.call(target, promptText);
        else target.value = promptText;
        target.dispatchEvent(new Event("input", { bubbles: true }));
        target.dispatchEvent(new Event("change", { bubbles: true }));
        target.focus();
        clickSendWhenReady(target, root, true);
        return true;
      }
      try { navigator.clipboard?.writeText(promptText); } catch {}
      return false;
    }

    function shortSessionLabel(inst) {
      const s = inst?.active_session;
      if (!s) return inst?.reachable === true ? "ready" : inst?.reachable === false ? "offline" : "";
      const parts = [];
      if (s.display) parts.push(String(s.display));
      if (s.workspace) parts.push(String(s.workspace).split(/[\\/]/).filter(Boolean).pop());
      else if (s.project) parts.push(String(s.project).split(/[\\/]/).filter(Boolean).pop());
      else if (s.cellview) parts.push(String(s.cellview));
      return parts.join(" · ") || "live";
    }

    function EdaDock() {
      injectCssOnce();
      const [client, setClient] = useState(null);
      const [topo, setTopo] = useState({ focus: { mode: "auto", locked: false, edit_policy: "in_place" }, nodes: [], summary: { node_count: 0, install_count: 0, reachable_count: 0, live_session_count: 0 } });
      const [batch, setBatch] = useState(null);
      const [jobs, setJobs] = useState([]);
      const [popOpen, setPopOpen] = useState(false);
      const [modalOpen, setModalOpen] = useState(false);
      const [refreshing, setRefreshing] = useState(false);
      const [policyTipDismissed, setPolicyTipDismissed] = useState(() => {
        try { return localStorage.getItem("eda_bridge_policy_tip_v1") === "1"; } catch { return false; }
      });
      const [autoAnalyze, setAutoAnalyze] = useState(() => {
        try { return localStorage.getItem("eda_bridge_auto_analyze_v1") === "1"; } catch { return false; }
      });
      const [nowMs, setNowMs] = useState(() => Date.now());
      const autoAnalyzeRef = useRef(autoAnalyze);
      autoAnalyzeRef.current = autoAnalyze;
      const autoTriggeredRef = useRef(new Set());
      const seenActiveIdsRef = useRef(new Set());

      // L2 Modal state
      const [modalView, setModalView] = useState("nodes"); // "nodes" | "add"
      const [selectedNodeId, setSelectedNodeId] = useState(null);
      const [addKind, setAddKind] = useState("ssh");
      const [addHost, setAddHost] = useState("");
      const [addSshOpts, setAddSshOpts] = useState("");
      const [addDisplay, setAddDisplay] = useState("");
      const [addAdsPath, setAddAdsPath] = useState("");
      const [addAnsysPath, setAddAnsysPath] = useState("");
      const [showAdv, setShowAdv] = useState(false);
      const [probing, setProbing] = useState(false);
      const [connecting, setConnecting] = useState(false);
      const [probeData, setProbeData] = useState(null);
      const [selAds, setSelAds] = useState([]);
      const [selAnsys, setSelAnsys] = useState([]);
      const [errState, setErrState] = useState(null);
      const [copied, setCopied] = useState(false);
      const [copiedChipId, setCopiedChipId] = useState("");

      const dockRef = useRef(null);

      // Discover runtime endpoint from same-origin /api/eda-bridge/info
      useEffect(() => {
        let cancelled = false;
        (async () => {
          for (let i = 0; i < 15 && !cancelled; i++) {
            try {
              const r = await fetch("/api/eda-bridge/info", { cache: "no-store" });
              if (r.ok) {
                const info = await r.json();
                if (info?.api_url && info?.token) {
                  if (!cancelled) setClient(createBrowserClient(info.api_url, info.token));
                  return;
                }
              }
            } catch {}
            await new Promise((res) => setTimeout(res, 600));
          }
        })();
        return () => { cancelled = true; };
      }, []);

      // Initial hydration + live SSE subscription (with dynamic /api/eda-bridge/info self-healing)
      useEffect(() => {
        if (!client) return undefined;
        let active = true;
        let lastCheck = 0;
        const maybeRefreshEndpoint = async () => {
          const now = Date.now();
          if (now - lastCheck < 2000 || !active) return;
          lastCheck = now;
          try {
            const r = await fetch("/api/eda-bridge/info", { cache: "no-store" });
            if (!r.ok || !active) return;
            const info = await r.json();
            if (info?.api_url && info?.token && (info.api_url !== client.apiUrl || info.token !== client.token)) {
              setClient(createBrowserClient(info.api_url, info.token));
            }
          } catch {}
        };
        client.fetchTopology(false).then((t) => active && setTopo(t)).catch(() => void maybeRefreshEndpoint());
        client.fetchStaging().then((b) => active && setBatch(b)).catch(() => {});
        client.fetchJobs().then((r) => active && setJobs(r.jobs || [])).catch(() => {});
        const unsub = client.subscribe((ev, data) => {
          if (!active) return;
          if (ev === "snapshot") {
            if (data.batch) setBatch(data.batch);
            if (data.jobs) setJobs(data.jobs);
            if (data.topology) setTopo(data.topology);
          } else if (ev === "topology.updated") {
            setTopo(data);
          } else if (ev === "focus.updated") {
            setTopo((prev) => ({ ...prev, focus: data.focus || prev.focus }));
          } else if (ev === "targets.updated") {
            client.fetchTopology(false).then((t) => active && setTopo(t)).catch(() => {});
          } else if (ev === "staging.updated" || ev === "staging.dispatched") {
            setBatch(data?.batch || data);
          } else if (ev === "job.completed") {
            client.fetchJobs().then((r) => active && setJobs(r.jobs || [])).catch(() => {});
            if (
              autoAnalyzeRef.current &&
              data?.mode === "copy_solve" &&
              data?.job_id &&
              !autoTriggeredRef.current.has(data.job_id)
            ) {
              autoTriggeredRef.current.add(data.job_id);
              const prompt = `EDA 后台仿真 ${data.job_id} (${data.eda}/${data.state}) 已完成：${data.summary || ""}。请用 eda_job(job_id="${data.job_id}", action="status") 读取完整指标与结果并总结分析。`;
              dispatchChatPrompt(prompt, dockRef.current);
              void client.jobAction(data.job_id, "accept").then(() => client.fetchJobs()).then((r) => active && r && setJobs(r.jobs || [])).catch(() => {});
            }
          } else {
            client.fetchJobs().then((r) => active && setJobs(r.jobs || [])).catch(() => {});
            if (ev === "patch.accepted" || ev === "job.accepted") {
              client.fetchStaging().then((b) => active && setBatch(b)).catch(() => {});
            }
          }
        }, () => void maybeRefreshEndpoint());
        return () => { active = false; unsub(); };
      }, [client]);

      // Live 1s elapsed timer only while at least one job is actively running
      const hasRunningJob = (jobs || []).some((j) => ["running", "queued", "accepted"].includes(j.state));
      useEffect(() => {
        for (const j of jobs || []) {
          if (["running", "queued", "accepted"].includes(j.state)) seenActiveIdsRef.current.add(j.job_id);
        }
      }, [jobs]);
      useEffect(() => {
        if (!hasRunningJob) return undefined;
        setNowMs(Date.now());
        const id = setInterval(() => setNowMs(Date.now()), 1000);
        return () => clearInterval(id);
      }, [hasRunningJob]);

      // Close L1 popover on outside click / Escape
      useEffect(() => {
        if (!popOpen) return undefined;
        const onDown = (e) => {
          if (dockRef.current && !dockRef.current.contains(e.target)) setPopOpen(false);
        };
        const onKey = (e) => { if (e.key === "Escape") setPopOpen(false); };
        document.addEventListener("mousedown", onDown);
        document.addEventListener("keydown", onKey);
        return () => {
          document.removeEventListener("mousedown", onDown);
          document.removeEventListener("keydown", onKey);
        };
      }, [popOpen]);

      // Close L2 modal on Escape
      useEffect(() => {
        if (!modalOpen) return undefined;
        const onKey = (e) => { if (e.key === "Escape") setModalOpen(false); };
        document.addEventListener("keydown", onKey);
        return () => document.removeEventListener("keydown", onKey);
      }, [modalOpen]);

      if (!client) return null;

      const nodes = topo.nodes || [];
      const focus = topo.focus || { mode: "auto", locked: false };
      const sum = topo.summary || { node_count: nodes.length, install_count: 0, reachable_count: 0, live_session_count: 0 };
      const allInstalls = nodes.flatMap((n) => (n.installs || []).map((inst) => ({ ...inst, node_id: n.node_id, node_kind: n.kind })));
      const focusedInst = focus.mode === "focus" && focus.connection_id
        ? allInstalls.find((i) => i.connection_id === focus.connection_id)
        : null;
      const otherCount = Math.max(0, allInstalls.length - (focusedInst ? 1 : 0));

      const hasGroups = Boolean(batch && batch.state !== "consumed" && Array.isArray(batch.groups) && batch.groups.length > 0);
      const activeJobs = (jobs || []).filter((j) => {
        if (["running", "queued", "accepted"].includes(j.state)) return true;
        if (j.mode === "live_patch" && j.state === "passed" && !j.accepted && !j.rolled_back) return true;
        if (
          j.mode === "copy_solve" &&
          ["passed", "failed", "cancelled", "uncertain"].includes(j.state) &&
          !j.accepted
        ) {
          const ageMs = Date.now() - Date.parse(j.updated_at || j.created_at || "");
          return seenActiveIdsRef.current.has(j.job_id) || (!Number.isNaN(ageMs) && ageMs <= 10 * 60 * 1000);
        }
        return false;
      });

      async function handleRefresh() {
        setRefreshing(true);
        try {
          const fresh = await client.fetchTopology(true);
          setTopo(fresh);
        } finally {
          setRefreshing(false);
        }
      }

      async function handleSetFocus(payload) {
        try {
          const res = await client.setFocus(payload);
          setTopo((prev) => ({ ...prev, focus: res.focus }));
        } catch {}
      }

      function openModal(mode = "nodes", presetNode = null) {
        setPopOpen(false);
        setErrState(null);
        setProbeData(null);
        setCopied(false);
        if (mode === "add" || nodes.length === 0) {
          setModalView("add");
          if (presetNode) {
            setAddKind(presetNode.kind || "ssh");
            setAddHost(presetNode.host || "");
          }
        } else {
          setModalView("nodes");
          setSelectedNodeId(presetNode?.node_id || selectedNodeId || nodes[0]?.node_id || null);
        }
        setModalOpen(true);
      }

      async function handleProbe(overrideKind = null, overrideHost = null) {
        const k = overrideKind || addKind;
        const h = (overrideHost !== null ? overrideHost : addHost).trim();
        if (k === "ssh" && !h) return;
        setProbing(true);
        setErrState(null);
        setProbeData(null);
        try {
          const sshOpts = addSshOpts.trim() ? addSshOpts.trim().split(/\s+/) : [];
          const body = k === "local" ? { kind: "local" } : { kind: "ssh", host: h, ssh_options: sshOpts };
          const res = await client.probeTarget(body);
          const p = res.probe || {};
          setProbeData(p);
          setSelAds((p.ads || []).slice(0, 1).map((x) => x.root));
          setSelAnsys((p.ansysem || []).slice(0, 1).map((x) => x.root));
        } catch (err) {
          setErrState({ code: err.code || "probe_failed", message: err.message, diagnostics: err.diagnostics });
        } finally {
          setProbing(false);
        }
      }

      async function handleConnect() {
        setConnecting(true);
        setErrState(null);
        try {
          const sshOpts = addSshOpts.trim() ? addSshOpts.trim().split(/\s+/) : [];
          const adsRoots = [...selAds, ...(addAdsPath.trim() ? [addAdsPath.trim()] : [])];
          const ansysRoots = [...selAnsys, ...(addAnsysPath.trim() ? [addAnsysPath.trim()] : [])];
          const body = addKind === "local"
            ? { kind: "local", ads_roots: adsRoots, ansysem_roots: ansysRoots, verify: true }
            : {
                kind: "ssh", host: addHost.trim(), ssh_options: sshOpts,
                ads_roots: adsRoots, ansysem_roots: ansysRoots,
                display: addDisplay.trim() || undefined, verify: true,
              };
          await client.connectTarget(body);
          const fresh = await client.fetchTopology(false);
          setTopo(fresh);
          setProbeData(null);
          setAddAdsPath("");
          setAddAnsysPath("");
          setModalView("nodes");
          const targetNid = addKind === "local" ? "local" : fresh.nodes?.[fresh.nodes.length - 1]?.node_id;
          if (targetNid) setSelectedNodeId(targetNid);
        } catch (err) {
          setErrState({ code: err.code || "connect_failed", message: err.message, diagnostics: err.diagnostics });
        } finally {
          setConnecting(false);
        }
      }

      async function copyDiagnostics() {
        const txt = errState?.diagnostics?.agent_prompt || `EDA Bridge connection failed: ${errState?.message || "unknown"}`;
        try { await navigator.clipboard.writeText(txt); setCopied(true); setTimeout(() => setCopied(false), 1800); } catch {}
      }

      // Compute L0 pill text
      let pillLabel = "Connect EDA";
      let pillSub = "";
      let dotClass = "eda-dot eda-dot-off";
      if (allInstalls.length > 0) {
        if (focusedInst) {
          dotClass = focus.locked ? "eda-dot eda-dot-warn" : (focusedInst.reachable === false ? "eda-dot eda-dot-err" : "eda-dot");
          const edaShort = String(focusedInst.eda || "").toUpperCase();
          const verShort = String(focusedInst.version || focusedInst.label || "").replace(/^ADS\s+/i, "").replace(/^AEDT\s+/i, "");
          pillLabel = `${edaShort} ${verShort}`.trim();
          pillSub = `${focusedInst.node_id}${otherCount > 0 ? ` +${otherCount}` : ""}`;
        } else {
          dotClass = "eda-dot";
          pillLabel = "EDA Auto";
          pillSub = `${nodes.length} ${nodes.length === 1 ? "node" : "nodes"} · ${allInstalls.length}`;
        }
      }

      const activeNodeObj = nodes.find((n) => n.node_id === selectedNodeId) || nodes[0] || null;
      const toggleItem = (list, setList, val) => setList(list.includes(val) ? list.filter((x) => x !== val) : [...list, val]);

      return React.createElement(
        "div",
        { ref: dockRef, className: "eda-dock", "data-eda-dock": "v2" },

        // L1: Floating Topology & Focus Popover
        popOpen && React.createElement(
          "div",
          { className: "eda-pop", role: "dialog", "aria-label": "EDA Topology & Focus", "data-eda-popover": "topology" },
          React.createElement(
            "div",
            { className: "eda-pop-hd" },
            React.createElement(
              "div",
              { style: { display: "flex", alignItems: "center", gap: 4 } },
              React.createElement(
                "button",
                {
                  type: "button",
                  className: `eda-btn${focus.mode !== "focus" ? " eda-btn-active" : ""}`,
                  onClick: () => void handleSetFocus({ mode: "auto" }),
                  title: "Agent sees all nodes and chooses autonomously",
                },
                React.createElement(Svg, { d: ICONS.spark, size: 12 }),
                React.createElement("span", null, "Auto"),
              ),
              focus.mode === "focus" && focus.connection_id && React.createElement(
                "button",
                {
                  type: "button",
                  className: `eda-btn${focus.locked ? " eda-btn-active" : ""}`,
                  onClick: () => void handleSetFocus({ mode: "focus", connection_id: focus.connection_id, workspace: focus.workspace, locked: !focus.locked }),
                  title: focus.locked ? "Locked: mutating eda.run restricted to this target" : "Soft default: click to lock mutations to this target",
                },
                React.createElement(Svg, { d: focus.locked ? ICONS.lock : ICONS.unlock, size: 12 }),
                React.createElement("span", null, focus.locked ? "Locked" : "Soft"),
              ),
            ),
            React.createElement(
              "button",
              { type: "button", className: "eda-btn eda-btn-icon", onClick: () => void handleRefresh(), disabled: refreshing, title: "Probe live sessions" },
              React.createElement(Svg, { d: ICONS.refresh, size: 13 }),
            ),
          ),
          React.createElement(
            "div",
            {
              style: {
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                gap: 6,
                padding: "6px 10px",
                borderBottom: "1px solid var(--eda-border)",
                fontSize: 11.5,
              },
            },
            React.createElement("span", { className: "eda-muted", style: { fontFamily: "inherit" } }, "修改模式"),
            React.createElement(
              "div",
              { style: { display: "flex", alignItems: "center", gap: 4 } },
              ...[
                { id: "in_place", label: "原位改", title: "默认：直接在当前打开设计原位修改（不自动存盘、支持 Revert 撤回）" },
                { id: "branch_design", label: "同工程分支", title: "在同一 Workspace/Project 下新建/复制 Design 再改" },
                { id: "isolated_copy", label: "隔离副本", title: "在磁盘隔离副本上修改或求解" },
              ].map((opt) => {
                const activePol = (focus.edit_policy || "in_place") === opt.id;
                return React.createElement(
                  "button",
                  {
                    key: opt.id,
                    type: "button",
                    className: `eda-btn${activePol ? " eda-btn-active" : ""}`,
                    style: { height: 22, padding: "0 7px", fontSize: 11 },
                    title: opt.title,
                    "data-eda-policy": opt.id,
                    onClick: () => void handleSetFocus({
                      mode: focus.mode || "auto",
                      connection_id: focus.connection_id || null,
                      workspace: focus.workspace || null,
                      locked: Boolean(focus.locked),
                      edit_policy: opt.id,
                    }),
                  },
                  React.createElement("span", null, opt.label),
                );
              }),
            ),
          ),
          React.createElement(
            "div",
            { className: "eda-pop-body" },
            nodes.length === 0
              ? React.createElement("div", { style: { padding: "14px 8px", textAlign: "center", color: "var(--eda-fg-3)" } }, "No EDA machines configured yet.")
              : nodes.map((node) => React.createElement(
                  "div",
                  { key: node.node_id, className: "eda-node-grp" },
                  React.createElement(
                    "div",
                    { className: "eda-node-hd" },
                    React.createElement("span", null, node.kind === "local" ? "LOCAL" : `${node.node_id} · SSH`),
                    node.host && node.host.toLowerCase() !== String(node.node_id || "").toLowerCase() && React.createElement("span", { className: "eda-muted" }, node.host),
                  ),
                  ...(node.installs || []).map((inst) => {
                    const isFocused = focus.mode === "focus" && focus.connection_id === inst.connection_id;
                    const sess = shortSessionLabel(inst);
                    const instDot = inst.reachable === false ? "eda-dot eda-dot-err" : inst.reachable === true ? "eda-dot" : "eda-dot eda-dot-off";
                    return React.createElement(
                      "button",
                      {
                        key: inst.connection_id,
                        type: "button",
                        className: `eda-inst-row${isFocused ? " sel" : ""}`,
                        onClick: () => void handleSetFocus(isFocused ? { mode: "auto" } : { mode: "focus", connection_id: inst.connection_id, locked: false }),
                      },
                      React.createElement(
                        "span",
                        { style: { display: "inline-flex", alignItems: "center", gap: 7, minWidth: 0 } },
                        React.createElement("span", { className: instDot }),
                        React.createElement("strong", { className: "eda-trunc" }, formatInstallTitle(inst)),
                      ),
                      React.createElement(
                        "span",
                        { style: { display: "inline-flex", alignItems: "center", gap: 6, flex: "none" } },
                        sess && React.createElement("span", { className: "eda-muted" }, sess),
                        isFocused && React.createElement(Svg, { d: ICONS.check, size: 13 }),
                      ),
                    );
                  }),
                )),
          ),
          React.createElement(
            "div",
            { className: "eda-pop-ft" },
            React.createElement(
              "button",
              { type: "button", className: "eda-btn", onClick: () => openModal("add") },
              React.createElement(Svg, { d: ICONS.plus, size: 12 }),
              React.createElement("span", null, "Add machine"),
            ),
            React.createElement(
              "button",
              { type: "button", className: "eda-btn", onClick: () => openModal("nodes") },
              React.createElement(Svg, { d: ICONS.gear, size: 12 }),
              React.createElement("span", null, "Manage…"),
            ),
          ),
        ),

        // L0: Whisper-quiet single-capsule composer strip
        React.createElement(
          "div",
          { className: "eda-l0" },
          React.createElement(
            "button",
            {
              type: "button",
              className: `eda-pill${focus.locked ? " eda-pill-locked" : ""}`,
              "aria-expanded": popOpen,
              "data-eda-pill": "status",
              onClick: () => {
                if (allInstalls.length === 0) openModal("add");
                else setPopOpen((v) => !v);
              },
            },
            React.createElement(Svg, { d: ICONS.chip, size: 13 }),
            React.createElement("span", { className: dotClass }),
            focus.locked && React.createElement(Svg, { d: ICONS.lock, size: 11 }),
            React.createElement("span", { className: "eda-trunc" }, pillLabel),
            pillSub && React.createElement("span", { className: "eda-muted eda-hide-sm" }, pillSub),
            React.createElement(Svg, { d: ICONS.chevDown, size: 12 }),
          ),
          React.createElement(
            "button",
            {
              type: "button",
              className: "eda-btn eda-btn-icon",
              title: "EDA Environment Center",
              "aria-label": "Manage EDA environments",
              "data-eda-manage": "open",
              onClick: () => openModal(nodes.length > 0 ? "nodes" : "add"),
            },
            React.createElement(Svg, { d: ICONS.gear, size: 14 }),
          ),
        ),

        // One-time gentle first-use policy hint (dismissed permanently via localStorage)
        !policyTipDismissed && allInstalls.length > 0 && React.createElement(
          "div",
          {
            className: "eda-strip",
            "data-eda-policy-tip": "v1",
            style: { fontSize: 11.5, color: "var(--eda-fg-2)" },
          },
          React.createElement("span", { className: "eda-dot" }),
          React.createElement(
            "span",
            { className: "eda-trunc" },
            "默认「原位直接改」(不自动存盘、支持 Revert 撤回)，可点胶囊切为「同工程分支」或「隔离副本」",
          ),
          React.createElement("span", { className: "eda-spacer" }),
          React.createElement(
            "button",
            {
              type: "button",
              className: "eda-btn eda-btn-out",
              style: { height: 22, padding: "0 8px", fontSize: 11 },
              onClick: () => {
                try { localStorage.setItem("eda_bridge_policy_tip_v1", "1"); } catch {}
                setPolicyTipDismissed(true);
              },
            },
            React.createElement("span", null, "知道了"),
          ),
        ),

        // Transient Bar 1: Live EDA Selection Queue (click a chip to copy [@eda:S1 ...] for inline mixing)
        hasGroups && React.createElement(
          "div",
          { className: "eda-strip", "data-eda-staging": "active" },
          React.createElement("span", { className: "eda-dot" }),
          React.createElement("span", { className: "eda-tag" }, `${String(batch.groups.length).padStart(2, "0")} EDA READY`),
          ...batch.groups.map((g, idx) => {
            const refTag = g.ref_id || g.label || `S${idx + 1}`;
            const handle = g.handle || `[@eda:${refTag} ${g.cellview || "design"}]`;
            const isChipCopied = copiedChipId === g.group_id;
            return React.createElement(
              "span",
              {
                key: g.group_id,
                className: "eda-chip",
                style: { cursor: "pointer" },
                title: `点击复制 ${handle}，粘贴到对话框任意位置混排引用\n${g.cellview}${g.note ? ` — ${g.note}` : ""}`,
                onClick: () => {
                  try { void navigator.clipboard.writeText(handle); } catch {}
                  setCopiedChipId(g.group_id);
                  setTimeout(() => setCopiedChipId((cur) => (cur === g.group_id ? "" : cur)), 1200);
                },
              },
              React.createElement("strong", null, isChipCopied ? `✓ ${refTag}` : refTag),
              React.createElement("span", { className: "eda-trunc" }, g.note || g.cellview),
              React.createElement(
                "button",
                {
                  type: "button",
                  className: "eda-chip-x",
                  onClick: (e) => {
                    e.stopPropagation();
                    void client.deleteGroup(g.group_id).then((r) => setBatch(r?.batch || r)).catch(() => {});
                  },
                  "aria-label": `Delete ${refTag}`,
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
              className: "eda-btn eda-btn-out",
              onClick: () => {
                const lines = batch.groups.map((g, i) => {
                  const r = g.ref_id || g.label || `S${i + 1}`;
                  const h = g.handle || `[@eda:${r} ${g.cellview || "design"}]`;
                  return g.note ? `${h} ${g.note}` : h;
                });
                try { void navigator.clipboard.writeText(lines.join("\n")); } catch {}
                setCopiedChipId("__all__");
                setTimeout(() => setCopiedChipId((cur) => (cur === "__all__" ? "" : cur)), 1200);
              },
              title: "Copy all inline handles",
            },
            React.createElement("span", null, copiedChipId === "__all__" ? "Copied" : "Copy"),
          ),
          React.createElement(
            "button",
            {
              type: "button",
              className: "eda-btn eda-btn-out",
              onClick: () => void client.clearStaging().then((r) => setBatch(r?.batch || r)).catch(() => {}),
              title: "Clear EDA queue",
            },
            React.createElement("span", null, "Clear"),
          ),
        ),

        // Transient Bar 2: Active Live Patch / Solve action bar
        ...activeJobs.slice(0, 2).map((job) => {
          const rbScope = job.rollback_scope || job.payload?.rollback_scope || "";
          const rbWarn = job.rollback_warning || job.payload?.rollback_warning || "";
          const isDiskRevert = rbScope === "to_last_disk_save";
          const isActiveSolve = ["running", "queued", "accepted"].includes(job.state);
          const isFinishedSolve = job.mode === "copy_solve" && !isActiveSolve;
          const prog = job.progress || job.payload?.progress;
          const progDetail = prog?.detail || prog?.phase || "";
          const elapsed = jobElapsedSeconds(job, nowMs);
          const errMsg = job.error?.message || job.payload?.error?.message || "";
          const mainText = isActiveSolve && progDetail
            ? `${progDetail} · ${job.diff_summary || job.summary}`
            : (isFinishedSolve && job.state !== "passed" && errMsg)
              ? `${job.summary} — ${errMsg}`
              : (job.diff_summary || job.summary);
          const dotClass = isActiveSolve
            ? "eda-dot eda-dot-busy"
            : (job.state === "failed" || job.state === "uncertain")
              ? "eda-dot eda-dot-err"
              : job.state === "cancelled"
                ? "eda-dot eda-dot-off"
                : "eda-dot";
          return React.createElement(
            "div",
            { key: job.job_id, className: "eda-strip", "data-eda-job": job.state },
            React.createElement("span", { className: dotClass }),
            React.createElement("span", { className: "eda-tag" }, `${String(job.eda || "").toUpperCase()}·${job.mode === "live_patch" ? "PATCH" : "SOLVE"}`),
            React.createElement("span", { className: "eda-trunc", style: { maxWidth: 320 }, title: mainText }, mainText),
            elapsed !== null && React.createElement("span", { className: "eda-muted", style: { flex: "none" } }, formatDuration(elapsed)),
            React.createElement("span", { className: "eda-spacer" }),
            isActiveSolve && job.mode === "copy_solve" && React.createElement(
              "button",
              {
                type: "button",
                className: `eda-btn ${autoAnalyze ? "eda-btn-pri" : "eda-btn-out"}`,
                title: "完成后自动通知 Agent 读取结果并分析",
                style: { height: 22, padding: "0 7px", fontSize: 11 },
                onClick: () => {
                  const next = !autoAnalyze;
                  setAutoAnalyze(next);
                  try { localStorage.setItem("eda_bridge_auto_analyze_v1", next ? "1" : "0"); } catch {}
                },
              },
              React.createElement("span", null, autoAnalyze ? "Auto✓" : "Auto"),
            ),
            isActiveSolve && React.createElement(
              "button",
              {
                type: "button",
                className: "eda-btn eda-btn-danger",
                title: "Cancel running solve",
                onClick: () => void client.jobAction(job.job_id, "cancel").then(() => client.fetchJobs()).then((r) => r && setJobs(r.jobs || [])).catch(() => {}),
              },
              React.createElement(Svg, { d: ICONS.x, size: 12 }),
            ),
            isFinishedSolve && React.createElement(
              "button",
              {
                type: "button",
                className: "eda-btn eda-btn-pri",
                title: "Ask Agent to read and analyze completed solve results",
                onClick: () => {
                  const prompt = `请用 eda_job(job_id="${job.job_id}", action="status") 读取后台仿真结果（${job.eda}/${job.state}：${job.summary || ""}）并总结分析。`;
                  dispatchChatPrompt(prompt, dockRef.current);
                  void client.jobAction(job.job_id, "accept")
                    .then(() => client.fetchJobs())
                    .then((jr) => { if (jr) setJobs(jr.jobs || []); })
                    .catch(() => {});
                },
              },
              React.createElement(Svg, { d: ICONS.check, size: 12 }),
              React.createElement("span", { className: "eda-hide-sm" }, "Analyze"),
            ),
            isFinishedSolve && React.createElement(
              "button",
              {
                type: "button",
                className: "eda-btn eda-btn-icon eda-btn-out",
                title: "Dismiss",
                onClick: () => void client.jobAction(job.job_id, "accept")
                  .then(() => client.fetchJobs())
                  .then((jr) => { if (jr) setJobs(jr.jobs || []); })
                  .catch(() => {}),
              },
              React.createElement(Svg, { d: ICONS.x, size: 12 }),
            ),
            job.mode === "live_patch" && job.state === "passed" && React.createElement(
              "button",
              {
                type: "button",
                className: "eda-btn eda-btn-pri",
                onClick: () => void client.jobAction(job.job_id, "accept")
                  .then(() => Promise.all([client.fetchJobs(), client.fetchStaging()]))
                  .then(([jr, sr]) => { if (jr) setJobs(jr.jobs || []); if (sr) setBatch(sr); })
                  .catch(() => {}),
              },
              React.createElement(Svg, { d: ICONS.check, size: 12 }),
              React.createElement("span", { className: "eda-hide-sm" }, "Accept"),
            ),
            job.mode === "live_patch" && job.rollback_ready && React.createElement(
              "button",
              {
                type: "button",
                className: `eda-btn eda-btn-out${isDiskRevert ? " eda-btn-danger" : ""}`,
                title: rbWarn || "Revert this live patch",
                onClick: () => void client.jobAction(job.job_id, "rollback").then(() => client.fetchJobs()).then((r) => r && setJobs(r.jobs || [])).catch(() => {}),
              },
              React.createElement(Svg, { d: ICONS.undo, size: 12 }),
              React.createElement("span", { className: "eda-hide-sm" }, isDiskRevert ? "Revert (to disk)" : "Revert"),
            ),
          );
        }),

        // L2: Dedicated Environment Center Modal (portaled to document.body with self-contained opaque palette)
        modalOpen && (() => {
          const darkClass = isDarkThemeHost() ? " eda-dark" : "";
          const modalTree = React.createElement(
            "div",
            {
              className: `eda-backdrop${darkClass}`,
              "data-eda-modal": "center",
              onMouseDown: (e) => { if (e.target === e.currentTarget) setModalOpen(false); },
            },
            React.createElement(
              "div",
              { className: "eda-modal", role: "dialog", "aria-modal": "true", "aria-label": "EDA Environment Center" },
            React.createElement(
              "div",
              { className: "eda-modal-hd" },
              React.createElement(
                "div",
                { style: { display: "flex", alignItems: "center", gap: 8, fontWeight: 700, fontSize: 13.5 } },
                React.createElement(Svg, { d: ICONS.chip, size: 16 }),
                React.createElement("span", null, "EDA Environment Center"),
                React.createElement("span", { className: "eda-muted" }, `${nodes.length} nodes · ${allInstalls.length} installs`),
              ),
              React.createElement(
                "div",
                { style: { display: "flex", alignItems: "center", gap: 4 } },
                React.createElement(
                  "a",
                  { href: client.uiUrl, target: "_blank", rel: "noreferrer", className: "eda-btn", title: "Open standalone Web UI" },
                  React.createElement(Svg, { d: ICONS.ext, size: 12 }),
                  React.createElement("span", { className: "eda-hide-sm" }, "Web UI"),
                ),
                React.createElement(
                  "button",
                  { type: "button", className: "eda-btn eda-btn-icon", onClick: () => setModalOpen(false), "aria-label": "Close" },
                  React.createElement(Svg, { d: ICONS.x, size: 14 }),
                ),
              ),
            ),
            React.createElement(
              "div",
              { className: "eda-modal-bd" },
              // Left sidebar: Nodes list + Add button
              React.createElement(
                "div",
                { className: "eda-modal-nav" },
                React.createElement(
                  "button",
                  {
                    type: "button",
                    className: `eda-btn eda-btn-pri`,
                    style: { width: "100%", marginBottom: 6 },
                    onClick: () => { setModalView("add"); setProbeData(null); setErrState(null); },
                  },
                  React.createElement(Svg, { d: ICONS.plus, size: 13 }),
                  React.createElement("span", null, "Add Machine"),
                ),
                ...nodes.map((n) => React.createElement(
                  "button",
                  {
                    key: n.node_id,
                    type: "button",
                    className: `eda-nav-btn${modalView === "nodes" && activeNodeObj?.node_id === n.node_id ? " on" : ""}`,
                    onClick: () => { setModalView("nodes"); setSelectedNodeId(n.node_id); setErrState(null); },
                  },
                  React.createElement(
                    "span",
                    { style: { display: "inline-flex", alignItems: "center", gap: 7, minWidth: 0 } },
                    React.createElement("span", { className: `eda-dot${n.reachable ? "" : " eda-dot-off"}` }),
                    React.createElement("span", { className: "eda-trunc" }, n.node_id),
                  ),
                  React.createElement("span", { className: "eda-muted" }, String((n.installs || []).length)),
                )),
              ),

              // Right content: Add Machine OR Inspect Node
              React.createElement(
                "div",
                { className: "eda-modal-main" },
                modalView === "add"
                  ? React.createElement(
                      React.Fragment,
                      null,
                      React.createElement(
                        "div",
                        { className: "eda-seg" },
                        React.createElement("button", { type: "button", className: addKind === "ssh" ? "on" : "", onClick: () => { setAddKind("ssh"); setProbeData(null); setErrState(null); } }, "SSH Remote"),
                        React.createElement("button", { type: "button", className: addKind === "local" ? "on" : "", onClick: () => { setAddKind("local"); setProbeData(null); setErrState(null); } }, "Local Machine"),
                      ),
                      addKind === "ssh"
                        ? React.createElement(
                            "div",
                            { className: "eda-inp-row" },
                            React.createElement("input", {
                              className: "eda-inp",
                              value: addHost,
                              onChange: (e) => setAddHost(e.target.value),
                              onKeyDown: (e) => { if (e.key === "Enter") void handleProbe(); },
                              placeholder: "user@eda-server or SSH host alias",
                            }),
                            React.createElement(
                              "button",
                              { type: "button", className: "eda-btn eda-btn-pri", disabled: probing || !addHost.trim(), onClick: () => void handleProbe() },
                              React.createElement("span", null, probing ? "Probing…" : "Probe"),
                              !probing && React.createElement(Svg, { d: ICONS.arrow, size: 12 }),
                            ),
                          )
                        : React.createElement(
                            "div",
                            { className: "eda-inp-row" },
                            React.createElement("span", { className: "eda-muted", style: { flex: 1 } }, "Discover locally installed Keysight ADS & Ansys AEDT"),
                            React.createElement(
                              "button",
                              { type: "button", className: "eda-btn eda-btn-pri", disabled: probing, onClick: () => void handleProbe("local", "") },
                              React.createElement("span", null, probing ? "Scanning…" : "Scan Local"),
                            ),
                          ),
                      React.createElement(
                        "div",
                        null,
                        React.createElement(
                          "button",
                          { type: "button", className: "eda-btn", onClick: () => setShowAdv((v) => !v) },
                          React.createElement(Svg, { d: ICONS.sliders, size: 12 }),
                          React.createElement("span", null, showAdv ? "Hide Advanced" : "Advanced (SSH options / Display / Manual paths)"),
                        ),
                      ),
                      showAdv && React.createElement(
                        "div",
                        { style: { display: "flex", flexDirection: "column", gap: 6, padding: 10, borderRadius: 9, background: "var(--eda-bg)" } },
                        addKind === "ssh" && React.createElement(
                          "div",
                          { className: "eda-inp-row" },
                          React.createElement("input", { className: "eda-inp", value: addSshOpts, onChange: (e) => setAddSshOpts(e.target.value), placeholder: "SSH options e.g. -p 22 -J jump" }),
                          React.createElement("input", { className: "eda-inp", style: { maxWidth: 96 }, value: addDisplay, onChange: (e) => setAddDisplay(e.target.value), placeholder: ":3" }),
                        ),
                        React.createElement("input", { className: "eda-inp", value: addAdsPath, onChange: (e) => setAddAdsPath(e.target.value), placeholder: "Manual ADS root (HPEESOF_DIR)" }),
                        React.createElement("input", { className: "eda-inp", value: addAnsysPath, onChange: (e) => setAddAnsysPath(e.target.value), placeholder: "Manual AEDT root (v261/AnsysEM)" }),
                      ),
                      probeData && React.createElement(
                        "div",
                        { style: { display: "flex", flexDirection: "column", gap: 6 } },
                        React.createElement("div", { style: { fontWeight: 600 } }, "Detected EDA Versions (multi-select supported)"),
                        ...(probeData.ads || []).map((a) => {
                          const on = selAds.includes(a.root);
                          return React.createElement(
                            "button",
                            { key: a.root, type: "button", className: `eda-card${on ? " sel" : ""}`, style: { width: "100%", cursor: "pointer", textAlign: "left" }, onClick: () => toggleItem(selAds, setSelAds, a.root) },
                            React.createElement("span", null, React.createElement("strong", null, `${on ? "✓" : "○"} ADS · `), a.name),
                            React.createElement("span", { className: "eda-muted eda-trunc", style: { maxWidth: 230 } }, a.root),
                          );
                        }),
                        ...(probeData.ansysem || []).map((a) => {
                          const on = selAnsys.includes(a.root);
                          return React.createElement(
                            "button",
                            { key: a.root, type: "button", className: `eda-card${on ? " sel" : ""}`, style: { width: "100%", cursor: "pointer", textAlign: "left" }, onClick: () => toggleItem(selAnsys, setSelAnsys, a.root) },
                            React.createElement("span", null, React.createElement("strong", null, `${on ? "✓" : "○"} AEDT · `), a.name),
                            React.createElement("span", { className: "eda-muted eda-trunc", style: { maxWidth: 230 } }, a.root),
                          );
                        }),
                        React.createElement(
                          "div",
                          { style: { display: "flex", justifyContent: "flex-end", marginTop: 4 } },
                          React.createElement(
                            "button",
                            { type: "button", className: "eda-btn eda-btn-pri", disabled: connecting || (selAds.length + selAnsys.length + (addAdsPath.trim() ? 1 : 0) + (addAnsysPath.trim() ? 1 : 0) === 0), onClick: () => void handleConnect() },
                            React.createElement(Svg, { d: ICONS.check, size: 12 }),
                            React.createElement("span", null, connecting ? "Connecting…" : `Connect (${selAds.length + selAnsys.length + (addAdsPath.trim() ? 1 : 0) + (addAnsysPath.trim() ? 1 : 0)})`),
                          ),
                        ),
                      ),
                      !probeData && showAdv && (addAdsPath.trim() || addAnsysPath.trim()) && React.createElement(
                        "div",
                        { style: { display: "flex", justifyContent: "flex-end" } },
                        React.createElement(
                          "button",
                          { type: "button", className: "eda-btn eda-btn-pri", disabled: connecting, onClick: () => void handleConnect() },
                          React.createElement("span", null, connecting ? "Connecting…" : "Connect Manual Path"),
                        ),
                      ),
                      errState && React.createElement(
                        "div",
                        { className: "eda-err-strip", role: "alert" },
                        React.createElement(
                          "span",
                          { style: { display: "inline-flex", alignItems: "center", gap: 6 } },
                          React.createElement(Svg, { d: ICONS.alert, size: 14 }),
                          React.createElement("span", null, errState.message),
                        ),
                        React.createElement(
                          "button",
                          { type: "button", className: "eda-btn eda-btn-out", onClick: () => void copyDiagnostics() },
                          React.createElement(Svg, { d: copied ? ICONS.check : ICONS.copy, size: 12 }),
                          React.createElement("span", null, copied ? "Copied" : "Copy for Agent"),
                        ),
                      ),
                    )
                  : activeNodeObj && React.createElement(
                      React.Fragment,
                      null,
                      React.createElement(
                        "div",
                        { style: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 } },
                        React.createElement(
                          "div",
                          null,
                          React.createElement("div", { style: { fontWeight: 700, fontSize: 14 } }, activeNodeObj.node_id),
                          React.createElement("div", { className: "eda-muted" }, `${activeNodeObj.kind}${activeNodeObj.host ? ` · ${activeNodeObj.host}` : ""}`),
                        ),
                        React.createElement(
                          "div",
                          { style: { display: "flex", gap: 6 } },
                          React.createElement(
                            "button",
                            {
                              type: "button",
                              className: "eda-btn eda-btn-out",
                              onClick: () => {
                                setModalView("add");
                                setAddKind(activeNodeObj.kind);
                                setAddHost(activeNodeObj.host || "");
                                void handleProbe(activeNodeObj.kind, activeNodeObj.host || "");
                              },
                            },
                            React.createElement(Svg, { d: ICONS.plus, size: 12 }),
                            React.createElement("span", null, "Add Version"),
                          ),
                          React.createElement(
                            "button",
                            {
                              type: "button",
                              className: "eda-btn eda-btn-danger",
                              onClick: async () => {
                                await client.removeNode(activeNodeObj.node_id);
                                const fresh = await client.fetchTopology(false);
                                setTopo(fresh);
                                setSelectedNodeId(fresh.nodes?.[0]?.node_id || null);
                              },
                            },
                            React.createElement(Svg, { d: ICONS.trash, size: 12 }),
                            React.createElement("span", null, "Remove"),
                          ),
                        ),
                      ),
                      ...(activeNodeObj.installs || []).map((inst) => {
                        const isF = focus.mode === "focus" && focus.connection_id === inst.connection_id;
                        const sess = shortSessionLabel(inst);
                        return React.createElement(
                          "div",
                          { key: inst.connection_id, className: `eda-card${isF ? " sel" : ""}` },
                          React.createElement(
                            "div",
                            { style: { minWidth: 0 } },
                            React.createElement(
                              "div",
                              { style: { display: "flex", alignItems: "center", gap: 6, fontWeight: 600 } },
                              React.createElement("span", { className: `eda-dot${inst.reachable === false ? " eda-dot-err" : inst.reachable === true ? "" : " eda-dot-off"}` }),
                              React.createElement("span", null, formatInstallTitle(inst)),
                              isF && React.createElement("span", { className: "eda-tag" }, focus.locked ? "LOCKED" : "DEFAULT"),
                            ),
                            React.createElement("div", { className: "eda-muted eda-trunc" }, `${inst.connection_id}${inst.install_root ? ` · ${inst.install_root}` : ""}`),
                            sess && React.createElement("div", { className: "eda-muted" }, sess),
                          ),
                          React.createElement(
                            "div",
                            { style: { display: "flex", gap: 5, flex: "none" } },
                            React.createElement(
                              "button",
                              {
                                type: "button",
                                className: `eda-btn${isF ? " eda-btn-out" : " eda-btn-pri"}`,
                                onClick: () => void handleSetFocus(isF ? { mode: "auto" } : { mode: "focus", connection_id: inst.connection_id, locked: false }),
                              },
                              React.createElement("span", null, isF ? "Unfocus" : "Focus"),
                            ),
                            React.createElement(
                              "button",
                              {
                                type: "button",
                                className: "eda-btn eda-btn-icon eda-btn-danger",
                                title: "Remove this EDA version",
                                onClick: async () => {
                                  await client.removeTarget(inst.connection_id);
                                  const fresh = await client.fetchTopology(false);
                                  setTopo(fresh);
                                },
                              },
                              React.createElement(Svg, { d: ICONS.x, size: 12 }),
                            ),
                          ),
                        );
                      }),
                    ),
              ),
            ),
            ),
          );
          const shadowMount = getModalShadowMount();
          return createPortal && shadowMount
            ? createPortal(modalTree, shadowMount)
            : modalTree;
        })(),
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
