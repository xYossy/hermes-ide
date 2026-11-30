"""Delivery must never land in a generation whose gateway process is gone.

A SIGKILLed gateway can leave its hub socket open long enough that the write
succeeds into a buffer nobody reads. The event is then consumed without an
exception and never reaches the router, which is how a message typed during a
restart window disappears while the bot looks healthy.

Behavior contract:
- a generation whose recorded PID is provably gone is dropped BEFORE delivery
  and the event re-routes to a live generation;
- ownership by that dead generation does not protect it;
- a generation with no recorded PID keeps the historical behavior (unknown
  counts as alive, so it is never dropped blind).
"""

import asyncio
import os

from plugins.platforms.discord.hub import DiscordSessionRouter

_DEAD_PID = 2 ** 22 + 987654


class FakeHub:
    def __init__(self):
        self.router = DiscordSessionRouter()
        self.received = {}

    def attach(self, generation, pid=None):
        self.received.setdefault(generation, [])

        async def deliver(session_key, record):
            self.received[generation].append(record)

        self.router.attach(generation, deliver, gateway_pid=pid)

    def detach(self, generation):
        self.router.detach(generation)


def run(coro):
    return asyncio.run(coro)


def test_owner_with_gone_pid_is_dropped_before_delivery():
    hub = FakeHub()
    hub.attach("dead", pid=_DEAD_PID)
    hub.attach("live", pid=os.getpid())
    hub.router._owners["sk"] = "dead"

    routed = run(hub.router.route("sk", {"session_key": "sk", "message_id": "m-1"}))

    assert routed == "live"
    assert hub.received["dead"] == []
    assert [row.get("message_id") for row in hub.received["live"]] == ["m-1"]


def test_generation_without_recorded_pid_is_not_dropped():
    hub = FakeHub()
    hub.attach("nopid", pid=None)
    hub.router._owners["sk"] = "nopid"

    routed = run(hub.router.route("sk", {"session_key": "sk", "message_id": "m-2"}))

    assert routed == "nopid"
    assert [row.get("message_id") for row in hub.received["nopid"]] == ["m-2"]
