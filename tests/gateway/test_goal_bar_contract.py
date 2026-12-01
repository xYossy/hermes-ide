"""Shared-contract parity for the goal bar hold/notice plan.

``internal/goalbar`` (Go twin) is the canonical statement of the contract;
``gateway.goal_bar`` mirrors it. This test reads the shared table from both
sides so the twins cannot drift.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from gateway import goal_bar

_TABLE = (
    Path(__file__).resolve().parents[2]
    / "internal"
    / "goalbar"
    / "testdata"
    / "goal_turn_cases.json"
)


def _load_table():
    return json.loads(_TABLE.read_text(encoding="utf-8"))


def test_constants_match_contract():
    contract = _load_table()["contract"]
    assert goal_bar.HELD_LINE_PREFIX == contract["held_line_prefix"]
    assert goal_bar.HELD_LINE_LIMIT == contract["held_line_limit"]
    assert goal_bar.NOTICE_LIMIT == contract["notice_limit"]


@pytest.mark.parametrize("case", _load_table()["turn_cases"], ids=lambda c: c["name"])
def test_plan_turn_matches_shared_table(case):
    got = goal_bar.plan_turn(
        goal_active=case["in"]["goal_active"],
        suppressible=case["in"]["suppressible"],
        has_bar=case["in"]["has_bar"],
        response=case["in"]["response"],
    )
    assert got["hold"] == case["out"]["hold"]
    assert got["birth"] == case["out"]["birth"]
    assert got["line"] == case["out"]["line"]


@pytest.mark.parametrize("case", _load_table()["notice_cases"], ids=lambda c: c["name"])
def test_plan_notice_matches_shared_table(case):
    got = goal_bar.plan_notice(
        has_bar=case["in"]["has_bar"],
        notice=case["in"]["notice"],
    )
    assert got["birth"] == case["out"]["birth"]
    assert got["line"] == case["out"]["line"]