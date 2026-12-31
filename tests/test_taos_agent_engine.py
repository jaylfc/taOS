from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest


@pytest.mark.asyncio
async def test_health_check_rejects_html_doc(monkeypatch, tmp_path):
    from tinyagentos.opencode_runtime import OpenCodeServer, OpenCodeServerConfig

    cfg = OpenCodeServerConfig(
        home=str(tmp_path), port=5999, server_password=None,
        litellm_base_url="http://127.0.0.1:1/v1", litellm_key="k", model_ids=["m"],
    )
    server = OpenCodeServer(cfg)

    class Resp:
        status_code = 200
        def json(self):
            raise ValueError("not json")

    class FakeClient:
        def __init__(self, *a, **kw): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def get(self, url):
            return Resp()

    import tinyagentos.opencode_runtime as rt
    monkeypatch.setattr(rt.httpx, "AsyncClient", FakeClient)
    assert await server._health_check() is False


@pytest.mark.asyncio
async def test_health_check_accepts_openapi_json(monkeypatch, tmp_path):
    from tinyagentos.opencode_runtime import OpenCodeServer, OpenCodeServerConfig

    cfg = OpenCodeServerConfig(
        home=str(tmp_path), port=5999, server_password=None,
        litellm_base_url="http://127.0.0.1:1/v1", litellm_key="k", model_ids=["m"],
    )
    server = OpenCodeServer(cfg)

    class Resp:
        status_code = 200
        def json(self):
            return {"openapi": "3.0.0", "paths": {"/": {}}}

    class FakeClient:
        def __init__(self, *a, **kw): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def get(self, url):
            return Resp()

    import tinyagentos.opencode_runtime as rt
    monkeypatch.setattr(rt.httpx, "AsyncClient", FakeClient)
    assert await server._health_check() is True

@pytest.mark.asyncio
async def test_chat_missing_engine_has_no_curl(monkeypatch, tmp_path):
    from tinyagentos.routes import taos_agent as r
    from tinyagentos.opencode_runtime import OpenCodeBinaryNotFoundError
    from tinyagentos import opencode_engine as oe

    oe._reset_state_for_tests()
    oe._set_state("failed", reason="network")

    class FakeStore:
        async def get_preference(self, user, ns):
            return {"model": "m1"}

    app_state = SimpleNamespace(
        desktop_settings=FakeStore(),
        data_dir=tmp_path,
        taos_agent_framework_decision=SimpleNamespace(device_class="desktop"),
    )
    req = SimpleNamespace(app=SimpleNamespace(state=app_state), state=SimpleNamespace(user_id="u1"))

    async def boom(*a, **kw):
        raise OpenCodeBinaryNotFoundError("missing")

    monkeypatch.setattr(r, "system_agent_framework", lambda app_state=None: "opencode")
    monkeypatch.setattr(r, "ensure_taos_opencode_server", boom)
    monkeypatch.setattr(r, "opencode_gateway_problem", lambda *a, **kw: asyncio.sleep(0, result=None))

    body = r.ChatRequest(messages=[{"role": "user", "content": "hi"}])
    resp = await r.chat(req, body)
    assert resp.status_code == 503
    data = resp.body
    assert b"curl" not in data.lower()
    assert b"opencode" not in data.lower()
    assert b"engine_missing" in data
    payload = __import__("json").loads(data)
    assert payload["error"] == "The agent could not be set up because the download did not work. Check the internet connection, then press Repair."
    assert payload["engine"]["reason"] == "network"

