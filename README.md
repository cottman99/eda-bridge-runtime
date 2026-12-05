# EDA Bridge Runtime

<p align="center">
  <img src="plugins/eda-bridge-runtime/assets/logo.png" width="136" alt="EDA Bridge Runtime logo">
</p>

<p align="center">
  <strong>Click <em>Copy for AI</em> inside Keysight ADS or Ansys HFSS. Paste one short <code>eda://c/…</code> link into any AI agent. Keep every live edit reversible and every simulation isolated.</strong>
</p>

<p align="center">
  <strong>English</strong> · <a href="README.zh-CN.md">简体中文</a> ·
  <a href="https://pypi.org/project/eda-bridge-runtime/"><img alt="PyPI" src="https://img.shields.io/pypi/v/eda-bridge-runtime"></a>
  <a href="https://pypi.org/project/eda-bridge-runtime/"><img alt="Python" src="https://img.shields.io/pypi/pyversions/eda-bridge-runtime"></a>
  <a href="https://github.com/cottman99/eda-bridge-runtime/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/cottman99/eda-bridge-runtime/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/github/license/cottman99/eda-bridge-runtime"></a>
</p>

<p align="center">
  <img src="docs/assets/readme/v05-dsh-inline-chips.png" alt="Mixing local Keysight ADS and remote SSH Ansys HFSS as native inline chips in one AI prompt" width="820">
</p>

**EDA Bridge Runtime (`v0.5.0a3`)** is an open-source **Model Context Protocol (MCP) server**, **MCP Resources** host, and **Protocol v2** local/SSH control plane connecting AI coding agents (**Codex Desktop App & VS Code**, **Claude Code**, **Gemini CLI**, **OpenCode**, **DeepSeek Harness**, **VS Code Chat**, **Antigravity**, **Cursor**) to **Keysight ADS** (DE schematic/layout, DDS, Momentum EM) and **Ansys Electronics Desktop (AEDT)** (3D HFSS, HFSS 3D Layout, PyAEDT, PyEDB) on **Windows and Linux**.

No in-EDA popovers. No staging queues. Just **one `Copy for AI` click** (or typing **`@`** directly in chat to pick live sessions & recent captures)—copying a native capsule-ready Markdown link backed by canonical `eda://c/<id>` and `eda://live/<connection>` **MCP Resources**, while private PDKs, workspaces, and vendor documentation stay strictly on the EDA host.

---

## How It Works in 10 Seconds

```mermaid
flowchart LR
    A["1. Select in ADS or HFSS\nRight-click: Copy for AI (<=50 ms)"] -->|"Atomic host JSON +\nCapsule-ready link +\nlist_changed push"| B["2. Paste or @ in Any AI Client\nNative chips / @ pickers across 7 clients"]
    B -->|"5 MCP Tools + openai/mentions\nMCP Resources (eda://c/{id}, eda://live/{conn})"| C["3. Protocol v2 Dual-Lane Runtime\nFast Lane (docs/ctx/jobs) + Exec Lane"]
    C --> D["Read-Only Inspect\nDirect Live Edit (Undo/Branch)\nZero-Copy Background or Opt-In Copy-Solve"]
```

| Step | What You Do | What Happens Under the Hood |
| :--- | :--- | :--- |
| **1. Capture** | Select objects or a tree branch in ADS or AEDT and click **`Copy for AI`** | Mints a 6-char ID, persists `eda.context-ref/v1` locally (`<= 50 ms`, zero cold SDK import), copies `[Label](mcp-resource://eda-bridge-runtime/eda%3A%2F%2Fc%2F<id>)` (configurable via `EDA_COPY_LINK_FORMAT=mcp-resource\|eda\|at`), and triggers `notifications/resources/list_changed` |
| **2. Compose** | Paste links anywhere—or type **`@`** to pick live sessions (`eda://live/…`) & recent captures | **Codex App & Codex VS Code** render native inline capsules & `@` search with zero plugin (`openai/mentions`); **DeepSeek Harness** renders native chips & `@`; **Claude Code / Gemini CLI / OpenCode / VS Code** auto-discover live **MCP Resources** |
| **3. Execute** | Ask the agent to check docs, inspect parameters, tweak live, or run EM/circuit sweeps | Read-only `eda.inspect`, default direct `eda.run(mode="live")` (single `Ctrl+Z` / `Undo`, never auto-saves), zero-copy `mode="background"` in-place solve, or opt-in bounded `mode="copy_solve"` |

