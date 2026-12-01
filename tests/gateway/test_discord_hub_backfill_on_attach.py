"""A gateway attach reconciles Discord history; a hub connect is not a gateway restart.

The hub owns discord.py, so the adapter's ``on_ready`` fires once per hub connect.
A gateway restart never reaches it, and the hub only holds events it could not
deliver at all — a message routed to a draining predecessor that then died is
delivered-then-lost. The scan therefore has to be kicked on every attach.
"""

import types
from pathlib import Path

import pytest

from plugins.platforms.discord.hub import DiscordHubServer


class _FakeRouter:
    def __init__(self, calls):
        self._calls = calls

    async def replay_undelivered(self):
        self._calls.append("replay")
        return 0


class _FakeAdapter:
    def __init__(self, calls, *, enabled=True, extra=None):
        self._calls = calls
        self._enabled = enabled
        self.config = types.SimpleNamespace(extra={} if extra is None else extra)

    def _missed_message_backfill_enabled(self):
        return self._enabled

    def _ensure_missed_message_backfill_task(self):
        self._calls.append("backfill")
        return None


class _FakeClient:
    def __init__(self, calls):
        self.router = _FakeRouter(calls)


def _server(tmp_path: Path) -> DiscordHubServer:
    return DiscordHubServer(tmp_path / "hub.sock")


@pytest.mark.asyncio
async def test_attach_kicks_backfill_after_replaying_undelivered(tmp_path):
    calls = []
    server = _server(tmp_path)
    server._adapters["tok"] = _FakeAdapter(calls)

    await server._after_client_attached(_FakeClient(calls), "tok")

    assert calls == ["replay", "backfill"]


@pytest.mark.asyncio
async def test_attach_skips_backfill_when_disabled(tmp_path):
    calls = []
    server = _server(tmp_path)
    server._adapters["tok"] = _FakeAdapter(calls, enabled=False)

    await server._after_client_attached(_FakeClient(calls), "tok")

    assert calls == ["replay"]


@pytest.mark.asyncio
async def test_attach_survives_an_adapter_without_the_backfill_surface(tmp_path):
    calls = []
    server = _server(tmp_path)
    server._adapters["tok"] = object()

    await server._after_client_attached(_FakeClient(calls), "tok")

    assert calls == ["replay"]


@pytest.mark.asyncio
async def test_a_failing_backfill_kick_does_not_break_the_attach(tmp_path):
    class _Exploding(_FakeAdapter):
        def _ensure_missed_message_backfill_task(self):
            raise RuntimeError("boom")

    calls = []
    server = _server(tmp_path)
    server._adapters["tok"] = _Exploding(calls)

    await server._after_client_attached(_FakeClient(calls), "tok")

    assert calls == ["replay"]


@pytest.mark.asyncio
async def test_attach_without_a_router_still_kicks_backfill(tmp_path):
    calls = []
    server = _server(tmp_path)
    server._adapters["tok"] = _FakeAdapter(calls)

    class _Routerless:
        router = None

    await server._after_client_attached(_Routerless(), "tok")

    assert calls == ["backfill"]


def test_reattach_takes_the_attaching_gateways_backfill_config(tmp_path):
    server = _server(tmp_path)
    adapter = _FakeAdapter([], extra={"missed_message_backfill": {"enabled": True, "channels": "1"}})
    incoming = types.SimpleNamespace(
        extra={"missed_message_backfill": {"enabled": True, "window_seconds": 3600}}
    )

    server._refresh_attach_config(adapter, incoming)

    assert adapter.config.extra["missed_message_backfill"] == {
        "enabled": True,
        "window_seconds": 3600,
    }


def test_reattach_drops_a_backfill_pin_the_gateway_no_longer_sets(tmp_path):
    """A removed config key must not survive on the reused hub adapter."""
    server = _server(tmp_path)
    adapter = _FakeAdapter([], extra={"missed_message_backfill": {"channels": "1"}, "keep": True})

    server._refresh_attach_config(adapter, types.SimpleNamespace(extra={"keep": True}))

    assert "missed_message_backfill" not in adapter.config.extra
    assert adapter.config.extra["keep"] is True


def test_refresh_leaves_other_keys_alone(tmp_path):
    server = _server(tmp_path)
    adapter = _FakeAdapter([], extra={"free_response_channels": "1,2"})

    server._refresh_attach_config(
        adapter, types.SimpleNamespace(extra={"free_response_channels": "9"}),
    )

    assert adapter.config.extra["free_response_channels"] == "1,2"
