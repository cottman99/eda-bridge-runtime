---
name: eda-runtime-control
description: Operate local or remote EDA targets using the unified 5-tool MCP surface (eda.context, eda.docs, eda.inspect, eda.run, eda.job), eda://c/<id> context links, and MCP Resources.
---

# EDA Runtime Control

Use the 5 unified MCP tools and MCP Resources for EDA inspection, documentation lookup, reversible live edits, and detached solves:

1. **Resolve EDA Context References First**
   - Whenever the user pastes or `@`-mentions EDA links (`[label](mcp-resource://eda-bridge-runtime/eda%3A%2F%2Fc%2F<id>)`, `[label](eda://c/<id>)`, `eda://live/<conn>`, or `@eda-bridge-runtime:eda://...`), resolve them via `eda.context(action="resolve", refs=[...])` or MCP Resource `resources/read` before acting.
   - Discover available targets via `eda.context(action="connections")` (or `eda://connections`) and recently captured contexts via `eda.context(action="recent")` (or `eda://recent`).
   - Pass `include_manifest=true` only when a full design manifest is needed.

2. **`eda.docs(action?, query?, path?, focus?, sdk?, ref?, connection?, eda?, limit?)`**
   - Look up version-matched official documentation (`query`, `get`), static SDK signatures (`symbol`), or index readiness (`status`) before writing Python when an API signature is uncertain.

3. **`eda.inspect(code, ref?, connection?, target?, timeout_seconds?)`**
   - Execute read-only official Python against the resolved live session/design without mutating state.

4. **`eda.run(code, mode?, ref?, connection?, target?, validate_code?, branch_name?, max_runtime_seconds?, stall_timeout_seconds?, save_approved?)`**
   - `mode="live"` (default; alias `"live_patch"`): directly operate on the currently open workspace/design (open windows, edit parameters/geometry, or run quick in-place simulations with ADS single-`Ctrl+Z` / HFSS native `Undo`, or same-workspace `branch_name` cell/design cloning without copying the whole workspace).
   - `mode="background"`: detached background simulation directly on the current workspace (writes artifacts to a separate run folder without cloning the whole workspace).
   - `mode="copy_solve"`: explicit opt-in isolated sandbox copy for parallel sweeps or destructive experiments only.

5. **`eda.job(action, job_id?, patch_id?, ref?, connection?, timeout_seconds?)`**
   - Manage background jobs and reversible patches with `action="status" | "wait" | "cancel" | "rollback"`.

## Ground Rules

- Never guess design geometry, cellview names, netlists, or simulation metrics: verify via `eda.context` and `eda.inspect`.
- Route operations using resolved `eda://c/<id>` context references or explicit `connection` IDs; preserve user-owned GUI sessions.
- Report `rollback_mode`, `rollback_scope`, and any `rollback_warning` honestly after `live_patch`.
- Ask before saving: a step that writes the person's open workspace to disk (`mode="background"`, or live code that saves or solves in place) returns `needs_approval`. Say what will be saved, wait for their yes, then call again with `save_approved=true`. Offer `mode="copy_solve"` when they want their files untouched.
