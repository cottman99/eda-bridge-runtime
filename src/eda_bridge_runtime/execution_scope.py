"""Propagate worker admission through nested vendor lifecycle calls."""

from contextlib import contextmanager
from contextvars import ContextVar

_current = ContextVar("eda_execution_admission", default=None)


def current_execution():
    return _current.get()


@contextmanager
def execution_scope(admission, purpose):
    payload = (
        {"admission": admission, "purpose": purpose}
        if isinstance(admission, dict) and admission.get("leases")
        else None
    )
    token = _current.set(payload)
    try:
        yield
    finally:
        _current.reset(token)
