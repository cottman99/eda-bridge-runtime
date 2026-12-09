"""Deterministic local and SSH EDA bridge connection registry."""

from __future__ import annotations

import json
import os
import re
import tempfile
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

from .resources import runtime_home
from .transport import DualLaneTransport, PersistentStdioTransport, SSHStdioTransport, Transport

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")

_EDA_SHORT_ALIASES: dict[str, str] = {
    "ads": "ads",
    "ads-de": "ads",
    "ads-dds": "ads",
    "dds": "ads",
    "keysight-ads": "ads",
    "keysight_ads": "ads",
    "keysight ads": "ads",
    "ansysem": "ansysem",
    "ansys": "ansysem",
    "ansys-em": "ansysem",
    "ansys-electronics-desktop": "ansysem",
    "aedt": "ansysem",
    "hfss": "ansysem",
    "hfss 3d": "ansysem",
    "hfss3d": "ansysem",
    "hfss3dlayout": "ansysem",
    "hfss 3d layout": "ansysem",
    "hfss-3d-layout": "ansysem",
    "maxwell": "ansysem",
    "maxwell2d": "ansysem",
    "maxwell3d": "ansysem",
    "q3d": "ansysem",
    "q3dextractor": "ansysem",
    "siwave": "ansysem",
    "icepak": "ansysem",
    "circuit": "ansysem",
    "twinbuilder": "ansysem",
    "edb": "ansysem",
    "pyedb": "ansysem",
    "virtuoso": "virtuoso",
    "cadence-virtuoso": "virtuoso",
    "cadence_virtuoso": "virtuoso",
    "cadence virtuoso": "virtuoso",
    "virtuoso-ic": "virtuoso",
    "ic": "virtuoso",
    "maestro": "virtuoso",
    "adexl": "virtuoso",
    "ade-xl": "virtuoso",
    "ade-assembler": "virtuoso",
    "ade-explorer": "virtuoso",
    "viva": "virtuoso",
    "spectre": "virtuoso",
    "ocean": "virtuoso",
    "jlceda": "jlceda",
    "jlceda-pro": "jlceda",
    "jlceda_pro": "jlceda",
    "jlceda pro": "jlceda",
    "lceda": "jlceda",
    "lceda-pro": "jlceda",
    "easyeda": "jlceda",
    "easyeda-pro": "jlceda",
    "easyeda_pro": "jlceda",
    "easyeda pro": "jlceda",
    "jlceda-sch": "jlceda",
    "jlceda-pcb": "jlceda",
    "jlceda-lib": "jlceda",
}


def normalize_eda_name(value: str | None) -> str | None:
    if value is None:
        return None
    low = str(value).strip().lower()
    if not low:
        return None
    return _EDA_SHORT_ALIASES.get(low, low)


