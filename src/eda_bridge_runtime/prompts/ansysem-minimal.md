# AnsysEM Minimal Guardrails

- Resolve any pasted `[HFSS ...](eda://c/<id>)` or `[AEDT ...](eda://c/<id>)` links first via `eda.context(action="resolve", refs=[...])` or MCP Resource `eda://c/<id>`.
- Use `eda.inspect` for read-only inspection on live AEDT sessions without copying `.aedt` projects.
- Verify unfamiliar PyAEDT / PyEDB signatures via `eda.docs` (`action="query"` or `action="symbol"`) before running code. Never invent API calls.
- Use `eda.run(mode="live_patch")` for reversible in-place edits (pass `branch_name` for atomic multi-step geometry edits so rollback uses branch deletion); use `mode="copy_solve"` for detached EM solves on an isolated copy.
- Long solves are durable: after disconnect or timeout, check progress with `eda.job(action="status" | "wait", job_id=...)` instead of re-submitting. Never claim electrical correctness from screenshots alone.
