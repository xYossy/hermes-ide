"""Clear-reaction handoff: 🧹 triggers /new carrying the whole prior transcript.

The Discord hub replays 🧹 reactions as a synthetic ``/new`` event flagged with
``metadata={"clear_handoff": True}``. The reset must rotate the session as usual
(old row end_reason ``session_reset`` + new row parent link) and seed the new
session with every transcript row (user, assistant, tool). A plain ``/new`` stays
empty. Guard failures (missing DB, unreadable history, post-reset copy failure)
must not silently discard the conversation.
"""

from __future__ import annotations

import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from gateway.config import GatewayConfig, Platform
from gateway.platforms.event import MessageEvent
from gateway.session import SessionSource, SessionStore
from gateway.slash_commands_status import HISTORY_UNREADABLE
from gateway.session_transcript import TranscriptReadError
from hermes_state import AsyncSessionDB


@pytest.fixture(autouse=True)
def _no_handoff_file(monkeypatch):
    """Keep the clear-reaction reset tests off the model route and the filesystem."""
    import gateway.clear_handoff as clear_handoff

    monkeypatch.setattr(clear_handoff, "schedule_clear_handoff_file", lambda *a, **k: None)


@pytest.fixture()
def store(tmp_path, monkeypatch):
    """Real SessionStore backed by a real SessionDB (SQLite in tmp_path)."""
    import hermes_state

    monkeypatch.setattr(hermes_state, "DEFAULT_DB_PATH", tmp_path / "state.db")
    return SessionStore(sessions_dir=tmp_path, config=GatewayConfig())


def _make_source() -> SessionSource:
    return SessionSource(
        platform=Platform.DISCORD,
        user_id="170829464",
        chat_id="170829464",
        chat_type="dm",
        thread_id="544520",
    )


def _make_event(metadata: dict | None = None) -> MessageEvent:
    return MessageEvent(
        text="/new",
        source=_make_source(),
        message_id="m1",
        metadata=metadata or {},
    )


def _make_runner(store: SessionStore):
    from gateway.run import GatewayRunner

    runner = object.__new__(GatewayRunner)
    runner.adapters = {}
    runner.config = GatewayConfig()
    runner.hooks = SimpleNamespace(emit=AsyncMock(), loaded_hooks=False)
    runner._background_tasks = set()
    runner._running_agents = {}
    runner._running_agents_ts = {}
    runner._busy_ack_ts = {}
    runner._update_prompt_pending = {}
    runner._pending_messages = {}
    runner._pending_approvals = {}
    runner._session_model_overrides = {}
    runner._session_reasoning_overrides = {}
    runner._pending_model_notes = {}
    runner._pending_skills_reload_notes = {}
    runner._agent_cache_lock = None
    runner.session_store = store
    runner._session_db = AsyncSessionDB(store._db)
    runner._is_user_authorized = lambda _source: True
    runner._format_session_info = lambda: ""
    return runner


def _seed_transcript(db, session_id: str) -> None:
    db.append_message(session_id, role="user", content="What is the weather in Berlin?")
    db.append_message(
        session_id,
        role="assistant",
        content="Let me check the forecast.",
        tool_calls=[{
            "id": "call_1",
            "type": "function",
            "function": {"name": "weather", "arguments": '{"city": "Berlin"}'},
        }],
    )
    db.append_message(
        session_id,
        role="tool",
        content="Sunny, 22C",
        tool_name="weather",
        tool_call_id="call_1",
    )
    db.append_message(session_id, role="assistant", content="It is sunny and 22C in Berlin.")


