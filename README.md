# EDA Bridge Runtime

<p align="center">
  <img src="plugins/eda-bridge-runtime/assets/logo.png" width="150" alt="EDA Bridge Runtime logo">
</p>

<p align="center"><strong>Point in your EDA window. Ask naturally. Keep every edit reversible and every simulation verifiable.</strong></p>

<p align="center">
  <strong>English</strong> · <a href="README.zh-CN.md">简体中文</a> ·
  <a href="https://pypi.org/project/eda-bridge-runtime/"><img alt="PyPI" src="https://img.shields.io/pypi/v/eda-bridge-runtime"></a>
  <a href="https://pypi.org/project/eda-bridge-runtime/"><img alt="Python" src="https://img.shields.io/pypi/pyversions/eda-bridge-runtime"></a>
  <a href="https://github.com/cottman99/eda-bridge-runtime/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/cottman99/eda-bridge-runtime/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/github/license/cottman99/eda-bridge-runtime"></a>
</p>

**EDA Bridge Runtime** is an open-source **Model Context Protocol (MCP) server** and local/SSH control plane connecting AI coding agents (**Codex**, **Antigravity**, **Claude Code**, **Cursor**, **Pi**, and **DeepSeek Harness**) to **Keysight ADS** (DE, DDS, Momentum) and **Ansys Electronics Desktop (AEDT)** (HFSS, HFSS 3D Layout, PyAEDT, PyEDB) on **Windows and Linux**. Engineers select circuit or layout objects visually with compact `[@eda:Sn ...]` handles, apply undoable live tweaks or isolated sibling-copy simulations, and keep all private PDKs and vendor documentation strictly on the EDA host.

![One engineering request reaches local or remote EDA work and returns a verified result](docs/assets/readme/runtime-engineer-workflow-v3.png)

---

## Live Showcase: Point-and-Ask in Action

### 1. Select Visually & Annotate in One Keystroke (`Enter` / `+ Stage` / `Ctrl+Enter`)

Select components or ports right inside **Keysight ADS** or **Ansys AEDT**, type a short instruction in the pop-up bar, and press `Enter` (copy handle `[@eda:S2 ...]`), `+ 暂存 / Stage` (queue up to 50 items across tools and SSH servers), or `Ctrl+Enter` (copy the full batch). Over SSH, staged handles sync automatically to your laptop clipboard.

![Real ADS schematic with the Point-and-Ask annotation popover queuing S1 and S2](docs/assets/readme/showcase-ads-popover.png)

### 2. Paste Compact `[@eda:Sn ...]` Handles & Review Every Edit Before Saving

No more pasting 20-line JSON blocks. Drop `[@eda:S1 ...]` or `[@eda:S2 ...]` into **Codex**, **Antigravity**, **Claude Code**, **Cursor**, or **DeepSeek Harness**. Live edits run inside the open session without saving to disk and give you explicit **Accept** or **Revert Unsaved** controls:

![DeepSeek Harness native EDA plugin showing clickable Sn chips, live patch readback table, and Accept/Revert review bar](docs/assets/readme/showcase-dsh-workflow.png)

> **What a typical turn looks like:**
> ```text
> You:  Compare [@eda:S1 Demo_Amp:R1,L_match] in ADS with [@eda:S2 Demo_Via:Port1] in HFSS,
>       and sweep L_match from 1.2 nH to 1.8 nH on a protected copy.
> Agent: Inspects both live designs read-only → clones ADS workspace to sibling folder →
>        runs AC sweep → verifies 31 finite frequency rows & opens native DDS plot.
> ```

### 3. Monitor Local + SSH EDA Hosts in the Environment Center Web UI (`eda-runtime ui`)

Run `eda-runtime ui` to inspect online workstations and remote SSH clusters, lock/focus a specific ADS or AEDT version when multiple releases are installed, view queued `Sn` handles, and check recent job status on `127.0.0.1`:

![Real Environment Center Web UI showing local workstation, SSH cluster rf-cluster-01, staged queue, and passed job](docs/assets/readme/showcase-web-ui.png)

### 4. Real Native Software Outputs (Unmodified Application Captures)

| Editable ADS Data Display (`DDS`) | Editable HFSS S-Parameter Report |
| --- | --- |
| ![Native ADS Data Display from the public acceptance](docs/assets/readme/ads-native-dds.png) | ![Native AEDT S-parameter Report from the public acceptance](docs/assets/readme/ansys-native-s-parameters.png) |

| Inspectable AEDT Stackup & Ports Window | System Architecture (`v0.3.0a1`) |
| --- | --- |
| ![Native AEDT model window with project tree, layout and stackup](docs/assets/readme/ansys-native-layout-stackup.png) | ![EDA Bridge Runtime 5-tool MCP control plane across local and SSH workstations](docs/assets/readme/vnext-architecture.png) |

