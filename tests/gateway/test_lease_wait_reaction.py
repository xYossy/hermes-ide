"""Discord/WhatsApp lease-wait receipts render as one reaction, not chat text.

A session-lease wait is a receipt, not a chat message: on chat platforms the wait
repeats every 15s and each status line would become its own message. The gateway
answers with a single ⏳ reaction on the user's own inbound message instead, and
surfaces without a reaction primitive keep the normal status text.
"""

import asyncio
import concurrent.futures

from gateway.config import Platform
from gateway.run_turn_runner import TurnRunner


class _StubSource:
    def __init__(self, platform=Platform.DISCORD):
        self.platform = platform
        self.chat_id = "12345"


class _StubCtx:
    def __init__(self, platform=Platform.DISCORD, reactions_enabled=True, inbound_message_id="msg-1",
                 has_add_reaction=True):
        self.source = _StubSource(platform=platform)
        self._status_adapter = _StubAdapter(reactions_enabled=reactions_enabled,
                                            has_add_reaction=has_add_reaction)
        self._status_chat_id = "12345"
        self._status_thread_metadata = None
        self._loop_for_step = object()
        self._cleanup_progress = False
        self.mute_notification_reply = False
        self.user_config = {}
        self.tool_progress_enabled = False
        self.progress_queue = None
        self._native_slack_task_cards = False
        self.inbound_message_id = inbound_message_id

    def _run_still_current(self):
        return True

    def deliver_visible(self, fn):
        return fn()


class _StubAdapter:
    def __init__(self, reactions_enabled=True, has_add_reaction=True):
        self._reactions = []
        self._reactions_enabled_flag = reactions_enabled
        if has_add_reaction:
            async def _add_reaction(message_id, emoji):
                self._reactions.append((message_id, emoji))
            self._add_reaction = _add_reaction

    def _reactions_enabled(self):
        return self._reactions_enabled_flag


def _deliver(monkeypatch, ctx, runner=None, event_type="lease_wait", message="waiting"):
    import gateway.run as gateway_run

    delivered = []

    def _fake_send_coro(_adapter, chat_id, etype, content, metadata):
        delivered.append((chat_id, etype, content))
        return object()

    def _fake_schedule(coro, _loop, **_kwargs):
        try:
            asyncio.run(coro)
        except Exception:
            pass
        fut = concurrent.futures.Future()
        fut.set_result(True)
        return fut

    monkeypatch.setattr("gateway.run._send_or_update_status_coro", _fake_send_coro)
    monkeypatch.setattr("gateway.run.safe_schedule_threadsafe", _fake_schedule)
    tr = runner if runner is not None else TurnRunner(runner=object(), ctx=ctx)
    tr._status_callback_sync(event_type, message)
    return delivered, ctx._status_adapter._reactions, tr


def test_discord_reactions_on_delivers_no_text_one_reaction(monkeypatch):
    ctx = _StubCtx(platform=Platform.DISCORD, reactions_enabled=True, inbound_message_id="msg-1")
    delivered, reactions, _ = _deliver(monkeypatch, ctx)
    assert delivered == []
    assert reactions == [("msg-1", "⏳")]


def test_discord_three_waits_one_reaction(monkeypatch):
    ctx = _StubCtx(platform=Platform.DISCORD, reactions_enabled=True, inbound_message_id="msg-1")
    tr = TurnRunner(runner=object(), ctx=ctx)
    for _ in range(3):
        delivered, reactions, _ = _deliver(monkeypatch, ctx, runner=tr)
    assert len(ctx._status_adapter._reactions) == 1
    assert ctx._status_adapter._reactions[0] == ("msg-1", "⏳")


def test_discord_reactions_off_delivers_text_no_reaction(monkeypatch):
    ctx = _StubCtx(platform=Platform.DISCORD, reactions_enabled=False, inbound_message_id="msg-1")
    delivered, reactions, _ = _deliver(monkeypatch, ctx)
    assert len(delivered) == 1
    assert reactions == []


def test_whatsapp_delivers_one_reaction_no_text(monkeypatch):
    ctx = _StubCtx(platform=Platform.WHATSAPP, reactions_enabled=True, inbound_message_id="msg-1")
    delivered, reactions, _ = _deliver(monkeypatch, ctx)
    assert delivered == []
    assert reactions == [("msg-1", "⏳")]


def test_adapter_without_add_reaction_delivers_text(monkeypatch):
    ctx = _StubCtx(platform=Platform.WHATSAPP, reactions_enabled=True, inbound_message_id="msg-1",
                   has_add_reaction=False)
    delivered, reactions, _ = _deliver(monkeypatch, ctx)
    assert len(delivered) == 1
    assert reactions == []