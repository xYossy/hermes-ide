"""Discord rename contracts: change-detection and 429 posture.

Discord allows 2 renames per 10 minutes per channel, so a rename whose target
equals the current name must issue no PATCH at all, and the category — touched
every tick — treats a 429 as a skip rather than a failure.
"""

from __future__ import annotations

import pytest

from conftest import FAKE_TOKEN_VALUE

from plugins.speed_channels.core import (
    DISCORD_TOKEN_ENV_KEY,
    SpeedChannelsError,
    discord_headers,
    discord_token,
    rename_channel,
)


def test_matching_name_issues_no_patch(hermes, transport):
    headers = discord_headers()
    transport.channels["cp"]["name"] = "Power: 63W · 2/3 online"

    assert rename_channel("cp", "Power: 63W · 2/3 online", headers, http_fn=transport) == "unchanged"
    assert transport.patch_calls == 0


def test_changed_name_is_patched_once(hermes, transport):
    headers = discord_headers()

    assert rename_channel("cp", "Power: 63W · 2/3 online", headers, http_fn=transport) == "renamed"
    assert transport.patched == [("cp", "Power: 63W · 2/3 online")]
    # Second call with the now-current name converges without another PATCH.
    assert rename_channel("cp", "Power: 63W · 2/3 online", headers, http_fn=transport) == "unchanged"
    assert transport.patch_calls == 1


def test_category_429_is_a_skip_not_a_failure(hermes, transport):
    transport.patch_status = 429

    result = rename_channel(
        "cat", "Speeds • 33ms • 24/8 9:07am • Next: 9:12am", discord_headers(),
        skip_on_429=True, http_fn=transport,
    )
    assert result == "skipped"


def test_channel_429_still_raises(hermes, transport):
    """A downloader channel must not silently freeze on rate limit."""
    transport.patch_status = 429

    with pytest.raises(SpeedChannelsError, match="429"):
        rename_channel("cp", "Power: 63W · 2/3 online", discord_headers(), http_fn=transport)


def test_authorization_header_shape(hermes):
    headers = discord_headers()
    assert headers["Authorization"].startswith("Bot ")
    assert FAKE_TOKEN_VALUE in headers["Authorization"]


def _set_token_env_file(hermes, value):
    config = hermes / "config.yaml"
    config.write_text(
        config.read_text(encoding="utf-8")
        + "plugins:\n"
        "  entries:\n"
        "    speed_channels:\n"
        "      settings:\n"
        f"        token_env_file: {value}\n",
        encoding="utf-8",
    )


def test_token_comes_from_configured_env_file(hermes):
    fresh = "fresh-" + FAKE_TOKEN_VALUE
    (hermes / ".env").write_text(
        f"{DISCORD_TOKEN_ENV_KEY}={fresh}\n", encoding="utf-8"
    )
    _set_token_env_file(hermes, ".env")

    assert discord_token() == fresh
    assert discord_headers()["Authorization"] == "Bot " + fresh


def test_token_defaults_to_secrets_discord_env_when_unset(hermes):
    assert discord_token() == FAKE_TOKEN_VALUE


def test_missing_key_error_never_contains_the_token_value(hermes):
    (hermes / ".env").write_text(f"OTHER={FAKE_TOKEN_VALUE}\n", encoding="utf-8")
    _set_token_env_file(hermes, ".env")

    with pytest.raises(SpeedChannelsError, match="missing") as exc_info:
        discord_token()
    assert FAKE_TOKEN_VALUE not in str(exc_info.value)
