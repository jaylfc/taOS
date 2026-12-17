"""A taOS Agent chat turn with the grok-build harness runs grok, never opencode
(mirrors test_chat_kilo_turn_runs_kilo_not_opencode in test_taos_agent_chat.py)."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from grok_fake_cli import ERROR_NOT_SIGNED_IN, ok_json, write_stub
from httpx import ASGITransport, AsyncClient
from taos_test_csrf import csrf_event_hooks


@pytest_asyncio.fixture
async def client(app):
    """An admin session with the desktop settings store open (the chat route
    reads the taOS Agent prefs from it), as in test_taos_agent_chat.py."""
    ds = app.state.desktop_settings
    if ds._db is not None:
        await ds.close()
    await ds.init()
    app.state.auth.setup_user("admin", "Test Admin", "", "testpass")
    record = app.state.auth.find_user("admin")
    token = app.state.auth.create_session(user_id=record["id"] if record else "", long_lived=True)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                           cookies={"taos_session": token}, event_hooks=csrf_event_hooks()) as c:
        yield c
    await ds.close()


def _patch_common(monkeypatch, app, harness):
    import tinyagentos.routes.taos_agent as ta_module
    import tinyagentos.taos_agent_cli_harnesses as helpers
    from tinyagentos.taos_agent_runtime import FRAMEWORK_GROK_BUILD

    monkeypatch.setattr(ta_module, "system_agent_framework", lambda app_state: FRAMEWORK_GROK_BUILD)

    async def fake_ensure(app_state, model, system_prompt):
        return harness

    monkeypatch.setattr(helpers, "ensure_taos_grok_build_harness", fake_ensure)
    opencode_calls: list = []

    async def fake_opencode(state, model):
        opencode_calls.append(model)
        raise AssertionError("opencode must not start for a grok-build turn")

    monkeypatch.setattr(ta_module, "ensure_taos_opencode_server", fake_opencode)
    app.state.secrets = SimpleNamespace(get=AsyncMock(return_value={"value": "xai-test"}))
    return opencode_calls


async def _set_model(client):
    r = await client.patch("/api/taos-agent/settings", json={"model": "grok-build"})
    assert r.status_code == 200, r.text


@pytest.mark.asyncio
async def test_chat_grok_build_turn_runs_grok_not_opencode(client, app, monkeypatch, tmp_path):
    from tinyagentos.grok_build_runtime import GrokBuildHarness

    stub = write_stub(tmp_path / "bin", ok_json("pong", "ses-g1"))
    harness = GrokBuildHarness(home=tmp_path / "home", key="xai-test", binary=stub)
    harness.write_home()
    calls = _patch_common(monkeypatch, app, harness)
    await _set_model(client)
    app.state.taos_grok_build_session_id = None
    resp = await client.post("/api/taos-agent/chat",
                             json={"messages": [{"role": "user", "content": "ping"}]})
    assert resp.status_code == 200
    assert "pong" in resp.text
    assert calls == []
    assert app.state.taos_grok_build_session_id == "ses-g1"


@pytest.mark.asyncio
async def test_chat_grok_build_error_is_surfaced(client, app, monkeypatch, tmp_path):
    from tinyagentos.grok_build_runtime import GrokBuildHarness

    stub = write_stub(tmp_path / "bin", ERROR_NOT_SIGNED_IN, rc=1)
    harness = GrokBuildHarness(home=tmp_path / "home", key="xai-test", binary=stub)
    harness.write_home()
    _patch_common(monkeypatch, app, harness)
    await _set_model(client)
    resp = await client.post("/api/taos-agent/chat",
                             json={"messages": [{"role": "user", "content": "ping"}]})
    assert resp.status_code == 200
    assert "Not signed in" in resp.text


@pytest.mark.asyncio
async def test_chat_grok_build_not_ready_is_503(client, app, monkeypatch):
    import tinyagentos.routes.taos_agent as ta_module
    import tinyagentos.taos_agent_cli_harnesses as helpers
    from tinyagentos.grok_build_runtime import GrokKeyMissingError
    from tinyagentos.taos_agent_runtime import FRAMEWORK_GROK_BUILD

    monkeypatch.setattr(ta_module, "system_agent_framework", lambda app_state: FRAMEWORK_GROK_BUILD)

    async def missing(app_state, model, system_prompt):
        raise GrokKeyMissingError("xai_api_key")

    monkeypatch.setattr(helpers, "ensure_taos_grok_build_harness", missing)
    await _set_model(client)
    resp = await client.post("/api/taos-agent/chat",
                             json={"messages": [{"role": "user", "content": "ping"}]})
    assert resp.status_code == 503
    assert "xai_api_key" in resp.json()["error"]
