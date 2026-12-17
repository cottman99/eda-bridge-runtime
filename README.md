# EDA Bridge Runtime

<p align="center">
  <img src="plugins/eda-bridge-runtime/assets/logo.png" width="136" alt="EDA Bridge Runtime logo">
</p>

<p align="center">
  <strong>Select content in Keysight ADS, Ansys HFSS, Cadence Virtuoso or JLCEDA Pro. Use <em>Copy for AI</em> and paste the reference into a connected AI client. Supported desktop apps show a card. Terminals use a text link.</strong>
</p>

<p align="center">
  <strong>English</strong> · <a href="README.zh-CN.md">简体中文</a> ·
  <a href="https://pypi.org/project/eda-bridge-runtime/"><img alt="PyPI" src="https://img.shields.io/pypi/v/eda-bridge-runtime"></a>
  <a href="https://pypi.org/project/eda-bridge-runtime/"><img alt="Python" src="https://img.shields.io/pypi/pyversions/eda-bridge-runtime"></a>
  <a href="https://github.com/cottman99/eda-bridge-runtime/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/cottman99/eda-bridge-runtime/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/github/license/cottman99/eda-bridge-runtime"></a>
</p>

**Copy for AI in 60 seconds** · Select a component, trace or 3D object and paste it into your question. Combine selections from different views in one prompt.

