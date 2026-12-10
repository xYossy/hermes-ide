"""Contract test tying the plan-exec-split skill to the code it documents.

The skill teaches the model to run ``hermes exec`` and to resume from the
per-workdir session file. Three artifacts have to agree for that to stay true:
the skill prose, the argparse wrapper (default profile ``exec`` plus the
``exec`` subcommand wiring in ``main.py``), and the Go helper that owns the
session path. Any one of them can be renamed or relocated on its own, and the
skill would then teach a command or a path that no longer exists. These tests
fail loudly when that drift happens.
"""

import re
from pathlib import Path


_ROOT = Path(__file__).resolve().parents[2]
_SKILL = _ROOT / "skills" / "devops" / "plan-exec-split" / "SKILL.md"
_CLI = _ROOT / "hermes_cli" / "exec_cmd.py"
_GO = _ROOT / "internal" / "execturn" / "execturn.go"
_MAIN = _ROOT / "hermes_cli" / "main.py"

_REQUIRED_SECTIONS = [
    "# Plan-Exec Split Skill",
    "## When to Use",
    "## Prerequisites",
    "## How to Run",
    "## Quick Reference",
    "## Procedure",
    "## Pitfalls",
    "## Verification",
]


def _skill_text() -> str:
    return _SKILL.read_text(encoding="utf-8")


def test_description_fits_listing_budget():
    match = re.search(r"^description: (.*)$", _skill_text(), re.MULTILINE)
    assert match is not None, "SKILL.md frontmatter has no description line"
    description = match.group(1).strip().strip('"').strip("'")
    assert description.endswith("."), description
    assert len(description) <= 60, len(description)


def test_sections_are_present_in_order():
    text = _skill_text()
    positions = [text.index(section) for section in _REQUIRED_SECTIONS]
    assert positions == sorted(positions), positions


def test_skill_names_the_real_command():
    text = _skill_text()
    assert "hermes exec" in text
    assert "`exec`" in text


def test_default_profile_matches_the_cli():
    cli_text = _CLI.read_text(encoding="utf-8")
    main_text = _MAIN.read_text(encoding="utf-8")
    assert 'default="exec"' in cli_text
    assert "exec_cmd" in main_text
    assert '"exec"' in main_text


def test_session_path_matches_the_go_helper():
    go_text = _GO.read_text(encoding="utf-8")
    assert 'SessionRelPath = ".hermes/exec-session"' in go_text
    assert ".hermes/exec-session" in _skill_text()


def test_skill_points_at_the_run_ledger():
    assert "exec-turns.jsonl" in _skill_text()


def test_summary_marks_the_lane():
    cli_text = _CLI.read_text(encoding="utf-8")
    assert "🟢 free-lane" in cli_text
    assert "💸 paid" in cli_text
