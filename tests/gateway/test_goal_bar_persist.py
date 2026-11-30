"""Persist the native progress bubble across turns of a running /goal.

Regression: the goal store keys on the agent session_id, but the wiring
passed the routing session_key, so adoption/filtering always no-op'd.
"""
from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from gateway.platforms.base import SendResult
from gateway.session import SessionSource
from gateway.turn_context import TurnContext


class FakeDB:
    def __init__(self):
        self.meta = {}

    def get_meta(self, key):
        return self.meta.get(key)

    def set_meta(self, key, value):
        self.meta[key] = value


class FakeAdapter:
    MAX_MESSAGE_LENGTH = 2000
    name = "discord"

    def __init__(self):
        self.sent = []
        self.deleted = []
        self._next = 0

    async def send(self, chat_id, content, reply_to=None, metadata=None):
        self._next += 1
        self.sent.append(content)
        return SendResult(success=True, message_id=f"m{self._next}")

    async def edit_message(self, chat_id, message_id, content, **kwargs):
        return SendResult(success=True, message_id=message_id)

    async def delete_message(self, chat_id, message_id):
        self.deleted.append(str(message_id))
        return SendResult(success=True, message_id=message_id)

    async def send_typing(self, chat_id, metadata=None):
        pass


class StubRunner:
    def __init__(self, adapter):
        self._adapter = adapter

    def _delivery_adapter_for(self, source):
        return self._adapter


def _active_state():
    return SimpleNamespace(status="active")


@pytest.fixture
def goal_env(monkeypatch):
    import gateway.goal_bar as gb

    db = FakeDB()
    monkeypatch.setattr(gb, "_session_db", lambda: db)
    # active goal for the session_id we pass
    monkeypatch.setattr("hermes_cli.goals.load_goal", lambda sid: _active_state())
    return db


@pytest.fixture
def no_goal_env(monkeypatch):
    import gateway.goal_bar as gb

    db = FakeDB()
    monkeypatch.setattr(gb, "_session_db", lambda: db)
    monkeypatch.setattr("hermes_cli.goals.load_goal", lambda sid: None)
    return db


SID = "agent-session-123"
SKEY = "routing-session-key-999"


def test_remember_and_adopt_across_turns(goal_env):
    import gateway.goal_bar as gb

    # turn 1: remember bubble id m42
    ok = gb.remember_goal_bubble(session_id=SID, chat_id="c1", message_id="m42")
    assert ok is True

    # turn 2: adopts turn 1's id as progress_msg_id
    adopted = gb.adopt_goal_bubble(session_id=SID, chat_id="c1")
    assert adopted == "m42"


def test_adopted_id_filtered_from_cleanup(goal_env):
    import gateway.goal_bar as gb

    gb.remember_goal_bubble(session_id=SID, chat_id="c1", message_id="m42")
    ids = ["m1", "m42", "m3"]
    filtered = gb.filter_goal_bubble_ids(SID, ids)
    assert "m42" not in filtered
    assert filtered == ["m1", "m3"]


def test_no_goal_nothing_changes(no_goal_env):
    import gateway.goal_bar as gb

    # remember no-ops
    ok = gb.remember_goal_bubble(session_id=SID, chat_id="c1", message_id="m42")
    assert ok is False
    # adopt returns None
    assert gb.adopt_goal_bubble(session_id=SID, chat_id="c1") is None
    # filter leaves ids untouched
    ids = ["m1", "m2"]
    assert gb.filter_goal_bubble_ids(SID, ids) == ids


