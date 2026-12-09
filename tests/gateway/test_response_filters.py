from gateway.response_filters import (
    is_autonomous_silence_response,
    is_intentional_silence_agent_result,
    is_intentional_silence_response,
    strip_model_control_tokens,
)


def test_exact_silence_tokens_are_intentional_silence():
    for token in ("[SILENT]", " SILENT ", "NO_REPLY", "no reply"):
        assert is_intentional_silence_response(token)


def test_autonomous_silence_accepts_marker_with_own_line_note():
    """The loose rule for cron/webhook lanes: marker + explanation suppresses."""
    assert is_autonomous_silence_response("[SILENT]")
    assert is_autonomous_silence_response("[SILENT]\n\nNothing new this tick.")
    assert is_autonomous_silence_response("2 deals filtered\n\n[SILENT]")
    assert is_autonomous_silence_response("no_reply\nduplicate inbound, already handled")
    assert is_autonomous_silence_response("[SILENT] No changes detected")


def test_translated_sentinel_is_silence_in_every_form_the_english_one_is():
    """#110935: a lane that answers the cron instruction in its own language translates the
    sentinel; ``[静默]`` must suppress delivery exactly like ``[SILENT]`` (exact, own-line note,
    reordered lines, bracketless, edge punctuation)."""
    assert is_intentional_silence_response("[静默]")
    assert is_intentional_silence_response("**沉默**")
    assert is_autonomous_silence_response("[静默]\n\nNothing new this tick.")
    assert is_autonomous_silence_response("2 deals filtered\n\n[沉默]")
    assert is_autonomous_silence_response("静默")


def test_prose_mentioning_the_translated_sentinel_is_delivered():
    assert not is_intentional_silence_response("status: 静默 means the lane is quiet")
    assert not is_autonomous_silence_response("the lane said 静默 mid-sentence and kept talking")


def test_autonomous_lane_agrees_with_interactive_lane_on_cjk_punctuation_variants():
    """A Chinese lane emits fullwidth brackets or a trailing ``。``; cron/webhook must suppress
    exactly what the interactive predicate suppresses, or the two lanes drift on the new tokens."""
    for variant in ("【静默】", "静默。", "【沉默】", "沉默。", "**[静默]**", "NO_REPLY."):
        assert is_intentional_silence_response(variant)
        assert is_autonomous_silence_response(variant) == is_intentional_silence_response(variant), variant


def test_model_control_token_markup_is_stripped():
    bar = "\uff5c"
    leaked = f"💬 </{bar}DSML{bar} parameter>\n</{bar}DSML{bar} invoke>\n</{bar}DSML{bar} calls>"
    assert strip_model_control_tokens(leaked).strip() == "💬"
    assert strip_model_control_tokens(f"before <{bar}end{bar}> after") == "before  after"


def test_plain_text_and_ascii_markup_are_untouched():
    assert strip_model_control_tokens("a < b and c > d") == "a < b and c > d"
    assert strip_model_control_tokens("") == ""
    assert strip_model_control_tokens("no markup here") == "no markup here"


def test_ascii_control_token_is_stripped():
    assert strip_model_control_tokens("answer<|im_end|>") == "answer"


def test_markup_only_final_sends_nothing():
    """A reply made only of model control tokens must produce no message and no fallback banner."""
    import asyncio
    from types import SimpleNamespace

    from gateway.platforms.base import BasePlatformAdapter

    class _Adapter:
        name = "discord"

        async def send(self, **kwargs):
            raise AssertionError("nothing should be sent for a markup-only final")

    class _Host:
        def _final_delivery_adapter(self, source):
            return _Adapter()

    bar = "\uff5c"
    text = f"</{bar}DSML{bar} parameter>\n</{bar}DSML{bar} invoke>\n</{bar}DSML{bar} calls>"
    event = SimpleNamespace(source=SimpleNamespace(chat_id="1", platform="discord"))
    result, adapter = asyncio.run(
        BasePlatformAdapter.send_final_ledgered(_Host(), event, "k", text, {}, reply_to=None))
    assert result.success is True
    assert result.message_id is None
    assert adapter.name == "discord"
