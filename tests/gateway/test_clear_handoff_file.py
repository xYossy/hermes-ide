"""Markdown handoff file for the clear-reaction (🧹) reset.

The reset schedules a background task that writes one Markdown handoff file under
``<hermes_home>/handoffs/``. The model call uses the auxiliary ``compression`` route (or the
OpenCode free-model snapshot's primary via ocgo-free); any failure still leaves a deterministic
transcript fallback on disk.
"""

from __future__ import annotations

import asyncio
import json
import stat
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from gateway.config import GatewayConfig, Platform
from gateway.platforms.event import MessageEvent
from gateway.session import SessionSource, SessionStore
from hermes_state import AsyncSessionDB


def _history():
    return [
        {"role": "system", "content": "system secret should be skipped"},
        {"role": "user", "content": "What is the weather in Berlin?"},
        {
            "role": "assistant",
            "content": "Let me check the forecast.",
            "tool_calls": [{
                "id": "call_1",
                "type": "function",
                "function": {"name": "weather", "arguments": '{"city": "Berlin"}'},
            }],
        },
        {"role": "tool", "tool_name": "weather", "content": "Sunny, 22C"},
        {"role": "assistant", "content": [{"type": "text", "text": "It is sunny and 22C."}]},
    ]


def _write_state(home, *, primary="iceman-contributor-free", secondary="other-free"):
    state_dir = home / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / "opencode-free-models.json").write_text(
        json.dumps({
            "primary": primary,
            "secondary": secondary,
            "free": [primary, secondary, "third-free"],
            "updated": "2026-12-25T09:00:00Z",
        }),
        encoding="utf-8",
    )


def _chat_response(text):
    message = SimpleNamespace(content=text)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


class TestGenerateHandoffFile:
    @pytest.mark.asyncio
    async def test_writes_file_with_model_output_and_free_models(self, tmp_path):
        from gateway.clear_handoff import generate_handoff_file

        _write_state(tmp_path)
        calls = []

        async def fake_caller(**kwargs):
            calls.append(kwargs)
            return _chat_response(
                "## Goal\nShip the handoff.\n\n## Current state\nDone.\n\n"
                "## Decisions\nWrite one file.\n\n## Open questions / next steps\nNone."
            )

        path = await generate_handoff_file(
            _history(),
            new_session_id="new-session-1",
            prior_session_id="old-session-9",
            home=tmp_path,
            caller=fake_caller,
        )
        assert path is not None
        assert path.parent == tmp_path / "handoffs"
        assert path.name.endswith("-handoff-new-session-1.md")
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700

        text = path.read_text(encoding="utf-8")
        assert "- new session: `new-session-1`" in text
        assert "- prior session: `old-session-9`" in text
        assert "- trigger: 🧹 clear-reaction reset" in text
        assert "`iceman-contributor-free`" in text
        assert "- iceman-contributor-free (primary)" in text
        assert "- other-free (fallback)" in text
        assert "- third-free" in text
        assert "- state snapshot: 2026-12-25T09:00:00Z" in text
        assert "## Handoff note" in text
        assert "## Goal\nShip the handoff." in text

        assert len(calls) == 1
        assert calls[0]["task"] == "compression"
        assert calls[0]["provider"] == "ocgo-free"
        assert calls[0]["model"] == "iceman-contributor-free"
        assert calls[0]["max_tokens"] == 1200
        assert calls[0]["temperature"] == 0.2
        assert calls[0]["timeout"] == 90
        prompt = "\n".join(str(m.get("content") or "") for m in calls[0]["messages"])
        assert "What is the weather in Berlin?" in prompt
        assert "weather" in prompt

    @pytest.mark.asyncio
    async def test_model_failure_writes_transcript_fallback(self, tmp_path):
        from gateway.clear_handoff import generate_handoff_file

        _write_state(tmp_path)

        async def broken_caller(**_kwargs):
            raise RuntimeError("provider exploded")

        path = await generate_handoff_file(
            _history(),
            new_session_id="new-session-2",
            home=tmp_path,
            caller=broken_caller,
        )
        assert path is not None
        text = path.read_text(encoding="utf-8")
        assert "transcript fallback" in text
        assert "`unavailable (transcript fallback)`" in text
        assert "What is the weather in Berlin?" in text
        assert "Let me check the forecast." in text

    @pytest.mark.asyncio
    async def test_missing_state_passes_no_provider_or_model(self, tmp_path):
        from gateway.clear_handoff import generate_handoff_file

        calls = []

        async def fake_caller(**kwargs):
            calls.append(kwargs)
            return _chat_response("## Goal\nOnly the transcript.")

        path = await generate_handoff_file(
            _history(),
            new_session_id="new-session-3",
            home=tmp_path,
            caller=fake_caller,
        )
        assert path is not None
        assert "provider" not in calls[0]
        assert "model" not in calls[0]
        text = path.read_text(encoding="utf-8")
        assert "model-sync state snapshot not available" in text
        assert "## Handoff note" in text
        assert "## Goal\nOnly the transcript." in text

    @pytest.mark.asyncio
    async def test_empty_history_returns_none_without_calling_or_writing(self, tmp_path):
        from gateway.clear_handoff import generate_handoff_file

        calls = []

        async def fake_caller(**kwargs):
            calls.append(kwargs)
            return _chat_response("unused")

        assert await generate_handoff_file(
            [], new_session_id="new-session-4", home=tmp_path, caller=fake_caller
        ) is None
        assert calls == []
        assert not (tmp_path / "handoffs").exists()