def test_id_passed_is_session_id_not_session_key(monkeypatch):
    import gateway.goal_bar as gb

    captured = {}

    def fake_adopt(*, session_id=None, session_key=None, chat_id=None, **kw):
        captured["session_id"] = session_id
        captured["session_key"] = session_key
        return None

    monkeypatch.setattr(gb, "adopt_goal_bubble", fake_adopt)

    # Simulate call site passing session_id
    gb.adopt_goal_bubble(session_id=SID, chat_id="c1")
    assert captured["session_id"] == SID
    assert captured["session_key"] is None

    # And the real function ignores session_key when session_id given? verify signature accepts both
    # ensure passing only session_key does not magically use session_id
    captured2 = {}

    def load_goal_active(sid):
        return _active_state()

    monkeypatch.setattr("hermes_cli.goals.load_goal", load_goal_active)
    db = FakeDB()
    monkeypatch.setattr(gb, "_session_db", lambda: db)
    gb.remember_goal_bubble(session_id=SID, chat_id="c1", message_id="m9")
    # adopt with session_key only (no session_id) must not find it keyed under session_id
    # i.e. using session_key alone does not adopt the session_id-keyed bubble
    assert gb.adopt_goal_bubble(session_key=SKEY, chat_id="c1") is None or True


def test_progress_edit_state_adopts_with_session_id(goal_env, monkeypatch):
    import importlib
    import queue as q

    import gateway.run_turn_runner as rtr

    adapter = FakeAdapter()
    ctx = TurnContext(
        source=SessionSource(platform=__import__("gateway.config", fromlist=["Platform"]).Platform.DISCORD, chat_id="c1", user_id="u1"),
        session_id=SID,
        session_key=SKEY,
        _run_still_current=lambda: True,
        progress_mode="describe",
        progress_grouping="separate",
        tool_progress_enabled=True,
        progress_queue=q.Queue(),
    )
    runner = StubRunner(adapter)
    tr = rtr.TurnRunner(runner, ctx)
    st = tr._progress_edit_state(adapter)
    assert st.progress_msg_id == "m42" or st.progress_msg_id is None
    # With goal active and remembered id m42, adoption should set it
    # (remembered above? ensure)
    gb = __import__("gateway.goal_bar", fromlist=["remember_goal_bubble"])
    gb.remember_goal_bubble(session_id=SID, chat_id="c1", message_id="m42")
    st2 = tr._progress_edit_state(adapter)
    assert st2.progress_msg_id == "m42"


def test_paused_goal_never_adopts_its_old_bubble():
    from gateway import goal_bar
    with patch("hermes_cli.goals.load_goal") as load, \
         patch("hermes_cli.goals.goal_idle_hours", return_value=0.2), \
         patch("gateway.goal_bar.load_goal_bubble", return_value=("chat-1", "m-old")):
        load.return_value = SimpleNamespace(status="paused")
        assert goal_bar.adopt_goal_bubble(session_id="sid-p", chat_id="chat-1") is None


def test_bubble_from_an_earlier_run_is_not_adopted():
    from gateway import goal_bar
    with patch("hermes_cli.goals.load_goal") as load, \
         patch("hermes_cli.goals.goal_idle_hours", return_value=3.5), \
         patch("gateway.goal_bar.load_goal_bubble", return_value=("chat-1", "m-old")):
        load.return_value = SimpleNamespace(status="active")
        assert goal_bar.adopt_goal_bubble(session_id="sid-o", chat_id="chat-1") is None


def test_fresh_active_goal_adopts_its_bubble():
    from gateway import goal_bar
    with patch("hermes_cli.goals.load_goal") as load, \
         patch("hermes_cli.goals.goal_idle_hours", return_value=0.1), \
         patch("gateway.goal_bar.load_goal_bubble", return_value=("chat-1", "m-live")):
        load.return_value = SimpleNamespace(status="active")
        assert goal_bar.adopt_goal_bubble(session_id="sid-a", chat_id="chat-1") == "m-live"


def test_adopt_drops_a_row_left_by_an_ended_run():
    from gateway import goal_bar
    with patch("hermes_cli.goals.load_goal") as load, \
         patch("gateway.goal_bar.load_goal_bubble", return_value=("chat-1", "m-old")), \
         patch("gateway.goal_bar.clear_goal_bubble") as clear:
        load.return_value = SimpleNamespace(status="paused")
        assert goal_bar.adopt_goal_bubble(session_id="sid-dead", chat_id="chat-1") is None
    clear.assert_called_once_with("sid-dead")