class TestClearHandoffReset:
    @pytest.mark.asyncio
    async def test_clear_handoff_copies_entire_transcript_into_new_session(self, store):
        source = _make_source()
        old_entry = store.get_or_create_session(source)
        old_id = old_entry.session_id
        _seed_transcript(store._db, old_id)
        expected = store._db.get_messages_as_conversation(old_id)
        assert len(expected) == 4

        runner = _make_runner(store)
        result = await runner._handle_reset_command(_make_event({"clear_handoff": True}))
        assert result is not None

        new_entry = store._entries[old_entry.session_key]
        new_id = new_entry.session_id
        assert new_id != old_id

        old_row = store._db.get_session(old_id)
        assert old_row["end_reason"] == "session_reset"
        new_row = store._db.get_session(new_id)
        assert new_row["parent_session_id"] == old_id

        copied = store._db.get_messages_as_conversation(new_id)
        assert len(copied) == len(expected) == 4
        assert [m["role"] for m in copied] == [m["role"] for m in expected]
        assert [m["content"] for m in copied] == [m["content"] for m in expected]
        assert copied[0]["content"] == "What is the weather in Berlin?"
        assert copied[1]["content"] == "Let me check the forecast."
        assert copied[1]["tool_calls"] == expected[1]["tool_calls"]
        assert copied[2]["role"] == "tool"
        assert copied[2]["tool_name"] == "weather"
        assert copied[2]["tool_call_id"] == "call_1"
        assert copied[3]["content"] == "It is sunny and 22C in Berlin."

    @pytest.mark.asyncio
    async def test_plain_new_leaves_new_transcript_empty(self, store):
        source = _make_source()
        old_entry = store.get_or_create_session(source)
        old_id = old_entry.session_id
        _seed_transcript(store._db, old_id)

        runner = _make_runner(store)
        await runner._handle_reset_command(_make_event())

        new_id = store._entries[old_entry.session_key].session_id
        assert new_id != old_id
        assert store._db.get_messages_as_conversation(new_id) == []
        # The old transcript is untouched.
        assert len(store._db.get_messages_as_conversation(old_id)) == 4
        assert store._db.get_session(old_id)["end_reason"] == "session_reset"

    @pytest.mark.asyncio
    async def test_empty_handoff_transcript_resets_without_copy(self, store):
        source = _make_source()
        old_entry = store.get_or_create_session(source)
        old_id = old_entry.session_id

        runner = _make_runner(store)
        await runner._handle_reset_command(_make_event({"clear_handoff": True}))

        new_id = store._entries[old_entry.session_key].session_id
        assert new_id != old_id
        assert store._db.get_messages_as_conversation(new_id) == []

    @pytest.mark.asyncio
    async def test_clear_handoff_without_session_db_returns_unavailable_before_mutation(self, store):
        source = _make_source()
        old_entry = store.get_or_create_session(source)
        old_id = old_entry.session_id
        _seed_transcript(store._db, old_id)

        runner = _make_runner(store)
        runner._session_db = None
        result = await runner._handle_reset_command(_make_event({"clear_handoff": True}))

        assert result == runner._session_db_unavailable_reply()
        assert store._entries[old_entry.session_key].session_id == old_id
        assert store._db.get_session(old_id)["end_reason"] in (None, "")
        assert len(store._db.get_messages_as_conversation(old_id)) == 4

    @pytest.mark.asyncio
    async def test_clear_handoff_unreadable_history_does_not_reset(self, store, monkeypatch):
        source = _make_source()
        old_entry = store.get_or_create_session(source)
        old_id = old_entry.session_id
        _seed_transcript(store._db, old_id)

        def _raise(_session_id):
            raise TranscriptReadError("malformed state.db")

        monkeypatch.setattr(store, "load_transcript", _raise)
        runner = _make_runner(store)
        result = await runner._handle_reset_command(_make_event({"clear_handoff": True}))

        assert result == HISTORY_UNREADABLE
        assert store._entries[old_entry.session_key].session_id == old_id
        assert store._db.get_session(old_id)["end_reason"] in (None, "")
        assert len(store._db.get_messages_as_conversation(old_id)) == 4

    @pytest.mark.asyncio
    async def test_clear_handoff_copy_failure_logs_and_reports_visible_error(self, store, monkeypatch, caplog):
        source = _make_source()
        old_entry = store.get_or_create_session(source)
        old_id = old_entry.session_id
        _seed_transcript(store._db, old_id)

        def _fail_copy(*_args, **_kwargs):
            raise RuntimeError("disk full during copy")

        monkeypatch.setattr(store._db, "append_messages_batch", _fail_copy)
        runner = _make_runner(store)

        with caplog.at_level(logging.ERROR, logger="gateway.run"):
            result = await runner._handle_reset_command(_make_event({"clear_handoff": True}))

        assert isinstance(result, str)
        assert result.strip()
        assert "disk full during copy" in result
        assert any("Clear-reaction handoff failed" in r.getMessage() for r in caplog.records)
        new_id = store._entries[old_entry.session_key].session_id
        assert new_id != old_id
        assert store._db.get_session(old_id)["end_reason"] == "session_reset"
        assert store._db.get_session(new_id)["parent_session_id"] == old_id
        # The old session stays readable/resumable after the failed copy.
        assert len(store._db.get_messages_as_conversation(old_id)) == 4


