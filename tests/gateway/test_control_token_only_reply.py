"""A reply that is only model special-token markup is an empty reply.

The transport strips control tokens at send time; deciding emptiness there left
the reply empty after every empty-response boundary had already accepted it as
text, so the user saw silence instead of the no-response explanation. The runner
must strip first.
"""

from types import SimpleNamespace

import pytest

from gateway.run_turn import GatewayTurnMixin


class _Runner(GatewayTurnMixin):
    def __init__(self):
        self.async_session_store = SimpleNamespace(clear_resume_pending=self._noop)

    async def _noop(self, *_a, **_k):
        return None

    async def _clear_restart_failure_count(self, *_a, **_k):
        return None


# Exact 52-character string the live turn produced (three closing DSML tags).
_TOKEN_ONLY = "</｜DSML｜ parameter>\n</｜DSML｜ invoke>\n</｜DSML｜ calls>"


@pytest.mark.asyncio
async def test_control_token_only_reply_is_treated_as_empty():
    runner = _Runner()
    agent_result = {"final_response": _TOKEN_ONLY, "messages": [], "api_calls": 1}
    source = SimpleNamespace(chat_id="c1", platform=SimpleNamespace(value="discord"))
    response, silent, _messages = await runner._hmwa_shape_agent_response(
        agent_result, source, history=[], session_entry=SimpleNamespace(session_id="s"),
        session_key=None, _quick_key=None, run_generation=0,
        _run_start_session_id="s", _platform_name="discord", _msg_start_time=0.0,
    )
    assert response.strip() != ""
    assert silent is False
    assert "no response was generated" in response


@pytest.mark.asyncio
async def test_normal_reply_comes_back_unchanged():
    runner = _Runner()
    agent_result = {"final_response": "done", "api_calls": 1}
    source = SimpleNamespace(chat_id="c1", platform=SimpleNamespace(value="discord"))
    response, silent, _messages = await runner._hmwa_shape_agent_response(
        agent_result, source, history=[], session_entry=SimpleNamespace(session_id="s"),
        session_key=None, _quick_key=None, run_generation=0,
        _run_start_session_id="s", _platform_name="discord", _msg_start_time=0.0,
    )
    assert response == "done"