---

## 3-Minute Quick Start

Choose whichever topology matches your desk setup:

### Scenario A — Single Machine (AI Client + ADS/AEDT on the Same PC)

```console
# 1. Install Runtime + whichever vendor Bridge(s) you use (--include-deps keeps eda-runtime on PATH)
pipx install --include-deps ads-agent-bridge
# and/or:
pipx install --include-deps ansysem-agent-bridge

# 2. Auto-discover local ADS/AEDT installations and register them
eda-runtime connect --local
eda-runtime doctor
```

### Scenario B — Laptop AI Client + Remote Linux EDA Server (SSH)

1. **On the remote Linux EDA server**, install the vendor Bridge (`pipx install ads-agent-bridge` and/or `ansysem-agent-bridge`) and run `ads-agent setup` / `ansysem-agent setup`.
2. **On your laptop**, install Runtime and provision the SSH server in one command (uses key-based SSH; no manual daemon scripts needed):

```console
python -m pip install "eda-bridge-runtime==0.3.0a1"
eda-runtime connect --ssh user@eda-server
eda-runtime ui   # Optional: opens the Web Console & keeps SSH clipboard sync active
```

### Connect Your AI Client

- **Antigravity / Claude Code / Cursor / Any MCP Client** — add to `mcpServers` (the client automatically spawns MCP over stdio; you do **not** need `eda-runtime serve` running first unless you want SSH clipboard sync or the Web UI):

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

- **Codex** — install the isolated vNext profile in one command:

```console
eda-runtime agent-profile codex install --surface vnext
```

- **DeepSeek Harness (In-Repo Native Plugin)** — the `Sn` chip bar and patch review card live directly in this repository at [`integrations/dsh-eda-bridge/`](integrations/dsh-eda-bridge/) (see [`cordis.patch.example.yml`](integrations/dsh-eda-bridge/cordis.patch.example.yml); it is private to this repo and not published to npm). Run `eda-runtime serve --port 0` in the background when using the HTTP/SSE dock.
- **Pi Agent** — inspect profile setup via `eda-runtime agent-profile pi install --help`.

---

## Support Matrix & 5-Tool MCP Surface

| What AI Calls | What It Does | Guardrail |
| --- | --- | --- |
| `eda.context` | Resolves `[@eda:Sn ...]` handles or legacy `EDA_CONTEXT:v2:` text and returns live project focus & structure | Read-only; never guesses an unbound window |
| `eda.docs` | Searches local version-matched official ADS/AEDT APIs and verified recipes | Runs locally on the EDA host; private docs never upload |
| `eda.inspect` | Reads component values, stackup layers, ports, setups, and sweep definitions | Strictly read-only; zero disk writes |
| `eda.run` | Applies an in-place reversible tweak (`live_patch`) or runs a simulation on a sibling copy (`copy_solve`) | Never implicitly saves user files; retries never duplicate objects |
| `eda.job` | Polls EM/circuit solve progress, resumes after disconnects, or cancels long runs cleanly | Survives laptop sleep or MCP client restarts |

