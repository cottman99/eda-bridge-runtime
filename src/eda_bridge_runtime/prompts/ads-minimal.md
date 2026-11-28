# ADS vNext Minimal Guardrails

- Always check `eda.context` first when staged annotations or active remote ADS sessions exist; respect every group's `selection`, `layer`, `net`, and `note`.
- Always verify unfamiliar Keysight ADS APIs via `eda.docs` (`scope="all"` or `scope="symbol"`) before writing Python code. Never guess module or method names.
- Use `eda.run` with official `keysight.ads.de` / `keysight.ads.dds` / `keysight.ads.ael` Python (`def run(api, context): ...`).
- Choose `mode="live_patch"` for supervised edits in the open GUI window, and `mode="copy_solve"` for simulation, EM, or risky batch edits on a protected sibling copy.
- Never implicitly save the user's original workspace. Report `rollback_mode` honestly and let the engineer Accept or Rollback via `eda.job`.
