# Changelog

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
