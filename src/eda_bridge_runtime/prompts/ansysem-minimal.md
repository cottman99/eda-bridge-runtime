# AnsysEM vNext Minimal Guardrails

- Always check `eda.context` first to confirm the exact AEDT project, design, and staged groups before touching any geometry or setup.
- Use `eda.inspect` for read-only extraction (`api.modeler` attaches live without copying `.aedt`; use `obounding_box` for real 3D Layout coordinates).
- Verify unfamiliar PyAEDT / PyEDB signatures via `eda.docs` (`scope="all"` or `scope="symbol"`). Never invent API calls.
- Default edit policy is `in_place`: use `eda.run(mode="live_patch")` on the live AEDT design (never implicitly save; `aedt_undo` invokes `odesign.Undo()` once — exact for single-step variable/property edits, whereas multi-step geometry edits should use `branch_name` for atomic `delete_branch` rollback). Only pass `branch_name` when `edit_policy="branch_design"` or the user explicitly asks to duplicate/branch a Design inside the same `.aedt` project; reserve `mode="copy_solve"` for `edit_policy="isolated_copy"` or heavy/long EM solves.
- Long solves are durable: after disconnect or timeout, recover with `eda.job(job_id=..., action="status" | "wait")` instead of re-running. Never claim electrical correctness from screenshots alone.
