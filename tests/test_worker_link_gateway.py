"""The LLM gateway reaches a chat backend on a cluster worker through a
``taos-worker://`` api_base (tsk-aytibe), and a worker with no live link is an
upstream error, never a crash. In-process only (tests/helpers/worker_link_harness.py)."""
from __future__ import annotations

import asyncio
import json
import types

import pytest

from helpers.worker_link_harness import Bridge, make_controller, make_identity, sleeper

KEY = bytes(range(32))
OK = {"id": "x", "object": "chat.completion", "choices": [{"index": 0, "finish_reason": "stop",
                                                           "message": {"role": "assistant", "content": "hi"}}],
      "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}
BODY = {"model": "m", "messages": [{"role": "user", "content": "x"}]}


def _route(worker: str):
    from tinyagentos.llm_gateway.resolve import Route
    return Route(model_name="m", provider="openai", upstream_model="m",
                 api_base=f"taos-worker://{worker}/svc-chat/v1", api_key_ref=None,
                 backend_name=f"chat-on-{worker}", backend_type="openai-compatible")


@pytest.mark.asyncio
async def test_chat_completion_goes_over_the_worker_link(tmp_path):
    from tinyagentos.llm_gateway import forward
    from tinyagentos.worker.link import LinkResponse, WorkerLink
    app, registry = make_controller(make_identity()[0], {"w1": KEY})
    seen = []

    async def handler(req):
        seen.append((req.method, req.service, req.path, json.loads(req.body)["model"]))
        return LinkResponse(200, {"content-type": "application/json"}, json.dumps(OK).encode())

    link = WorkerLink("http://controller.test", "w1", KEY, tmp_path, handler=handler, connect=Bridge(app),
                      sleep=sleeper([], block_after=0), jitter=lambda: 0.0)
    task = asyncio.create_task(link.run())
    assert await registry.wait_for("w1", 1.0) is not None
    out = await forward.chat_completion([_route("w1")], BODY, "agent:a", types.SimpleNamespace())
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert out["choices"][0]["message"]["content"] == "hi"
    assert seen == [("POST", "svc-chat", "/v1/chat/completions", "m")]


@pytest.mark.asyncio
async def test_worker_without_a_link_is_an_upstream_error_not_a_crash(monkeypatch):
    from tinyagentos.cluster import worker_link_transport
    from tinyagentos.llm_gateway import forward
    from tinyagentos.llm_gateway.errors import GatewayError
    make_controller(make_identity()[0], {})
    monkeypatch.setattr(worker_link_transport, "DEFAULT_CONNECT_S", 0.05)
    monkeypatch.setattr(forward, "TIMEOUT", __import__("httpx").Timeout(5.0, connect=0.05))
    forward._clear_cooldowns()
    with pytest.raises(GatewayError) as exc:
        await asyncio.wait_for(
            forward.chat_completion([_route("gone")], BODY, "agent:a", types.SimpleNamespace()), 5.0)
    forward._clear_cooldowns()
    assert exc.value.status in (502, 503, 504)


@pytest.mark.asyncio
@pytest.mark.parametrize("kind,call", [
    ("strata-ctl", lambda a: a.status()),
    ("comfyui", lambda a: a.checkpoints()),
    ("comfyui", lambda a: a.status()),
])
async def test_adapters_keep_the_worker_named_error_type(kind, call):
    """The broker's two-phase handling (tsk-mpmdr4) needs WorkerUnreachable
    itself, not a plain EngineError that only mentions it in the text."""
    from tinyagentos.cluster.worker_link import WorkerUnreachable
    from tinyagentos.gpu_broker.adapters import ComfyUIAdapter, StrataCtlAdapter
    from tinyagentos.gpu_broker.registry import parse_engine_specs
    _, registry = make_controller(make_identity()[0], {})

    async def no_link(host, timeout):
        return None

    registry.wait_for = no_link
    spec = parse_engine_specs({"gpu_engines": [
        {"name": "e", "kind": kind, "url": "taos-worker://w7/svc-e", "worker": "w7"}]})[0]
    adapter = StrataCtlAdapter(spec, "tok") if kind == "strata-ctl" else ComfyUIAdapter(spec)
    with pytest.raises(WorkerUnreachable) as exc:
        await asyncio.wait_for(call(adapter), 5.0)
    assert exc.value.worker == "w7"


@pytest.mark.asyncio
async def test_a_worker_name_with_a_space_is_reachable_by_worker_url(tmp_path):
    """URL parsing percent-encodes a space in the host; the transport must
    still find the worker the name in ``worker_url`` was built from."""
    from tinyagentos.cluster.link_frames import worker_url
    from tinyagentos.cluster.worker_link_transport import make_http_client
    from tinyagentos.worker.link import LinkResponse, WorkerLink
    app, registry = make_controller(make_identity()[0], {"Living Room PC": KEY})

    async def handler(req):
        return LinkResponse(200, {}, b"found")

    link = WorkerLink("http://controller.test", "Living Room PC", KEY, tmp_path, handler=handler,
                      connect=Bridge(app), sleep=sleeper([], block_after=0), jitter=lambda: 0.0)
    task = asyncio.create_task(link.run())
    assert await registry.wait_for("Living Room PC", 1.0) is not None
    async with make_http_client(timeout=__import__("httpx").Timeout(5.0, connect=0.2)) as c:
        r = await asyncio.wait_for(c.get(worker_url("Living Room PC", "svc-x", "/ping")), 2.0)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert r.content == b"found"
