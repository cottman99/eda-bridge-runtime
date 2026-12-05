# EDA Bridge Runtime

<p align="center">
  <img src="plugins/eda-bridge-runtime/assets/logo.png" width="150" alt="EDA Bridge Runtime logo">
</p>

<p align="center"><strong>Ask naturally. Reach the right EDA. Keep the work recoverable and verifiable.</strong></p>

<p align="center">
  <strong>English</strong> · <a href="README.zh-CN.md">简体中文</a> ·
  <a href="https://pypi.org/project/eda-bridge-runtime/"><img alt="PyPI" src="https://img.shields.io/pypi/v/eda-bridge-runtime"></a>
  <a href="https://pypi.org/project/eda-bridge-runtime/"><img alt="Python" src="https://img.shields.io/pypi/pyversions/eda-bridge-runtime"></a>
  <a href="https://github.com/cottman99/eda-bridge-runtime/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/cottman99/eda-bridge-runtime/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/github/license/cottman99/eda-bridge-runtime"></a>
</p>

**EDA Bridge Runtime** is an open-source **Model Context Protocol (MCP) server** and local/SSH control plane that connects AI agents (**Codex**, **Antigravity**, **Claude Code**, **Cursor**, **Pi**, and **DeepSeek Harness**) to **Keysight ADS** (DE, DDS, Momentum) and **Ansys Electronics Desktop (AEDT)** (HFSS, HFSS 3D Layout, PyAEDT, PyEDB) on **Windows and Linux**. It gives engineers visual **Point-and-Ask** `[@eda:Sn ...]` handles, strict target routing, transaction/branch rollback, isolated copy simulation, and durable job recovery without exposing private PDKs, customer schematics, or raw vendor documentation outside the EDA host.

![One engineering request reaches local or remote EDA work and returns a verified result](docs/assets/readme/runtime-engineer-workflow-v3.png)

---

## System Architecture (`v0.3.0a1` vNext)

EDA Bridge Runtime splits **AI interaction** (compact `5-tool` MCP + HTTP/SSE + local Web UI) from **vendor execution** (local or SSH-attached vendor Bridges running version-matched official Python).

![EDA Bridge Runtime v0.3.0a1 5-tool MCP control plane architecture](docs/assets/readme/vnext-architecture.png)

### The 5-Tool vNext MCP Surface

| MCP Tool | Purpose | Safety Guarantee |
| --- | --- | --- |
| `eda.context` | Resolve `[@eda:Sn]` handles or `EDA_CONTEXT:v2:`, inspect focus/locks, and surface decoded live `design_manifest` | Read-only; never guesses an unverified foreground window |
| `eda.docs` | Query version-matched vendor Python/AEL/PyAEDT/PyEDB APIs, indexed `helpers.py`, and job-verified memory snippets | Offline local doc index; stays private on the EDA host |
| `eda.inspect` | Run bounded live geometry, hierarchy, setup, sweep, and port probes | Strictly read-only; zero file writes |
| `eda.run` | Execute `live_patch` (reversible transaction/branch edit) or `copy_solve` (isolated sibling simulation) | Never implicitly saves user files; enforces idempotency keys |
| `eda.job` | Poll solver progress, read durable receipts, recover after disconnect, or cancel long solves cleanly | Loopback-only control plane (`127.0.0.1`); survives client disconnects |

---

## Point-and-Ask Interface & Workflow

Select any circuit component, net, layout port, setup, or sweep inside **Keysight ADS** or **Ansys AEDT**, add a short note in the pre-warmed keyboard popover, and paste the compact `[@eda:Sn ...]` token straight into your Agent chat.

![Four-step Point-and-Ask workflow from visual selection to verified execution](docs/assets/readme/vnext-point-and-ask-flow.png)

