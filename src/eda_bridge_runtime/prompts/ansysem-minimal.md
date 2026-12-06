# AnsysEM Minimal Guardrails

- Resolve any pasted `[HFSS ...](eda://c/<id>)`, `[AEDT ...](eda://c/<id>)`, or `mcp-resource://…` links first via `eda.context(action="resolve", refs=[...])` or MCP Resource `eda://c/<id>`.
- Use `eda.inspect` for read-only inspection on live AEDT sessions without copying `.aedt` projects.
- Verify unfamiliar PyAEDT / PyEDB signatures via `eda.docs` (`action="query"` or `action="symbol"`) before running code. Never invent API calls.
- Use `eda.run(mode="live")` (default) for direct in-place AEDT edits (no implicit save; native `Undo`), and `eda.run(mode="background")` for detached zero-copy in-place solves.
- Never auto-guess project/design branching or silently clone `.aedt`/`.aedb` bundles: pass `branch_name` or `mode="copy_solve"` only when the user explicitly asks for isolation (note: running AEDT `Analyze` in-place saves the project and updates `.aedtresults` per native AEDT behavior).
- Long solves are durable: after disconnect or timeout, check progress with `eda.job(action="status" | "wait", job_id=...)` instead of re-submitting. Never claim electrical correctness from screenshots alone.
