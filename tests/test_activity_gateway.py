"""Requests through the gateway show in the activity feed, an answer only when there was one."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
import respx

from test_anthropic_gateway import DOC_TEXT_STREAM, UPSTREAM_CHAT, _anthropic_response, _chat, _gateway_app, _post, _stream_body
from test_llm_gateway import OPENAI_COMPAT
from test_llm_gateway import UPSTREAM_CHAT as LOCAL_CHAT
from tinyagentos.llm_gateway import forward
from tinyagentos.model_activity import REQUEST_FINISH, REQUEST_START

SSE = {"content-type": "text/event-stream"}


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize("answer, stream, kinds", [
    (httpx.Response(200, json=_anthropic_response()), False, ["request", "answer"]),
    (httpx.Response(200, content=_stream_body(DOC_TEXT_STREAM), headers=SSE), True, ["request", "answer"]),
    (httpx.Response(400, json={"error": {"message": "no"}}), False, ["request"]),
])
async def test_asked_and_answered(tmp_path_factory, answer, stream, kinds):
    app, session = await _gateway_app(tmp_path_factory)
    respx.post(UPSTREAM_CHAT).mock(return_value=answer)
    (await _post(app, session, _chat(stream=stream))).read()
    pulses = app.state.activity_feed.pulses()
    assert [p.kind for p in pulses] == kinds and {p.service for p in pulses} == {"model:claude-x"}


async def _watched(tmp_path_factory, monkeypatch, backends=None):
    """The app with the notices of spend, trace and lifecycle watched."""
    app, session = await _gateway_app(tmp_path_factory, backends)
    trace, spend = AsyncMock(), MagicMock()
    monkeypatch.setattr(forward, "_record_trace", trace)
    monkeypatch.setattr(forward, "_record_spend", spend)
    app.state.lifecycle_manager, app.state.model_activity = MagicMock(), MagicMock()
    return app, session, trace, spend


def _others_as_ever(app, trace, spend, backend, status="success", spent=1):
    assert trace.await_count == 1 and trace.await_args.args[9] == status
    assert spend.call_count == spent  # an estimate, unless the usage came and has no price
    app.state.lifecycle_manager.notify_task_complete.assert_called_once_with(backend)


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize("answer, stream, status, spent", [
    (httpx.Response(200, json={"type": "error", "error": {"message": "overloaded"}}), False, "success", 1),
    (httpx.Response(200, content=_stream_body(DOC_TEXT_STREAM[:-1]), headers=SSE), True, "failure", 0),
])
async def test_no_answer_from_anthropic_and_the_rest_as_ever(tmp_path_factory, monkeypatch, answer, stream, status, spent):
    app, session, trace, spend = await _watched(tmp_path_factory, monkeypatch)
    respx.post(UPSTREAM_CHAT).mock(return_value=answer)
    (await _post(app, session, _chat(stream=stream))).read()
    _others_as_ever(app, trace, spend, "claude-cloud", status, spent)
    assert [p.kind for p in app.state.activity_feed.pulses()] == ["request"]


_PART = 'data: {"choices": [{"index": 0, "delta": {"content": "hal"}, "finish_reason": null}]}\n\n'
_FINISH = 'data: {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}\n\n'


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize("answer, stream, kinds", [
    (httpx.Response(200, content=_PART, headers=SSE), True, ["request"]),
    (httpx.Response(200, content=_PART + _FINISH, headers=SSE), True, ["request", "answer"]),
    (httpx.Response(200, content=_PART + "data: [DONE]\n\n", headers=SSE), True, ["request", "answer"]),
    (httpx.Response(200, json={"error": {"message": "overloaded"}}), False, ["request"]),
])
async def test_an_openai_answer_counts_only_when_it_came(tmp_path_factory, monkeypatch, answer, stream, kinds):
    app, session, trace, spend = await _watched(tmp_path_factory, monkeypatch, [OPENAI_COMPAT])
    respx.post(LOCAL_CHAT).mock(return_value=answer)
    (await _post(app, session, _chat("qwen3-8b", stream=stream))).read()
    _others_as_ever(app, trace, spend, "local-llama")
    records = app.state.model_activity.record.call_args_list
    assert [c.args[0] for c in records] == [REQUEST_START, REQUEST_FINISH]
    assert records[1].kwargs["reason"] is None
    assert [p.kind for p in app.state.activity_feed.pulses()] == kinds
