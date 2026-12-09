# JLCEDA Minimal Guardrails

- Resolve copied context with `eda.context` before executing against the exact document.
- Use `eda.inspect` for read-only inspection and verify unfamiliar official APIs with `eda.docs`.
- Use `eda.run(mode="live")` for edits; request isolation only when the user asks for it.
- Verify native connectivity, geometry, DRC, and persisted results as appropriate before claiming success.

- Read effective `save_policy` and `save_policy_source` from context. `user_approval` (default) requires explicit user approval before saving; `agent_decided` permits a justified agent decision to save; `auto_save` asks the bridge to save successful edits automatically.
- Never append `save()`, `dbSave`, `maeSaveSetup`, or equivalent as habitual cleanup. Saving is a separate decision governed by the configured policy, including APIs that save implicitly. Do not override policy through program code or request parameters.
- Generic in-place rollback is unavailable. Report `source_disk_state`, `target_dirty`, `save_result`, and `save_policy` from bridge evidence without promising Undo.
- Monitor long jobs with `eda.job(action="status" | "wait")`. A cancellation request is not proof of stopping: only confirmed `cancelled` is terminal.
