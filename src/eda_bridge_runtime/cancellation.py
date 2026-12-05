"""Cooperative cancellation and progress telemetry shared by durable workers."""

from __future__ import annotations

import contextlib
from collections.abc import Callable
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from .errors import ExecutionError

_requested = ContextVar("eda_cancel_requested", default=None)
_progress_sink: ContextVar[Callable[[dict[str, Any]], None] | None] = ContextVar(
    "eda_progress_sink", default=None
)


@contextmanager
def cancellation_scope(check):
    token = _requested.set(check)
    try:
        yield
    finally:
        _requested.reset(token)


def check_cancellation():
    check = _requested.get()
    if check is not None and check():
        raise ExecutionError(
            "cancellation_requested",
            "Cancellation requested; verify the target before another write",
            phase="execution",
            uncertain=True,
        )


@contextmanager
def progress_scope(callback: Callable[[dict[str, Any]], None] | None):
    """Bind a callback that receives structured progress dicts during execution."""
    token = _progress_sink.set(callback)
    try:
        yield
    finally:
        _progress_sink.reset(token)


def emit_progress(progress: dict[str, Any]) -> None:
    """Publish progress through the active worker scope without risking job failure."""
    sink = _progress_sink.get()
    if sink is None or not isinstance(progress, dict):
        return
    with contextlib.suppress(Exception):
        sink(dict(progress))
