"""A mid-turn /steer after a pre_turn_end nudge must not have its answer replaced.

The pre_turn_end continuation branch stashes the answer composed before the
synthetic nudge and restores it at the end of the loop. A real user /steer
arriving during that continuation is newer user input, so the continuation's
answer to it must win; the restore is skipped when a steer row lands after the
nudge row.
"""

from __future__ import annotations

from agent.conversation_loop import _steer_row_after
from agent.prompt_builder import STEER_MARKER_OPEN, steer_user_row


def test_steer_user_row_after_idx_is_detected():
    messages = [
        {"role": "user", "content": "hi"},
        {"role": "user", "content": "synthetic nudge", "_pre_turn_end_synthetic": True},
        steer_user_row("actually, change of plan"),
    ]
    assert _steer_row_after(messages, 2) is True


def test_normal_user_row_after_idx_is_not_a_steer():
    messages = [
        {"role": "user", "content": "hi"},
        {"role": "user", "content": "synthetic nudge", "_pre_turn_end_synthetic": True},
        {"role": "user", "content": "normal follow-up"},
    ]
    assert _steer_row_after(messages, 2) is False


def test_steer_marker_in_tool_message_content_is_detected():
    messages = [
        {"role": "user", "content": "hi"},
        {"role": "user", "content": "synthetic nudge", "_pre_turn_end_synthetic": True},
        {"role": "tool", "content": f"output\n{STEER_MARKER_OPEN}\nsteer text"},
    ]
    assert _steer_row_after(messages, 2) is True


def test_steer_row_before_start_idx_is_ignored():
    messages = [
        steer_user_row("earlier steer"),
        {"role": "user", "content": "synthetic nudge", "_pre_turn_end_synthetic": True},
    ]
    assert _steer_row_after(messages, 2) is False


def test_steer_marker_in_multimodal_block_is_detected():
    messages = [
        {"role": "user", "content": "synthetic nudge", "_pre_turn_end_synthetic": True},
        {"role": "user", "content": [{"type": "text", "text": f"{STEER_MARKER_OPEN}\nnew"}]},
    ]
    assert _steer_row_after(messages, 1) is True