---

## Visual Showcase (`v0.5.0a3`)

### Native `@` Mention Picker & Minimal 240-LOC `/ui` Console

| Native `@` Picker (Recent Captures on Top) | Minimal 240-LOC `/ui` Console (`eda-runtime serve`) |
| :---: | :---: |
| ![DeepSeek Harness @ picker listing recent ADS and remote SSH HFSS captures](docs/assets/readme/v05-dsh-at-picker.png) | ![Minimal EDA Bridge Runtime /ui console showing Connections, Active Jobs & Patches, and Recent Copies](docs/assets/readme/v05-runtime-console.png) |
| *Type `@` to pick recent ADS/HFSS captures across local & SSH hosts—zero idle polling.* | *Loopback `127.0.0.1` console strictly for Connections (Local/SSH), Active Jobs, and Recent Copies.* |

### Real Native EDA Outputs (Unmodified Application Captures)

| Editable ADS Schematic (`DE`) | Editable ADS Data Display (`DDS`) |
| :---: | :---: |
| ![Native ADS schematic from public acceptance](docs/assets/readme/ads-native-schematic.png) | ![Native ADS Data Display from public acceptance](docs/assets/readme/ads-native-dds.png) |

| Editable HFSS S-Parameter Report | Inspectable AEDT Stackup & Ports Window |
| :---: | :---: |
| ![Native AEDT S-parameter Report from public acceptance](docs/assets/readme/ansys-native-s-parameters.png) | ![Native AEDT model window with project tree, layout and stackup](docs/assets/readme/ansys-native-layout-stackup.png) |

---

## Ecosystem & Client Support Matrix

### Companion Vendor Bridges (Align on `v0.5.0a3`)