@pytest.fixture()
def store(tmp_path, monkeypatch):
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


async def _drain(runner):
    tasks = list(runner._background_tasks)
    if tasks:
        await asyncio.gather(*tasks)


class TestResetSchedulesHandoffFile:
    @pytest.mark.asyncio
    async def test_clear_handoff_reset_writes_exactly_one_file(self, store, tmp_path, monkeypatch):
        import agent.auxiliary_client as aux
        import gateway.clear_handoff as clear_handoff

        _write_state(tmp_path)
        monkeypatch.setattr(clear_handoff, "get_hermes_home", lambda: tmp_path)

        async def fake_caller(**_kwargs):
            return _chat_response(
                "## Goal\nKeep the thread.\n\n## Current state\nCopied.\n\n"
                "## Decisions\nOne file.\n\n## Open questions / next steps\nNone."
            )

        monkeypatch.setattr(aux, "async_call_llm", fake_caller)

        source = _make_source()
        old_entry = store.get_or_create_session(source)
        old_id = old_entry.session_id
        _seed_transcript(store._db, old_id)

        runner = _make_runner(store)
        result = await runner._handle_reset_command(_make_event({"clear_handoff": True}))
        assert result is not None
        await _drain(runner)

        new_id = store._entries[old_entry.session_key].session_id
        assert new_id != old_id
        copied = store._db.get_messages_as_conversation(new_id)
        assert len(copied) == 4
        assert [m["role"] for m in copied] == ["user", "assistant", "tool", "assistant"]

        files = list((tmp_path / "handoffs").glob("*.md"))
        assert len(files) == 1
        text = files[0].read_text(encoding="utf-8")
        assert f"- new session: `{new_id}`" in text
        assert f"- prior session: `{old_id}`" in text
        assert "## Current OpenCode free models" in text
        assert "- iceman-contributor-free (primary)" in text
        assert "## Handoff note" in text
        assert "## Goal\nKeep the thread." in text

    @pytest.mark.asyncio
    async def test_plain_new_creates_no_handoff_file(self, store, tmp_path, monkeypatch):
        import agent.auxiliary_client as aux
        import gateway.clear_handoff as clear_handoff

        _write_state(tmp_path)
        monkeypatch.setattr(clear_handoff, "get_hermes_home", lambda: tmp_path)

        async def fake_caller(**_kwargs):
            raise AssertionError("model must not be called for a plain /new")

        monkeypatch.setattr(aux, "async_call_llm", fake_caller)

        source = _make_source()
        old_entry = store.get_or_create_session(source)
        old_id = old_entry.session_id
        _seed_transcript(store._db, old_id)

        runner = _make_runner(store)
        await runner._handle_reset_command(_make_event())
        await _drain(runner)

        assert not (tmp_path / "handoffs").exists()

    @pytest.mark.asyncio
    async def test_model_failure_still_writes_file_in_reset(self, store, tmp_path, monkeypatch):
        import agent.auxiliary_client as aux
        import gateway.clear_handoff as clear_handoff

        _write_state(tmp_path)
        monkeypatch.setattr(clear_handoff, "get_hermes_home", lambda: tmp_path)

        async def broken_caller(**_kwargs):
            raise RuntimeError("quota exhausted")

        monkeypatch.setattr(aux, "async_call_llm", broken_caller)

        source = _make_source()
        old_entry = store.get_or_create_session(source)
        old_id = old_entry.session_id
        _seed_transcript(store._db, old_id)

        runner = _make_runner(store)
        await runner._handle_reset_command(_make_event({"clear_handoff": True}))
        await _drain(runner)

        files = list((tmp_path / "handoffs").glob("*.md"))
        assert len(files) == 1
        text = files[0].read_text(encoding="utf-8")
        assert "transcript fallback" in text
        assert "What is the weather in Berlin?" in text
