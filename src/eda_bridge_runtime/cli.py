"""Small operational CLI; EDA-specific commands are supplied by adapters."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ._version import __version__
from .connections import ConnectionRegistry, ConnectionSpec, discover_connection_origin
from .context import EDAContext
from .ledger import ExecutionLedger
from .protocol import ActorIdentity, RuntimeFacts


def _configure_protocol_stdio() -> None:
    """Use the MCP/Hook wire encoding instead of the Windows active code page."""
    for stream in (sys.stdin, sys.stdout):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8")
        except (AttributeError, OSError, ValueError):
            # In-memory and captured streams may not support reconfiguration.
            continue


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="eda-runtime")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    doctor = sub.add_parser("doctor")
    doctor.add_argument("--registry", type=Path)
    doctor.add_argument(
        "--probe",
        action="store_true",
        help="Actively probe all registered nodes in parallel during doctor.",
    )
    resources = sub.add_parser("resources")
    resource_sub = resources.add_subparsers(dest="resource_command", required=True)
    resource_sub.add_parser("status")
    reconcile = resource_sub.add_parser("reconcile")
    reconcile.add_argument("--resource", required=True)
    reconcile.add_argument("--owner", required=True)
    reconcile.add_argument("--fencing-token", type=int, required=True)
    reconcile.add_argument(
        "--observation",
        type=Path,
        required=True,
        help="JSON evidence of a fresh vendor observation proving execution stopped",
    )
    reconcile.add_argument("--purpose", required=True)
    agent_profile = sub.add_parser("agent-profile")
    agent_profile_sub = agent_profile.add_subparsers(dest="agent_profile_command", required=True)
    codex_profile = agent_profile_sub.add_parser("codex")
    codex_profile_sub = codex_profile.add_subparsers(dest="codex_profile_command", required=True)
    codex_install = codex_profile_sub.add_parser("install")
    codex_install.add_argument("--codex-home", type=Path, default=Path.home() / ".codex")
    codex_install.add_argument("--profile-name", default="eda-runtime")
    codex_install.add_argument(
        "--runtime-command",
        help=(
            "Exact Runtime executable override. The default uses this installer's Python "
            "module entry point."
        ),
    )
    codex_install.add_argument("--approve-mutations", action="store_true")
    codex_install.add_argument("--surface", choices=("legacy", "vnext"), default="legacy")
    codex_install.add_argument("--url", dest="mcp_url")
    codex_install.add_argument("--bearer-token-env-var")
    codex_install.add_argument("--keep-name", action="append", dest="keep_names")
    pi_profile = agent_profile_sub.add_parser("pi")
    pi_profile_sub = pi_profile.add_subparsers(dest="pi_profile_command", required=True)
    pi_install = pi_profile_sub.add_parser("install")
    pi_install.add_argument("--profile-dir", type=Path, required=True)
    pi_install.add_argument("--session-dir", type=Path, required=True)
    pi_install.add_argument("--launcher", type=Path, required=True)
    pi_install.add_argument("--login-launcher", type=Path)
    pi_install.add_argument("--status-launcher", type=Path)
    pi_install.add_argument("--auth-provider", default="openai-codex")
    pi_install.add_argument("--node", type=Path, required=True)
    pi_install.add_argument("--pi-cli", type=Path, required=True)
    pi_install.add_argument(
        "--runtime-command",
        help=(
            "Exact Runtime executable override. The default injects this installer's Python "
            "module entry point into the generated Pi launcher."
        ),
    )
    pi_install.add_argument("--vendor-skill", type=Path, action="append", default=[])
    context = sub.add_parser("context")
    context_sub = context.add_subparsers(dest="context_command", required=True)
    decode = context_sub.add_parser("decode")
    decode.add_argument("token")
    ledger = sub.add_parser("ledger")
    ledger_sub = ledger.add_subparsers(dest="ledger_command", required=True)
    verify = ledger_sub.add_parser("verify")
    verify.add_argument("database", type=Path)
    verify.add_argument("run_id")
    export = ledger_sub.add_parser("export")
    export.add_argument("database", type=Path)
    export.add_argument("destination", type=Path)
    connection = sub.add_parser("connection")
    connection_sub = connection.add_subparsers(dest="connection_command", required=True)
    for action in ("list", "set", "remove"):
        item = connection_sub.add_parser(action)
        item.add_argument("--registry", type=Path)
        if action in {"set", "remove"}:
            item.add_argument("connection_id")
        if action == "set":
            item.add_argument("--eda", required=True)
            item.add_argument("--kind", choices=("local", "ssh"), required=True)
            item.add_argument("--host")
            item.add_argument("--origin-id")
            item.add_argument("--no-origin-probe", action="store_true")
            item.add_argument("--ssh-option", action="append", default=[])
            item.add_argument("--timeout-seconds", type=float, default=30)
            item.add_argument("launch_command", nargs=argparse.REMAINDER)
    mcp = sub.add_parser("mcp")
    mcp_sub = mcp.add_subparsers(dest="mcp_command", required=True)
    mcp_serve = mcp_sub.add_parser("serve")
    mcp_serve.add_argument("--registry", type=Path)
    mcp_serve.add_argument(
        "--surface",
        choices=("vnext", "legacy"),
        default="legacy",
        help="MCP tool surface: vnext (4 minimal primitives) or legacy (12 tools).",
    )
    serve = sub.add_parser("serve")
    serve.add_argument("--registry", type=Path)
    serve.add_argument("--port", type=int, default=18765)
    serve.add_argument("--token")
    serve.add_argument("--sync-interval", type=float, default=0.4)
    ui_cmd = sub.add_parser(
        "ui",
        help="Open the built-in local EDA Environment Center web UI.",
    )
    ui_cmd.add_argument("--registry", type=Path)
    ui_cmd.add_argument("--port", type=int, default=18765)
    ui_cmd.add_argument("--no-open", action="store_true")
    connect = sub.add_parser(
        "connect",
        help="Auto-discover and zero-dep SSH provision local or remote EDA hosts.",
    )
    connect.add_argument("--registry", type=Path)
    connect_target = connect.add_mutually_exclusive_group(required=True)
    connect_target.add_argument(
        "--local", action="store_true", help="Connect locally installed ADS/AEDT."
    )
    connect_target.add_argument("--ssh", metavar="HOST", help="SSH host (e.g. user@eda-server).")
    connect.add_argument("--remote-dir", default="~/.eda-bridge-vnext")
    connect.add_argument("--ssh-option", action="append", default=[])
    connect.add_argument("--prefix", help="Optional connection_id prefix.")
    connect.add_argument("--no-verify", action="store_true")
    hook = sub.add_parser("hook")
    hook_sub = hook.add_subparsers(dest="hook_command", required=True)
    for phase in ("codex-pre-tool-use", "codex-post-tool-use"):
        item = hook_sub.add_parser(phase)
        item.add_argument("--database", type=Path)
    audit = sub.add_parser("audit")
    audit_sub = audit.add_subparsers(dest="audit_command", required=True)
    audit_list = audit_sub.add_parser("list")
    audit_list.add_argument("--database", type=Path)
    audit_list.add_argument("--limit", type=int, default=20)
    audit_list.add_argument("--session-id")
    audit_list.add_argument("--execution-run-id")
    audit_list.add_argument(
        "--full",
        action="store_true",
        help="Return complete hash-chained events instead of compact call rows.",
    )
    audit_analyze = audit_sub.add_parser("analyze")
    audit_analyze.add_argument("--database", type=Path)
    audit_analyze.add_argument("--limit", type=int, default=1000)
    audit_analyze.add_argument("--session-id")
    audit_analyze.add_argument("--execution-run-id")
    audit_bypass = audit_sub.add_parser("bypass")
    audit_bypass.add_argument("--database", type=Path)
    audit_bypass.add_argument("--purpose", required=True)
    audit_bypass.add_argument(
        "--lane", choices=("shell", "gui", "vendor-cli", "other"), required=True
    )
    audit_bypass.add_argument("--reason", required=True)
    audit_bypass.add_argument(
        "--outcome", choices=("passed", "failed", "blocked", "unknown"), required=True
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "resources":
        import time

        from .connections import runtime_home
        from .lease import Lease, LeaseStore

        store = LeaseStore(runtime_home() / "resources.sqlite3")
        if args.resource_command == "status":
            print(json.dumps({"resources": store.status()}))
            return 0
        evidence = json.loads(args.observation.read_text(encoding="utf-8"))
        if (
            evidence.get("resource") != args.resource
            or evidence.get("execution_stopped") is not True
            or not 0 <= time.time() - float(evidence.get("observed_at_unix", 0)) <= 300
            or not evidence.get("vendor_observation")
        ):
            raise ValueError(
                "Reconciliation needs matching target evidence from the last five minutes"
            )
        changed = store.reconcile(
            Lease(args.resource, args.owner, args.fencing_token, 0),
            observation=json.dumps({"purpose": args.purpose, "evidence": evidence}),
        )
        print(json.dumps({"status": "reconciled" if changed else "unchanged"}))
        return 0 if changed else 2
    if args.command in {"mcp", "hook"}:
        _configure_protocol_stdio()
    if args.command == "doctor":
        import urllib.request

        from .connections import runtime_home
        from .local_api import default_server_state_path
        from .provisioner import _locate_package_root
        from .vnext_core import VNextControlPlane

        home = runtime_home()
        registry = ConnectionRegistry(args.registry)
        sym_dir = home / "symbol-indexes"
        sym_count = len(list(sym_dir.glob("sym-*.sqlite3"))) if sym_dir.is_dir() else 0

        sp = default_server_state_path()
        server_diag: dict[str, object] = {"running": False, "state_path": str(sp)}
        if sp.is_file():
            try:
                sinfo = json.loads(sp.read_text(encoding="utf-8"))
                api_url = str(sinfo.get("api_url") or "").rstrip("/")
                tok = str(sinfo.get("token") or "")
                if api_url:
                    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                    with opener.open(f"{api_url}/v1/health", timeout=2.0) as resp:
                        if resp.status == 200:
                            server_diag = {
                                "running": True,
                                "api_url": api_url,
                                "ui_url": f"{api_url}/ui?token={tok}" if tok else None,
                                "pid": sinfo.get("pid"),
                            }
            except Exception:
                server_diag["stale_state"] = True

        control = VNextControlPlane(registry=registry)
        try:
            topo = control.topology(refresh=bool(getattr(args, "probe", False)))
            mem_count = len(control.memory.list_recent(limit=500))
        finally:
            control.close()

        ads_pkg = _locate_package_root("ads_agent_bridge")
        ansys_pkg = _locate_package_root("ansysem_agent_bridge")
        print(
            json.dumps(
                {
                    "status": "ok",
                    "runtime": RuntimeFacts(__version__).to_dict(),
                    "actor": ActorIdentity.detect().to_dict(),
                    "protocols": {"request": 1, "context": [1, 2], "handshake": 1},
                    "package_path": str(Path(__file__).resolve()),
                    "runtime_home": str(home),
                    "bridges": {
                        "ads_agent_bridge": str(ads_pkg) if ads_pkg else None,
                        "ansysem_agent_bridge": str(ansys_pkg) if ansys_pkg else None,
                    },
                    "server": server_diag,
                    "topology": topo,
                    "symbol_indexes": {"cache_dir": str(sym_dir), "count": sym_count},
                    "verified_memory_count": mem_count,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    if args.command == "agent-profile" and args.agent_profile_command == "codex":
        from .codex_profile import install_profile

        output, enabled, disabled = install_profile(
            args.codex_home.expanduser().resolve(),
            profile_name=args.profile_name,
            keep_names=set(args.keep_names) if args.keep_names else None,
            runtime_command=args.runtime_command,
            approve_mutations=args.approve_mutations,
            surface=args.surface,
            mcp_url=args.mcp_url,
            bearer_token_env_var=args.bearer_token_env_var,
        )
        print(
            json.dumps(
                {
                    "status": "installed",
                    "agent": "codex",
                    "profile": args.profile_name,
                    "surface": args.surface,
                    "path": str(output),
                    "enabled_skills": enabled,
                    "disabled_skills": disabled,
                },
                indent=2,
            )
        )
        return 0
    if args.command == "agent-profile" and args.agent_profile_command == "pi":
        from .pi_profile import install_profile

        result = install_profile(
            profile_dir=args.profile_dir,
            session_dir=args.session_dir,
            launcher=args.launcher,
            login_launcher=args.login_launcher,
            status_launcher=args.status_launcher,
            auth_provider=args.auth_provider,
            node=args.node,
            pi_cli=args.pi_cli,
            runtime_command=args.runtime_command,
            vendor_skills=tuple(args.vendor_skill),
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "context" and args.context_command == "decode":
        print(json.dumps(EDAContext.decode(args.token).__dict__, indent=2))
        return 0
    if args.command == "connection":
        registry = ConnectionRegistry(args.registry)
        if args.connection_command == "list":
            print(
                json.dumps(
                    {
                        "status": "ready",
                        "connections": [item.to_dict() for item in registry.list()],
                    },
                    indent=2,
                )
            )
            return 0
        if args.connection_command == "remove":
            removed = registry.remove(args.connection_id)
            print(json.dumps({"status": "removed" if removed else "not_found"}))
            return 0 if removed else 1
        launch_command = list(args.launch_command)
        if launch_command and launch_command[0] == "--":
            launch_command.pop(0)
        spec = ConnectionSpec(
            connection_id=args.connection_id,
            eda=args.eda,
            kind=args.kind,
            command=tuple(launch_command),
            host=args.host,
            ssh_options=tuple(args.ssh_option),
            timeout_seconds=args.timeout_seconds,
            origin_id=args.origin_id,
        )
        if not spec.origin_id and not args.no_origin_probe:
            spec = discover_connection_origin(spec)
        registry.upsert(spec)
        print(json.dumps({"status": "ready", "connection": spec.to_dict()}, indent=2))
        return 0
    if args.command == "mcp" and args.mcp_command == "serve":
        if getattr(args, "surface", "legacy") == "vnext":
            from .vnext_core import serve_vnext_stdio

            serve_vnext_stdio(registry=ConnectionRegistry(args.registry))
            return 0
        from .agent_audit import default_agent_audit_path
        from .mcp_server import serve_mcp

        serve_mcp(
            registry=ConnectionRegistry(args.registry),
            audit_database=default_agent_audit_path(),
        )
        return 0
    if args.command == "serve":
        from .local_api import run_vnext_server

        run_vnext_server(
            registry=ConnectionRegistry(args.registry),
            port=args.port,
            token=args.token,
            sync_interval_seconds=args.sync_interval,
        )
        return 0
    if args.command == "ui":
        import urllib.request
        import webbrowser

        from .clipboard import write_local_clipboard
        from .local_api import VNextHTTPServer, default_server_state_path
        from .vnext_core import VNextControlPlane

        state_path = default_server_state_path()
        url = None
        if state_path.is_file():
            try:
                info = json.loads(state_path.read_text(encoding="utf-8"))
                api_url = str(info.get("api_url") or "").rstrip("/")
                tok = str(info.get("token") or "")
                if api_url and tok:
                    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                    with opener.open(f"{api_url}/v1/health", timeout=2.0) as resp:
                        if resp.status == 200:
                            url = f"{api_url}/ui?token={tok}"
            except Exception:
                url = None
        if url:
            print(json.dumps({"status": "running", "ui_url": url}, ensure_ascii=False))
            if not args.no_open:
                webbrowser.open(url)
            return 0
        control = VNextControlPlane(
            registry=ConnectionRegistry(args.registry), clipboard_writer=write_local_clipboard
        )
        server = VNextHTTPServer(
            control, port=args.port, sync_interval_seconds=0.4, auto_clipboard=True
        )
        try:
            info = server.start(write_state=True)
            url = f"{info['api_url']}/ui?token={info['token']}"
            print(json.dumps({"status": "started", "ui_url": url}, ensure_ascii=False), flush=True)
            if not args.no_open:
                webbrowser.open(url)
            while True:
                import time

                time.sleep(0.5)
        except KeyboardInterrupt:
            return 0
        finally:
            server.stop()
            control.close()
    if args.command == "connect":
        from .provisioner import connect_local_targets, provision_ssh_host

        registry = ConnectionRegistry(args.registry)
        if args.local:
            result = connect_local_targets(registry)
        else:
            result = provision_ssh_host(
                args.ssh,
                registry=registry,
                remote_dir=args.remote_dir,
                ssh_options=tuple(args.ssh_option),
                verify=not args.no_verify,
                connection_prefix=args.prefix,
            )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "hook":
        from .agent_audit import record_codex_hook

        try:
            event = json.load(sys.stdin)
            phase = "pre" if args.hook_command == "codex-pre-tool-use" else "post"
            record_codex_hook(event, phase=phase, database=args.database)
        except Exception:
            # Audit is fail-open: telemetry must never alter or block an EDA call.
            return 0
        return 0
    if args.command == "audit" and args.audit_command == "list":
        from .agent_audit import compact_audit_calls_from_database, recent_audit_run_events

        if args.full:
            result = {
                "events": recent_audit_run_events(
                    args.database,
                    limit=args.limit,
                    session_id=args.session_id,
                    execution_run_id=args.execution_run_id,
                )
            }
        else:
            result = {
                "schema_version": "eda-runtime.audit-calls/v1",
                "source_policy": "mcp-runtime-preferred",
                "included_sources": ["mcp-runtime", "runtime-bypass"],
                "calls": compact_audit_calls_from_database(
                    args.database,
                    limit=args.limit,
                    session_id=args.session_id,
                    execution_run_id=args.execution_run_id,
                ),
            }
        print(json.dumps(result, indent=2))
        return 0
    if args.command == "audit" and args.audit_command == "analyze":
        from .agent_audit import recent_audit_run_events
        from .audit_analysis import analyze_events

        events = recent_audit_run_events(
            args.database,
            limit=args.limit,
            session_id=args.session_id,
            execution_run_id=args.execution_run_id,
        )
        print(json.dumps(analyze_events(events), indent=2))
        return 0
    if args.command == "audit" and args.audit_command == "bypass":
        from .agent_audit import record_runtime_bypass

        run_id = record_runtime_bypass(
            purpose=args.purpose,
            lane=args.lane,
            reason=args.reason,
            outcome=args.outcome,
            database=args.database,
        )
        print(json.dumps({"status": "recorded", "run_id": run_id}))
        return 0
    if args.command == "ledger":
        with ExecutionLedger(args.database) as ledger:
            if args.ledger_command == "verify":
                valid = ledger.verify(args.run_id)
                print(json.dumps({"run_id": args.run_id, "valid": valid}))
                return 0 if valid else 1
            ledger.export_ndjson(args.destination)
            print(json.dumps({"status": "ok", "destination": str(args.destination)}))
            return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
