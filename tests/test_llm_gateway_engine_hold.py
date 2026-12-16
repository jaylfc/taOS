"""A chat request for an engine the GPU broker holds waits for it (503 engine_held + Retry-After)."""
from __future__ import annotations

import types

import httpx
import pytest

from tinyagentos.llm_gateway import engine_hold, forward
from tinyagentos.llm_gateway.errors import GatewayError
from tinyagentos.llm_gateway.resolve import Route

OK = {"id": "x", "object": "chat.completion", "choices": [{"index": 0, "finish_reason": "stop",
                                                           "message": {"role": "assistant", "content": "hi"}}],
      "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}
HELD = {"error": {"message": "engine held by a GPU job", "type": "api_error", "code": "engine_held"}}


def _route():
    return Route(model_name="m", provider="openai", upstream_model="m", api_base="http://strata.test/v1",
                 api_key_ref=None, backend_name="strata", backend_type="openai-compatible")


class Clock:
    """Fake time: sleeping advances it, so waits cost nothing."""

    def __init__(self):
        self.now, self.sleeps = 1000.0, []

    def monotonic(self):
        return self.now

    async def sleep(self, s):
        self.sleeps.append(s)
        self.now += s


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(engine_hold, "_monotonic", c.monotonic)
    monkeypatch.setattr(engine_hold, "_sleep", c.sleep)
    return c


def _serve(monkeypatch, answers):
    """answers: list of (status, body, headers); the last repeats."""
    seen = {"n": 0}

    def handler(req):
        i = min(seen["n"], len(answers) - 1)
        seen["n"] += 1
        status, body, headers = answers[i]
        if body is None:
            return httpx.Response(status, headers=headers)
        return httpx.Response(status, json=body, headers=headers)

    real = httpx.AsyncClient

    class Patched(real):
        def __init__(self, *a, **kw):
            kw["transport"] = httpx.MockTransport(handler)
            super().__init__(*a, **kw)

    monkeypatch.setattr(httpx, "AsyncClient", Patched)
    return seen


@pytest.mark.asyncio
async def test_chat_during_hold_waits_then_succeeds(monkeypatch, clock):
    held = (503, HELD, {"Retry-After": "5"})
    seen = _serve(monkeypatch, [held] * 8 + [(200, OK, {})])  # more than the old failover limit
    out = await forward.chat_completion([_route()], {"model": "m", "messages": [{"role": "user", "content": "x"}]},
                                        "agent:a", types.SimpleNamespace())
    assert out["choices"][0]["message"]["content"] == "hi"
    assert seen["n"] == 9
    assert all(0 < s <= 10 for s in clock.sleeps) and len(clock.sleeps) == 8  # honours Retry-After, never above 10 s


@pytest.mark.asyncio
async def test_long_retry_after_is_rechecked_every_ten_seconds(monkeypatch, clock):
    _serve(monkeypatch, [(503, HELD, {"Retry-After": "55"})] * 2 + [(200, OK, {})])
    await forward.chat_completion([_route()], {"model": "m", "messages": [{"role": "user", "content": "x"}]},
                                  "agent:a", types.SimpleNamespace())
    assert clock.sleeps == [10.0, 10.0]


@pytest.mark.asyncio
async def test_wait_is_capped_by_the_request_timeout(monkeypatch, clock):
    seen = _serve(monkeypatch, [(503, HELD, {"Retry-After": "10"})])
    with pytest.raises(GatewayError) as ei:
        await forward.chat_completion([_route()], {"model": "m", "messages": [{"role": "user", "content": "x"}]},
                                      "agent:a", types.SimpleNamespace())
    assert ei.value.status == 503 and ei.value.code == "engine_held"
    assert ei.value.headers and "retry-after" in {k.lower() for k in ei.value.headers}
    assert sum(clock.sleeps) <= engine_hold.MAX_WAIT_S and seen["n"] > 3


@pytest.mark.asyncio
async def test_other_503_still_fails_over_without_waiting(monkeypatch, clock):
    _serve(monkeypatch, [(503, {"error": {"message": "overloaded", "code": "overloaded"}}, {})])
    with pytest.raises(GatewayError) as ei:
        await forward.chat_completion([_route()], {"model": "m", "messages": [{"role": "user", "content": "x"}]},
                                      "agent:a", types.SimpleNamespace())
    assert ei.value.status >= 500 and ei.value.code != "engine_held" and clock.sleeps == []


@pytest.mark.asyncio
async def test_streaming_chat_during_hold_waits_then_streams(monkeypatch, clock):
    sse = b'data: {"choices":[{"index":0,"delta":{"content":"hi"}}]}\n\ndata: [DONE]\n\n'

    def handler(req):
        handler.n += 1
        if handler.n <= 3:
            return httpx.Response(503, json=HELD, headers={"Retry-After": "4"})
        return httpx.Response(200, stream=httpx.ByteStream(sse), headers={"content-type": "text/event-stream"})

    handler.n = 0
    real = httpx.AsyncClient

    class Patched(real):
        def __init__(self, *a, **kw):
            kw["transport"] = httpx.MockTransport(handler)
            super().__init__(*a, **kw)

    monkeypatch.setattr(httpx, "AsyncClient", Patched)
    body = {"model": "m", "stream": True, "messages": [{"role": "user", "content": "x"}]}
    resp = await forward.chat_completion_stream([_route()], body, "agent:a", types.SimpleNamespace())
    chunks = [c if isinstance(c, bytes) else c.encode() async for c in resp.body_iterator]
    assert resp.status_code == 200 and b"hi" in b"".join(chunks) and clock.sleeps == [4.0, 4.0, 4.0]
