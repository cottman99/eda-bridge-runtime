---
name: eda-runtime-control
description: Operate live or remote EDA targets (Keysight ADS and Ansys AEDT) using the 5-tool vNext MCP surface (eda.context, eda.docs, eda.inspect, eda.run, eda.job) and inline [@eda:Sn ...] selection handles.
---

# EDA Runtime Control (vNext)

Use the 5 vNext MCP tools for all EDA inspection, editing, simulation, and documentation lookup:

1. `eda.context(eda?, connection?, node?, refs?)`
   - Always call `eda.context` first to inspect connected nodes, live GUI sessions, active workspace/cellview, `open_cellviews`, `design_manifest`, staged selections, and `recent_refs`.
   - When the user message contains inline handles like `[@eda:S1 ...]` or `S1`, pass `refs=["S1", ...]` to `eda.context` so the runtime resolves their exact `connection_id`, `workspace`, `cellview`, selected object names/paths, bounding boxes, and fingerprints — even if the active dock queue was already cleared or belongs to another machine/EDA.
   - Respect `focus` mode and `edit_policy` (`in_place` vs `isolated_copy`) returned by `eda.context`.

2. `eda.docs(eda, query, scope?, limit?, connection?, node?)`
   - Look up version-locked official SDK APIs (`docs`), local package helper signatures (`symbols`), and verified tips (`memory`) before writing `eda.run` scripts when an API signature is uncertain.

3. `eda.inspect(eda, code, summary, connection?, node?, workspace?, cellview?, consume_staging?, wait_seconds?, ...)`
   - Read-only observation inside the target EDA session/design without mutating design state.

4. `eda.run(eda, code, mode, summary, validate_code?, branch_name?, connection?, node?, workspace?, cellview?, consume_staging?, wait_seconds?, ...)`
   - `mode="live_patch"`: reversible in-place mutation with snapshot/validate/auto-rollback (`validate_code` recommended).
   - `mode="copy_solve"`: detached background simulation/solve on an isolated branch copy (returns a durable `job_id`).
   - Pass `consume_staging=true` only once a queued staged batch has been intentionally acted upon and verified.

5. `eda.job(job_id, action, connection?, wait_seconds?, title?, note?)`
   - Manage asynchronous jobs (`status`, `wait`, `cancel`, `accept`, `rollback`) and promote verified takeaways (`action="remember"`).

## Ground Rules

- Never guess design geometry, cellview names, netlists, or simulation results: verify via `eda.context` and `eda.run(mode="inspect")` / `design_manifest`.
- Preserve user-owned GUI sessions on active displays; target only the resolved `connection_id` and `workspace` from `eda.context` or `refs`.
- Keep private project paths, geometries, credentials, and host-specific details out of shared skills and public configs.
