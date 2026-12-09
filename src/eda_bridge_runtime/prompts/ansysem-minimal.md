# AnsysEM Minimal Guardrails

- Resolve any pasted `[HFSS ...](eda://c/<id>)`, `[AEDT ...](eda://c/<id>)`, or `mcp-resource://…` links first via `eda.context(action="resolve", refs=[...])` or MCP Resource `eda://c/<id>`.
- Use `eda.inspect` for read-only inspection on live AEDT sessions without copying `.aedt` projects.
- Verify unfamiliar PyAEDT / PyEDB signatures via `eda.docs` (`action="query"` or `action="symbol"`) before running code. Never invent API calls.
- Use `eda.run(mode="live")` (default) for direct in-place AEDT edits (no implicit save; native `Undo`), and `eda.run(mode="background")` for detached zero-copy in-place solves.
- Ask before saving: a step that writes the person's open workspace to disk (`mode="background"`, or live code that saves or solves in place) returns `needs_approval`. Say what will be saved and why, wait for their yes, then call again with `save_approved=true`; a saved edit leaves the no-prompt rollback path, so say that too. Offer `mode="copy_solve"` when they want their files untouched.
- Never auto-guess project/design branching or silently clone `.aedt`/`.aedb` bundles: pass `branch_name` or `mode="copy_solve"` only when the user explicitly asks for isolation.
- Long solves are durable: after disconnect or timeout, check progress with `eda.job(action="status" | "wait", job_id=...)` instead of re-submitting. Never claim electrical correctness from screenshots alone.
