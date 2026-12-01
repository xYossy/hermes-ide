"""Footer branch of the editable progress bubble pump.

A ``("__footer__", line)`` queue item pins a plugin metrics line under the
bubble: it never creates a message. With an existing bubble and editable
transport it edits that bubble; otherwise it is a silent no-op and the
footer rides along with the next row.
"""

import asyncio
import queue as queue_mod
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from gateway.config import Platform
from gateway.platforms.base import SendResult
from gateway.session import SessionSource
from gateway.turn_context import TurnContext
from gateway.run_turn_runner import TurnRunner


class FakeAdapter:
    MAX_MESSAGE_LENGTH = 2000
    name = "discord"

    def __init__(self):
        self.sent = []
        self._next = 0
        self.edited = []

    async def send(self, chat_id, content, reply_to=None, metadata=None):
        self._next += 1
        self.sent.append(content)
        return SendResult(success=True, message_id=f"m{self._next}")

    async def edit_message(self, chat_id, message_id, content, **kwargs):
        self.edited.append(message_id)
        return SendResult(success=True, message_id=message_id)

    async def send_typing(self, chat_id, metadata=None):
        pass


class StubRunner:
    def __init__(self, adapter):
        self._adapter = adapter
        self.adapters = {}

    def _adapter_for_source(self, source):
        return self._adapter

    def _delivery_adapter_for(self, source):
        return self._adapter


def _ctx():
    return TurnContext(
        source=SessionSource(platform=Platform.DISCORD, chat_id="c1", user_id="u1"),
        _run_still_current=lambda: True,
        progress_mode="describe",
        progress_grouping="accumulate",
        tool_progress_enabled=True,
        progress_queue=queue_mod.Queue(),
    )


@pytest.mark.asyncio
async def test_footer_no_rows_zero_sends_edits():
    adapter = FakeAdapter()
    ctx = _ctx()
    for i in range(10):
        ctx.progress_queue.put(("__footer__", f"line{i}"))
    with patch("gateway.goal_bar.adopt_goal_bubble", return_value=None):
        task = asyncio.get_event_loop().create_task(
            TurnRunner(StubRunner(adapter), ctx).send_progress_messages()
        )
        for _ in range(50):
            if ctx.progress_queue.empty():
                break
            await asyncio.sleep(0.05)
        await asyncio.sleep(0.1)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
    assert adapter.sent == []
    assert adapter.edited == []


@pytest.mark.asyncio
async def test_footer_after_row_three_edits_same_id():
    adapter = FakeAdapter()
    ctx = _ctx()
    ctx.progress_queue.put("ROW")
    with patch("gateway.goal_bar.adopt_goal_bubble", return_value=None):
        task = asyncio.get_event_loop().create_task(
            TurnRunner(StubRunner(adapter), ctx).send_progress_messages()
        )
        for _ in range(50):
            if adapter.sent:
                break
            await asyncio.sleep(0.05)
        assert adapter.sent == ["```\nROW\n```"]
        for i in range(3):
            ctx.progress_queue.put(("__footer__", f"f{i}"))
        for _ in range(50):
            if len(adapter.edited) >= 3:
                break
            await asyncio.sleep(0.05)
        ctx.agent_holder[:] = [SimpleNamespace(is_interrupted=True)]
        await asyncio.sleep(0.1)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
    assert len(adapter.sent) == 1
    assert len(adapter.edited) == 3
    assert all(e == "m1" for e in adapter.edited)