class _FakeClient:
    def __init__(self, bot_id: int):
        self.user = SimpleNamespace(id=bot_id)
        self.listeners: list[tuple[str, object]] = []

    def add_listener(self, callback, event_name: str) -> None:
        self.listeners.append((event_name, callback))

    def get_channel(self, _channel_id: int):
        return object()

    def get_user(self, _user_id: int):
        return SimpleNamespace(display_name="Alice")


class _FakeAdapter:
    def __init__(self, bot_id: int = 9999):
        self._client = _FakeClient(bot_id)
        self.events: list[MessageEvent] = []
        self._source = _make_source()

    def _thread_id_and_chat_for_channel(self, _channel):
        return self._source.thread_id, self._source.chat_id

    def build_source(self, **_kwargs):
        return self._source

    async def handle_message(self, event: MessageEvent) -> None:
        self.events.append(event)


def _clear_payload(*, user_id="12345", emoji_name="🧹"):
    return SimpleNamespace(
        emoji=SimpleNamespace(name=emoji_name),
        user_id=user_id,
        channel_id=5511,
        guild_id=None,
        message_id=8822,
        member=SimpleNamespace(display_name="Alice"),
    )


class TestDiscordHubClearReactionBridge:
    @pytest.mark.asyncio
    async def test_bridge_emits_new_event_with_clear_handoff_metadata(self, tmp_path):
        from plugins.platforms.discord.hub import DiscordHubServer

        server = object.__new__(DiscordHubServer)
        adapter = _FakeAdapter()
        server._install_clear_reaction_bridge(adapter)
        event_name, listener = adapter._client.listeners[0]
        assert event_name == "on_raw_reaction_add"

        await listener(_clear_payload())

        assert len(adapter.events) == 1
        event = adapter.events[0]
        assert event.text == "/new"
        assert event.metadata == {"clear_handoff": True}
        assert event.source is adapter._source

        # The bot's own reactions and non-🧹 emojis stay ignored.
        await listener(_clear_payload(user_id="9999"))
        await listener(_clear_payload(emoji_name="🔥"))
        assert len(adapter.events) == 1

    @pytest.mark.asyncio
    async def test_bridge_event_drives_handoff_copy_end_to_end(self, store):
        from plugins.platforms.discord.hub import DiscordHubServer

        source = _make_source()
        old_entry = store.get_or_create_session(source)
        old_id = old_entry.session_id
        _seed_transcript(store._db, old_id)

        server = object.__new__(DiscordHubServer)
        adapter = _FakeAdapter()
        server._install_clear_reaction_bridge(adapter)
        _, listener = adapter._client.listeners[0]
        await listener(_clear_payload())
        synthetic_event = adapter.events[0]

        runner = _make_runner(store)
        await runner._handle_reset_command(synthetic_event)

        new_id = store._entries[old_entry.session_key].session_id
        assert new_id != old_id
        assert store._db.get_session(old_id)["end_reason"] == "session_reset"
        assert store._db.get_session(new_id)["parent_session_id"] == old_id
        assert len(store._db.get_messages_as_conversation(new_id)) == 4
