from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_public_chart_data_and_bilingual_readmes_stay_aligned() -> None:
    english = (ROOT / "README.md").read_text(encoding="utf-8")
    chinese = (ROOT / "README.zh-CN.md").read_text(encoding="utf-8")

    for relative_path in (
        "docs/assets/readme/v05-dsh-inline-chips.png",
        "docs/assets/readme/v05-codex-paste-cards.png",
        "docs/assets/readme/v05-codex-at-picker.png",
        "docs/assets/readme/v05-dsh-at-picker.png",
    ):
        assert (ROOT / relative_path).is_file()
        assert relative_path in english
        assert relative_path in chinese

    for retired in ("Patch-local rollback", "Official ADS MCP", "ACTIVE JOBS & PATCHES"):
        assert retired not in english
        assert retired not in chinese


def test_public_chart_generator_is_tracked_and_source_backed() -> None:
    generator = ROOT / "scripts" / "render_public_readme_charts.py"
    data_path = ROOT / "evals" / "public-readme-data-v1.json"
    assert generator.is_file()
    assert data_path.is_file()
    assert "public-readme-data-v1.json" in generator.read_text(encoding="utf-8")
