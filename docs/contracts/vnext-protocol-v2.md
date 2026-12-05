# EDA Bridge Protocol v2 & Next-Generation Contracts (v0.5.0a1)

This document is the **frozen cross-repo contract** shared by:
- `eda-bridge-runtime` (Core Runtime, Unified MCP Server, Local Daemon, Provisioner, Worker Kernel)
- `ads-agent-bridge` (Keysight ADS Addon + Bridge Worker)
- `ansysem-agent-bridge` (Ansys Electronics Desktop Add-in + Bridge Worker)
- `dsh-eda-bridge` (Thin DeepSeek Harness Client Plugin)

All four Wave 1 implementation tracks MUST conform strictly to these schemas and pass `golden_v2_fixtures.json`.

---

## 1. Unified Context Reference Contract (`eda.context-ref/v1`)

### 1.1 Canonical Clipboard & Wire Format
- **Local host**: `[<EDA> · <DesignOrCell> · <SelectionSummary>](eda://c/<id>)`
  - Whole design/workspace/project (no object selection): `[<EDA> · <DesignOrCell>](eda://c/<id>)`
- **Remote SSH host**: `[<EDA>@<host> · <DesignOrCell> · <SelectionSummary>](eda://c/<id>)`
- **Canonical regexes**:
  - Markdown link: `\[([^\]\n]+)\]\((eda://c/([a-z0-9]{6,16}))\)`
  - Bare URI: `\beda://c/([a-z0-9]{6,16})\b`
- **Short ID**: 6 lowercase hex chars minted locally via `secrets.token_hex(3)` (parsers accept 6–16 `[a-z0-9]`).
- **EDA display prefixes**: `ADS`, `DDS`, `HFSS`, `HFSS 3D`, `AEDT`.
- **Selection summary**: up to 3 comma-separated names (`R1,C2,L1`); if >3 objects, `<first>,<second> +<N-2>` or `<N> items`.

### 1.2 Host-Side Persistence
- ADS: `<ads_data_dir>/contexts/<id>.json` (default `~/.ads-agent/contexts/<id>.json`, honoring `ADS_AGENT_HOME` / `ADS_AGENT_DATA_DIR`).
- AnsysEM: `<agent_home>/contexts/<id>.json` (default `~/.ansysem-agent/contexts/<id>.json`, honoring `ANSYSEM_AGENT_HOME`).
- Written atomically (`<id>.json.tmp.<pid>` → `os.replace`, `0o600` on POSIX).
- Ring retention: keep latest 200 files (lazy prune when count > 220).
- Click-time budget: **<= 50 ms**, zero cold SDK import, stat-only revision (no full `.aedb` SHA-256 on click).

### 1.3 Canonical JSON Payload (`eda.context-ref/v1`)
```json
{
  "schema": "eda.context-ref/v1",
  "id": "7f3a9c",
  "uri": "eda://c/7f3a9c",
  "label": "ADS · LNA_Stage1 · R1,C2",
  "markdown": "[ADS · LNA_Stage1 · R1,C2](eda://c/7f3a9c)",
  "eda": "ads",
  "eda_version": "2026.20",
  "hostname": "workstation-01",
  "captured_at": "2026-12-05T08:00:00Z",
  "scope": "selection",
  "workspace_or_project": "/path/to/workspace_or_project",
  "design_or_cellview": "lib:LNA_Stage1:schematic",
  "editor": "schematic",
  "session": {
    "pid": 12345,
    "port": 50051,
    "display": ":10",
    "session_id": "ads-12345"
  },
  "selection": [
    {"name": "R1", "kind": "instance", "component": "ads_rflib:R:symbol"}
  ],
  "branch_items": [],
  "bbox_uu": null,
  "revision": {
    "kind": "cellview_fingerprint",
    "value": "sha256:...",
    "stat_mtime_ns": 1764921600000000000
  }
}
```
- `scope`: `"selection" | "design" | "workspace" | "project" | "branch" | "dds"`.
- For AEDT tree `/Item` right-clicks, `scope = "branch"` and `branch_items` lists all child names under that tree branch (zero modal popups).