- **Keystroke staging**: Press `Enter` (copy single handle), `+ Stage` (queue silently into the 50-item persistent `StagingStore` ring), or `Ctrl+Enter` (copy the entire batch).
- **Anti-hijack SSH clipboard sync**: When connected over SSH, newly staged handles sync automatically to your local clipboard without overwriting whatever was on your clipboard at startup.
- **Native DeepSeek Harness Dock (`@eda-bridge-runtime/dsh-eda-bridge`)**: Renders live click-to-copy `Sn` chips above the composer plus a staging drawer, node connection wizard, and diff preview card.
- **Environment Center Web UI (`eda-runtime ui`)**: Opens the loopback web console to manage local/SSH nodes, monitor running EM/circuit jobs, and inspect staged `Sn` handles.

### Context Formats: `[@eda:Sn ...]` vs. Legacy `EDA_CONTEXT:v2:`

| Dimension | `[@eda:Sn ...]` Inline Handle (`v0.3.0a1`) | Legacy `EDA_CONTEXT:v2:` Paste Block |
| --- | --- | --- |
| Token & visual footprint | Single short handle (`[@eda:S1 R1 (ADS)]`) backed by persistent 50-item ring | ~20-line human-readable JSON envelope + checksum |
| Cross-tool / cross-node mixing | Mix ADS and AEDT selections across local and SSH hosts in one batch | Single snapshot per copy |
| Multi-process coherence | File-backed mtime/digest reload syncs across CLI, MCP server, and DSH | Self-contained payload |
| Backward compatibility | Resolved via `eda.context(refs=["S1"])` | Still 100% accepted by `eda.context` |

---

## Quick Start (10 Seconds)

### 1. Install on the Agent Host

```console
python -m pip install "eda-bridge-runtime==0.3.0a1"
eda-runtime doctor
```

Install the vendor Bridge(s) on each EDA workstation or server (installing a Bridge also brings its compatible Runtime dependency):

