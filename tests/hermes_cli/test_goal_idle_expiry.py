"""A goal that sat untouched for a day must not re-animate on the next message."""

import time
from unittest.mock import patch

from hermes_cli.goals import GOAL_IDLE_EXPIRY_HOURS, GoalManager, GoalState, goal_idle_hours


def _manager(state):
    mgr = GoalManager(session_id="idle-expiry-sid")
    mgr._state = state
    saved = []
    mgr._save = lambda: saved.append(state.status) or state
    return mgr, saved


def _state(hours_idle, *, turns=2, last_turn_at=None):
    now = time.time()
    return GoalState(
        goal="alte Arbeit von gestern",
        status="active",
        turns_used=turns,
        max_turns=50,
        created_at=now - hours_idle * 3600,
        last_turn_at=last_turn_at if last_turn_at is not None else now - hours_idle * 3600,
    )


def test_stale_goal_pauses_without_judging():
    state = _state(30)
    mgr, saved = _manager(state)
    with patch("hermes_cli.goals.judge_goal") as judge:
        decision = mgr.evaluate_after_turn("voellig anderes Thema")
    assert judge.call_count == 0, "a stale goal must not spend a judge call"
    assert decision["status"] == "paused"
    assert decision["should_continue"] is False
    assert "30h" in decision["reason"]
    assert state.status == "paused"
    assert state.paused_reason == "idle for 30h"
    assert saved == ["paused"], "the pause must be persisted"


def test_fresh_goal_is_still_judged():
    state = _state(2)
    mgr, _saved = _manager(state)
    with patch(
        "hermes_cli.goals.judge_goal",
        return_value=("continue", "not done yet", False, None, False),
    ) as judge:
        decision = mgr.evaluate_after_turn("weiter")
    assert judge.call_count == 1
    assert decision["status"] == "active"
    assert state.status == "active"


def test_never_evaluated_goal_ages_from_creation():
    state = _state(40, turns=0, last_turn_at=0.0)
    assert round(goal_idle_hours(state)) == 40
    mgr, _saved = _manager(state)
    with patch("hermes_cli.goals.judge_goal") as judge:
        decision = mgr.evaluate_after_turn("neue Frage")
    assert judge.call_count == 0
    assert decision["status"] == "paused"


def test_expiry_window_is_a_day():
    assert GOAL_IDLE_EXPIRY_HOURS == 24
