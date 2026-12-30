# Changelog

## 0.6.0a8.post2 - 2026-12-30

- Expire terminal execution history after 90 days by default. See [retention settings and preview](docs/LEDGER_RETENTION.md).
- Preserve active work and idempotency responses. Verify complete audit chains before transactional removal.

## 0.6.0a8.post1 - 2026-12-30

- Stop recording successful context lists, bridge information, documentation status and job status polls in the execution ledger. Full responses still reach callers.
- Preserve failed requests, mutations, solves, cancellation and idempotency records. Upgrade Runtime in each local and SSH worker environment. Existing ledgers are unchanged.

## 0.6.0a8 - 2026-12-17

- Paste an EDA selection into a connected client. The 60-second demo distinguishes selection data from additional project files and shows paired JLCEDA use. This Alpha aligns all five installation guides.

## 0.6.0a7.post1 - 2026-12-15

- Recover a plain-text echo of a Windows remote selection, retry failed rich clipboard writes, and prefer pipx and current IC releases during SSH discovery.

## 0.6.0a7 - 2026-12-15

- Copy a selection over SSH and check its name in Codex. Windows drops a stale mirrored reference after a failed poll if the clipboard is unchanged. Reconnecting with a changed command or environment replaces the cached transport. AEDT discovery checks pipx for PyAEDT.

## 0.6.0a6.post1 - 2026-12-14

