"""Clean operational CLI for EDA Bridge Runtime (Protocol v2)."""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

from ._version import __version__
from .connections import SAVE_POLICIES, ConnectionRegistry, ConnectionSpec, RuntimeConfig
from .ledger import ExecutionLedger
from .protocol import PROTOCOL_VERSION, RuntimeFacts
from .resources import runtime_home


def _configure_protocol_stdio() -> None:
    """Force UTF-8 on stdio so Windows CP936/CP1252 pipes never corrupt MCP JSON."""
    for stream in (sys.stdin, sys.stdout):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8")
        except (AttributeError, OSError, ValueError):
            continue


def _parse_env_pairs(pairs: list[str]) -> dict[str, str]:
    env: dict[str, str] = {}
    for item in pairs:
        if "=" not in item:
            raise ValueError(f"--env entry must be KEY=VALUE, got: {item!r}")
        key, val = item.split("=", 1)
        if not key.strip():
            raise ValueError(f"--env key must be non-empty, got: {item!r}")
        env[key.strip()] = val
    return env


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="eda-runtime")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    config = sub.add_parser("config", help="Manage runtime defaults.")
    config_sub = config.add_subparsers(dest="config_action", required=True)
    for action in ("get", "set"):
        item = config_sub.add_parser(action)
        item.add_argument("key", choices=("save_policy",))
        if action == "set":
            item.add_argument("value", choices=SAVE_POLICIES)

    # doctor
    doctor = sub.add_parser("doctor", help="Inspect runtime health, bridges, and connections.")
    doctor.add_argument("--registry", type=Path)
    doctor.add_argument(
        "--probe",
        action="store_true",
        help="Actively probe all registered connections via bridge.info.",
    )

    # connect
    connect = sub.add_parser(
        "connect",
        help="Auto-discover and zero-dep SSH provision local or remote EDA bridges.",
    )
    connect.add_argument("--registry", type=Path)
    connect.add_argument("--save-policy", choices=SAVE_POLICIES)
    target = connect.add_mutually_exclusive_group(required=True)
    target.add_argument(
        "--local", action="store_true", help="Connect local ADS/AEDT/Virtuoso/JLCEDA installs."
    )
    target.add_argument("--ssh", metavar="HOST", help="Provision and connect an SSH host.")
    connect.add_argument("--remote-dir", default="~/.eda-bridge-worker")
    connect.add_argument("--ssh-option", action="append", default=[])
    connect.add_argument("--prefix", help="Optional connection_id prefix.")
    connect.add_argument("--display", help="Optional X11 DISPLAY (e.g. :10).")
    connect.add_argument("--ads-root", action="append", default=[], dest="ads_roots")
    connect.add_argument("--ansysem-root", action="append", default=[], dest="ansysem_roots")
    connect.add_argument("--virtuoso-root", action="append", default=[], dest="virtuoso_roots")
    connect.add_argument("--jlceda-root", action="append", default=[], dest="jlceda_roots")
    connect.add_argument("--remote-python", help="Optional remote Python >= 3.10 executable.")
    connect.add_argument("--no-verify", action="store_true")

    # connection
    connection = sub.add_parser("connection", help="Manage registered EDA bridge connections.")
    conn_sub = connection.add_subparsers(dest="connection_command", required=True)
    for action in ("list", "set", "remove", "test"):
        item = conn_sub.add_parser(action)
        item.add_argument("--registry", type=Path)
        if action in {"set", "remove", "test"}:
            item.add_argument("connection_id")
        if action == "set":
            item.add_argument("--eda", required=True)
            item.add_argument("--kind", choices=("local", "ssh"), required=True)
            item.add_argument("--host")
            item.add_argument("--env", action="append", default=[], dest="env_pairs")
            item.add_argument("--ssh-option", action="append", default=[])
            item.add_argument("--timeout-seconds", type=float, default=30.0)
            item.add_argument("launch_command", nargs=argparse.REMAINDER)

    # serve
    serve = sub.add_parser("serve", help="Run the loopback HTTP/SSE/MCP daemon and /ui console.")
    serve.add_argument("--registry", type=Path)
    serve.add_argument("--port", type=int, default=18765)
    serve.add_argument("--token")
    serve.add_argument(
        "--mirror-remote-clipboard",
        action="store_true",
        help="Opt-in fast-lane mirroring of newly captured remote SSH contexts to local clipboard.",
    )
    serve.add_argument(
        "--mirror-interval",
        type=float,
        default=2.0,
        help="Remote clipboard mirror interval in seconds (minimum 1.5s when enabled).",
    )
    # Temporary v0.3 CLI shim (owner: runtime, remove in 0.6.0).
    serve.add_argument("--sync-interval", type=float, default=None, help=argparse.SUPPRESS)

    # mcp serve
    mcp = sub.add_parser("mcp", help="Run the unified MCP stdio server.")
    mcp_sub = mcp.add_subparsers(dest="mcp_command", required=True)
    mcp_serve = mcp_sub.add_parser("serve")
    mcp_serve.add_argument("--registry", type=Path)
    # Temporary v0.3 CLI shim (owner: runtime, remove in 0.6.0).
    mcp_serve.add_argument("--surface", default=None, help=argparse.SUPPRESS)

    # resources
    resources = sub.add_parser("resources", help="Inspect or reconcile Worker Kernel leases.")
    res_sub = resources.add_subparsers(dest="resource_command", required=True)
    res_sub.add_parser("status")
    reconcile = res_sub.add_parser("reconcile")
    reconcile.add_argument("--resource", required=True)
    reconcile.add_argument("--owner", required=True)
    reconcile.add_argument("--fencing-token", type=int, required=True)
    reconcile.add_argument(
        "--observation",
        type=Path,
        required=True,
        help="JSON evidence of a fresh vendor observation proving execution stopped.",
    )
    reconcile.add_argument("--purpose", required=True)

    # ledger
    ledger = sub.add_parser("ledger", help="Verify or export ExecutionLedger databases.")
    ledger_sub = ledger.add_subparsers(dest="ledger_command", required=True)
    prune = ledger_sub.add_parser("prune", help="Preview or expire a batch of terminal runs")
    prune.add_argument("database", type=Path)
    prune.add_argument("--days", type=int)
    prune.add_argument("--after", type=int, default=0)
    prune.add_argument("--apply", action="store_true")
    verify = ledger_sub.add_parser("verify")
    verify.add_argument("database", type=Path)
    verify.add_argument("run_id")
    export = ledger_sub.add_parser("export")
    export.add_argument("database", type=Path)
    export.add_argument("destination", type=Path)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)

    if args.command == "config":
        config = RuntimeConfig()
        result = config.get() if args.config_action == "get" else config.set_save_policy(args.value)
        print(json.dumps(result))
        return 0

    if args.command == "mcp" and args.mcp_command == "serve":
        _configure_protocol_stdio()
        from .mcp import serve_mcp_stdio

        serve_mcp_stdio(registry=ConnectionRegistry(args.registry))
        return 0

    if args.command == "serve":
        from .local_api import run_local_server

        run_local_server(
            registry=ConnectionRegistry(args.registry),
            port=args.port,
            token=args.token,
            mirror_remote_clipboard=bool(args.mirror_remote_clipboard),
            mirror_interval_seconds=float(args.mirror_interval),
        )
        return 0

    if args.command == "doctor":
        from .control_plane import ControlPlane
        from .local_api import default_server_state_path
        from .provisioner import _locate_package_root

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

        control = ControlPlane(registry=registry)
        try:
            conns = control.list_connections(probe=bool(args.probe))
            ctx_count = len(control.contexts.list_recent(limit=500))
        finally:
            control.close()

        ads_pkg = _locate_package_root("ads_agent_bridge")
        ansys_pkg = _locate_package_root("ansysem_agent_bridge")
        virt_pkg = _locate_package_root("virtuoso_agent_bridge")
        jlc_pkg = _locate_package_root("jlceda_agent_bridge")
        print(
            json.dumps(
                {
                    "status": (
                        "degraded"
                        if args.probe and any(c.get("reachable") is False for c in conns)
                        else "ok"
                    ),
                    "version": __version__,
                    "protocol": PROTOCOL_VERSION,
                    "runtime": RuntimeFacts(__version__).to_dict(),
                    "package_path": str(Path(__file__).resolve()),
                    "runtime_home": str(home),
                    "bridges": {
                        "ads_agent_bridge": str(ads_pkg) if ads_pkg else None,
                        "ansysem_agent_bridge": str(ansys_pkg) if ansys_pkg else None,
                        "virtuoso_agent_bridge": str(virt_pkg) if virt_pkg else None,
                        "jlceda_agent_bridge": str(jlc_pkg) if jlc_pkg else None,
                    },
                    "server": server_diag,
                    "connections": conns,
                    "cached_contexts": ctx_count,
                    "symbol_indexes": {"cache_dir": str(sym_dir), "count": sym_count},
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if args.command == "connect":
        from .provisioner import connect_local_targets, provision_ssh_host

        registry = ConnectionRegistry(args.registry)
        if args.local:
            result = connect_local_targets(
                registry,
                ads_roots=list(args.ads_roots),
                ansysem_roots=list(args.ansysem_roots),
                virtuoso_roots=list(args.virtuoso_roots),
                jlceda_roots=list(args.jlceda_roots),
                verify=not args.no_verify,
            )
        else:
            result = provision_ssh_host(
                args.ssh,
                registry=registry,
                remote_dir=args.remote_dir,
                ssh_options=tuple(args.ssh_option),
                verify=not args.no_verify,
                connection_prefix=args.prefix,
                ads_roots=list(args.ads_roots),
                ansysem_roots=list(args.ansysem_roots),
                virtuoso_roots=list(args.virtuoso_roots),
                remote_python=args.remote_python,
                display=args.display,
            )
        if args.save_policy is not None:
            result["registered"] = [
                registry.set_save_policy(item["connection_id"], args.save_policy).to_dict()
                for item in result.get("registered", [])
            ]
        print(json.dumps(result, ensure_ascii=False, indent=2))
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
        if args.connection_command == "test":
            from .control_plane import ControlPlane

            control = ControlPlane(registry=registry)
            try:
                res = control.test_connection(args.connection_id)
            finally:
                control.close()
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0 if res.get("reachable") else 1
        launch_command = list(args.launch_command)
        if launch_command and launch_command[0] == "--":
            launch_command.pop(0)
        spec = ConnectionSpec(
            connection_id=args.connection_id,
            eda=args.eda,
            kind=args.kind,
            command=tuple(launch_command),
            env=_parse_env_pairs(list(args.env_pairs)),
            host=args.host,
            ssh_options=tuple(args.ssh_option),
            timeout_seconds=args.timeout_seconds,
        )
        registry.upsert(spec)
        print(json.dumps({"status": "ready", "connection": spec.to_dict()}, indent=2))
        return 0

    if args.command == "resources":
        from .lease import Lease, LeaseStore

        store = LeaseStore(runtime_home() / "resources.sqlite3")
        try:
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
        finally:
            store.connection.close()

    if args.command == "ledger":
        if args.ledger_command == "prune" and not args.database.is_file():
            raise FileNotFoundError(args.database)
        with ExecutionLedger(args.database) as ledger:
            if args.ledger_command == "prune":
                print(json.dumps(ledger.prune(days=args.days, apply=args.apply, after=args.after)))
                return 0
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