[![Download the 60-second English demo in landscape MP4](https://raw.githubusercontent.com/cottman99/eda-bridge-runtime/v0.6.0a8/docs/assets/readme/copy-for-ai-60s-en.jpg)](https://github.com/cottman99/eda-bridge-runtime/releases/download/v0.6.0a8/EDA_Bridge_Runtime_16x9_EN.mp4)

[Download landscape MP4](https://github.com/cottman99/eda-bridge-runtime/releases/download/v0.6.0a8/EDA_Bridge_Runtime_16x9_EN.mp4) · [Download portrait MP4](https://github.com/cottman99/eda-bridge-runtime/releases/download/v0.6.0a8/EDA_Bridge_Runtime_9x16_EN.mp4)

The film replays real DeepSeek Harness exchanges with a recreated interface and charts. After [pairing JLCEDA Pro in Connected mode](https://github.com/cottman99/jlceda-agent-bridge#quick-start), the Agent checked U1 net names from the selection alone. The other examples also used waveform data or port and report records from the demo workspace.

**EDA Bridge Runtime (`v0.6.0a8`)** is an open-source **MCP server**, **MCP Resources** host, and **Protocol v2** local/SSH control plane connecting **11 verified AI coding clients** (including **Codex Desktop & VS Code**, **DeepSeek Harness**, **Claude Desktop / Code**, **Gemini CLI**, **OpenCode**, and **VS Code Chat**) on **Windows, macOS, or Linux** controllers to **Keysight ADS**, **Ansys Electronics Desktop (AEDT)**, **Cadence Virtuoso / Maestro / ViVA / Spectre**, and **JLCEDA Pro** on **Windows, macOS, and Linux** EDA hosts.

Paste a selection in a connected client or use **@** to pick a recent capture. Compatible clients show inline cards. Others may show text links. Review the selection and the files available to your Agent before sending.

---

## How It Works in 10 Seconds

```mermaid
flowchart LR
    A["1. Select in ADS, HFSS, Virtuoso or JLCEDA Pro\nCopy for AI"] -->|"Atomic host JSON +\nCapsule-ready link +\nlist_changed push"| B["2. Paste in a connected client\nCard or text link, depending on client"]
    B -->|"5 MCP Tools + openai/mentions\nMCP Resources (eda://c/{id}, eda://live/{conn})"| C["3. Protocol v2 Dual-Lane Runtime\nFast Lane (docs/ctx/jobs) + Exec Lane"]
    C --> D["Read-Only Inspect\nDirect Live Edit (save_policy)\nZero-Copy Background or Opt-In Copy-Solve"]
```

| Step | What You Do | What Happens Under the Hood |
| :--- | :--- | :--- |
| **1. Capture** | Select objects or a tree branch in ADS, AEDT, or Virtuoso and click **`Copy for AI`** | Mints a compact ID, persists `eda.context-ref/v1` locally (zero cold SDK import), copies `[Label](mcp-resource://eda-bridge-runtime/eda%3A%2F%2Fc%2F<id>)` with a fallback-preserving companion HTML span, and pushes `notifications/resources/list_changed` |
| **2. Compose** | Paste links anywhere—or type **`@`** to pick live sessions (`eda://live/…`) & recent captures | **Codex App & VS Code**: both **`@` → `EDA Bridge Runtime`** AND **`Ctrl+V` paste** insert clickable `resourceMention` cards (zero plugin); **DeepSeek Harness**: one-step **`@`** AND **`Ctrl+V` paste** collapse into blue inline chips; **Claude / Gemini / OpenCode / VS Code Chat** discover live **MCP Resources** |
| **3. Execute** | Ask the agent to check docs, inspect parameters, tweak live, or run EM/circuit sweeps | Read-only `eda.inspect`, default direct `eda.run(mode="live")` governed by persistent `save_policy` (`user_approval` / `agent_decided` / `auto_save`), zero-copy `mode="background"` in-place solve, or opt-in bounded `mode="copy_solve"` |

---

## Visual Showcase & How to Read Cards, Links & `/ui`

### 1. Native Paste Cards & `@` Pickers — Codex Desktop vs DeepSeek Harness (`DSH`)

<p align="center">
  <img src="docs/assets/readme/v05-codex-paste-cards.png" alt="Codex Desktop composer turning pasted Copy for AI links into native clickable resourceMention cards with zero client plugin" width="820">
</p>

<p align="center">
  <img src="docs/assets/readme/v05-dsh-inline-chips.png" alt="Mixing local Keysight ADS and remote SSH Ansys HFSS as native inline chips in one AI prompt" width="820">
</p>

| Codex Desktop App — Two-Step `@` Picker | DeepSeek Harness (`DSH`) — One-Step `@` Picker |
| :---: | :---: |
| ![Codex Desktop App two-step @ picker showing red EDA Bridge Runtime scope chip with recent captures and live sessions](docs/assets/readme/v05-codex-at-picker.png) | ![DeepSeek Harness @ picker listing top EDA section with recent captures, live sessions, and green EDA button](docs/assets/readme/v05-dsh-at-picker.png) |
| *Type `@` → select `EDA Bridge Runtime` → the red scope chip lists recent captures above `Live` sessions.* | *Type `@` directly → the `EDA` group appears at the top (captures + `Live` sessions), with the green `● EDA` console button below.* |

#### When Does Codex Show a Clickable Card? (At a Glance)

| Where You Copy / How You Pick | Appearance in Codex | Works for AI? |
| :--- | :--- | :---: |
| **Local** ADS / HFSS / Virtuoso `Copy for AI` → `Ctrl+V` | ✅ **Clickable native card** | ✅ Yes |
| **`/ui` web console** `COPY` / `COPY LIVE` → `Ctrl+V` *(Windows / macOS / Linux)* | ✅ **Clickable native card** | ✅ Yes |
| **Remote SSH host** + local Windows `eda-runtime serve --mirror-remote-clipboard` → `Ctrl+V` | ✅ **Clickable native card** | ✅ Yes |
| **Type `@` → `EDA Bridge Runtime` → pick the top item** *(Windows / macOS / Linux)* | ✅ **Clickable native card** | ✅ Yes |
| **Remote desktop (`mstsc` / RDP / VNC)** plain copy → `Ctrl+V` | ⚠️ **Plain Markdown link** *(RDP/VNC forwards plain text only and strips hidden HTML format)* | ✅ **Yes** (`eda.context` resolves it identically) |

> **2-line daily rule (Windows, macOS & Linux controllers):**
> - **In DeepSeek Harness (`DSH`)**: `Ctrl+V` or `@` works identically everywhere—local or over remote desktop (`mstsc`/VNC)—and always renders blue inline chips.
> - **In Codex Desktop / Codex VS Code**: `Ctrl+V` from local ADS/HFSS or `/ui` turns straight into a clickable card; over remote desktop (`mstsc`/VNC), plain `Ctrl+V` still works cleanly, or type **`@` → `EDA Bridge Runtime`** (newest capture is always on top) to insert a card—zero background clipboard hooks required.

### 2. How to Read & Decode Context Links, Cards & `@` Entries

```text
[HFSS 3D@lab-gpu · PatchAnt · Port1](mcp-resource://eda-bridge-runtime/eda%3A%2F%2Fc%2F9b4e10)
 │       │         │          │      │                                  └─ Canonical URI: eda://c/9b4e10
 │       │         │          │      └─ MCP resource wrapper (server name + percent-encoded inner URI)
 │       │         │          └─ Selected object(s), port(s), or tree branch (omitted at design level)
 │       │         └─ Active design or cellview name
 │       └─ Remote SSH host alias (omitted for local workstation captures)
 └─ EDA tool badge: ADS | HFSS | HFSS 3D | AEDT | Virtuoso | Maestro | ViVA
```

| What You See in Chat or `@` | Meaning | What the Agent Reads Under the Hood |
| :--- | :--- | :--- |
| **`eda://c/<6-char>`** (e.g. `HFSS 3D@lab-gpu · PatchAnt · Port1`) | **Captured snapshot** from clicking `Copy for AI` | Resolves exact host, `(pid, port)`, project/workspace path, design/cellview, selected objects, and stat/fingerprint revision |
| **`eda://live/<conn>`** (e.g. `ADS · Live (ads-local)`, `AnsysEM@lab-gpu · Live (hfss-lab-gpu)`) | **Live session handle** from `@` picker or `/ui` **`COPY LIVE`** | Binds directly to the currently active EDA window on that connection without needing a fresh `Copy for AI` click |
| **`[Label]\(mcp-resource://…)`** *(backslash before `(`)* | **Plain-text paste escape in Codex** (via RDP/VNC or `Ctrl+Shift+V`) | `eda.context` automatically extracts the 6-char ID (`9b4e10`) despite `\(`—use local/`/ui` `Ctrl+V` or **`@` → `EDA Bridge Runtime`** for a clickable card |
| **Gray subtitle in `@` pickers** | **Disambiguation metadata** | `library:cell:view · host` or `design · host` for captures; `<EDA version> · <host> · live session` for live handles |

### 3. How to Open & Read the `/ui` Management Web Console

Start the local loopback console with `eda-runtime serve` and open the printed `http://127.0.0.1:<port>/ui` URL (or click the green **`● EDA`** button in DeepSeek Harness):


| Console Panel / Control | What It Shows | Action Buttons & When to Use Them |
| :--- | :--- | :--- |
| **Header & Status Banner** (`ONLINE: ads-local, hfss-lab-gpu`) | Loopback runtime status & last probe/action result | **`REFRESH`** forces an immediate re-probe of all local/SSH connections and recent copies |
| **`CONNECTIONS`** (`LOCAL` / `SSH`) | Registered local EDA installs and SSH remote hosts (`host`, `DISPLAY`, version, install path) | **`+ ADD LOCAL`** / **`+ ADD SSH`** (`user@host` + optional `DISPLAY :4`); **`COPY LIVE`** copies an `eda://live/<conn>` link; **`TEST`** probes live EDA windows; **`REMOVE`** unregisters the connection; **Save policy** switches `save_policy` |
| **`RECENT COPIES`** | Newest `Copy for AI` snapshots (`eda://c/<id>`) aggregated across local and SSH hosts | **`COPY`** puts that capture's link on your local clipboard—especially handy for remote Linux SSH captures when `--mirror-remote-clipboard` is off |

`/ui` focuses on connection management, `save_policy`, and RECENT COPIES. The Agent manages long-task status and cancellation through `eda.job`.

### 4. Real Native EDA Outputs (Unmodified Application Captures)

| Keysight ADS 2026 — 5.8 GHz Chebyshev BPF Schematic (`DE`) | Keysight ADS 2026 — Editable Data Display (`DDS`: S21/S11 + Smith) |
| :---: | :---: |
| ![Native Keysight ADS 2026 schematic of a 5.8 GHz 3rd-order Chebyshev bandpass filter](docs/assets/readme/ads-native-schematic.png) | ![Native Keysight ADS 2026 Data Display window showing S21/S11 markers at 5.8 GHz and Smith chart](docs/assets/readme/ads-native-dds.png) |

| Ansys AEDT 2026 R1 — 28 GHz 3D HFSS Patch Antenna | Ansys AEDT 2026 R1 — Native S11 Return-Loss Report (`-19.3 dB`) |
| :---: | :---: |
| ![Native Ansys 2026 R1 3D HFSS isometric view of a 28 GHz inset-fed patch antenna on Rogers RT/duroid 5880](docs/assets/readme/ansys-native-3d-hfss.png) | ![Native Ansys 2026 R1 HFSS return loss plot showing -19.3 dB resonance near 28.9 GHz](docs/assets/readme/ansys-native-s-parameters.png) |

| Cadence Virtuoso Studio IC25.1 — Schematic Right-Click (`Copy for AI`) | Cadence Virtuoso Studio IC25.1 — Library Manager (`EDA Agent` + Right-Click) |
| :---: | :---: |
| ![Native Cadence Virtuoso Studio IC25.1 Schematic Editor with EDA Agent menu and multi-select right-click Copy for AI Ctrl+Shift+C](docs/assets/readme/virtuoso-native-schematic-rightclick.png) | ![Native Cadence Virtuoso Studio IC25.1 Library Manager with EDA Agent banner menu and right-click Copy for AI](docs/assets/readme/virtuoso-native-libmgr-rightclick.png) |

---

## Ecosystem & Verified Harness Support Matrix

### Companion Vendor Bridges (Protocol v2 — `v0.6.0a8`)

| Package | Role | Supported Platforms & Capabilities |
| :--- | :--- | :--- |
| **[eda-bridge-runtime](https://github.com/cottman99/eda-bridge-runtime)** (`0.6.0a8`) | Control plane, unified MCP server, `openai/mentions` + live **MCP Resources**, dual-format clipboard, persistent 3-mode `save_policy`, SSH Worker Kernel provisioner, self-healing DSH plugin, `/ui` console | **Windows, macOS & Linux** controllers (`dependencies = []`; `pbcopy`, `wl-copy`, `xclip`, `xsel`, Win32) |
| **[virtuoso-agent-bridge](https://github.com/cottman99/virtuoso-agent-bridge)** (`0.6.0a8`) | Cadence Virtuoso, Maestro, ViVA, Library Manager & Spectre addon + execution bridge | Linux EDA host (Windows/macOS/Linux SSH controllers) · **IC25.1** & **IC6.1.8** · [Capability Matrix](https://github.com/cottman99/virtuoso-agent-bridge/blob/main/docs/CAPABILITY_MATRIX.md) |
| **[ads-agent-bridge](https://github.com/cottman99/ads-agent-bridge)** (`0.6.0a8`) | Keysight ADS DE/DDS addon + execution bridge | Windows & Linux · ADS 2025+ stable · ADS 2024 Update 2 preview · [Capability Matrix](https://github.com/cottman99/ads-agent-bridge/blob/main/docs/CAPABILITY_MATRIX.md) |
| **[ansysem-agent-bridge](https://github.com/cottman99/ansysem-agent-bridge)** (`0.6.0a8`) | Ansys AEDT add-in + execution bridge | Windows & Linux · AEDT 2026 R1 verified · Standalone **3D HFSS `.aedt`**, **HFSS 3D Layout**, PyAEDT & PyEDB · [Capability Matrix](https://github.com/cottman99/ansysem-agent-bridge/blob/main/docs/CAPABILITY_MATRIX.md) |
| **[jlceda-agent-bridge](https://github.com/cottman99/jlceda-agent-bridge)** (`0.6.0a8`) | JLCEDA Pro / EasyEDA Pro `.eext` extension + Protocol v2 CLI bridge  | [Windows setup](https://github.com/cottman99/jlceda-agent-bridge#quick-start) · Pro 4.1.126 sends chunked selections. Upgrade both the extension and the local receiver. |

### Verified Per-Harness `@` & Paste Capability Matrix

Each harness below was audited directly against its installed client bundle/binary and live MCP protocol support:

| AI Harness | `@` / Context Picker Method | Picker → Card / Chip | `Ctrl+V` Paste (`v0.6.0a8`) | Recommended `EDA_COPY_LINK_FORMAT` |
| :--- | :--- | :--- | :--- | :--- |
| **Codex Desktop App** (`26.1123+`) | Two-step: **`@` → `EDA Bridge Runtime`** → live search (`openai/mentions`) | ✅ Clickable `resourceMention` card + preview drawer | ✅ **Clickable card** from local copy, `/ui` `COPY`, or Windows `--mirror-remote-clipboard`; plain text over RDP/VNC still resolves cleanly via `eda.context` | `mcp-resource` *(default)* |
| **Codex VS Code Ext** (`26.908+`) | Two-step: **`@` → `EDA Bridge Runtime`** (`mentions/search`) | ✅ Native `resourceMention` card | ✅ **Native card** from local copy, `/ui` `COPY`, or Windows `--mirror-remote-clipboard`; plain text over RDP/VNC resolves via `eda.context` | `mcp-resource` *(default)* |
| **DeepSeek Harness (`DSH`)** (`0.2.2-rc.5+`) | One-step: **`@`** → top **`EDA`** group (`/v1/mentions`) | ✅ Blue inline chip + sent pill (`ReferenceChipNode`) | ✅ **Auto-collapses into blue inline chip immediately** (reads `text/plain` only; zero HTML side effect) | `mcp-resource` or `eda` |
| **Claude Desktop** | **`+` / Connectors / `@`** attaches live **MCP Resources** (`eda://c/…`, `eda://live/…`) | ✅ Native MCP Resource attachment chip | Preserves full `[Label](mcp-resource://…)` text (zero ID loss); resolved cleanly by `eda.context` | `mcp-resource` or `eda` |
| **Claude Code CLI** (`2.1+`) | **`@`** fuzzy-completes `@eda-bridge-runtime:eda://…` (`list_changed`) | ⚠️ Highlighted `@server:uri` + client auto-read | Plain text (`eda.context`); paste `@eda-bridge-runtime:eda://c/<id>` for client auto-read | `at` *(auto-read paste)* or `eda` |
| **Claude Code VS Code Ext** | Webview `@` searches workspace files only (CLI handles `@server:uri`) | ⚠️ Files only in GUI `@` | Plain text; resolved cleanly by `eda.context` | `eda` or `mcp-resource` |
| **Gemini CLI** (`0.67+`) | **`@`** completes MCP resources (`ResourceRegistry` + `list_changed`) | ⚠️ `@server:uri` + client resource read card | Plain text (`eda.context`); paste `@eda-bridge-runtime:eda://c/<id>` for client auto-read | `at` *(auto-read paste)* or `eda` |
| **OpenCode CLI** (`1.18+`) | **`@`** completes MCP resources (`list_changed` live refresh) | ✅ TUI `extmark` highlighted badge + auto-read | Plain text; resolved cleanly by `eda.context` | `eda` or `mcp-resource` |
| **VS Code Native Chat** (`1.140+`) | **`Add Context → MCP Resources`** + `/mcp.eda-bridge-runtime.*` prompts | ✅ Native Chat Context Pill | Plain text; resolved cleanly by `eda.context` | `eda` or `mcp-resource` |
| **ZCode (`3.17+`) & WorkBuddy (`5.9+`)** | Standard 5 MCP tools (`mcp.servers` / `.mcp.json`) + MCP Apps host | — | Plain text (ZCode reads `text/plain` only); resolved cleanly by `eda.context` | `eda` or `mcp-resource` |
| **Codex CLI (`0.173+`), Antigravity, Cursor** | Standard 5 MCP tools + `read_mcp_resource` | — | Plain text; resolved cleanly by `eda.context` | `eda` or `mcp-resource` |

<details>
<summary><strong>Advanced: Clipboard Link Formats &amp; Companion HTML (<code>EDA_COPY_LINK_FORMAT</code>, <code>EDA_COPY_HTML</code>)</strong></summary>

Defaults to `EDA_COPY_LINK_FORMAT=mcp-resource` (`[Label](mcp-resource://eda-bridge-runtime/eda%3A%2F%2Fc%2F<id>)`) paired with a fallback-preserving companion HTML span (`<span resource-mention-resource-uri="eda://…" …>[Label](mcp-resource://…)</span>`) so **`Ctrl+V` natively turns into cards in both Codex App / VS Code AND DeepSeek Harness** while non-Codex rich-text editors (Claude Desktop, Notion, Feishu, Word) harmlessly strip unknown attributes and preserve the exact link text with zero ID loss.

- Set `EDA_COPY_HTML=0` for plain-text-only clipboard writes.
- Set `EDA_COPY_LINK_FORMAT=eda` for shortest `[Label](eda://c/<id>)` links.
- Set `EDA_COPY_LINK_FORMAT=at` for `@eda-bridge-runtime:eda://c/<id>` client-side auto-read paste in **Claude Code CLI / Gemini CLI** (`EDA_MCP_SERVER_NAME` overrides the server name).

</details>

---

## Quick Start

### Option A — Local Workstation (AI Client + ADS / AEDT / Virtuoso on the Same PC)

If pipx reports an incompatible uv version, set `$env:PIPX_DEFAULT_BACKEND='pip'` in this PowerShell session and retry.

```console
# 1. Pick one bridge; --include-deps exposes the eda-runtime command
pipx install --include-deps "ads-agent-bridge==0.6.0a8"
pipx install --include-deps "ansysem-agent-bridge==0.6.0a8"
pipx inject ansysem-agent-bridge "pyaedt==1.4.0"
# Cadence Virtuoso (Linux host):
pipx install --include-deps "virtuoso-agent-bridge==0.6.0a8"

# 2. Install the in-EDA "Copy for AI" menu, discover installs, and verify Protocol v2
virtuoso-agent setup --with-libmgr
# ADS
ads-agent setup
# AEDT
ansysem-agent --pretty setup --aedt-root /opt/ansys/v261/AnsysEM --version 2026.1 --personal-lib /path/to/PersonalLib
eda-runtime connect --local
eda-runtime doctor --probe
```

To use multiple bridges from one Runtime, install them into the same Python virtual environment.

### Option B — Windows / macOS / Linux Controller + Remote Linux EDA Server (SSH)

Have Python 3.10+, non-interactive SSH access, and a licensed EDA installation ready. If using pipx on Linux, make sure the chosen Python supports `venv` (typically `python3-venv` on Debian or Ubuntu).

1. **Linux EDA server**: Follow the [Virtuoso](https://github.com/cottman99/virtuoso-agent-bridge), [ADS](https://github.com/cottman99/ads-agent-bridge), or [AEDT](https://github.com/cottman99/ansysem-agent-bridge) README to install and configure the in-EDA addon. Virtuoso can use system `/usr/bin/python3` 3.9+ for the sidecar and needs Python 3.10+ for the bridge service.
2. **Controller**: Create and activate a Python virtual environment. Install the Runtime and the vendor bridge into **that same environment** so `connect` can bundle the adapter with the SSH Worker. For Virtuoso:

```console
python -m pip install "eda-bridge-runtime==0.6.0a8" "virtuoso-agent-bridge==0.6.0a8"
eda-runtime connect --ssh user@eda-host --display :2
eda-runtime doctor --probe
```

**Verify Copy for AI**　After setup, leave `eda-runtime serve --mirror-remote-clipboard` running for SSH copies. Select an object, click **Copy for AI**, wait for synchronization and paste into Codex Desktop. Check the name on the blue reference or chip before sending. If the name differs or the mirror reports an error, run `eda-runtime doctor --probe`, reconnect and copy again.

**Multiple installs**　Use pipx under the SSH login account. Discovery checks its pipx environments before older launchers on PATH. Make custom PIPX_HOME settings visible to non-interactive SSH sessions. For Virtuoso, live sessions and configured paths take priority. When scanning the same directory, IC25.1 ranks ahead of IC618.

**Windows remote copy**　Start the server with `--mirror-remote-clipboard` and wait for the initial connection. Copy in the EDA and check the pasted capsule label. If a sync tool echoes the same reference as plain text, Runtime attempts one HTML repair within four seconds of writing it. Use a single clipboard sync tool.

**HFSS**　Check for `pyaedt.available` set to `true` in `eda-runtime doctor --probe`. Discovery checks pipx. For a custom location, run `pipx environment --value PIPX_HOME` on the server. Append `--remote-python /absolute/pipx/home/venvs/ansysem-agent-bridge/bin/python` to the controller’s `eda-runtime connect --ssh` command using the actual absolute path.

For ADS or AEDT, replace `virtuoso-agent-bridge==0.6.0a8` with `ads-agent-bridge==0.6.0a8` or `ansysem-agent-bridge==0.6.0a8`. Use the X11 display for your EDA session. If discovery does not select the intended Python, add `--remote-python /path/to/python3.11` to `connect`.

In the `doctor` JSON output, find your connection and check `reachable: true` and `bridge_version`.

Optional: Run `eda-runtime serve` for the local `/ui` console. Add `--mirror-remote-clipboard` to opt in to SSH clipboard mirroring. On macOS/Linux controllers, mirroring copies plain-text links; browser `/ui` COPY supports cross-platform `text/plain` + `text/html` cards.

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
| **Tool** | `eda.inspect` | Strictly read-only official ADS/AEDT Python or Virtuoso SKILL execution against the bound live session (zero disk writes, zero undo entries). |
| **Tool** | `eda.run` | `mode="live"` (default, alias `"live_patch"`: direct GUI edit governed by persistent `save_policy`: `user_approval` default / `agent_decided` / `auto_save`), `mode="background"` (detached zero-copy in-place solve returning `job_id`), or opt-in `mode="copy_solve"` (bounded isolated copy under `<agent_home>/isolated_runs/`). |
| **Tool** | `eda.job` | Durable task status and cancellation: `status`, `wait`, `cancel` (reaps isolated solver PID tree). Generic programmatic `rollback` is retired (`unsupported_operation`). |
| **Resources** | `eda://c/{id}`, `eda://live/{connection}`, `eda://recent`, `eda://connections` | Standard MCP `resources/list`, `resources/templates/list`, `resources/read`, plus live `notifications/resources/list_changed` push on new local captures. |

### Architecture Highlights

- **Protocol v2 Dual-Lane Transport (`eda-bridge.protocol/v2`)**: Separates a non-blocking **Fast Lane** (`bridge.info`, `context.list`, `context.get`, `docs.*`, `job.status`, `job.cancel`) from the **Exec Lane** (`eda.inspect`, `eda.live_patch`, `eda.copy_solve`; `eda.rollback` is retired and returns `unsupported_operation`) with flat `eda-runtime.response/v2` envelopes.
- **Persistent 3-Mode `save_policy`**: Configurable globally or per-connection via `eda-runtime config`, HTTP API, or `/ui` (`user_approval` default: never auto-saves; `agent_decided`: lets the agent decide when to save; `auto_save`: saves after verified edits where supported).
- **Zero-Dependency Worker Kernel**: Remote SSH provisioning ships only the 25-module pure-stdlib `eda_bridge_runtime.kernel` subset—zero UI, MCP, or client bloat on remote EDA hosts.
- **Zero-Popup, Single-Action Ergonomics**: Every supported EDA exposes one instant `Copy for AI` action (zero popovers or staging queues), backed by standard MCP Resources and explicit user-controlled isolation.

---

## FAQ & Documentation Index

<details>
<summary><strong>1. Do I need to run <code>eda-runtime serve</code> before using Claude Code, VS Code Copilot, Codex, or Cursor?</strong></summary>
<p>No for local MCP stdio usage: your MCP host launches <code>eda-runtime mcp serve</code> automatically. Run <code>eda-runtime serve</code> only when you want the <code>/ui</code> console, Streamable HTTP <code>POST /mcp</code>, SSE <code>/v1/events</code>, or opt-in <code>--mirror-remote-clipboard</code>.</p>
</details>

<details>
<summary><strong>2. Can an AI agent silently overwrite or corrupt my open ADS schematic or HFSS project?</strong></summary>
<p>Reads use strictly read-only <code>eda.inspect</code>, and live edits via <code>eda.run(mode="live")</code> follow your configured <code>save_policy</code> (default <code>user_approval</code>, which never auto-saves; you can switch to <code>agent_decided</code> or <code>auto_save</code> per connection or globally in <code>/ui</code> or CLI). When you run an in-place solver (<code>mode="background"</code>), each EDA follows its own native disk rules (ADS netlisting/simulation and HFSS <code>Analyze</code> save/update project files and results on disk). Because EDA hierarchies (cellviews, cells, testbenches, substrates, project <code>$variables</code>) have no universal automatic branch rule, the bridge never guesses or silently copies multi-GB workspaces—when you want to protect existing results, copy/switch inside ADS or AEDT and click <code>Copy for AI</code>, or explicitly request <code>mode="copy_solve"</code>.</p>
</details>

<details>
<summary><strong>3. Does EDA Bridge Runtime poll my EDA windows or clipboard in the background?</strong></summary>
<p>No by default. <code>Copy for AI</code> writes an atomic JSON record only when you click. Remote SSH clipboard mirroring is strictly opt-in via <code>eda-runtime serve --mirror-remote-clipboard</code> (minimum <code>1.5 s</code> fast-lane interval).</p>
</details>

<details>
<summary><strong>4. How do I upgrade from <code>v0.3.0a1</code> / <code>v0.4.0a1</code>?</strong></summary>
<p>Upgrade to <code>0.6.0a8</code> (Protocol v2) and re-run <code>virtuoso-agent setup --with-libmgr</code>, <code>ads-agent addon install</code>, and/or <code>ansysem-agent context-addin install</code>—installers automatically prune legacy files. Existing MCP configs still passing <code>--surface vnext</code> remain temporarily accepted during migration.</p>
</details>

- **Contracts & Schemas**: [Protocol v2 Contract](docs/contracts/vnext-protocol-v2.md) · [`eda.context-ref/v1`](docs/schemas/context-ref-v1.schema.json) · [`request/v2`](docs/schemas/request-v2.schema.json) · [`response/v2`](docs/schemas/response-v2.schema.json)
- **Integrations**: [DeepSeek Harness Plugin (`integrations/dsh-eda-bridge/`)](integrations/dsh-eda-bridge/) · [Codex Plugin (`plugins/eda-bridge-runtime/`)](plugins/eda-bridge-runtime/)
- **Companion Bridges & History**: [Virtuoso Agent Bridge](https://github.com/cottman99/virtuoso-agent-bridge) · [ADS Agent Bridge](https://github.com/cottman99/ads-agent-bridge) · [AnsysEM Agent Bridge](https://github.com/cottman99/ansysem-agent-bridge) · [Acceptance Notes](docs/ACCEPTANCE.md) · [Changelog](CHANGELOG.md)
