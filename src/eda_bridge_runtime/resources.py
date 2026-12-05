"""Runtime home directory and vendor-neutral canonical resource keys."""

from __future__ import annotations

import os
from pathlib import Path

from .protocol import RequestEnvelope

_PATH_FIELDS = (
    "workspace_or_project",
    "workspace",
    "workspace_path",
    "project",
    "source",
    "output",
    "source_project",
    "output_project",
    "source_workspace",
    "output_workspace",
)


def runtime_home() -> Path:
    return Path(os.environ.get("EDA_RUNTIME_HOME", Path.home() / ".eda-bridge-runtime"))


def resource_keys(request: RequestEnvelope) -> tuple[str, ...]:
    """Derive canonical vendor-neutral path lease keys from a Protocol v2 request."""
    eda = str(request.target.get("eda") or request.target.get("bridge") or "unknown")
    plan = request.payload.get("plan")
    plan = plan if isinstance(plan, dict) else {}
    scope = plan.get("scope") if isinstance(plan.get("scope"), dict) else {}
    paths: set[str] = set()
    sources = (request.target, request.payload, plan)
    for source in sources:
        if not isinstance(source, dict):
            continue
        for field_name in _PATH_FIELDS:
            value = source.get(field_name)
            if isinstance(value, str) and value.strip():
                paths.add(value.strip())
    for field_name in ("read_paths", "write_paths"):
        items = scope.get(field_name, [])
        if isinstance(items, list):
            paths.update(item.strip() for item in items if isinstance(item, str) and item.strip())
    if paths:
        canonical = {
            f"{eda}:path:{os.path.normcase(str(Path(value).expanduser().resolve()))}"
            for value in paths
        }
        return tuple(sorted(canonical))
    return (f"{eda}:unresolved-target",)
