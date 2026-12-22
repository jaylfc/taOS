"""Strata's ``X-Strata-Priority`` / ``X-Client`` headers through the gateway.

The real app and the real routes; only the upstream is faked (respx). A
backend is Strata when its config entry says ``engine: strata``. Both headers
reach such a backend and nothing else, also after failover.
"""
# ruff: noqa: F811 - pytest fixtures imported from test_llm_gateway
from __future__ import annotations

import httpx
import pytest
import respx
import yaml

from test_llm_gateway import (  # noqa: F401
    BASE,
    UPSTREAM,
    UPSTREAM_CHAT,
    _app,
    _ASYNC,
    _bare,
    _chat,
    _completion,
    _sse_chunk,
    _sse_done,
    client,
    gateway_client,
)
from tinyagentos.litellm_config import build_model_list
from tinyagentos.llm_gateway.auth import mint_gateway_key
from tinyagentos.llm_gateway.listener import create_agent_listener_app

PRIORITY = "x-strata-priority"
NAME = "x-client"
CLOUD = "https://openrouter.test/api/v1"
CLOUD_CHAT = f"{CLOUD}/chat/completions"
URL = BASE + "/chat/completions"

STRATA = {
    "name": "coder-box",
    "type": "openai-compatible",
    "url": UPSTREAM,
    "engine": "strata",
    "models": [{"id": "coder"}],
    "priority": 1,
}
FALLBACK = {
    "name": "or-cloud",
    "type": "openrouter",
    "url": CLOUD,
    "models": [{"id": "coder"}],
    "api_key": "sk-or-test",
    "priority": 2,
}
BOTH_PATHS = pytest.mark.parametrize("stream", [False, True], ids=["json", "stream"])


def _use(client, *backends) -> None:
    _app(client).state.config.backends = [dict(b) for b in backends]


def _ok(url: str, stream: bool):
    if stream:
        reply = httpx.Response(200, content=_sse_chunk("hi") + _sse_done(),
                               headers={"content-type": "text/event-stream"})
    else:
        reply = httpx.Response(200, json=_completion("coder"))
    return respx.post(url).mock(return_value=reply)


def _session_name(client) -> str:
    return "user:" + _app(client).state.auth.find_user("admin")["id"]


async def _ask(client, stream: bool, headers=None, model="coder"):
    resp = await client.post(URL, json=_chat(model, stream=stream), headers=headers or {})
    assert resp.status_code == 200, resp.text
    return resp


def _sent(route) -> httpx.Headers:
    assert route.call_count == 1
    return route.calls.last.request.headers


@_ASYNC
@respx.mock
@BOTH_PATHS
@pytest.mark.parametrize("value", ["interactive", "Interactive", "INTERACTIVE"])
async def test_priority_and_client_reach_strata(client, stream, value):
    _use(client, STRATA)
    upstream = _ok(UPSTREAM_CHAT, stream)
    await _ask(client, stream, {"X-Strata-Priority": value})
    assert _sent(upstream)[PRIORITY] == "interactive"
    assert _sent(upstream)[NAME] == _session_name(client)


@_ASYNC
@respx.mock
@BOTH_PATHS
async def test_no_priority_asked_sends_only_the_client_name(client, stream):
    _use(client, STRATA)
    upstream = _ok(UPSTREAM_CHAT, stream)
    await _ask(client, stream)
    assert PRIORITY not in _sent(upstream)
    assert _sent(upstream)[NAME] == _session_name(client)


@_ASYNC
@respx.mock
@BOTH_PATHS
@pytest.mark.parametrize("value", [
    "high", "normal", "", "interactive-ish", "interactive, interactive",
    "interactive\r\nX-Evil: 1", "interactive\nX-Evil: 1",
], ids=["high", "normal", "empty", "suffix", "list", "crlf", "lf"])
async def test_any_other_priority_value_is_dropped(client, stream, value):
    _use(client, STRATA)
    upstream = _ok(UPSTREAM_CHAT, stream)
    await _ask(client, stream, {"X-Strata-Priority": value})
    sent = _sent(upstream)
    assert PRIORITY not in sent
    assert "x-evil" not in sent
    assert sent[NAME] == _session_name(client)