---

## 2. Bridge <-> Runtime Wire Protocol v2 (`eda-bridge.protocol/v2`)

### 2.1 Handshake
- Client sends: `{"protocol": "eda-runtime.handshake/v2", "version": 2}`
- Server replies:
```json
{
  "protocol": "eda-runtime.handshake/v2",
  "version": 2,
  "bridge": "ads",
  "bridge_version": "0.5.0a1",
  "fast_ops": [
    "bridge.info",
    "context.list",
    "context.get",
    "docs.status",
    "docs.query",
    "docs.get",
    "docs.symbol",
    "job.status",
    "job.cancel"
  ]
}
```

### 2.2 Request Envelope (`eda-runtime.request/v2`)
```json
{
  "protocol": "eda-runtime.request/v2",
  "request_id": "req_01",
  "operation": "context.get",
  "target": {},
  "payload": {"ids": ["7f3a9c"]},
  "timeout_seconds": 30,
  "idempotency_key": null,
  "created_at": "2026-12-05T08:00:00Z"
}
```
- No `ActorIdentity`, no `SourcedValue`.

### 2.3 Response Envelope (`eda-runtime.response/v2`)
```json
{
  "protocol": "eda-runtime.response/v2",
  "request_id": "req_01",
  "ok": true,
  "status": "completed",
  "job_id": null,
  "data": {},
  "error": null,
  "duration_ms": 8
}
```
- `status`: `"completed" | "accepted" | "failed" | "cancelled"`.
- `data` MUST be flat (never double-wrapped in `data.bridge`).
- `error`: `null` or `{"code": "...", "message": "...", "recoverable": false, "details": {}}`.

### 2.4 Canonical 13 Bridge Operations
| Lane | Operation | Payload | Response `data` |
|---|---|---|---|
| Fast (Exec if `include_manifest`) | `bridge.info` | `{include_manifest?: bool}` | `{bridge, bridge_version, eda, eda_versions, hostname, sessions, capabilities, prompt_hint, manifest?}` |
| Fast | `context.list` | `{limit?: int}` | `{contexts: [<summary>...], latest_id: str\|null}` |
| Fast | `context.get` | `{ids: [str]}` | `{contexts: {<id>: <context-ref/v1>}, missing: [str]}` |
| Fast | `docs.status` | `{eda_version?: str}` | `{ready, eda_version, doc_count, docs_root, building}` |
| Fast | `docs.query` | `{query: str, limit?: int, eda_version?: str}` | `{hits: [...]}` |
| Fast | `docs.get` | `{path: str, focus?: str}` | `{path, content, truncated}` |
| Fast | `docs.symbol` | `{query: str, sdk?: str, limit?: int}` | `{symbols: [...]}` |
| Fast | `job.status` | `{job_id: str}` | `{job_id, status, progress, percent, stage, elapsed_seconds, result?, error?, artifacts?}` |
| Fast | `job.cancel` | `{job_id: str}` | `{job_id, status, cancelled}` |
| Exec | `eda.inspect` | `{code: str, timeout_seconds?: int}` | `{stdout, stderr, result, artifacts?}` |
| Exec | `eda.live_patch` | `{code: str, validate_code?: str, branch_name?: str, timeout_seconds?: int}` | `{patch_id, rollback_mode, rollback_scope, rollback_warning?, branch_name?, stdout, result}` |
| Exec (Detached) | `eda.copy_solve` | `{code: str, validate_code?: str, max_runtime_seconds?: int, stall_timeout_seconds?: int}` | `status="accepted"`, `job_id`, `data={patch_id, job_id, stage_dir}` |
| Exec | `eda.rollback` | `{patch_id: str}` | `{patch_id, rolled_back, rollback_mode, detail}` |

