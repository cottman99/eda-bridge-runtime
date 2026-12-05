# Changelog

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
