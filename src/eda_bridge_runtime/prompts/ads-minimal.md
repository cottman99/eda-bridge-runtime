# ADS vNext Minimal Guardrails

- Always check `eda.context` first when staged annotations or active remote ADS sessions exist; respect every group's `selection`, `layer`, `net`, and `note`.
- Use `eda.inspect` for read-only queries (`context["designs"]` exposes all open cellviews read-only without switching windows).
- Verify unfamiliar Keysight ADS APIs via `eda.docs` (`scope="all"` or `scope="symbol"`) before writing Python code. Never guess module or method names.
- Default edit policy is `in_place`: use `eda.run(mode="live_patch")` on the open GUI cellview (no new cell/workspace, never implicitly save, supports single-transaction `design.undo()` rollback). Only pass `branch_name` when `edit_policy="branch_design"` or the user asks for a branch/copy inside the same library; use `mode="copy_solve"` only when `edit_policy="isolated_copy"` or for heavy/offline simulation.
- Report `rollback_mode` honestly and let the engineer Accept or Revert/Rollback via `eda.job`.
