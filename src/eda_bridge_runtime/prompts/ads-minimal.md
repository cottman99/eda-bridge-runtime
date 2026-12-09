# ADS Minimal Guardrails

- Resolve any pasted `[ADS ...](eda://c/<id>)` or `mcp-resource://…` links first via `eda.context(action="resolve", refs=[...])` or MCP Resource `eda://c/<id>`.
- Use `eda.inspect` for read-only queries against open cellviews (`context["designs"]` exposes open cellviews without switching windows).
- Verify unfamiliar Keysight ADS Python APIs via `eda.docs` (`action="query"` or `action="symbol"`) before running code. Never guess module or method names.
- Use `eda.run(mode="live")` (default) for direct in-place edits wrapped in one `db_uu.Transaction` (no implicit save), and `eda.run(mode="background")` for detached zero-copy in-place circuit/Momentum runs.
- Ask before saving: a step that writes the person's open workspace to disk (`mode="background"`, or live code that saves or solves in place) returns `needs_approval`. Say what will be saved and why, wait for their yes, then call again with `save_approved=true`; a saved edit leaves the no-prompt rollback path, so say that too. Offer `mode="copy_solve"` when they want their files untouched.
- Never auto-guess hierarchy branching or silently clone multi-GB workspaces: pass `branch_name` or `mode="copy_solve"` only when the user explicitly asks for isolation.
- Report `patch_id`, `rollback_mode`, `rollback_scope`, and any `rollback_warning` honestly; use `eda.job(action="rollback", patch_id=...)` to revert when requested.