def _slug_node_id(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", value.strip()).strip("-._").lower()
    return (cleaned or "remote")[:64]


def default_connections_path() -> Path:
    return runtime_home() / "connections.json"


SAVE_POLICIES = ("user_approval", "agent_decided", "auto_save")


def validate_save_policy(value: str) -> str:
    if value not in SAVE_POLICIES:
        raise ValueError(f"save_policy must be one of {SAVE_POLICIES}")
    return value


class RuntimeConfig:
    """Owner-controlled global defaults, persisted independently of connections."""

    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path is not None else runtime_home() / "runtime-config.json"

    def get(self) -> dict[str, Any]:
        data = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}
        return {
            **data,
            "save_policy": validate_save_policy(data.get("save_policy", "user_approval")),
        }

    def set_save_policy(self, value: str) -> dict[str, Any]:
        value = validate_save_policy(value)
        data = {**self.get(), "save_policy": value}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle, temporary = tempfile.mkstemp(prefix="config-", suffix=".json", dir=self.path.parent)
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                json.dump(data, stream, indent=2)
                stream.write("\n")
            os.replace(temporary, self.path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        return data

    def resolve(self, spec: ConnectionSpec) -> dict[str, str]:
        return {
            "save_policy": spec.save_policy
            if spec.save_policy is not None
            else self.get()["save_policy"],
            "save_policy_source": "connection" if spec.save_policy is not None else "global",
        }


@dataclass(frozen=True)
class ConnectionSpec:
    connection_id: str
    eda: str
    kind: str
    command: tuple[str, ...]
    env: dict[str, str] = field(default_factory=dict)
    host: str | None = None
    ssh_options: tuple[str, ...] = ()
    timeout_seconds: float = 30.0
    node_id: str | None = None
    label: str | None = None
    version: str | None = None
    install_root: str | None = None
    display: str | None = None
    save_policy: str | None = None

    def __post_init__(self) -> None:
        if self.save_policy is not None:
            validate_save_policy(self.save_policy)
        if not _ID.fullmatch(self.connection_id):
            raise ValueError("connection_id must be 1..64 safe identifier characters")
        if not self.eda.strip() or not self.command:
            raise ValueError("eda and command are required")
        if not isinstance(self.command, tuple):
            object.__setattr__(self, "command", tuple(str(x) for x in self.command))
        if not isinstance(self.ssh_options, tuple):
            object.__setattr__(self, "ssh_options", tuple(str(x) for x in self.ssh_options))
        if not isinstance(self.env, Mapping):
            raise TypeError("env must be a string-to-string mapping")
        clean_env = {str(k): str(v) for k, v in self.env.items() if str(k).strip()}
        object.__setattr__(self, "env", clean_env)
        if self.kind not in {"local", "ssh"}:
            raise ValueError("connection kind must be local or ssh")
        if self.kind == "ssh" and not self.host:
            raise ValueError("SSH connections require host")
        if self.kind == "local" and self.host:
            raise ValueError("local connections must not define host")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if self.node_id and not _ID.fullmatch(self.node_id):
            raise ValueError("node_id must be 1..64 safe identifier characters")

    def effective_node_id(self) -> str:
        if self.node_id:
            return self.node_id
        if self.kind == "local":
            return "local"
        host_part = str(self.host or "remote").split("@")[-1]
        return _slug_node_id(host_part)

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["command"] = list(self.command)
        value["ssh_options"] = list(self.ssh_options)
        value["env"] = dict(self.env)
        for opt_key in ("node_id", "label", "version", "install_root", "display", "save_policy"):
            if value.get(opt_key) is None:
                value.pop(opt_key, None)
        return value

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> ConnectionSpec:
        data = dict(value)
        data["command"] = tuple(data.get("command", ()))
        data["ssh_options"] = tuple(data.get("ssh_options", ()))
        data["env"] = dict(data.get("env") or {})
        allowed = {
            "connection_id",
            "eda",
            "kind",
            "command",
            "env",
            "host",
            "ssh_options",
            "timeout_seconds",
            "node_id",
            "label",
            "version",
            "install_root",
            "display",
            "save_policy",
        }
        filtered = {k: v for k, v in data.items() if k in allowed}
        return cls(**filtered)

    def open(self) -> Transport:
        if self.kind == "local":
            return PersistentStdioTransport(
                self.command,
                env=self.env,
                timeout_seconds=self.timeout_seconds,
            )
        return SSHStdioTransport(
            str(self.host),
            self.command,
            env=self.env,
            ssh_options=self.ssh_options,
            timeout_seconds=self.timeout_seconds,
        )

    def open_dual_lane(self) -> DualLaneTransport:
        return DualLaneTransport(self.open)


class ConnectionRegistry:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else default_connections_path()

    def list(self) -> list[ConnectionSpec]:
        if not self.path.is_file():
            return []
        data = json.loads(self.path.read_text(encoding="utf-8"))
        if data.get("schema_version") not in {1, 2} or not isinstance(
            data.get("connections"), list
        ):
            raise ValueError(f"unsupported connection registry: {self.path}")
        return sorted(
            (ConnectionSpec.from_dict(item) for item in data["connections"]),
            key=lambda item: item.connection_id,
        )

    def get(self, connection_id: str) -> ConnectionSpec | None:
        return next((item for item in self.list() if item.connection_id == connection_id), None)

    def upsert(self, spec: ConnectionSpec) -> ConnectionSpec:
        values = {item.connection_id: item for item in self.list()}
        values[spec.connection_id] = spec
        self._write(list(values.values()))
        return spec

    def set_save_policy(self, connection_id: str, value: str | None) -> ConnectionSpec:
        spec = self.resolve(connection_id=connection_id)
        return self.upsert(replace(spec, save_policy=value))

    def remove(self, connection_id: str) -> bool:
        values = {item.connection_id: item for item in self.list()}
        removed = values.pop(connection_id, None) is not None
        if removed:
            self._write(list(values.values()))
        return removed

    def resolve(
        self,
        *,
        connection_id: str | None = None,
        eda: str | None = None,
    ) -> ConnectionSpec:
        values = self.list()
        req_eda = normalize_eda_name(eda)
        if connection_id:
            match = next((item for item in values if item.connection_id == connection_id), None)
            if not match:
                raise ValueError(f"unknown EDA connection: {connection_id}")
            if req_eda and normalize_eda_name(match.eda) != req_eda:
                raise ValueError(f"connection {connection_id} does not target {eda}")
            return match
        matches = [
            item
            for item in values
            if not req_eda or normalize_eda_name(item.eda) == req_eda or item.eda == eda
        ]
        if len(matches) != 1:
            target = eda or "requested EDA"
            raise ValueError(
                f"{target} resolves to {len(matches)} connections; "
                "pass an eda://c/<id> ref or explicit connection_id"
            )
        return matches[0]

    def _write(self, values: list[ConnectionSpec]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema_version": 2,
            "connections": [
                item.to_dict() for item in sorted(values, key=lambda x: x.connection_id)
            ],
        }
        handle, temporary = tempfile.mkstemp(
            prefix="connections-", suffix=".json", dir=self.path.parent
        )
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                json.dump(payload, stream, indent=2, sort_keys=True)
                stream.write("\n")
            os.replace(temporary, self.path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
