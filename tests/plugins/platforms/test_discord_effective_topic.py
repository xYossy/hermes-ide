"""Discord threads expose their name as the effective chat topic."""
from types import SimpleNamespace

from plugins.platforms.discord.adapter import DiscordAdapter


class _Self:
    def __init__(self, forum=False):
        self._forum = forum

    def _is_forum_parent(self, channel):
        return self._forum


def test_plain_thread_name_becomes_topic():
    thread = SimpleNamespace(
        name="Xbox 360 emulator on Steam Deck",
        parent=SimpleNamespace(),
        type=SimpleNamespace(value=11),
    )
    assert (
        DiscordAdapter._get_effective_topic(_Self(forum=False), thread, is_thread=True)
        == "Xbox 360 emulator on Steam Deck"
    )


def test_forum_thread_keeps_parent_topic_over_name():
    parent = SimpleNamespace(topic="Forum description")
    thread = SimpleNamespace(name="Post title", parent=parent, type=SimpleNamespace(value=11))
    assert (
        DiscordAdapter._get_effective_topic(_Self(forum=True), thread, is_thread=True)
        == "Forum description"
    )
