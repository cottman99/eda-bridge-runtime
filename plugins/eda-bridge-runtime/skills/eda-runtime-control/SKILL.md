---
name: eda-runtime-control
description: Operate local or remote EDA targets using the unified 5-tool MCP surface (eda.context, eda.docs, eda.inspect, eda.run, eda.job), eda://c/<id> context links, and MCP Resources.
---

# EDA Runtime Control

Use the 5 unified MCP tools and MCP Resources for EDA inspection, documentation lookup, live edits, and detached solves:

1. **Resolve EDA Context References First**
   - Whenever the user pastes or `@`-mentions EDA links (`[label](mcp-resource://eda-bridge-runtime/eda%3A%2F%2Fc%2F<id>)`, `[label](eda://c/<id>)`, `eda://live/<conn>`, or `@eda-bridge-runtime:eda://...`), resolve them via `eda.context(action="resolve", refs=[...])` or MCP Resource `resources/read` before acting.
   - Discover available targets via `eda.context(action="connections")` (or `eda://connections`) and recently captured contexts via `eda.context(action="recent")` (or `eda://recent`).
   - Pass `include_manifest=true` only when a full design manifest is needed.

2. **`eda.docs(action?, query?, path?, focus?, sdk?, ref?, connection?, eda?, limit?, max_chars?)`**
   - Look up version-matched official documentation (`query`, `get`), static SDK signatures (`symbol`), or index readiness (`status`) before writing official code when an API signature is uncertain.

3. **`eda.inspect(code, ref?, connection?, target?, timeout_seconds?)`**
   - Execute read-only official code (ADS/AEDT Python, Virtuoso SKILL, JLCEDA JavaScript) against the resolved live session/design without mutating state.

4. **`eda.run(code, mode?, ref?, connection?, target?, validate_code?, branch_name?, max_runtime_seconds?, stall_timeout_seconds?, executor_ref?, idempotency_key?)`**
   - `mode="live"` (default; alias `"live_patch"`): operate directly on the open workspace/design under the configured `save_policy`. Connection policy overrides global policy; values are `user_approval`, `auto_save`, and `agent_decided`. This policy is configured by the user, not supplied as a run argument.
   - `mode="background"`: detached background simulation directly on the current workspace (writes artifacts to a separate run folder without cloning the whole workspace).
   - `mode="copy_solve"`: explicit opt-in isolated sandbox copy for parallel sweeps or destructive experiments only.

   - Use ADS/AEDT Python, Virtuoso SKILL, or JLCEDA JavaScript. For background/copy-solve Spectre or OCEAN, select `executor_ref="spectre"` or `"ocean"`.
   - Reuse `idempotency_key` when retrying the same run after a timeout.

5. **`eda.job(action, job_id?, ref?, connection?, timeout_seconds?)`**
   - Manage background jobs with `action="status" | "wait" | "cancel"`.

## Ground Rules

- Never guess design geometry, cellview names, netlists, or simulation metrics: verify via `eda.context` and `eda.inspect`.
- Route operations using resolved `eda://c/<id>` context references or explicit `connection` IDs; preserve user-owned GUI sessions.
- Report observed results and the effective `save_policy`; verify edits with fresh readback.
