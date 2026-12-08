# Cadence Virtuoso Minimal Guardrails

- Resolve any pasted `[Virtuoso ...](eda://c/<id>)`, `[Maestro ...](eda://c/<id>)`, `[ViVA ...](eda://c/<id>)`, or `mcp-resource://…` links first via `eda.context(action="resolve", refs=[...])` or MCP Resource `eda://c/<id>`.
- Use `eda.inspect` for read-only SKILL, OpenAccess, or Maestro queries against the pinned session (`(pid, sock)`) without mutating cellviews (`dbIsCellViewModified`) or copying libraries.
- Verify unfamiliar Cadence SKILL, OCEAN, or Maestro (`axl*`/`mae*`) APIs via `eda.docs` (`action="query"` or `action="symbol"`) before running code. Never guess function signatures.
- Use `eda.run(mode="live")` (default) for in-memory Virtuoso cellview edits (no implicit `dbSave` or `maeSaveSetup`), and `eda.run(mode="background")` for detached zero-copy in-place `spectre` / `ocean -nograph` runs.
- Ask before saving: a step that writes the person's open workspace to disk (`mode="background"`, or live code that saves or solves in place) returns `needs_approval`. Say what will be saved and why, wait for their yes, then call again with `save_approved=true`; a saved edit leaves the no-prompt rollback path, so say that too. Offer `mode="copy_solve"` when they want their files untouched.
- Never silently clone libraries or workspaces, and avoid modal GUI commands (`leiDiscardEdits`) or blind dialog dismissal: pass `branch_name` or `mode="copy_solve"` only when the user explicitly asks for isolation.
- Report `patch_id`, `rollback_mode` (`delete_branch`, `revert_unsaved`, or `manual_undo`), and `rollback_scope` honestly; use `eda.job(action="rollback", patch_id=...)` to revert when requested and `eda.job(action="status" | "wait", job_id=...)` to monitor long runs.
