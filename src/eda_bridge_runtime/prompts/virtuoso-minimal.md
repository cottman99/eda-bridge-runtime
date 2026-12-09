# Cadence Virtuoso Minimal Guardrails

- Resolve any pasted `[Virtuoso ...](eda://c/<id>)`, `[Maestro ...](eda://c/<id>)`, `[ViVA ...](eda://c/<id>)`, or `mcp-resource://…` links first via `eda.context(action="resolve", refs=[...])` or MCP Resource `eda://c/<id>`.
- Use `eda.inspect` for read-only SKILL, OpenAccess, or Maestro queries against the pinned session (`(pid, sock)`) without mutating cellviews (`dbIsCellViewModified`) or copying libraries.
- Verify unfamiliar Cadence SKILL, OCEAN, or Maestro (`axl*`/`mae*`) APIs via `eda.docs` (`action="query"` or `action="symbol"`) before running code. Never guess function signatures.
- Use `eda.run(mode="live")` (default) for in-memory Virtuoso cellview edits (governed by the connection save policy), and `eda.run(mode="background")` for detached zero-copy in-place `spectre` / `ocean -nograph` runs.
- Never silently clone libraries or workspaces, and avoid modal GUI commands (`leiDiscardEdits`) or blind dialog dismissal: pass `branch_name` or `mode="copy_solve"` only when the user explicitly asks for isolation.

- Read effective `save_policy` and `save_policy_source` from context. `user_approval` (default) requires explicit user approval before saving; `agent_decided` permits a justified agent decision to save; `auto_save` asks the bridge to save successful edits automatically.
- Never append `save()`, `dbSave`, `maeSaveSetup`, or equivalent as habitual cleanup. Saving is a separate decision governed by the configured policy, including APIs that save implicitly. Do not override policy through program code or request parameters.
- Generic in-place rollback is unavailable. Report `source_disk_state`, `target_dirty`, `save_result`, and `save_policy` from bridge evidence without promising Undo.
- Monitor long jobs with `eda.job(action="status" | "wait")`. A cancellation request is not proof of stopping: only confirmed `cancelled` is terminal.
