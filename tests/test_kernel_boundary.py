"""Strict AST boundary checks for the ADS vendored subset and Remote Worker Kernel subset."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

from eda_bridge_runtime import kernel

PKG_DIR = Path(__file__).resolve().parents[1] / "src" / "eda_bridge_runtime"
STDLIB_NAMES = set(sys.stdlib_module_names) | {"__future__", "msvcrt", "fcntl"}


def _imported_modules(path: Path) -> tuple[set[str], set[str]]:
    """Return (top_level_external_imports, relative_local_imports) for a Python file."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    external: set[str] = set()
    relative: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                external.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.level > 0:
                if node.module:
                    relative.add(node.module.split(".")[0])
            elif node.module:
                external.add(node.module.split(".")[0])
    return external, relative


def test_ads_vendored_5_files_are_strictly_self_contained_stdlib_only() -> None:
    vendored_stems = {Path(name).stem for name in kernel.KERNEL_VENDORED_FILES}
    assert vendored_stems == {
        "admission",
        "errors",
        "lease",
        "native_program",
        "python_execution",
    }
    for filename in kernel.KERNEL_VENDORED_FILES:
        path = PKG_DIR / filename
        assert path.is_file(), f"missing vendored file: {filename}"
        external, relative = _imported_modules(path)
        bad_external = external - STDLIB_NAMES
        bad_relative = relative - vendored_stems
        assert not bad_external, f"{filename} imports non-stdlib modules: {bad_external}"
        assert not bad_relative, f"{filename} imports non-vendored local modules: {bad_relative}"


def test_remote_worker_kernel_subset_never_imports_control_plane_modules() -> None:
    kernel_stems = {Path(name).stem for name in kernel.KERNEL_MODULES}
    assert len(kernel.KERNEL_MODULES) == 25
    for filename in kernel.KERNEL_MODULES:
        path = PKG_DIR / filename
        assert path.is_file(), f"missing kernel module: {filename}"
        external, relative = _imported_modules(path)
        bad_external = external - STDLIB_NAMES
        bad_relative = relative - kernel_stems
        assert not bad_external, f"{filename} imports non-stdlib modules: {bad_external}"
        assert not bad_relative, f"{filename} imports control-plane modules: {bad_relative}"


def test_kernel_module_exports_contract_surface() -> None:
    expected_symbols = (
        "assert_admission",
        "ExecutionError",
        "error_facts",
        "Lease",
        "LeaseTicket",
        "LeaseStore",
        "validate_native_program",
        "NATIVE_PROGRAM_SCHEMA",
        "execute_python",
        "BoundedTextIO",
        "pid_is_alive",
        "JobStore",
        "Runtime",
        "DurableService",
        "ExecutionLedger",
        "DualLaneTransport",
        "serve_json_lines",
        "RequestEnvelope",
        "ResponseEnvelope",
        "FAST_OPS",
    )
    for sym in expected_symbols:
        assert hasattr(kernel, sym), f"kernel.py missing export: {sym}"
