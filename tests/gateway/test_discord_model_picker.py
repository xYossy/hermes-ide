"""Regression tests for the Discord /model picker.

Uses the shared discord mock from tests/gateway/conftest.py (installed
at collection time via _ensure_discord_mock()). Previously this file
installed its own mock at module-import time and clobbered sys.modules,
breaking other gateway tests in the same process.
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from gateway.platforms.base import utf16_len
from plugins.platforms.discord.adapter import ModelPickerView


@pytest.mark.asyncio
async def test_model_picker_clears_controls_before_running_switch_callback():
    events: list[object] = []

    async def on_model_selected(chat_id: str, model_id: str, provider_slug: str) -> str:
        events.append(("switch", chat_id, model_id, provider_slug))
        return "Model switched"

    async def edit_message(**kwargs):
        events.append(
            (
                "initial-edit",
                kwargs["embed"].title,
                kwargs["embed"].description,
                kwargs["view"],
            )
        )

    async def edit_original_response(**kwargs):
        events.append((
            "final-edit",
            kwargs["embed"].title,
            kwargs["embed"].description,
            kwargs["view"],
        ))

    view = ModelPickerView(
        providers=[
            {
                "slug": "copilot",
                "name": "GitHub Copilot",
                "models": ["gpt-5.4"],
                "total_models": 1,
                "is_current": True,
            }
        ],
        current_model="gpt-5-mini",
        current_provider="copilot",
        session_key="session-1",
        on_model_selected=on_model_selected,
        allowed_user_ids={"123"},  # matches the interaction user; empty = fail-closed
    )
    view._selected_provider = "copilot"

    interaction = SimpleNamespace(
        user=SimpleNamespace(id=123),
        channel_id=456,
        data={"values": ["gpt-5.4"]},
        response=SimpleNamespace(
            defer=AsyncMock(),
            send_message=AsyncMock(),
            edit_message=AsyncMock(side_effect=edit_message),
        ),
        edit_original_response=AsyncMock(side_effect=edit_original_response),
    )

    await view._on_model_selected(interaction)

    assert events == [
        ("initial-edit", "⚙ Switching Model", "Switching to `gpt-5.4`...", None),
        ("switch", "456", "gpt-5.4", "copilot"),
        ("final-edit", "⚙ Model Switched", "Model switched", None),
    ]
    interaction.response.edit_message.assert_awaited_once()
    interaction.response.defer.assert_not_called()
    interaction.edit_original_response.assert_awaited_once()


def _picker_view(monkeypatch=None):
    return ModelPickerView(providers=[{"slug": "copilot", "name": "GitHub Copilot", "models": ["pricy", "cheap-free", "mid", "unknown-one"], "total_models": 4, "is_current": True}], current_model="pricy", current_provider="copilot", session_key="session-1", on_model_selected=AsyncMock(), allowed_user_ids=set())
def test_model_picker_price_order(monkeypatch):
    view = _picker_view()
    def fake(provider, model_ids):
        return [{"id": "pricy", "price": 30.0, "in": 10.0, "out": 20.0, "context": 200000}, {"id": "cheap-free", "price": 0.0, "in": 0.0, "out": 0.0, "context": 128000}, {"id": "mid", "price": 4.0, "in": 1.0, "out": 3.0, "context": 1000000}, {"id": "unknown-one", "price": -1.0, "in": 0.0, "out": 0.0, "context": 0}]
    monkeypatch.setattr("hermes_cli.model_sort.picker_entries", fake)
    view.sort_mode = "price"
    view._build_model_select("copilot")
    select = next(c for c in view.children if getattr(c, "custom_id", None) == "model_model_select_0")
    assert [o.value for o in select.options] == ["pricy", "cheap-free", "mid", "unknown-one"]
    assert [o.description for o in select.options] == ["in $10.00 · out $20.00 · 200k ctx · current", "free · 128k ctx", "in $1.00 · out $3.00 · 1M ctx", "price unknown"]
def test_model_picker_sort_control():
    view = _picker_view()
    view._build_provider_select()
    select = next(c for c in view.children if getattr(c, "custom_id", None) == "model_sort_select")
    assert len(select.options) == 4
    assert [o.value for o in select.options] == ["catalog", "price", "name", "context"]
    default_opt = next(o for o in select.options if getattr(o, "default", False) is True)
    assert default_opt.value == view.sort_mode
    view.sort_mode = "price"
    view._build_provider_select()
    select = next(c for c in view.children if getattr(c, "custom_id", None) == "model_sort_select")
    default_opt = next(o for o in select.options if getattr(o, "default", False) is True)
    assert default_opt.value == "price"
def test_model_picker_broken_data_layer(monkeypatch):
    view = _picker_view()
    def boom(provider, model_ids): raise RuntimeError("boom")
    monkeypatch.setattr("hermes_cli.model_sort.picker_entries", boom)
    view.sort_mode = "price"
    view._build_model_select("copilot")
    select = next(c for c in view.children if getattr(c, "custom_id", None) == "model_model_select_0")
    assert [o.value for o in select.options] == ["pricy", "cheap-free", "mid", "unknown-one"]
    assert all(getattr(o, "description", None) is None for o in select.options)