from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, PropertyMock, patch

import pytest

from gateway.config import Platform
from gateway.run import GatewayRunner
from gateway.session import SessionSource


class FakeAdapter:
    def __init__(self):
        self.calls = []

    async def send(self, chat_id, content, reply_to=None, metadata=None):
        self.calls.append({"chat_id": chat_id, "content": content,
                           "reply_to": reply_to, "metadata": metadata})
        self._next = getattr(self, "_next", 0) + 1
        return SimpleNamespace(success=True, message_id=f"m{self._next}")


def _source():
    return SessionSource(platform=Platform.DISCORD, chat_id="parent-channel",
                         thread_id="thread-123", user_id="user-1")


def _runner():
    adapter = FakeAdapter()
    runner = GatewayRunner.__new__(GatewayRunner)
    runner.adapters = {Platform.DISCORD: adapter}
    runner.config = SimpleNamespace(group_sessions_per_user=True,
                                    thread_sessions_per_user=False)
    runner._thread_metadata_for_source = lambda _s: {"thread_id": "thread-123"}
    runner._session_key_for_source = lambda _s: "routing-key"
    store = MagicMock()
    store.get_or_create_session = AsyncMock(
        return_value=SimpleNamespace(session_id="sid-1"))
    return runner, adapter, store


@pytest.mark.asyncio
async def test_bar_present_no_send():
    runner, adapter, store = _runner()
    with patch.object(GatewayRunner, "async_session_store", new_callable=PropertyMock) as prop, \
         patch("gateway.goal_bar.goal_bubble_message_id", return_value="bubble-1") as gb, \
         patch("hermes_cli.progress_bridge.has_queue", return_value=True), patch("hermes_cli.progress_bridge.push_progress", return_value=True) as pp:
        prop.return_value = store
        await runner._send_goal_status_notice(_source(), "🚫 paused: x")
    assert adapter.calls == []
    assert pp.call_count == 1
    assert gb.call_args.kwargs.get("session_id") == "sid-1"


@pytest.mark.asyncio
async def test_push_false_still_no_send():
    runner, adapter, store = _runner()
    with patch.object(GatewayRunner, "async_session_store", new_callable=PropertyMock) as prop, \
         patch("gateway.goal_bar.goal_bubble_message_id", return_value="bubble-1"), \
         patch("hermes_cli.progress_bridge.has_queue", return_value=True), patch("hermes_cli.progress_bridge.push_progress", return_value=False) as pp:
        prop.return_value = store
        await runner._send_goal_status_notice(_source(), "✓ done")
    assert adapter.calls == []
    assert pp.call_count == 1


@pytest.mark.asyncio
async def test_no_bar_sends_once():
    runner, adapter, store = _runner()
    with patch.object(GatewayRunner, "async_session_store", new_callable=PropertyMock) as prop, \
         patch("gateway.goal_bar.goal_bubble_message_id", return_value=None), \
         patch("hermes_cli.progress_bridge.has_queue", return_value=True), patch("hermes_cli.progress_bridge.push_progress") as pp:
        prop.return_value = store
        await runner._send_goal_status_notice(_source(), "↻ Goal continuing",
                                              non_conversational=False)
    assert len(adapter.calls) == 1
    assert adapter.calls[0]["content"] == "↻ Goal continuing"
    assert pp.call_count == 0


@pytest.mark.asyncio
async def test_newlines_single_line():
    runner, adapter, store = _runner()
    with patch.object(GatewayRunner, "async_session_store", new_callable=PropertyMock) as prop, \
         patch("gateway.goal_bar.goal_bubble_message_id", return_value="bubble-1"), \
         patch("hermes_cli.progress_bridge.has_queue", return_value=True), patch("hermes_cli.progress_bridge.push_progress", return_value=True) as pp:
        prop.return_value = store
        await runner._send_goal_status_notice(_source(), "line1\nline2")
    pushed = pp.call_args.args[0]
    assert "\n" not in pushed
    assert pushed == "line1 · line2"
    assert adapter.calls == []


@pytest.mark.asyncio
async def test_achieved_sends_held_text_once():
    runner, adapter, store = _runner()
    with patch.object(GatewayRunner, "async_session_store", new_callable=PropertyMock) as prop, \
         patch("gateway.goal_bar.load_held_final", return_value="Die Antwort") as load, \
         patch("gateway.goal_bar.clear_held_final") as clear, \
         patch("gateway.goal_bar.goal_bubble_message_id", return_value="b1"), \
         patch("hermes_cli.progress_bridge.has_queue", return_value=True), patch("hermes_cli.progress_bridge.push_progress") as pp:
        prop.return_value = store
        await runner._send_goal_status_notice(_source(), "✓ Goal achieved: done")
    assert len(adapter.calls) == 1
    assert adapter.calls[0]["content"] == "Die Antwort"
    assert clear.call_count == 1
    assert pp.call_count == 1


@pytest.mark.asyncio
async def test_birth_no_bar_sends_flattened_notice_once():
    runner, adapter, store = _runner()
    with patch.object(GatewayRunner, "async_session_store", new_callable=PropertyMock) as prop, \
         patch("gateway.goal_bar.goal_bubble_message_id", return_value=None), \
         patch("gateway.goal_bar.plan_notice", return_value={"birth": True, "line": "↻ Goal continuing"}), \
         patch("gateway.goal_bar.remember_goal_bubble") as remember, \
         patch("hermes_cli.progress_bridge.has_queue", return_value=True), patch("hermes_cli.progress_bridge.push_progress") as pp:
        prop.return_value = store
        await runner._send_goal_status_notice(_source(), "↻ Goal continuing")
    assert len(adapter.calls) == 1
    assert adapter.calls[0]["content"] == "↻ Goal continuing"
    assert remember.call_count == 1
    assert pp.call_count == 0