@_ASYNC
@respx.mock
@BOTH_PATHS
async def test_a_client_sent_x_client_is_ignored(client, stream):
    _use(client, STRATA)
    upstream = _ok(UPSTREAM_CHAT, stream)
    await _ask(client, stream, {"X-Client": "somebody-else"})
    assert _sent(upstream).get_list(NAME) == [_session_name(client)]


@_ASYNC
@respx.mock
@BOTH_PATHS
@pytest.mark.parametrize("bound_to,expected", [
    ("builder-1", "builder-1"),
    ("bad name\r\nX-Evil: 1", "bad_name__X-Evil:_1"),
    ("caf\u00e9-bot", "caf_-bot"),
    ("a" * 300, "a" * 64),
], ids=["plain", "crlf", "non-ascii", "long"])
async def test_agent_through_the_listener(client, stream, bound_to, expected):
    """The path agent containers use: the agent listener and a gateway key."""
    app = _app(client)
    _use(client, STRATA)
    key = mint_gateway_key(bound_to=bound_to, kind="agent", allowed_models=["coder"],
                           data_dir=app.state.data_dir)
    upstream = _ok(UPSTREAM_CHAT, stream)
    async with _bare(create_agent_listener_app(app)) as agent:
        resp = await agent.post("/v1/chat/completions", json=_chat("coder", stream=stream), headers={
            "Authorization": f"Bearer {key}",
            "X-Strata-Priority": "interactive",
            "X-Client": "somebody-else",
        })
    assert resp.status_code == 200, resp.text
    sent = _sent(upstream)
    assert sent[PRIORITY] == "interactive"
    assert sent.get_list(NAME) == [expected]
    assert "x-evil" not in sent
    assert key not in str(sent)


@_ASYNC
@respx.mock
@BOTH_PATHS
async def test_a_llama_cpp_strata_default_model_gets_them(client, stream):
    _use(client, {"name": "coder-box", "type": "llama-cpp", "url": UPSTREAM,
                  "engine": "strata", "priority": 1})
    upstream = _ok(UPSTREAM_CHAT, stream)
    await _ask(client, stream, {"X-Strata-Priority": "interactive"}, model="default")
    assert _sent(upstream)[PRIORITY] == "interactive"


@_ASYNC
@respx.mock
@BOTH_PATHS
@pytest.mark.parametrize("backend,url", [
    (FALLBACK, CLOUD_CHAT),
    ({**FALLBACK, "engine": "strata"}, CLOUD_CHAT),
    ({k: v for k, v in STRATA.items() if k != "engine"}, UPSTREAM_CHAT),
    ({**STRATA, "name": "strata", "engine": "llama"}, UPSTREAM_CHAT),
], ids=["cloud", "cloud-marked-by-mistake", "unmarked", "other-engine-named-strata"])
async def test_nothing_is_sent_to_other_backends(client, stream, backend, url):
    _use(client, backend)
    upstream = _ok(url, stream)
    await _ask(client, stream, {"X-Strata-Priority": "interactive", "X-Client": "me"})
    sent = _sent(upstream)
    assert PRIORITY not in sent
    assert NAME not in sent


@_ASYNC
@respx.mock
@BOTH_PATHS
async def test_failover_from_strata_to_cloud_drops_both(client, stream):
    _use(client, STRATA, FALLBACK)
    strata = respx.post(UPSTREAM_CHAT).mock(return_value=httpx.Response(500))
    cloud = _ok(CLOUD_CHAT, stream)
    await _ask(client, stream, {"X-Strata-Priority": "interactive"})
    assert _sent(strata)[PRIORITY] == "interactive"
    assert _sent(strata)[NAME] == _session_name(client)
    assert PRIORITY not in _sent(cloud)
    assert NAME not in _sent(cloud)


