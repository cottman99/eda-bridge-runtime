"""Guardrail verifying zero private identifiers or hardcoded developer paths in runtime files."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Assemble forbidden tokens dynamically so this guardrail itself never embeds private strings.
FORBIDDEN_PATTERNS: tuple[str, ...] = (
    "pf" + "li",
    "100." + "65.",
    "ADS_" + "code/",
    "ADS_" + "code\\",
    "Ansys" + "EM/",
    "Ansys" + "EM\\",
    "Diff_" + "Via",
    "diffVia" + "Nominal",
    "MMIC_" + "LNA",
    "LNA_" + "Spar",
    "VGA_" + "7SW",
    "GF_" + "7SW",
    "ws_tx_" + "verify",
    "pf-eda-" + "server",
    "sy" + "269",
    "d728" + "7331",
    "DieC_" + "QFN",
)

SCAN_DIRS: tuple[Path, ...] = (
    ROOT / "src" / "eda_bridge_runtime",
    ROOT / "plugins" / "eda-bridge-runtime",
    ROOT / "docs" / "schemas",
    ROOT / "tests",
)

TEXT_SUFFIXES = {".py", ".json", ".md", ".yml", ".yaml", ".toml", ".txt"}


def test_no_private_identifiers_or_dev_paths_in_owned_surfaces() -> None:
    violations: list[str] = []
    for base in SCAN_DIRS:
        if not base.exists():
            continue
        for path in sorted(base.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES:
                continue
            if "__pycache__" in path.parts:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for needle in FORBIDDEN_PATTERNS:
                if needle in text:
                    violations.append(f"{path.relative_to(ROOT)} contains forbidden token")
    assert not violations, "Privacy/dev-path violations found:\n" + "\n".join(violations)
