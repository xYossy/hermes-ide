from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

from gateway.platforms.base import BasePlatformAdapter


def _self(peek=None):
    self = SimpleNamespace(name="test-adapter")
    self._session_store = SimpleNamespace(peek_session_id=peek) if peek else None
    return self


def _event(internal):
    return SimpleNamespace(source=SimpleNamespace(internal=internal))


def test_held_when_bar_and_internal():
    pushed = []
    self = _self(peek=lambda key: "sid-1")
    with patch("gateway.goal_bar.goal_bubble_message_id", return_value="b1"), \
         patch("hermes_cli.progress_bridge.push_progress",
               side_effect=lambda text, **kw: pushed.append(text) or True):
        out = BasePlatformAdapter._maybe_hold_goal_final(
            self, _event(True), "sk", "Antwort\nzweite Zeile")
    assert out is None
    assert pushed == ["◆ Antwort zweite Zeile"]


def test_no_bar_sends_normally():
    self = _self(peek=lambda key: "sid-1")
    with patch("gateway.goal_bar.goal_bubble_message_id", return_value=None), \
         patch("hermes_cli.progress_bridge.push_progress") as pp:
        out = BasePlatformAdapter._maybe_hold_goal_final(self, _event(True), "sk", "Antwort")
    assert out == "Antwort"
    assert pp.call_count == 0


def test_headline_turn_not_held():
    self = _self(peek=lambda key: "sid-1")
    with patch("gateway.goal_bar.goal_bubble_message_id", return_value="b1"), \
         patch("hermes_cli.progress_bridge.push_progress") as pp:
        out = BasePlatformAdapter._maybe_hold_goal_final(self, _event(False), "sk", "Antwort")
    assert out == "Antwort"
    assert pp.call_count == 0


def test_without_store_not_held():
    self = _self(peek=None)
    with patch("gateway.goal_bar.goal_bubble_message_id", return_value="b1"), \
         patch("hermes_cli.progress_bridge.push_progress") as pp:
        out = BasePlatformAdapter._maybe_hold_goal_final(self, _event(True), "sk", "Antwort")
    assert out == "Antwort"
    assert pp.call_count == 0


def test_held_text_is_saved_for_the_final_answer():
    saved = []
    self = _self(peek=lambda key: "sid-1")
    with patch("gateway.goal_bar.goal_bubble_message_id", return_value="b1"), \
         patch("gateway.goal_bar.save_held_final",
               side_effect=lambda sid, text: saved.append((sid, text)) or True), \
         patch("hermes_cli.progress_bridge.push_progress", return_value=True):
        out = BasePlatformAdapter._maybe_hold_goal_final(self, _event(True), "sk", "Ganze Antwort")
    assert out is None
    assert saved == [("sid-1", "Ganze Antwort")]
