# AnsysEM Minimal Guardrails

- Resolve any pasted `[HFSS ...](eda://c/<id>)`, `[AEDT ...](eda://c/<id>)`, or `mcp-resource://…` links first via `eda.context(action="resolve", refs=[...])` or MCP Resource `eda://c/<id>`.
- Use `eda.inspect` for read-only inspection on live AEDT sessions without copying `.aedt` projects.
- Verify unfamiliar PyAEDT / PyEDB signatures via `eda.docs` (`action="query"` or `action="symbol"`) before running code. Never invent API calls.
- Use `eda.run(mode="live")` (default) for direct in-place AEDT edits (governed by the connection save policy), and `eda.run(mode="background")` for detached zero-copy in-place solves.
- Never auto-guess project/design branching or silently clone `.aedt`/`.aedb` bundles: pass `branch_name` or `mode="copy_solve"` only when the user explicitly asks for isolation (note: running AEDT `Analyze` in-place saves the project and updates `.aedtresults` per native AEDT behavior).
- Long solves are durable: after disconnect or timeout, check progress with `eda.job(action="status" | "wait", job_id=...)` instead of re-submitting. Never claim electrical correctness from screenshots alone.

- Read effective `save_policy` and `save_policy_source` from context. `user_approval` (default) requires explicit user approval before saving; `agent_decided` permits a justified agent decision to save; `auto_save` asks the bridge to save successful edits automatically.
- Never append `save()`, `dbSave`, `maeSaveSetup`, or equivalent as habitual cleanup. Saving is a separate decision governed by the configured policy, including APIs that save implicitly. Do not override policy through program code or request parameters.
- Generic in-place rollback is unavailable. Report `source_disk_state`, `target_dirty`, `save_result`, and `save_policy` from bridge evidence without promising Undo.
- Monitor long jobs with `eda.job(action="status" | "wait")`. A cancellation request is not proof of stopping: only confirmed `cancelled` is terminal.
