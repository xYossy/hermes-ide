"""Regression: a busy chat must not starve the startup-restore queue.

Live incident (2026-12-01): three messages arrived during a gateway restart. The
drain dispatched two and left the third parked for "the platform's own
re-delivery" — which never came, because the message had already been deduped.
The chat stayed unanswered until a human noticed.

Contract under test: every event in the queue is either dispatched or kept for a
retry; no event is dropped, and one busy chat does not block the others.
"""

from __future__ import annotations

import asyncio
import types
from types import SimpleNamespace

import gateway.run_startup as run_startup
from gateway.run_startup import GatewayStartupMixin


def _event(chat_id: str):
    return SimpleNamespace(source=SimpleNamespace(chat_id=chat_id, platform=None))


class _Gateway:
    def __init__(self, busy=()):
        self._startup_restore_queue = []
        self.busy = set(busy)
        self.dispatched = []
        self.redrain_scheduled = False

    def _session_key_for_source(self, source):
        return source.chat_id

    def _intake_adapter_for(self, source):
        return object()

    def _is_session_running(self, key):
        return key in self.busy

    def _dispatch_startup_restore_event(self, adapter, event, session_key):
        self.dispatched.append(session_key)
        self.busy.add(session_key)
        return True

    def _schedule_startup_restore_redrain(self):
        self.redrain_scheduled = True


_Gateway._drain_startup_restore_queue = GatewayStartupMixin._drain_startup_restore_queue


def test_busy_chat_does_not_block_other_chats():
    gateway = _Gateway(busy={"A"})
    gateway._startup_restore_queue = [_event("A"), _event("B")]

    drained = asyncio.run(gateway._drain_startup_restore_queue())

    assert drained == 1
    assert gateway.dispatched == ["B"]
    assert [e.source.chat_id for e in gateway._startup_restore_queue] == ["A"]
    assert gateway.redrain_scheduled, "a parked event must be retried"


def test_second_message_of_a_busy_chat_is_kept_and_dispatched_later():
    gateway = _Gateway()
    gateway._startup_restore_queue = [_event("A"), _event("A"), _event("B")]

    drained = asyncio.run(gateway._drain_startup_restore_queue())

    assert drained == 2, "the second chat must drain even though chat A went busy"
    assert gateway.dispatched == ["A", "B"]
    assert [e.source.chat_id for e in gateway._startup_restore_queue] == ["A"]

    gateway.busy.discard("A")
    assert asyncio.run(gateway._drain_startup_restore_queue()) == 1
    assert gateway.dispatched == ["A", "B", "A"]
    assert gateway._startup_restore_queue == []


def test_redrain_task_is_scheduled_once():
    gateway = _Gateway()
    gateway._startup_restore_queue = [_event("A"), _event("A")]

    async def _run():
        gateway._schedule_startup_restore_redrain = types.MethodType(
            GatewayStartupMixin._schedule_startup_restore_redrain, gateway
        )
        gateway._startup_restore_queue = [_event("A"), _event("A")]
        await gateway._drain_startup_restore_queue()
        first = gateway._startup_restore_redrain_task
        await gateway._drain_startup_restore_queue()
        second = gateway._startup_restore_redrain_task
        first.cancel()
        return first is second

    assert asyncio.run(_run()) is True, "a second drain must reuse the running retry task"


def test_no_redrain_when_nothing_is_parked():
    gateway = _Gateway()
    gateway._startup_restore_queue = [_event("A")]

    assert asyncio.run(gateway._drain_startup_restore_queue()) == 1
    assert gateway.redrain_scheduled is False
    assert run_startup is not None
