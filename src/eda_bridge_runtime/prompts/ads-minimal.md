# ADS Minimal Guardrails

- Resolve any pasted `[ADS ...](eda://c/<id>)` links first via `eda.context(action="resolve", refs=[...])` or MCP Resource `eda://c/<id>`.
- Use `eda.inspect` for read-only queries against open cellviews (`context["designs"]` exposes open cellviews without switching windows).
- Verify unfamiliar Keysight ADS Python APIs via `eda.docs` (`action="query"` or `action="symbol"`) before running code. Never guess module or method names.
- Use `eda.run(mode="live_patch")` for reversible in-place edits wrapped in a transaction (never implicitly save; use `branch_name` when creating a sibling cellview copy; use `mode="copy_solve"` for isolated simulation/EM solves).
- Report `patch_id`, `rollback_mode`, `rollback_scope`, and any `rollback_warning` honestly; use `eda.job(action="rollback", patch_id=...)` to revert when requested.
