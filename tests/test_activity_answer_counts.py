"""Activity feed: an answer is counted once, and only when it really came."""
from __future__ import annotations

import httpx
import pytest
import respx

from test_activity_gateway import SSE, _FINISH, _PART, _others_as_ever, _watched
from test_anthropic_gateway import DOC_TEXT_STREAM, UPSTREAM_CHAT, _anthropic_response, _chat, _post, _stream_body
from test_llm_gateway import OPENAI_COMPAT
from test_llm_gateway import UPSTREAM_CHAT as LOCAL_CHAT

_ERROR_CHUNK = 'data: {"error": {"message": "overloaded", "type": "api_error"}}\n\n'
_CHOICE_ERROR = 'data: {"choices": [{"index": 0, "delta": {}, "finish_reason": "error"}]}\n\n'
_DONE = "data: [DONE]\n\n"


def _kinds(app):
    return [p.kind for p in app.state.activity_feed.pulses()]


@pytest.mark.asyncio
@respx.mock
async def test_a_200_answer_with_an_error_in_its_choice_is_no_answer(tmp_path_factory, monkeypatch):
    app, session, trace, spend = await _watched(tmp_path_factory, monkeypatch, [OPENAI_COMPAT])
    body = {"choices": [{"index": 0, "message": {"role": "assistant", "content": None}, "error": {"message": "no"}}]}
    respx.post(LOCAL_CHAT).mock(return_value=httpx.Response(200, json=body))
    r = await _post(app, session, _chat("qwen3-8b"))
    assert r.status_code == 200 and r.json() == body
    _others_as_ever(app, trace, spend, "local-llama")
    assert _kinds(app) == ["request"]


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize("stream, answers", [
    (_PART + _ERROR_CHUNK + _DONE, 0),
    (_PART + _CHOICE_ERROR + _DONE, 0),
    (_PART + _FINISH + _DONE, 1),
])
async def test_a_stream_that_said_error_is_no_answer_even_after_done(tmp_path_factory, monkeypatch, stream, answers):
    app, session, trace, spend = await _watched(tmp_path_factory, monkeypatch, [OPENAI_COMPAT])
    respx.post(LOCAL_CHAT).mock(return_value=httpx.Response(200, content=stream, headers=SSE))
    (await _post(app, session, _chat("qwen3-8b", stream=True))).read()
    _others_as_ever(app, trace, spend, "local-llama")
    assert _kinds(app) == ["request"] + ["answer"] * answers


@pytest.mark.asyncio
@respx.mock
async def test_an_anthropic_answer_that_cannot_be_converted_is_no_answer(tmp_path_factory, monkeypatch):
    from tinyagentos.llm_gateway.forward import _clear_cooldowns

    _clear_cooldowns()
    app, session, trace, spend = await _watched(tmp_path_factory, monkeypatch)
    respx.post(UPSTREAM_CHAT).mock(return_value=httpx.Response(
        200, json=_anthropic_response([{"type": "text", "text": 5}])))
    with pytest.raises(TypeError):
        await _post(app, session, _chat())
    assert _kinds(app) == ["request"]


class _ThenReadError(httpx.AsyncByteStream):
    """Sends the whole stream, then the connection drops on the next read."""

    def __init__(self, body: bytes):
        self._body = body

    async def __aiter__(self):
        yield self._body
        raise httpx.ReadError("connection reset after the end")

    async def aclose(self) -> None:
        pass


@pytest.mark.asyncio
@respx.mock
async def test_an_anthropic_stream_that_drops_after_message_stop_is_one_answer(tmp_path_factory, monkeypatch):
    from tinyagentos.llm_gateway.forward import _clear_cooldowns

    _clear_cooldowns()
    app, session, trace, spend = await _watched(tmp_path_factory, monkeypatch)
    respx.post(UPSTREAM_CHAT).mock(return_value=httpx.Response(
        200, stream=_ThenReadError(_stream_body(DOC_TEXT_STREAM)), headers=SSE))
    with pytest.raises(httpx.ReadError):
        (await _post(app, session, _chat(stream=True))).read()
    assert _kinds(app) == ["request", "answer"]
    app.state.lifecycle_manager.notify_task_complete.assert_not_called()
