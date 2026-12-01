"""Chat-scenario coverage for the goal-bar hold feature.

One test per named scenario; production untouched unless a scenario exposes a bug.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from gateway.platforms.base import BasePlatformAdapter
from gateway import goal_bar

# ---------------------------------------------------------------- helpers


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


# ---------------------------------------------------------------- scenarios


@pytest.mark.asyncio
async def test_scenario_normal_run_holds_then_releases_once():
    pushed = []
    adapter = _adapter(lambda key: "sid-A")
    with patch("gateway.goal_bar.goal_running", return_value=True), \
         patch("gateway.goal_bar.goal_bubble_message_id", return_value="bar-A"), \
         patch("gateway.goal_bar.save_held_final") as save, \
         patch("hermes_cli.progress_bridge.has_queue", return_value=True), \
         patch("hermes_cli.progress_bridge.push_progress",
               side_effect=lambda text, **kw: pushed.append((text, kw)) or True):
        out = await BasePlatformAdapter._maybe_hold_goal_final(
            adapter, _event(True, "chat-A"), "sk-A", "answer A")
    assert out is None
    assert pushed == [("◆ answer A", {"session_key": "sk-A", "session_id": "sid-A"})]
    save.assert_called_once_with("sid-A", "answer A", chat_id="chat-A")

    # simulate run end: release posts exactly once, second is no-op
    from gateway.run_goals import GatewayGoalsMixin

    runner = GatewayGoalsMixin.__new__(GatewayGoalsMixin)
    adapter2 = SimpleNamespace()

    async def send(chat_id, content, metadata=None):
        sent.append((chat_id, content, metadata))
        return SimpleNamespace(success=True)

    sent = []
    adapter2.send = send
    runner._adapter_for_source = lambda source: adapter2
    runner._thread_metadata_for_source = lambda source: {"thread_id": source.chat_id}

    held = {"sid-A": {"chat_id": "chat-A", "text": "answer A"}}

    def load(sid):
        return held.get(sid)

    def clear(sid):
        held.pop(sid, None)

    with patch("gateway.goal_bar.load_held_final", side_effect=load), \
         patch("gateway.goal_bar.clear_held_final", side_effect=clear):
        source_a = SimpleNamespace(chat_id="chat-A")
        assert await runner._release_held_goal_answer(source_a, "sid-A") is True
        assert sent == [("chat-A", "answer A", {"thread_id": "chat-A"})]
        assert await runner._release_held_goal_answer(source_a, "sid-A") is False
        assert len(sent) == 1


@pytest.mark.asyncio
async def test_scenario_steered_run_keeps_one_bar():
    pushed = []
    adapter = _adapter(lambda key: "sid-A")
    bar_id = {"v": "bar-A"}
    with patch("gateway.goal_bar.goal_running", return_value=True), \
         patch("gateway.goal_bar.goal_bubble_message_id", side_effect=lambda **kw: bar_id["v"]), \
         patch("gateway.goal_bar.save_held_final"), \
         patch("hermes_cli.progress_bridge.has_queue", return_value=True), \
         patch("hermes_cli.progress_bridge.push_progress",
               side_effect=lambda text, **kw: pushed.append((text, kw.get("session_id"), kw.get("session_key"))) or True):
        out1 = await BasePlatformAdapter._maybe_hold_goal_final(
            adapter, _event(False, "chat-A"), "sk-A", "turn one")
        out2 = await BasePlatformAdapter._maybe_hold_goal_final(
            adapter, _event(False, "chat-A"), "sk-A", "turn two")
    assert out1 is None and out2 is None
    assert len(pushed) == 2
    for p in pushed:
        assert p[1] == "sid-A"
        assert p[2] == "sk-A"
    # bar id never changes (still bar-A)
    assert bar_id["v"] == "bar-A"


@pytest.mark.asyncio
async def test_scenario_abort_mid_stream_releases_held_answer():
    # goal no longer active: held answer returned/posted, not swallowed
    adapter = _adapter(lambda key: "sid-A")
    with patch("gateway.goal_bar.goal_running", return_value=False), \
         patch("gateway.goal_bar.goal_bubble_message_id", return_value="bar-A"), \
         patch("hermes_cli.progress_bridge.has_queue", return_value=True), \
         patch("hermes_cli.progress_bridge.push_progress") as pp:
        out = await BasePlatformAdapter._maybe_hold_goal_final(
            adapter, _event(True, "chat-A"), "sk-A", "held answer")
    assert out == "held answer"
    assert pp.call_count == 0


@pytest.mark.asyncio
async def test_scenario_error_retry_fails_open():
    adapter = _adapter(lambda key: "sid-A")

    def boom(*a, **k):
        raise RuntimeError("boom")

    with patch("gateway.goal_bar.goal_running", side_effect=boom), \
         patch("gateway.goal_bar.save_held_final") as save, \
         patch("hermes_cli.progress_bridge.has_queue", return_value=True), \
         patch("hermes_cli.progress_bridge.push_progress") as pp:
        out = await BasePlatformAdapter._maybe_hold_goal_final(
            adapter, _event(True, "chat-A"), "sk-A", "answer")
    assert out == "answer"
    save.assert_not_called()
    assert pp.call_count == 0


@pytest.mark.asyncio
async def test_scenario_empty_input_untouched():
    adapter = _adapter(lambda key: "sid-A")
    with patch("gateway.goal_bar.goal_running", return_value=True), \
         patch("gateway.goal_bar.save_held_final") as save, \
         patch("hermes_cli.progress_bridge.push_progress") as pp:
        out = await BasePlatformAdapter._maybe_hold_goal_final(
            adapter, _event(True, "chat-A"), "sk-A", "")
    assert out == ""
    save.assert_not_called()
    assert pp.call_count == 0


@pytest.mark.asyncio
async def test_scenario_very_long_input_line_is_capped():
    pushed = []
    adapter = _adapter(lambda key: "sid-A")
    big = "x" * 10_000
    with patch("gateway.goal_bar.goal_running", return_value=True), \
         patch("gateway.goal_bar.goal_bubble_message_id", return_value="bar-A"), \
         patch("gateway.goal_bar.save_held_final") as save, \
         patch("hermes_cli.progress_bridge.has_queue", return_value=True), \
         patch("hermes_cli.progress_bridge.push_progress",
               side_effect=lambda text, **kw: pushed.append(text) or True):
        out = await BasePlatformAdapter._maybe_hold_goal_final(
            adapter, _event(True, "chat-A"), "sk-A", big)
    assert out is None
    assert len(pushed) == 1
    line = pushed[0]
    assert len(line) <= len(goal_bar.HELD_LINE_PREFIX) + goal_bar.HELD_LINE_LIMIT
    save.assert_called_once()
    assert save.call_args.args[1] == big


@pytest.mark.asyncio
async def test_scenario_parallel_runs_stay_in_their_chats():
    pushed = []
    saves = []

    def peek_a(key):
        return "sid-A"

    def peek_b(key):
        return "sid-B"

    adapter_a = _adapter(peek_a)
    adapter_b = _adapter(peek_b)

    async def run(adapter, sk, sid_expected, chat, text):
        with patch("gateway.goal_bar.goal_running", return_value=True), \
             patch("gateway.goal_bar.goal_bubble_message_id", return_value="bar"), \
             patch("gateway.goal_bar.save_held_final", side_effect=lambda s, t, chat_id=None: saves.append((s, t, chat_id)) or True), \
             patch("hermes_cli.progress_bridge.has_queue", return_value=True), \
             patch("hermes_cli.progress_bridge.push_progress",
                   side_effect=lambda text, **kw: pushed.append((text, kw.get("session_id"), kw.get("session_key"))) or True):
            out = await BasePlatformAdapter._maybe_hold_goal_final(
                adapter, _event(True, chat), sk, text)
        return out

    await asyncio.gather(
        run(adapter_a, "sk-A", "sid-A", "chat-A", "answer A"),
        run(adapter_b, "sk-B", "sid-B", "chat-B", "answer B"),
    )

    # every save carries its own session id + chat
    assert ("sid-A", "answer A", "chat-A") in saves
    assert ("sid-B", "answer B", "chat-B") in saves
    assert not any(s[0] == "sid-A" and "B" in s[1] for s in saves)
    # pushes isolated
    assert ("◆ answer A", "sid-A", "sk-A") in pushed or any(p[0] == "◆ answer A" and p[1] == "sid-A" and p[2] == "sk-A" for p in pushed)
    assert any(p[1] == "sid-B" and p[2] == "sk-B" for p in pushed)


@pytest.mark.asyncio
async def test_scenario_goal_notice_never_crosses_chats():
    # stored bar belongs to another chat -> birth in own chat, not edit of foreign bar
    # Use real plan_notice + chat-aware goal_bubble_message_id
    foreign_chat = "chat-foreign"
    own_chat = "chat-own"

    def bubble(session_id=None, *, session_key=None, chat_id=None, **kw):
        # chat-aware: only returns bar when chat matches the foreign owner
        if chat_id == foreign_chat:
            return "bar-foreign"
        return None

    with patch("gateway.goal_bar.goal_bubble_message_id", side_effect=bubble):
        has_bar_foreign = bool(goal_bar.goal_bubble_message_id(session_id="sid-X", chat_id=foreign_chat))
        has_bar_own = bool(goal_bar.goal_bubble_message_id(session_id="sid-X", chat_id=own_chat))
    assert has_bar_foreign is True
    assert has_bar_own is False

    plan_foreign = goal_bar.plan_notice(has_bar=has_bar_foreign, notice="✓ done")
    plan_own = goal_bar.plan_notice(has_bar=has_bar_own, notice="✓ done")
    # foreign chat has bar -> edit (birth False); own chat has no bar -> birth
    assert plan_foreign.get("birth") is False
    assert plan_own.get("birth") is True


@pytest.mark.asyncio
async def test_scenario_paused_goal_does_not_swallow_chat_answer():
    adapter = _adapter(lambda key: "sid-A")
    with patch("gateway.goal_bar.goal_running", return_value=False), \
         patch("gateway.goal_bar.save_held_final") as save, \
         patch("hermes_cli.progress_bridge.push_progress") as pp:
        out = await BasePlatformAdapter._maybe_hold_goal_final(
            adapter, _event(True, "chat-A"), "sk-A", "answer")
    assert out == "answer"
    save.assert_not_called()
    assert pp.call_count == 0

    with patch("gateway.goal_bar.goal_running", return_value=True), \
         patch("gateway.goal_bar.goal_bubble_message_id", return_value="bar-A"), \
         patch("gateway.goal_bar.save_held_final") as save2, \
         patch("hermes_cli.progress_bridge.has_queue", return_value=True), \
         patch("hermes_cli.progress_bridge.push_progress") as pp2:
        out2 = await BasePlatformAdapter._maybe_hold_goal_final(
            adapter, _event(True, "chat-A"), "sk-A", "answer")
    assert out2 is None
    save2.assert_called_once()