- Accept chunked JSON from JLCEDA Pro 4.1.126. The previous local API treated a selection without a Content-Length header as an empty request and returned HTTP 400.
- Enforce the same 4 MiB payload limit for both encodings, bound chunk framing and reject conflicting lengths. Upgrade the process serving the clipboard endpoint, then follow the [JLCEDA pairing guide](https://github.com/cottman99/jlceda-agent-bridge#quick-start).

## 0.6.0a6 - 2026-12-12

- Align clean installation instructions for Windows pipx and HFSS with the bridge releases. Copied snapshots and live targets remain independent.

## 0.6.0a5 - 2026-12-12

- A live reference now follows its named connection without reusing the last copied design or process. A copied reference still identifies the original snapshot.

## 0.6.0a4 - 2026-12-10

- **Bilingual README alignment & stale benchmark removal**: Align `README.md` and `README.zh-CN.md` with `v0.6.0a4` architecture (`save_policy`, retired programmatic `eda.rollback`, streamlined `/ui`, 4 companion bridges including JLCEDA Pro) and remove outdated pre-v0.6.0a4 performance baselines and official MCP comparisons pending re-benchmarking.

## 0.6.0a3 - 2026-12-10

- **O(1) `JobStore` events & honest job statuses**: Add `(job_id, cursor)` composite index, denormalized `worker_pid`/`latest_progress_json`/`last_cursor` (with `BEGIN IMMEDIATE` migration), stop full-history scans on `record_event` / `job.status`, and preserve honest `queued`/`running`/`cancellation_requested` statuses.
- **Context deduplication & lazy `details`/`image_png_base64` projection**: Remove redundant `contexts_by_id` and duplicate live-session fields; add `include_details`/`include_images` on `eda.context`, `max_chars`/`refresh` on `eda.docs`, and `idempotency_key` on `eda.run`.
- **Streamlined `/ui`, DSH idempotency & security hardening**: Retire the fragile `/ui` long-job dashboard (keeping `CONNECTIONS` + `save_policy` + `RECENT COPIES`), inject stable `idempotency_key` on DSH self-healing retries, `shlex.quote` SSH deploy paths, tighten Linux `0o700`/`O_CREAT|O_EXCL 0o600` token writes, and align HTTP `listChanged: false` & `doctor --probe` degraded status.

## 0.6.0a2 - 2026-12-09

- **Retire fragile in-place programmatic rollback**: Remove `rollback` from the public `eda.job` MCP schema and `/ui` live-patch controls, returning explicit `unsupported_operation` on legacy `eda.rollback` calls so engineers rely on native EDA `Ctrl+Z`, un-saved memory edits, or explicit `branch_name` / `copy_solve` isolation.
- **Persistent 3-mode `save_policy` (`user_approval` / `agent_decided` / `auto_save`)**: Persist global default (`runtime-config.json`) and per-connection overrides (`connections.json`) with CLI (`eda-runtime config get/set save_policy`, `connect --save-policy`), HTTP (`/v1/config`, `/v1/connections/<id>/policy`), `/ui` selector, dynamic surfacing in `eda.context` / `list_connections`, and updated minimal prompts including `prompts/jlceda-minimal.md`.
- **Honest two-stage cancellation & `executor_ref` routing**: Distinguish immediate `cancelled` (for `queued` jobs) from `cancellation_requested` (for `running` jobs) while preventing late events from overwriting confirmed terminal states; pass optional `executor_ref` through `eda.run` for multi-executor bridges such as Virtuoso Spectre/OCEAN.

## 0.6.0a1 - 2026-12-06

- **First-class Cadence Virtuoso / Maestro / ViVA / Spectre support (`virtuoso-agent-bridge`)**:
  - Normalize `virtuoso`, `cadence-virtuoso`, `virtuoso-ic`, `ic`, `maestro`, `adexl`, `ade-explorer`, `ade-assembler`, `viva`, `spectre`, and `ocean` to the canonical `virtuoso` bridge while preserving distinct `Virtuoso`, `Maestro`, and `ViVA` capsule/mention display prefixes in `ControlPlane` and `integrations/dsh-eda-bridge/lib/client.js`.
  - Extend `provisioner.py` (`build_stdlib_bundle`, `discover_local_installations`, `discover_remote_installations`, `connect_ssh`, `connect_local`) to bundle `virtuoso_agent_bridge` (`.py`, `.il`, `.json`) alongside `kernel_only=True` and auto-discover Cadence `IC25.1` / `IC6.1.8` + `SPECTRE` installs and live `~/.virtuoso-agent/sessions/*.sock` sessions.
  - Add built-in MCP prompt `prompts/virtuoso-minimal.md` documenting zero-CIW Fast Lane docs/context lookups, session-pinned `(pid, sock)` inspection, modal-free honest rollback (`revert_unsaved` via `dbReopen("r")`, `delete_branch`, `manual_undo`), and detached Spectre/OCEAN runs.
- **Self-healing DSH runtime supervision (`integrations/dsh-eda-bridge/lib/index.js`)**: Automatically detect exited/crashed managed `eda-runtime serve` child processes and transparently respawn with single-flight locking and cooldown on the next tool call (`eda_*`) or `/api/eda-bridge/info` refresh instead of staying permanently disconnected until desktop restart; covered by an end-to-end crash-and-recover Node test.
- **Bilingual `v0.6.0a1` READMEs**: Added Cadence Virtuoso IC25.1 real right-click `Copy for AI` captures (Schematic Editor & Library Manager), updated companion ecosystem table, link anatomy (`Virtuoso | Maestro | ViVA`), and Quick Start commands.

## 0.5.0a6 - 2026-12-06

- **Align built-in MCP prompts with direct in-place first & user-owned isolation**: Update `prompts/ads-minimal.md` and `prompts/ansysem-minimal.md` to recommend `mode="live"` (default) and `mode="background"` (zero-copy in-place), never auto-guessing EDA hierarchy branching or silently cloning multi-GB projects unless explicitly requested by the user.
- **Honest execution & disk-save contract in bilingual READMEs**: Clarify hero taglines and FAQ #2 (pure live edits never auto-save; native ADS/HFSS solvers save/update files and results on disk per vendor behavior; whether and how to branch/backup stays cleanly in the user's hands) and align DSH plugin fallback `DEFAULT_VERSION` to `0.5.0a6`.
- **Single-source-of-truth docs & decoupled bridge releases**: `eda-bridge-runtime` READMEs own the canonical 5-scenario Codex table and client matrix; companion bridges (`ads-agent-bridge` and `ansysem-agent-bridge`) now depend on Protocol v2 baseline `eda-bridge-runtime>=0.5.0a5,<0.6` so future runtime updates no longer force three-repo lockstep releases.

## 0.5.0a5 - 2026-12-06

- **Linux Wayland controller support (`clipboard.py`)**: Add `wl-copy` support alongside `xclip`/`xsel` (preferring `wl-copy` when `WAYLAND_DISPLAY` is set) so Windows, macOS (`pbcopy`), Linux X11, and Linux Wayland controllers all work cleanly out of the box.
- **Clearer Codex / DSH / Remote Desktop & Cross-OS documentation**: Add a concise 5-scenario Codex card table (explicitly explaining local copy, `/ui` `COPY`, `--mirror-remote-clipboard`, `@` picker, and why RDP/`mstsc`/VNC plain-text forwarding degrades cleanly to plain text while staying fully resolvable) plus a 2-line daily workflow guide and Windows/macOS/Linux controller notes across all bilingual READMEs.

## 0.5.0a4 - 2026-12-06

- **Dual-format fallback-preserving clipboard (`CF_HTML` / `ClipboardItem` + `text/plain`)**: Write a companion `<span resource-mention-resource-uri="eda://..." resource-mention-server="..." resource-mention-title="...">[Label](mcp-resource://…)</span>` HTML representation alongside UTF-8 `text/plain` from Windows `write_local_clipboard()` (including `--mirror-remote-clipboard`) and the `/ui` console's `COPY` & `COPY LIVE` buttons (`opt-out` via `EDA_COPY_HTML=0`).
  - **Codex Desktop App & Codex VS Code**: `Ctrl+V` pasting now collapses directly into native clickable `resourceMention` cards without `remark-stringify` `\(` escaping.
  - **Zero side effects on other clients**: DeepSeek Harness (`DSH`), ZCode, and terminals read `text/plain` only; rich-text editors (Claude Desktop, Notion, Feishu, Word) strip unknown `<span>` attributes and retain the full `[Label](mcp-resource://…)` fallback text with zero ID loss.
- **Documentation**: Update the verified harness matrix across Codex, DSH, Claude Desktop, ZCode, WorkBuddy, Claude Code, Gemini CLI, OpenCode, and VS Code.

## 0.5.0a3 - 2026-12-06

- **Fix read-only empty-admission bug (`runtime.py` + `execution_scope.py`)**: Stop emitting truthy `{"store": ..., "leases": []}` tickets into `execution_scope` on non-mutating requests, fixing live ADS `bridge.info` session reachability probing and `eda.inspect` execution.
- **Fix HFSS 3D Layout / AEDT sub-tool routing (`connections.py`)**: Normalize `hfss3dlayout`, `hfss 3d layout`, `maxwell*`, `q3d*`, `siwave`, `icepak`, `circuit`, `twinbuilder`, `edb`, and `pyedb` to `ansysem` so `Copy for AI` refs from HFSS 3D Layout route directly into `eda.inspect(ref=...)` and `eda.run(ref=...)`.
- **Direct current-workspace first (`eda.run`)**: Add `mode="live"` (default, alias `live_patch`) and `mode="background"` (in-place detached background solve with `isolate_copy=False`, no workspace directory cloning) while keeping `mode="copy_solve"` as an explicit opt-in isolated copy (`isolate_copy=True`). Allow `strategy="in_place"` and optional `validation.program` (`promotion="direct"`) in `validate_native_program`.
- **Fresher remote `@` mentions**: Force fresh `context.list` pull on empty `@` queries (`search_mentions(query="")`) and periodically poll SSH fast lanes in `serve_mcp_stdio()` so remote `Copy for AI` captures also emit `notifications/resources/list_changed`.

## 0.5.0a2 - 2026-12-05

- **Native Codex Desktop App & Codex VS Code `@` mentions + inline capsules (zero client plugin)**: Advertise `openai/mentions` in both `capabilities.extensions` and `capabilities.experimental` backed by read-only `eda.context(query=...)` returning strict `{"items": [...]}` resource candidates (`eda://c/<id>` + `eda://live/<connection>`). Verified end-to-end against live `codex.exe app-server`.
- **Live asynchronous `notifications/resources/list_changed` push & local capture ingestion**: `eda-runtime mcp serve` now runs a lightweight stat-gated watcher over `contexts.sqlite3`, `connections.json`, and local ADS/AnsysEM context drop directories (`~/.ads-agent/contexts`, `~/.ansysem-agent/contexts`), pushing `notifications/resources/list_changed` over stdio within `< 1 s` so **Claude Code CLI**, **OpenCode CLI**, and **VS Code** immediately refresh `@` / MCP resource lists after each `Copy for AI` click.
- **First-class live session resources (`eda://live/<connection>`)**: `resources/list`, `resources/templates/list` (`eda://live/{connection}`), `resources/read`, and `eda.context` / `eda.inspect` / `eda.run` now support referencing live open connections directly via `@` without pre-copying.
- **Unified multi-format copy links & reference normalization**: Default `Copy for AI` and `/ui` copy format now outputs `[<label>](mcp-resource://eda-bridge-runtime/eda%3A%2F%2Fc%2F<id>)` (configurable via `EDA_COPY_LINK_FORMAT=mcp-resource|eda|at` and `EDA_MCP_SERVER_NAME`), collapsing into native inline capsules on paste in **Codex Desktop App**, **Codex VS Code**, and **DeepSeek Harness** while all tools and `resources/read` normalize `mcp-resource://...`, `eda://c/<id>`, `eda://live/<conn>`, and `@<server>:eda://...`.
- **DSH plugin upgrades (`@eda-bridge-runtime/dsh-eda-bridge`)**: Paste-to-chip and sent-message chips now recognize both `mcp-resource://...` and `eda://...` (captures and live sessions), and the native `@` trigger queries `/v1/mentions` to surface both recent captures and live EDA sessions while staying strictly under the 350-LOC client guard.

## 0.5.0a1 - 2026-12-05

**Breaking architecture reset:** Upgrade `eda-bridge-runtime`, `ads-agent-bridge`, and `ansysem-agent-bridge` together to `0.5.0a1`.

- **Unified `eda.context-ref/v1` Markdown links**: Replaced in-EDA overlays and stateful queues with a single `<= 50 ms` `Copy for AI` action minting short `eda://c/<id>` Markdown links (`[ADS · LNA_Stage1 · R1,C2](eda://c/7f3a9c)` / `[HFSS@lab-gpu · PatchAnt · Port1](eda://c/9b4e10)`), persisted atomically on the EDA host (200-item ring) and cached locally in SQLite (`ContextStore`).
- **Protocol v2 (`eda-bridge.protocol/v2`) dual-lane non-blocking transport**: Split the 13 canonical bridge operations across a dedicated **Fast Lane** (`bridge.info`, `context.list`, `context.get`, `docs.*`, `job.status`, `job.cancel`) and **Exec Lane** (`eda.inspect`, `eda.live_patch`, `eda.copy_solve`, `eda.rollback`) with flat `eda-runtime.response/v2` envelopes.
- **Unified 5-tool MCP server + MCP Resources**: Standardized on 5 tools (`eda.context`, `eda.docs`, `eda.inspect`, `eda.run`, `eda.job`) over stdio (`eda-runtime mcp serve`) and Streamable HTTP (`POST /mcp`), adding MCP Resources (`resources/list`, `resources/templates/list` for `eda://c/{id}`, `resources/read` for `eda://c/<id>`, `eda://recent`, `eda://connections`) and minimal guardrails prompts (`ads-minimal`, `ansysem-minimal`).
- **Worker Kernel boundary & zero-dep SSH provisioning**: Formalized `eda_bridge_runtime.kernel` for self-contained SSH tarball deployment (`eda-runtime connect --ssh`) and stdlib-only ADS addon vendoring.
- **Minimal 240-LOC `/ui` console & opt-in remote clipboard mirroring**: Replaced the multi-panel dashboard with a zero-dependency `/ui` console (Connections, Active Jobs & Patches, Recent Copies) served by `eda-runtime serve`; disabled background clipboard polling by default and added opt-in `--mirror-remote-clipboard` (`>= 1.5 s` interval over the fast lane).
- **Thin DeepSeek Harness plugin (~540 LOC)**: Rebuilt `integrations/dsh-eda-bridge` around native `@` mentions, zero-DOM-hack `ReferenceChipNode` paste-to-chip conversion, sent-message inline chips, and a single `EDA` status launcher button.
- **Legacy cleanup**: Removed Protocol v1 envelopes/schemas, legacy surface routing, in-EDA overlay/queue subsystems, routing-lock/policy toggles, verified-memory/experience-library/agent-audit layers, and standalone external profile installers (Codex now connects via standard `mcpServers` or `plugins/eda-bridge-runtime/`).

## 0.3.0a1 - 2026-12-04

- Introduce the 5-tool vNext MCP surface (`eda.context`, `eda.docs`, `eda.inspect`, `eda.run`, `eda.job`) alongside a local loopback HTTP/SSE API and Environment Center web UI.
- Add immutable `[@eda:Sn ...]` inline selection handles backed by a persistent 50-item ring history, cross-process `StagingStore` file reload coherence, `eda.context(refs=[...])` lookup, and anti-hijack local clipboard synchronization.
- Add multi-node and multi-version topology discovery (`local` and SSH auto-provisioning), focus/lock routing, `in_place` / `isolated_copy` edit policy, and background long-solve stall watchdogs.
- Add the thin-shell DeepSeek Harness plugin (`@eda-bridge-runtime/dsh-eda-bridge`), click-to-copy `Sn` chips, and Codex `--surface vnext` plugin/profile support.

## 0.2.0a2 - 2026-10-23

- Copy readable Context JSON containing the selected project, design, version and session.
- Continue accepting existing Base64 v1/v2 Contexts with the same checksum validation.
- Reconnect Agent MCP clients after upgrading to read the new multiline format.

## 0.2.0a1 - 2026-10-23

- Use official Python through one `native.execute` contract with independent live/background/offline modes and observe/mutate effects.
- Share Worker resource admission, idempotency, cancellation, structured errors and durable evidence across retained entry points.
- Prepare private versioned knowledge automatically; missing Markdown or experience does not disable execution.
- Remove the old native protocol and raw unsafe execution paths. Upgrade selected Bridges and Runtime together.

- Keep the claimed worker authoritative during duplicate submission and orphan recovery.