| Platform Support | Coverage |
| --- | --- |
| **Keysight ADS** | ADS 2025+ stable · ADS 2024 Update 2 preview (DE schematic/layout, DDS, Momentum) — [ADS Agent Bridge](https://github.com/cottman99/ads-agent-bridge) |
| **Ansys AEDT** | AEDT 2026 R1 verified (HFSS, HFSS 3D Layout, PyAEDT, PyEDB) — [AnsysEM Agent Bridge](https://github.com/cottman99/ansysem-agent-bridge) |
| **OS & Transport** | Windows 10/11 & Linux (local workstation or passwordless SSH) |

---

## Verified Performance Baselines

> **Scope note:** All metrics below are dated, bounded engineering measurements on disposable synthetic testbenches ([public-readme-data-v1.json](evals/public-readme-data-v1.json)), not statistical vendor rankings.

### Supervised Live-Edit Latency (Bound Open Session, Instant Undo)

![Observed supervised live-edit latency in ADS and AEDT](docs/assets/readme/supervised-live-edit-latency.png)

| Accepted live operation | ADS 2026 Update 2.1 | AEDT 2026 R1 |
| --- | ---: | ---: |
| Warm parameter edit | **93–187 ms** | **296–453 ms** |
| Create object(s) + readback | 253 ms | 937 ms |
| Exact idempotent replay (zero duplicates) | 3 ms | 12 ms |
| Patch-local rollback (no implicit save) | 21 ms | 204 ms |

### Complete End-to-End Journeys (2026-08-30 Frozen Baseline)

![Complete ADS and HFSS workflow time split between the Agent and the actual Bridge plus EDA work](docs/assets/readme/runtime-complete-workflow-time.png)

- **ADS circuit → data → two-page DDS** (6-instance circuit from empty workspace, 31 finite rows, freshly reopened rectangular & polar DDS): Codex **40.594 s** wall (**5.157 s** Bridge + EDA) · Pi **36.953 s** wall (**5.157 s** Bridge + EDA).
- **HFSS 3D Layout → solve → native report** (3-layer 2-port trace from empty project, 5 frequencies 1–5 GHz, freshly reopened report): Codex **242.657 s** wall (**209.360 s** Bridge + EDA) · Pi **229.328 s** wall (**202.641 s** Bridge + EDA).

| Journey | Codex wall / Bridge + EDA | Pi wall / Bridge + EDA |
| --- | ---: | ---: |
| ADS circuit → data → two-page DDS | 40.594 s / 5.157 s | 36.953 s / 5.157 s |
| HFSS layout → solve → report | 242.657 s / 209.360 s | 229.328 s / 202.641 s |

![Codex and Pi Agent wall time across six bounded repeated EDA tests](docs/assets/readme/codex-pi-bounded-tests.png)

- Full method & interpretation boundary: [2026-08-30 Codex & Pi Summary](evals/BASELINE_2026-08-30_CODEX_PI_SUMMARY.md) · [Chart generator](scripts/render_public_readme_charts.py).
- In a separate 2026-09-01 ADS 2027 comparison, Runtime MCP + Skills passed **22/24** overall (**18/18** knowledge runs; `2.379 s` governed native program median), vs **18/24** overall (**6/6** headless AC execution runs) for the official ADS MCP ([audited benchmark details](https://github.com/cottman99/ads-agent-bridge/blob/main/docs/BENCHMARK_ADS2027_HEADLESS_AC.md)).

---

## Frequently Asked Questions (FAQ)

<details>
<summary><strong>1. Do I need to manually run <code>eda-runtime serve</code> before opening Codex, Antigravity, or Claude Code?</strong></summary>
<p>No for local MCP stdio usage: your MCP client launches <code>eda-runtime mcp serve --surface vnext</code> automatically. Start <code>eda-runtime ui</code> (or <code>eda-runtime serve --port 0</code>) when you want the Environment Center dashboard, continuous SSH clipboard sync, or DeepSeek Harness HTTP/SSE integration.</p>
</details>

<details>
<summary><strong>2. Can the Agent corrupt or overwrite my open ADS schematic or HFSS project?</strong></summary>
<p>No by default. Reads use strict read-only <code>eda.inspect</code>; live GUI adjustments are wrapped in reversible undo/branch transactions that never auto-save; and simulations run on isolated sibling copies.</p>
</details>

<details>
<summary><strong>3. What if I already copied a legacy <code>EDA_CONTEXT:v2:</code> JSON block instead of <code>[@eda:Sn ...]</code>?</strong></summary>
<p>Paste it directly—<code>eda.context</code> still accepts both compact <code>[@eda:Sn ...]</code> handles and legacy <code>EDA_CONTEXT:v2:</code> / Base64 tokens.</p>
</details>

<details>
<summary><strong>4. Do my PDKs, customer models, or vendor help files get uploaded anywhere?</strong></summary>
<p>No. Everything stays on the EDA host. Only loopback <code>127.0.0.1</code> sockets (or your own SSH tunnel) carry typed tool calls and structured verification summaries.</p>
</details>

---

## Safety Guarantees & More Documentation

- **Localhost only (`127.0.0.1`)**, random session tokens, append-only structured audit ledger, and no implicit save on user projects.
- Missing optional Markdown/experience packs never block running official vendor Python inside governed transactions.
- **Docs**: [Architecture](docs/ARCHITECTURE.md) · [Capability Model](docs/CAPABILITY_MODEL.md) · [Native Execution](docs/NATIVE_EXECUTION.md) · [MCP & Codex](docs/MCP_AND_CODEX.md) · [Deployment Roles](docs/DEPLOYMENT_ROLES.md) · [Acceptance](docs/ACCEPTANCE.md) · [October Core Acceptance](https://github.com/cottman99/eda-bridge-runtime/blob/v0.2.0a1/docs/VALIDATION_2026-10-23_NATIVE_CORE.md) · [Protocol Schema](docs/schemas/request-v1.schema.json) · [Changelog](CHANGELOG.md)

> **Software Status:** Public alpha (`0.3.0a1`). Test new setups on disposable projects before running production designs.
