from __future__ import annotations

import pytest

from eda_bridge_runtime.consent import approval_required, persisting_reason


@pytest.mark.parametrize(
    "code",
    [
        "dbSave(cv)",
        "(dbSave cv)",
        "(progn\n  (  dbSave\n    cv))",
        "(maeSaveSetup ?session s)",
        "maeSaveSetup(?session s)",
        "oProject.Save()",
        "app.save_project()",
        "design.save()",
        "oDesign.Analyze('Setup1')",
        "hfss.analyze_setup('Setup1')",
    ],
)
def test_live_code_that_saves_needs_approval(code: str) -> None:
    refusal = approval_required("live", code)
    assert refusal is not None
    assert refusal["status"] == "needs_approval"
    assert "save_approved=true" in refusal["error"]["message"]


def test_live_patch_identifies_the_prefix_skill_save() -> None:
    assert persisting_reason("live_patch", "( \n dbSave cv)") == "the live code calls dbSave()"


@pytest.mark.parametrize(
    "code",
    [
        "result = {'ok': True}",
        "inst.params['C'] = '1.1 pF'",
        "dbSaveAs = None  # a name, not a call",
        "(dbSaved cv)",
        "saved = design.is_saved()",
    ],
)
def test_ordinary_live_edits_run_without_asking(code: str) -> None:
    assert approval_required("live", code) is None


def test_background_always_asks_and_copy_solve_never_does() -> None:
    assert persisting_reason("background", "result = 1") is not None
    assert persisting_reason("copy_solve", "oProject.Save()") is None