- **Keysight ADS (DE / DDS / Momentum)**: [ADS Agent Bridge](https://github.com/cottman99/ads-agent-bridge) (`pipx install ads-agent-bridge`)
- **Ansys Electronics Desktop (HFSS / 3D Layout / PyEDB)**: [AnsysEM Agent Bridge](https://github.com/cottman99/ansysem-agent-bridge) (`pipx install ansysem-agent-bridge`)

### 2. Connect Your AI Client (Copy-Ready MCP Config)

Add the vNext MCP server to **Antigravity**, **Claude Code**, **Cursor**, or any standard MCP client (`mcpServers`):

```json
{
  "mcpServers": {
    "eda-bridge-runtime": {
      "command": "eda-runtime",
      "args": ["mcp", "serve", "--surface", "vnext"]
    }
  }
}
```

Or generate/install isolated client integrations directly from the CLI:

```console
# Codex isolated profile (vNext 5-tool MCP + skill)
eda-runtime agent-profile codex install --surface vnext

# Pi Agent extension
eda-runtime agent-profile pi install --help

# Local loopback API daemon & Environment Center Web UI (port auto-selected if --port 0)
eda-runtime serve --port 0
eda-runtime ui
```

---

## Support Matrix

| Category | Supported Targets & Capabilities | Notes |
| --- | --- | --- |
| **EDA Simulators** | Keysight ADS 2025+ (2024.2 Preview; DE, DDS, Momentum) · Ansys AEDT 2026 R1 (HFSS, HFSS 3D Layout, PyAEDT, PyEDB) | Uses official installed Python/APIs; does not ship proprietary vendor code |
| **AI Agent Clients** | Codex · Antigravity · Claude Code · Cursor · Pi Agent · DeepSeek Harness (`@eda-bridge-runtime/dsh-eda-bridge`) | Standard MCP stdio (`--surface vnext`), loopback HTTP/SSE, and native DSH plugin |
| **Deployment Topologies** | Single workstation (`local`) · Multi-node workstation + Linux SSH EDA server (`ssh` + auto-provisioning) | Same safety, audit, and `Sn` staging path across both topologies |
| **Operating Systems** | Windows 10/11 · Linux (with X11/Xvfb GTK3 or Tk selection popovers) | Loopback `127.0.0.1` binding only |

---

## Real Native EDA Results (Public Acceptance)

These captures come from real ADS and AEDT application windows run on public synthetic testbenches (not mockups or Python replots).

| Editable ADS result | Editable HFSS result |
| --- | --- |
| ![Native ADS Data Display from the public acceptance](docs/assets/readme/ads-native-dds.png) | ![Native AEDT S-parameter Report from the public acceptance](docs/assets/readme/ansys-native-s-parameters.png) |

| Model state you can inspect | Recoverable Runtime execution route |
| --- | --- |
| ![Native AEDT model window with project tree, layout and stackup](docs/assets/readme/ansys-native-layout-stackup.png) | ![One natural-language request becomes one recoverable EDA plan and returns fresh evidence](docs/assets/readme/runtime-user-flow.png) |

---

## Observed Performance & Benchmarks

> **Scope note:** All numbers below are dated, bounded engineering baselines on disposable synthetic projects (`evals/public-readme-data-v1.json`), not statistical vendor rankings.

### Supervised Live-Edit Latency (No Restart, Patch-Local Rollback)

![Observed supervised live-edit latency in ADS and AEDT](docs/assets/readme/supervised-live-edit-latency.png)

| Accepted live operation | ADS 2026 Update 2.1 | AEDT 2026 R1 |
| --- | ---: | ---: |
| Warm parameter edit | **93–187 ms** | **296–453 ms** |
| Create object(s) + readback | 253 ms | 937 ms |
| Exact idempotent replay (zero duplicates) | 3 ms | 12 ms |
| Patch-local rollback (no implicit save) | 21 ms | 204 ms |

### Complete End-to-End Journeys (2026-08-30 Frozen Baseline)

![Complete ADS and HFSS workflow time split between the Agent and the actual Bridge plus EDA work](docs/assets/readme/runtime-complete-workflow-time.png)

- **ADS circuit → data → two-page DDS** (from empty workspace, 6 instances, 31 finite rows, freshly reopened rectangular/polar DDS): Codex **40.594 s** wall (**5.157 s** Bridge + EDA) · Pi **36.953 s** wall (**5.157 s** Bridge + EDA).
- **HFSS 3D Layout → solve → native report** (from empty project, 3 layers, 2 ports, 5 frequencies 1–5 GHz, freshly reopened report): Codex **242.657 s** wall (**209.360 s** Bridge + EDA) · Pi **229.328 s** wall (**202.641 s** Bridge + EDA).

| Journey | Codex wall / Bridge + EDA | Pi wall / Bridge + EDA |
| --- | ---: | ---: |
| ADS circuit → data → two-page DDS | 40.594 s / 5.157 s | 36.953 s / 5.157 s |
| HFSS layout → solve → report | 242.657 s / 209.360 s | 229.328 s / 202.641 s |

![Codex and Pi Agent wall time across six bounded repeated EDA tests](docs/assets/readme/codex-pi-bounded-tests.png)

- See the [bounded benchmark summary](evals/BASELINE_2026-08-30_CODEX_PI_SUMMARY.md), [machine-readable chart data](evals/public-readme-data-v1.json), and [chart generator](scripts/render_public_readme_charts.py).
- A separate 2026-09-01 ADS 2027 comparison tested Runtime MCP + Skills against the official ADS MCP across 3 trials/case: Runtime passed **22/24** overall and **18/18** knowledge runs (`2.379 s` governed native program median), vs **18/24** overall and **6/6** headless AC execution runs for the official surface. See the [audited comparison](https://github.com/cottman99/ads-agent-bridge/blob/main/docs/BENCHMARK_ADS2027_HEADLESS_AC.md).

---

## Safety & Privacy Guarantees

- **Loopback-only & host-private**: Services bind strictly to `127.0.0.1` (cross-machine links go over user-authenticated SSH). PDKs, customer schematics, `.aedt`/`.aedb` bundles, and local vendor docs stay on the EDA host.
- **No implicit save on user projects**: Supervised live edits verify readback and leave saving or reverting explicit (`undo` / `revert_design` / `branch_name` rollback).
- **Isolated solver sandboxes**: `copy_solve` clones projects/inputs to sibling workspaces so EM and circuit sweeps never overwrite original designs.
- **Durable jobs & idempotent retries**: Long solves emit receipts before execution, survive client disconnects, stream live progress in `eda.job`, and never duplicate mutations on retry.
- **No credential leakage in handles or ledger**: `[@eda:Sn]` handles and `EDA_CONTEXT:v2:` tokens hold only locators and content fingerprints; append-only ledgers store bounded metadata rather than raw chat transcripts.

---

## Frequently Asked Questions (FAQ)

<details>
<summary><strong>1. Which AI agents and IDEs work with EDA Bridge Runtime?</strong></summary>
<p>Any Model Context Protocol (MCP) client works via <code>eda-runtime mcp serve --surface vnext</code>, including Codex, Antigravity, Claude Code, Cursor, and Pi. DeepSeek Harness additionally gets native <code>Sn</code> selection chips and docking panels via <code>@eda-bridge-runtime/dsh-eda-bridge</code>.</p>
</details>

<details>
<summary><strong>2. Can the AI overwrite or corrupt my live ADS schematic or HFSS project?</strong></summary>
<p>No by default. Every action runs inside explicit mode boundaries: <code>eda.inspect</code> is read-only, <code>live_patch</code> requires a bound session fingerprint + reversible transaction/branch rollback without auto-saving, and <code>copy_solve</code> operates strictly on a protected sibling copy.</p>
</details>

<details>
<summary><strong>3. How do I run the AI Agent on my laptop while ADS or HFSS runs on a Linux server?</strong></summary>
<p>Install Runtime on your laptop, install <code>ads-agent-bridge</code> or <code>ansysem-agent-bridge</code> on the Linux server, and register the server via the Environment Center Web UI (SSH provisioning) or <code>eda-runtime</code>. Point-and-Ask selections made inside X11/Xvfb on the Linux server automatically sync to your laptop clipboard.</p>
</details>

<details>
<summary><strong>4. What is the difference between <code>[@eda:Sn ...]</code> and <code>EDA_CONTEXT:v2:</code>?</strong></summary>
<p><code>[@eda:Sn ...]</code> (introduced in v0.3.0a1) is a compact immutable reference stored in Runtime's 50-item ring buffer and resolved on demand with <code>eda.context(refs=[...])</code>, saving prompt space and enabling multi-window/cross-EDA batching. Legacy <code>EDA_CONTEXT:v2:</code> JSON blocks remain fully supported.</p>
</details>

<details>
<summary><strong>5. Does EDA Bridge Runtime replace official vendor APIs with limited wrappers?</strong></summary>
<p>No. Runtime + vendor Bridges let Agents search version-matched local documentation and execute official ADS Python/AEL or Ansys PyAEDT/PyEDB code inside governed, verified transactions. Missing Markdown packs never block official Python execution.</p>
</details>

---

## Documentation & Links

- [Architecture overview](docs/ARCHITECTURE.md) · [Capability growth model](docs/CAPABILITY_MODEL.md)
- [Native execution and vNext migration](docs/NATIVE_EXECUTION.md)
- [MCP and Codex integration](docs/MCP_AND_CODEX.md) · [Pi Agent pilot](docs/PI_AGENT_PILOT.md)
- [Agent host, EDA host, and combined deployment](docs/DEPLOYMENT_ROLES.md)
- [Acceptance evidence](docs/ACCEPTANCE.md) · [October core acceptance](https://github.com/cottman99/eda-bridge-runtime/blob/v0.2.0a1/docs/VALIDATION_2026-10-23_NATIVE_CORE.md)
- [Request protocol schema](docs/schemas/request-v1.schema.json) · [Changelog](CHANGELOG.md) · [Current scope](docs/V0_1_SCOPE.md)

> **Software Status:** Public alpha (`0.3.0a1`). Validate new setups on disposable projects before running production designs.