---

## 3. Worker Kernel Export Surface (`eda_bridge_runtime.kernel`)

### 3.1 ADS Vendored Subset (MUST stay self-contained & stdlib-only)
Copied verbatim into `AdsAgentBridge/execution_kernel/` by `ads_agent_bridge/addon_installer.py`:
- `admission.py` (`assert_admission`)
- `errors.py` (`ExecutionError`, `error_facts`)
- `lease.py` (`LeaseStore`, `LeaseTicket`)
- `native_program.py` (`validate_native_program`, `NATIVE_PROGRAM_SCHEMA`)
- `python_execution.py` (`execute_python`, `BoundedTextIO`)

### 3.2 Full Remote Worker Kernel Subset (SSH Provisioning Tarball)
`_version.py`, `adapter.py`, `admission.py`, `build_lock.py`, `cancellation.py`, `errors.py`, `execution_scope.py`, `html_utils.py`, `jobs.py` (public `pid_is_alive`), `kernel.py`, `lease.py`, `ledger.py`, `native_program.py`, `process_execution.py`, `promotion.py`, `protocol.py`, `python_execution.py`, `redaction.py`, `resources.py`, `retention.py`, `runtime.py`, `service.py`, `source_symbols.py`, `supervisor.py`, `transport.py`.

---

## 4. Unified MCP Surface (5 Tools + MCP Resources)

- **Capabilities**: `{"tools": {"listChanged": false}, "resources": {"listChanged": true}, "prompts": {"listChanged": false}}`
- **5 Tools**:
  1. `eda.context`: `{action?: "resolve"|"recent"|"connections", refs?: string[], connection?: string, include_manifest?: bool, limit?: int}`
  2. `eda.docs`: `{action?: "query"|"symbol"|"get"|"status", query?: string, path?: string, focus?: string, sdk?: string, ref?: string, connection?: string, eda?: string, limit?: int}`
  3. `eda.inspect`: `{code: string, ref?: string, connection?: string, target?: object, timeout_seconds?: int}`
  4. `eda.run`: `{mode: "live_patch"|"copy_solve", code: string, ref?: string, connection?: string, target?: object, validate_code?: string, branch_name?: string, max_runtime_seconds?: int, stall_timeout_seconds?: int}`
  5. `eda.job`: `{action: "status"|"wait"|"cancel"|"rollback", job_id?: string, patch_id?: string, ref?: string, connection?: string, timeout_seconds?: int}`
- **MCP Resources**:
  - `resources/list` → recent `eda://c/<id>` contexts + `eda://recent` + `eda://connections`
  - `resources/templates/list` → `eda://c/{id}` (`mimeType: "application/json"`)
  - `resources/read` → resolves `eda://c/<id>`, `eda://recent`, `eda://connections` as JSON text
- **Local Daemon HTTP Routes**:
  - `POST /mcp`, `GET /v1/health`, `GET /v1/contexts`, `POST /v1/contexts`, `GET /v1/contexts/<id>`, `GET /v1/connections`, `POST /v1/connections/connect`, `POST /v1/connections/test`, `DELETE /v1/connections/<id>`, `GET /v1/jobs`, `GET /v1/jobs/<id>`, `POST /v1/jobs/<id>/cancel`, `POST /v1/patches/<id>/rollback`, `GET /v1/events`, `GET /ui`.

---

## 5. Versioning & Release Order
- Unified version across all 3 repositories: **`0.5.0a1`** (`v0.5.0a1`).
- `ads-agent-bridge` and `ansysem-agent-bridge` pin `eda-bridge-runtime>=0.5.0a1,<0.6`.
- Release order: PyPI `eda-bridge-runtime==0.5.0a1` FIRST → wait for PyPI index visibility → release `ads-agent-bridge==0.5.0a1` and `ansysem-agent-bridge==0.5.0a1` in parallel.
