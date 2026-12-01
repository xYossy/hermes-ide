from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from gateway.platforms.base import BasePlatformAdapter


def _self(peek=None):
    self = SimpleNamespace(name="test-adapter")
    self._session_store = SimpleNamespace(peek_session_id=peek) if peek else None
    self.send = AsyncMock(return_value=SimpleNamespace(success=True, message_id="m-born"))
    return self


def _event(internal):
    return SimpleNamespace(internal=internal, source=SimpleNamespace(chat_id="c1", internal=None))


@pytest.mark.asyncio
async def test_held_and_pushed_when_bar_exists():
    pushed = []
    self = _self(peek=lambda key: "sid-1")
    with patch("gateway.goal_bar.goal_running", return_value=True), \
         patch("gateway.goal_bar.goal_bubble_message_id", return_value="b1"), \
         patch("gateway.goal_bar.save_held_final") as save, \
         patch("hermes_cli.progress_bridge.has_queue", return_value=True), patch("hermes_cli.progress_bridge.push_progress",
               side_effect=lambda text, **kw: pushed.append(text) or True):
        out = await BasePlatformAdapter._maybe_hold_goal_final(
            self, _event(True), "sk", "Antwort\nzweite Zeile")
    assert out is None
    assert pushed == ["◆ Antwort zweite Zeile"]
    save.assert_called_once()


@pytest.mark.asyncio
async def test_held_and_bar_born_when_none_exists():
    self = _self(peek=lambda key: "sid-1")
    sent = []
    self.send = AsyncMock(side_effect=lambda chat_id, content, metadata=None: (sent.append((chat_id, content, metadata)) or SimpleNamespace(success=True, message_id="m-born")))
    with patch("gateway.goal_bar.goal_running", return_value=True), \
         patch("gateway.goal_bar.goal_bubble_message_id", return_value=None), \
         patch("gateway.goal_bar.save_held_final") as save, \
         patch("gateway.goal_bar.remember_goal_bubble") as remember:
        out = await BasePlatformAdapter._maybe_hold_goal_final(
            self, _event(True), "sk", "Antwort")
    assert out is None
    assert sent and sent[0][1] == "◆ Antwort"
    remember.assert_called_once()


@pytest.mark.asyncio
async def test_birth_failure_delivers_answer():
    self = _self(peek=lambda key: "sid-1")
    self.send = AsyncMock(side_effect=RuntimeError("boom"))
    with patch("gateway.goal_bar.goal_running", return_value=True), \
         patch("gateway.goal_bar.goal_bubble_message_id", return_value=None), \
         patch("gateway.goal_bar.save_held_final"), \
         patch("gateway.goal_bar.clear_held_final") as clear:
        out = await BasePlatformAdapter._maybe_hold_goal_final(
            self, _event(True), "sk", "Antwort")
    assert out == "Antwort"
    clear.assert_called()


@pytest.mark.asyncio
async def test_steered_human_turn_held_into_bar():
    pushed = []
    self = _self(peek=lambda key: "sid-1")
    with patch("gateway.goal_bar.goal_running", return_value=True), \
         patch("gateway.goal_bar.goal_bubble_message_id", return_value="b1"), \
         patch("gateway.goal_bar.save_held_final") as save, \
         patch("hermes_cli.progress_bridge.has_queue", return_value=True), patch("hermes_cli.progress_bridge.push_progress",
               side_effect=lambda text, **kw: pushed.append(text) or True):
        out = await BasePlatformAdapter._maybe_hold_goal_final(
            self, _event(False), "sk", "Antwort")
    assert out is None
    assert pushed == ["◆ Antwort"]
    save.assert_called_once()


@pytest.mark.asyncio
async def test_no_goal_untouched():
    self = _self(peek=lambda key: "sid-1")
    with patch("gateway.goal_bar.goal_running", return_value=False), \
         patch("gateway.goal_bar.goal_bubble_message_id", return_value="b1"), \
         patch("hermes_cli.progress_bridge.has_queue", return_value=True), patch("hermes_cli.progress_bridge.push_progress") as pp:
        out = await BasePlatformAdapter._maybe_hold_goal_final(
            self, _event(True), "sk", "Antwort")
    assert out == "Antwort"
    assert pp.call_count == 0


@pytest.mark.asyncio
async def test_no_live_queue_delivers_answer():
    self = _self(peek=lambda key: "sid-1")
    with patch("gateway.goal_bar.goal_running", return_value=True), \
         patch("gateway.goal_bar.goal_bubble_message_id", return_value="b1"), \
         patch("gateway.goal_bar.save_held_final") as save, \
         patch("gateway.goal_bar.clear_held_final") as clear, \
         patch("hermes_cli.progress_bridge.has_queue", return_value=False), \
         patch("hermes_cli.progress_bridge.push_progress") as pp:
        out = await BasePlatformAdapter._maybe_hold_goal_final(
            self, _event(True), "sk", "Antwort")
    assert out == "Antwort"
    assert pp.call_count == 0
    clear.assert_called()


@pytest.mark.asyncio
async def test_live_queue_still_held():
    pushed = []
    self = _self(peek=lambda key: "sid-1")
    with patch("gateway.goal_bar.goal_running", return_value=True), \
         patch("gateway.goal_bar.goal_bubble_message_id", return_value="b1"), \
         patch("gateway.goal_bar.save_held_final") as save, \
         patch("hermes_cli.progress_bridge.has_queue", return_value=True), \
         patch("hermes_cli.progress_bridge.push_progress",
               side_effect=lambda text, **kw: pushed.append(text) or True):
        out = await BasePlatformAdapter._maybe_hold_goal_final(
            self, _event(True), "sk", "Antwort")
    assert out is None
    assert pushed == ["◆ Antwort"]
    save.assert_called_once()


@pytest.mark.asyncio
async def test_push_failure_delivers_answer():
    self = _self(peek=lambda key: "sid-1")
    with patch("gateway.goal_bar.goal_running", return_value=True), \
         patch("gateway.goal_bar.goal_bubble_message_id", return_value="b1"), \
         patch("gateway.goal_bar.save_held_final"), \
         patch("gateway.goal_bar.clear_held_final") as clear, \
         patch("hermes_cli.progress_bridge.has_queue", return_value=True), \
         patch("hermes_cli.progress_bridge.push_progress", return_value=False):
        out = await BasePlatformAdapter._maybe_hold_goal_final(
            self, _event(True), "sk", "Antwort")
    assert out == "Antwort"
    clear.assert_called()


def test_unregister_bubble_removes_key():
    from hermes_cli import progress_bridge
    q = object()
    progress_bridge.register_progress_queue(queue=q, session_key="sk-x", session_id="sid-x")
    assert progress_bridge.has_queue(session_key="sk-x") is True
    progress_bridge.unregister_bubble(session_key="sk-x", session_id="sid-x")
    assert progress_bridge.has_queue(session_key="sk-x") is False
    assert progress_bridge.has_queue(session_id="sid-x") is False