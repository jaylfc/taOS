"""Requests to Anthropic through the gateway show in the activity feed."""
from __future__ import annotations

import httpx
import pytest
import respx

from test_anthropic_gateway import DOC_TEXT_STREAM, UPSTREAM_CHAT, _anthropic_response, _chat, _gateway_app, _post, _stream_body


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize("answer, stream, kinds", [
    (httpx.Response(200, json=_anthropic_response()), False, ["request", "answer"]),
    (httpx.Response(200, content=_stream_body(DOC_TEXT_STREAM), headers={"content-type": "text/event-stream"}),
     True, ["request", "answer"]),
    (httpx.Response(400, json={"error": {"message": "no"}}), False, ["request"]),
])
async def test_asked_and_answered(tmp_path_factory, answer, stream, kinds):
    app, session = await _gateway_app(tmp_path_factory)
    respx.post(UPSTREAM_CHAT).mock(return_value=answer)
    (await _post(app, session, _chat(stream=stream))).read()
    pulses = app.state.activity_feed.pulses()
    assert [p.kind for p in pulses] == kinds and {p.service for p in pulses} == {"model:claude-x"}