| Package | Role | Supported EDA Versions & Capabilities |
| :--- | :--- | :--- |
| **[eda-bridge-runtime](https://github.com/cottman99/eda-bridge-runtime)** (`0.5.0a3`) | Control plane, unified MCP server, `openai/mentions` + live **MCP Resources**, SSH Worker Kernel provisioner, `/ui` console | Windows & Linux · Zero third-party Python dependencies (`dependencies = []`) |
| **[ads-agent-bridge](https://github.com/cottman99/ads-agent-bridge)** (`0.5.0a3`) | Keysight ADS DE/DDS addon + execution bridge | ADS 2025+ stable · ADS 2024 Update 2 preview · Schematic/Layout, DDS, Momentum EM (`adsMomWrapper` + `inspect_citi`) |
| **[ansysem-agent-bridge](https://github.com/cottman99/ansysem-agent-bridge)** (`0.5.0a3`) | Ansys AEDT add-in + execution bridge | AEDT 2026 R1 verified · Standalone **3D HFSS `.aedt`**, **HFSS 3D Layout** (`.aedt`+`.aedb`), generic PyAEDT & offline PyEDB |

### Native Progressive Enhancement Across AI Clients (Verified Matrix)

One MCP server (`eda-runtime mcp serve`) unlocks native `@` pickers, inline capsules, and live `notifications/resources/list_changed` refreshes automatically wherever the client supports them:

| AI Client | Native `@` / Context Picker | Inline Capsule / Highlight | Paste Behavior | Setup |
| :--- | :--- | :--- | :--- | :--- |
| **Codex Desktop App & Codex VS Code** | ✅ Live `@` search (`openai/mentions` → `eda.context`) | ✅ Native `resourceMention` capsules via `@` picker | Paste Markdown link (resolved via `eda.context`); pick via `@` for native capsule | **Zero client plugin** (`mcpServers` or [`plugins/eda-bridge-runtime/`](plugins/eda-bridge-runtime/)) |
| **Claude Code CLI** | ✅ Fuzzy `@` search over `resources/list` + live `list_changed` push | ⚠️ Terminal `@server:uri` reference | ✅ Paste `@eda-bridge-runtime:eda://c/<id>` auto-reads resource client-side | Standard `mcpServers` |
| **Gemini CLI** | ✅ `@` resource completion (`ResourceRegistry`) | ⚠️ Terminal `@server:uri` + client read card | ✅ Paste `@eda-bridge-runtime:eda://c/<id>` auto-reads resource client-side | Standard `mcpServers` |
| **OpenCode CLI** | ✅ `@` resource completion + live `list_changed` refresh | ✅ Native TUI `extmark` highlighted badge | Plain text (pick via `@` for `extmark` badge) | Standard `mcpServers` |
| **DeepSeek Harness (`0.2.2-rc.5+`)** | ✅ Native `@` picker over live sessions & recent captures (`/v1/mentions`) | ✅ Native `ReferenceChipNode` inline & sent chips | ✅ Paste `mcp-resource://…` or `eda://…` collapses into inline chips | Thin Cordis plugin ([`integrations/dsh-eda-bridge/`](integrations/dsh-eda-bridge/)) |
| **VS Code Native Chat** | ✅ Add Context → MCP Resources + `/mcp.eda-bridge-runtime.*` prompts | ✅ Chat Context Pill attachments | Context picker / standard Markdown links | Standard `mcp.json` |
| **Codex CLI, Antigravity, Cursor & Plain MCP** | Standard 5 MCP tools + `read_mcp_resource` | Plain Markdown links | Paste link directly; resolved cleanly via `eda.context` | Standard `mcpServers` |

> **Copy link format (`EDA_COPY_LINK_FORMAT`):** Defaults to `mcp-resource` (`[Label](mcp-resource://eda-bridge-runtime/eda%3A%2F%2Fc%2F<id>)`) so pasting collapses into native chips in **DeepSeek Harness** and resolves cleanly via `eda.context` everywhere (in **Codex App / VS Code**, type `@` to insert native `resourceMention` capsules). Set `EDA_COPY_LINK_FORMAT=eda` for shortest `[Label](eda://c/<id>)` links, or `EDA_COPY_LINK_FORMAT=at` for `@eda-bridge-runtime:eda://c/<id>` auto-read paste in **Claude Code CLI / Gemini CLI** (`EDA_MCP_SERVER_NAME` overrides the server name).

---

## 3-Minute Quick Start (`v0.5.0a3`)

### Option A — Local Workstation (AI Client + ADS / AEDT on the Same PC)

```console
# 1. Install the vendor bridge(s) with --include-deps so eda-runtime is on PATH
pipx install --include-deps "ads-agent-bridge==0.5.0a3"
# and/or:
pipx install --include-deps "ansysem-agent-bridge==0.5.0a3"

# 2. Install the in-EDA "Copy for AI" menu, discover installs, and verify Protocol v2
ads-agent setup          # and/or: ansysem-agent setup
eda-runtime connect --local
eda-runtime doctor --probe
```

### Option B — Laptop AI Client + Remote Linux EDA Server (SSH)

1. **On the remote Linux EDA server**: install the bridge (`pipx install "ads-agent-bridge==0.5.0a3"` and/or `pipx install "ansysem-agent-bridge==0.5.0a3"`) and run `ads-agent setup` / `ansysem-agent setup`.
2. **On your laptop**: install `eda-bridge-runtime==0.5.0a3` and provision the self-contained Worker Kernel over passwordless SSH in one command:

```console
python -m pip install "eda-bridge-runtime==0.5.0a3"
eda-runtime connect --ssh user@eda-host --display :10
eda-runtime doctor --probe

# Optional: start loopback /ui console, Streamable HTTP /mcp,
# or opt-in remote SSH clipboard mirroring (off by default; min interval 1.5 s)
eda-runtime serve --mirror-remote-clipboard
```

### Connect Any MCP Client

Add this block to **Claude Code**, **VS Code**, **Codex**, **Cursor**, **Antigravity**, or any MCP host (your client spawns stdio MCP automatically; `eda-runtime serve` is only required for `/ui`, Streamable HTTP `/mcp`, or `--mirror-remote-clipboard`):

```json
{
  "mcpServers": {
    "eda-bridge-runtime": {
      "command": "eda-runtime",
      "args": ["mcp", "serve"]
    }
  }
}
```

---

## Unified MCP Surface & Protocol v2

### 5 MCP Tools + MCP Resources

| Surface | Name | Purpose & Safety Boundary |
| :--- | :--- | :--- |
| **Tool** | `eda.context` | Read-only resolution of `eda://c/<id>`, `eda://live/<conn>`, `mcp-resource://…`, and `@server:eda://…` refs; powers native Codex `openai/mentions` `@` search (`query`), recent captures (`recent`), connections (`connections`), and optional live design manifests. |
| **Tool** | `eda.docs` | Local version-matched vendor documentation (`query`, `get`, `status`) and AST Python SDK signature lookup (`symbol`); private docs never leave the EDA host. |
| **Tool** | `eda.inspect` | Strictly read-only official ADS/AEDT Python execution against the bound live session (zero disk writes, zero undo entries). |
| **Tool** | `eda.run` | `mode="live"` (default, alias `"live_patch"`: direct GUI edit via native undo or `branch_name`, never auto-saves), `mode="background"` (detached zero-copy in-place solve returning `job_id`), or opt-in `mode="copy_solve"` (bounded isolated copy under `<agent_home>/isolated_runs/`). |
| **Tool** | `eda.job` | Durable lifecycle control: `status`, `wait`, `cancel` (reaps isolated solver PID tree), and `rollback` (by `patch_id`). |
| **Resources** | `eda://c/{id}`, `eda://live/{connection}`, `eda://recent`, `eda://connections` | Standard MCP `resources/list`, `resources/templates/list`, `resources/read`, plus live `notifications/resources/list_changed` push on new local captures. |

### Architecture Highlights (`v0.5.0a3`)

- **Protocol v2 Dual-Lane Transport (`eda-bridge.protocol/v2`)**: Separates a non-blocking **Fast Lane** (`bridge.info`, `context.list`, `context.get`, `docs.*`, `job.status`, `job.cancel`) from the **Exec Lane** (`eda.inspect`, `eda.live_patch`, `eda.copy_solve`, `eda.rollback`) across 13 canonical operations with flat `eda-runtime.response/v2` envelopes.
- **Zero-Dependency Worker Kernel**: Remote SSH provisioning ships only the 25-module pure-stdlib `eda_bridge_runtime.kernel` subset—no UI, MCP, or client bloat on remote EDA hosts.
- **50% Smaller Surface**: `v0.5.0a1` removed all legacy popovers, staging queues, `S1..S50` handles, dual MCP servers, and fragile DOM hacks, cutting ~46k lines of legacy baggage across the three repositories while adding MCP Resources and standalone 3D HFSS parity.

---

## Verified Performance Baselines

> **Scope note:** Metrics below are dated, bounded engineering measurements on disposable synthetic testbenches ([public-readme-data-v1.json](evals/public-readme-data-v1.json)), not universal vendor speed rankings.

### Supervised Live-Edit Latency (Bound Live Session, Instant Undo)

![Observed supervised live-edit latency in ADS and AEDT](docs/assets/readme/supervised-live-edit-latency.png)

| Accepted Live Operation | ADS 2026 Update 2.1 | AEDT 2026 R1 |
| :--- | ---: | ---: |
| Warm parameter edit | **93–187 ms** | **296–453 ms** |
| Create object(s) + readback | 253 ms | 937 ms |
| Exact idempotent replay (zero duplicates) | 3 ms | 12 ms |
| Patch-local rollback (no implicit save) | 21 ms | 204 ms |

<details>
<summary><strong>Historical End-to-End Acceptance Baselines (2026-08-30 &amp; ADS 2027 Comparison)</strong></summary>

![Complete ADS and HFSS workflow time split between the Agent and the actual Bridge plus EDA work](docs/assets/readme/runtime-complete-workflow-time.png)

| Journey (2026-08-30 Frozen Baseline) | Codex Wall / Bridge + EDA | Secondary Agent Wall / Bridge + EDA |
| :--- | ---: | ---: |
| ADS circuit → data → two-page DDS (6 instances, 31 rows) | **40.594 s** / **5.157 s** | **36.953 s** / **5.157 s** |
| HFSS 3D Layout → solve → native report (5 freqs 1–5 GHz) | 242.657 s / 209.360 s | 229.328 s / 202.641 s |

![Agent wall time across six bounded repeated EDA tests](docs/assets/readme/codex-pi-bounded-tests.png)

- Full method & boundary notes: [2026-08-30 Baseline Summary](evals/BASELINE_2026-08-30_CODEX_PI_SUMMARY.md) · [Chart Generator](scripts/render_public_readme_charts.py).
- Separate 2026-09-01 ADS 2027 regression check: Runtime MCP + Skills passed **22/24** overall (**18/18** knowledge runs; `2.379 s` governed native median) vs **18/24** overall (**6/6** headless AC runs) for the official ADS MCP ([audited details](https://github.com/cottman99/ads-agent-bridge/blob/main/docs/BENCHMARK_ADS2027_HEADLESS_AC.md)).

</details>

---

## FAQ & Documentation Index

<details>
<summary><strong>1. Do I need to run <code>eda-runtime serve</code> before using Claude Code, VS Code Copilot, Codex, or Cursor?</strong></summary>
<p>No for local MCP stdio usage: your MCP host launches <code>eda-runtime mcp serve</code> automatically. Run <code>eda-runtime serve</code> only when you want the 240-LOC <code>/ui</code> console, Streamable HTTP <code>POST /mcp</code>, SSE <code>/v1/events</code>, or opt-in <code>--mirror-remote-clipboard</code>.</p>
</details>

<details>
<summary><strong>2. Can an AI agent silently overwrite or corrupt my open ADS schematic or HFSS project?</strong></summary>
<p>No. Reads run via read-only <code>eda.inspect</code>; direct live GUI tweaks run via <code>eda.run(mode="live")</code> with native undo / <code>branch_name</code> protection and zero implicit disk saves; background solves run in-place with artifacts isolated under the run directory (<code>mode="background"</code>), or on an explicit opt-in bounded scratch copy (<code>mode="copy_solve"</code>).</p>
</details>

<details>
<summary><strong>3. Does EDA Bridge Runtime poll my EDA windows or clipboard in the background?</strong></summary>
<p>No by default. <code>Copy for AI</code> writes an atomic JSON record only when you click (<code>&lt;= 50 ms</code>). Remote SSH clipboard mirroring is strictly opt-in via <code>eda-runtime serve --mirror-remote-clipboard</code> (minimum <code>1.5 s</code> fast-lane interval).</p>
</details>

<details>
<summary><strong>4. How do I upgrade from <code>v0.3.0a1</code> / <code>v0.4.0a1</code>?</strong></summary>
<p>Upgrade all three packages to <code>0.5.0a3</code> and re-run <code>ads-agent addon install</code> and/or <code>ansysem-agent context-addin install</code>—both installers automatically prune legacy popover files and old extra toolbar buttons. Existing MCP configs still passing <code>--surface vnext</code> remain temporarily accepted during migration.</p>
</details>

- **Contracts & Schemas**: [Protocol v2 Contract](docs/contracts/vnext-protocol-v2.md) · [`eda.context-ref/v1`](docs/schemas/context-ref-v1.schema.json) · [`request/v2`](docs/schemas/request-v2.schema.json) · [`response/v2`](docs/schemas/response-v2.schema.json)
- **Integrations**: [DeepSeek Harness Plugin (`integrations/dsh-eda-bridge/`)](integrations/dsh-eda-bridge/) · [Codex Plugin (`plugins/eda-bridge-runtime/`)](plugins/eda-bridge-runtime/)
- **Companion Bridges & History**: [ADS Agent Bridge](https://github.com/cottman99/ads-agent-bridge) · [AnsysEM Agent Bridge](https://github.com/cottman99/ansysem-agent-bridge) · [Acceptance Notes](docs/ACCEPTANCE.md) · [Changelog](CHANGELOG.md)
