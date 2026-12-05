# ADS vNext Minimal Guardrails

- Always check `eda.context` first when staged annotations or active remote ADS sessions exist; respect every group's `selection`, `layer`, `net`, and `note`.
- Use `eda.inspect` for read-only queries (`context["designs"]` exposes all open cellviews read-only without switching windows).
- Verify unfamiliar Keysight ADS APIs via `eda.docs` (`scope="all"` or `scope="symbol"`) before writing Python code. Never guess module or method names.
- Default edit policy is `in_place`: use `eda.run(mode="live_patch")` on the open GUI cellview (pass `cellview="lib:cell:view"` when targeting a non-active open window; auto-wrapped in `db_uu.Transaction`, never implicitly saves, rolls back via `revert_unsaved` — `rollback_scope="patch_only"` if clean before patch, or `"to_last_disk_save"` with a warning if prior unsaved edits existed). Only pass `branch_name` when `edit_policy="branch_design"` or the user asks for a branch/copy inside the same library; use `mode="copy_solve"` only when `edit_policy="isolated_copy"` or for heavy/offline simulation.
- Report `rollback_mode`, `rollback_scope`, and any `rollback_warning` honestly and leave completed `live_patch` jobs pending so the engineer can click Accept or Revert in the UI (do not auto-call `accept` unless asked).
