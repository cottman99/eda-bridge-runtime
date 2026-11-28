# AnsysEM vNext Minimal Guardrails

- Always check `eda.context` first to confirm the exact AEDT project, design, version, and staged groups before touching any geometry or setup.
- Always verify unfamiliar PyAEDT / PyEDB signatures via `eda.docs` (`scope="all"` or `scope="symbol"`). Never invent API calls.
- Use `mode="copy_solve"` by default for stackup changes, port placement, meshing, and HFSS/3D Layout EM solves so the original `.aedt`/`.aedb` bundle is protected.
- Long solves are durable: after disconnect or timeout, recover with `eda.job(job_id=..., action="status" | "wait")` instead of re-running.
- Never claim electrical or numerical correctness from screenshots alone; require native report or S-parameter readback. Never implicitly save the original project.
