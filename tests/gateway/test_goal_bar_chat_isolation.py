"""Chat isolation for the goal bar: no held line, bar, or withheld answer
may land in a chat that does not own the run."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from gateway.platforms.base import BasePlatformAdapter


def _adapter(peek):
    self = SimpleNamespace(name="test-adapter")
    self._session_store = SimpleNamespace(peek_session_id=peek)
    self.send = AsyncMock(return_value=SimpleNamespace(success=True, message_id="m-born"))
    return self


def _event(internal, chat_id):
    return SimpleNamespace(
        internal=internal,
        source=SimpleNamespace(chat_id=chat_id, internal=None),
    )


@pytest.mark.asyncio
async def test_held_line_stays_in_owning_session_bar():
    pushed = []
    adapter = _adapter(lambda key: "sid-A" if key == "sk-A" else "sid-B")
    with patch("gateway.goal_bar.goal_running", return_value=True), \
         patch("gateway.goal_bar.goal_bubble_message_id", return_value="bar-A"), \
         patch("gateway.goal_bar.save_held_final") as save, \
         patch("hermes_cli.progress_bridge.has_queue", return_value=True), patch("hermes_cli.progress_bridge.push_progress",
               side_effect=lambda text, **kw: pushed.append((text, kw.get("session_id"))) or True):
        out = await BasePlatformAdapter._maybe_hold_goal_final(
            adapter, _event(True, "chat-A"), "sk-A", "answer A")
    assert out is None
    assert pushed == [("◆ answer A", "sid-A")]
    save.assert_called_once_with("sid-A", "answer A", chat_id="chat-A")


@pytest.mark.asyncio
async def test_birth_message_goes_to_owning_chat_only():
    adapter = _adapter(lambda key: "sid-A")
    sent = []
    adapter.send = AsyncMock(side_effect=lambda chat_id, content, metadata=None:
                            (sent.append((chat_id, content)) or
                             SimpleNamespace(success=True, message_id="m-born")))
    with patch("gateway.goal_bar.goal_running", return_value=True), \
         patch("gateway.goal_bar.goal_bubble_message_id", return_value=None), \
         patch("gateway.goal_bar.save_held_final"), \
         patch("gateway.goal_bar.remember_goal_bubble"):
        out = await BasePlatformAdapter._maybe_hold_goal_final(
            adapter, _event(True, "chat-A"), "sk-A", "answer A")
    assert out is None
    assert sent == [("chat-A", "◆ answer A")]


@pytest.mark.asyncio
async def test_withheld_answer_released_only_to_owning_chat():
    from gateway.run import GatewayRunner

    runner = GatewayRunner.__new__(GatewayRunner)
    adapter = SimpleNamespace()
    sent = []

    async def send(chat_id, content, metadata=None):
        sent.append((chat_id, content, metadata))
        return SimpleNamespace(success=True)

    adapter.send = send
    runner._adapter_for_source = lambda source: adapter
    runner._thread_metadata_for_source = lambda source: {"thread_id": source.chat_id}

    held = {"sid-A": "held A", "sid-B": "held B"}

    def load(sid):
        return held.get(sid)

    cleared = []

    def clear(sid):
        cleared.append(sid)
        held.pop(sid, None)

    with patch("gateway.goal_bar.load_held_final", side_effect=load), \
         patch("gateway.goal_bar.clear_held_final", side_effect=clear):
        source_a = SimpleNamespace(chat_id="chat-A")
        source_b = SimpleNamespace(chat_id="chat-B")
        assert await runner._release_held_goal_answer(source_a, "sid-A") is True
        assert sent == [("chat-A", "held A", {"thread_id": "chat-A"})]
        # B is untouched.
        assert held.get("sid-B") == "held B"
        assert await runner._release_held_goal_answer(source_b, "sid-B") is True
        assert sent[-1] == ("chat-B", "held B", {"thread_id": "chat-B"})


@pytest.mark.asyncio
async def test_second_run_does_not_leak_held_answer():
    from gateway.run import GatewayRunner

    runner = GatewayRunner.__new__(GatewayRunner)
    adapter = SimpleNamespace()
    sent = []

    async def send(chat_id, content, metadata=None):
        sent.append((chat_id, content))
        return SimpleNamespace(success=True)

    adapter.send = send
    runner._adapter_for_source = lambda source: adapter
    runner._thread_metadata_for_source = lambda source: None

    held = {"sid-A": "held A"}

    def load(sid):
        return held.get(sid)

    def clear(sid):
        held.pop(sid, None)

    with patch("gateway.goal_bar.load_held_final", side_effect=load), \
         patch("gateway.goal_bar.clear_held_final", side_effect=clear):
        source_a = SimpleNamespace(chat_id="chat-A")
        # Nothing withheld for B.
        assert await runner._release_held_goal_answer(
            SimpleNamespace(chat_id="chat-B"), "sid-B") is False
        assert sent == []
        # A still held.
        assert held.get("sid-A") == "held A"