"""Ask the person before an agent action writes their open workspace to disk.

One gate covers every bridge. An ``eda.run`` step needs ``save_approved=True`` when it
will persist the person's own files:

* ``mode="background"`` solves in place, and native solvers save or rewrite the open
  project as they run (ADS netlisting, AEDT ``Analyze``, in-place Spectre/OCEAN).
* ``mode="live"`` code that calls a save entry point (``dbSave``, ``.Save()``,
  ``.save_project()``, AEDT ``Analyze`` and similar).

``copy_solve`` only writes a managed sandbox and never needs approval. The code check is
a safety net for honest agents, not a sandbox: it looks for common save verbs, and the
bridges still never save on their own.
"""

from __future__ import annotations

import re

# Vendor-neutral save/solve-in-place verbs. Kept short on purpose: it names the call
# shapes official EDA APIs use for "write the open design to disk".
_SKILL_SAVE = r"(?:dbSave|maeSaveSetup|axlSaveSetup)"
_PERSISTING_CALL = re.compile(
    rf"\b{_SKILL_SAVE}\s*\("
    rf"|\(\s*{_SKILL_SAVE}(?=[\s;)])"
    r"|\.(?:save|save_as|save_project|save_design|Save|SaveAs|SaveProject)\s*\("
    r"|\.(?:Analyze|AnalyzeAll|analyze|analyze_setup|analyze_all|solve_in_batch)\s*\("
)

APPROVAL_CODE = "save_approval_required"


def persisting_reason(mode: str, code: str) -> str | None:
    """Return why this step writes the person's workspace, or ``None`` if it does not."""
    if mode == "background":
        return "an in-place background solve lets the EDA tool save the open project"
    if mode in {"live", "live_patch"}:
        match = _PERSISTING_CALL.search(code or "")
        if match:
            name = match.group(0).strip(" .(\t\n\r\v\f")
            return f"the live code calls {name}()"
    return None


def approval_required(mode: str, code: str) -> dict | None:
    """Build the structured refusal returned instead of running an unapproved save."""
    reason = persisting_reason(mode, code)
    if reason is None:
        return None
    return {
        "ok": False,
        "status": "needs_approval",
        "mode": mode,
        "error": {
            "code": APPROVAL_CODE,
            "message": (
                f"Not run: {reason}, which writes the person's files on disk. "
                "Tell them what will be saved and ask first. If they agree, call eda.run "
                "again with save_approved=true. To leave their files untouched, offer "
                "mode='copy_solve' instead."
            ),
            "reason": reason,
        },
    }