@_ASYNC
@respx.mock
async def test_the_setting_survives_the_config_api(client):
    """What an owner does on a running controller: PUT /api/config."""
    app = _app(client)
    original = app.state.config
    data = original.to_dict()
    data["backends"] = [dict(STRATA)]
    path = app.state.config_path
    before = path.read_text()
    try:
        saved = await client.put("/api/config", json={"yaml": yaml.safe_dump(data)})
        assert saved.status_code == 200, saved.text
        assert yaml.safe_load(path.read_text())["backends"][0]["engine"] == "strata"
        upstream = _ok(UPSTREAM_CHAT, False)
        await _ask(client, False, {"X-Strata-Priority": "interactive"})
        assert _sent(upstream)[PRIORITY] == "interactive"
    finally:
        app.state.config = original
        path.write_text(before)


@_ASYNC
@respx.mock
@pytest.mark.parametrize("new_url,kept", [(UPSTREAM, True), ("http://elsewhere.test/v1", False)],
                         ids=["same-url", "repointed"])
async def test_repointing_a_provider_drops_the_marker(client, new_url, kept):
    """``engine: strata`` is the owner's word about ONE endpoint, not the entry's name."""
    _use(client, STRATA)
    respx.get(f"{new_url}/models").mock(return_value=httpx.Response(200, json={"data": [{"id": "coder"}]}))
    path = _app(client).state.config_path
    before = path.read_text()
    try:
        patched = await client.patch("/api/providers/coder-box", json={"url": new_url})
        assert patched.status_code == 200, patched.text
        upstream = _ok(f"{new_url}/chat/completions", False)
        await _ask(client, False, {"X-Strata-Priority": "interactive"})
        assert (PRIORITY in _sent(upstream)) is kept
        assert (NAME in _sent(upstream)) is kept
    finally:
        path.write_text(before)


# A marked entry with no address falls back to the hosted default base, so it
# is not Strata: nothing about the caller may go there.
HOSTED_DEFAULT = "https://api.openai.com/v1"
NO_ADDRESS = pytest.mark.parametrize("kind,model", [("openai-compatible", "coder"), ("llama-cpp", "default")])


def _no_address(kind: str) -> dict:
    return {**STRATA, "type": kind, "url": ""}


@_ASYNC
@respx.mock
@BOTH_PATHS
@NO_ADDRESS
async def test_a_marked_backend_without_an_address_sends_nothing(client, stream, kind, model):
    _use(client, _no_address(kind))
    upstream = _ok(f"{HOSTED_DEFAULT}/chat/completions", stream)
    await _ask(client, stream, {"X-Strata-Priority": "interactive"}, model=model)
    assert PRIORITY not in _sent(upstream)
    assert NAME not in _sent(upstream)


@_ASYNC
@respx.mock
async def test_embeddings_without_an_address_send_nothing(client):
    _use(client, _no_address("openai-compatible"))
    upstream = respx.post(f"{HOSTED_DEFAULT}/embeddings").mock(return_value=httpx.Response(
        200, json={"object": "list", "data": [{"object": "embedding", "index": 0, "embedding": [0.1]}]}))
    resp = await client.post(BASE + "/embeddings", json={"model": "coder", "input": "hi"},
                             headers={"X-Strata-Priority": "interactive"})
    assert resp.status_code == 200, resp.text
    assert PRIORITY not in _sent(upstream)
    assert NAME not in _sent(upstream)


@pytest.mark.parametrize("kind", ["openai-compatible", "llama-cpp", "lmstudio"])
def test_no_route_is_marked_without_a_configured_address(kind):
    """LM Studio's ``/v1`` suffix must not make an empty address look like one."""
    table = build_model_list([_no_address(kind)], discover=False)
    assert table
    assert not [e for e in table if "engine" in e["metadata"]]
