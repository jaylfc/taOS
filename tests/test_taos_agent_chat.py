"""Tests for the rewired POST /api/taos-agent/chat endpoint (opencode backend).

Uses the same client/app fixtures as the rest of the route tests.
Adapters and ensure_taos_opencode_server are monkeypatched so no real
opencode server or LiteLLM proxy is needed.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
import yaml
from httpx import ASGITransport, AsyncClient

from tinyagentos.app import create_app
from taos_test_csrf import csrf_event_hooks


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def tmp_data_dir(tmp_path):
    config = {
        "server": {"host": "0.0.0.0", "port": 6969},
        "backends": [
            {"name": "test-backend", "type": "rkllama", "url": "http://localhost:8080", "priority": 1}
        ],
        "qmd": {"url": "http://localhost:7832"},
        "agents": [],
        "metrics": {"poll_interval": 30, "retention_days": 30},
    }
    config_path = tmp_path / "config.yaml"
    config_path.write_text(yaml.dump(config))
    (tmp_path / ".setup_complete").touch()
    return tmp_path


@pytest.fixture
def app(tmp_data_dir):
    return create_app(data_dir=tmp_data_dir)


@pytest_asyncio.fixture
async def client(app):
    ds = app.state.desktop_settings
    if ds._db is not None:
        await ds.close()
    await ds.init()
    app.state.auth.setup_user("admin", "Test Admin", "", "testpass")
    record = app.state.auth.find_user("admin")
    uid = record["id"] if record else ""
    token = app.state.auth.create_session(user_id=uid, long_lived=True)
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        cookies={"taos_session": token},
        event_hooks=csrf_event_hooks(),
    ) as c:
        yield c
    await ds.close()
    await app.state.http_client.aclose()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _fake_server(base_url: str = "http://127.0.0.1:4188"):
    """A minimal stand-in for OpenCodeServer that has a base_url."""
    s = SimpleNamespace()
    s.base_url = base_url
    return s


def _make_mock_proxy(running: bool = True):
    """A key-service stand-in. ``running`` used to mean "LiteLLM is up"; with
    LiteLLM gone the only LLM path is the gateway, so the chat route's
    gateway check is what these tests steer instead (see the autouse
    ``_gateway_can_serve`` fixture and ``test_chat_no_gateway_path_returns_503``)."""
    return MagicMock(spec=["port", "create_agent_key", "update_agent_key"])


@pytest.fixture(autouse=True)
def _gateway_can_serve(monkeypatch):
    """The chat route refuses (503) a model the gateway cannot route; these
    tests are about the opencode turn, not routing, so the gateway can serve."""
    import tinyagentos.routes.taos_agent as ta_module

    async def no_problem(app_state, model, prefs):
        return None

    monkeypatch.setattr(ta_module, "opencode_gateway_problem", no_problem)


def _parse_ndjson(text: str) -> list[dict]:
    """Parse all non-empty NDJSON lines from a response body."""
    items = []
    for line in text.splitlines():
        line = line.strip()
        if line:
            items.append(json.loads(line))
    return items


# ---------------------------------------------------------------------------
# Guard tests (400 / 503 before opencode is touched)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_chat_no_model_returns_400(client):
    """POST /api/taos-agent/chat with no model configured → 400."""
    resp = await client.post(
        "/api/taos-agent/chat",
        json={"messages": [{"role": "user", "content": "Hello"}]},
    )
    assert resp.status_code == 400
    data = resp.json()
    assert "model" in data.get("error", "").lower()


@pytest.mark.asyncio
async def test_chat_no_gateway_path_returns_503(client, app, monkeypatch):
    """POST /api/taos-agent/chat when the gateway cannot serve the model → 503."""
    import tinyagentos.routes.taos_agent as ta_module

    async def problem(app_state, model, prefs):
        return "the taOS LLM gateway cannot serve it: model 'gpt-4o' is not in the routing table"

    monkeypatch.setattr(ta_module, "opencode_gateway_problem", problem)
    await client.patch("/api/taos-agent/settings", json={"model": "gpt-4o"})

    resp = await client.post(
        "/api/taos-agent/chat",
        json={"messages": [{"role": "user", "content": "Hello"}]},
    )
    assert resp.status_code == 503


@pytest.mark.asyncio
async def test_chat_hermes_without_secret_returns_503(client, app, monkeypatch):
    """POST /api/taos-agent/chat with framework=hermes and no hermes_api_key secret → 503."""
    import tinyagentos.routes.taos_agent as ta_module
    from tinyagentos.taos_agent_runtime import FRAMEWORK_HERMES

    monkeypatch.setattr(ta_module, "system_agent_framework", lambda app_state: FRAMEWORK_HERMES)
    # Ensure the secrets store returns None for hermes_api_key
    app.state.secrets = SimpleNamespace(get=AsyncMock(return_value=None))
    await client.patch("/api/taos-agent/settings", json={"model": "gpt-4o"})

    resp = await client.post(
        "/api/taos-agent/chat",
        json={"messages": [{"role": "user", "content": "Hello"}]},
    )
    assert resp.status_code == 503
    data = resp.json()
    assert "Hermes is not ready" in data.get("error", "")
    assert "hermes_api_key" in data.get("error", "")


# ---------------------------------------------------------------------------
# #1616 — opencode-not-found vs opencode-found-but-failed-to-start must
# return distinct, accurate errors (the old code masked both behind a single
# generic "check that opencode is installed" message).
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_chat_without_an_engine_starts_the_setup_and_says_so(client, app, monkeypatch):
    """When opencode isn't there, taOS fetches it itself: the chat says so at
    once and never asks the person to install anything."""
    from tinyagentos.opencode_runtime import OpenCodeBinaryNotFoundError

    await client.patch("/api/taos-agent/settings", json={"model": "gpt-4o"})
    app.state.llm_proxy = _make_mock_proxy(running=True)

    async def fake_ensure_server(state, model):
        raise OpenCodeBinaryNotFoundError("opencode binary not found (tried 'opencode')")

    monkeypatch.setattr(
        "tinyagentos.routes.taos_agent.ensure_taos_opencode_server",
        fake_ensure_server,
    )

    resp = await client.post(
        "/api/taos-agent/chat",
        json={"messages": [{"role": "user", "content": "Hello"}]},
    )
    assert resp.status_code == 503
    assert (resp.json()["code"], resp.json()["engine"]["state"]) == ("engine_missing", "downloading")
    assert "getting ready" in resp.json()["error"]
    assert (await client.get("/api/taos-agent/engine")).json()["engine"]["state"] in ("downloading", "failed")


@pytest.mark.asyncio
async def test_chat_opencode_start_failure_surfaces_real_error(client, app, monkeypatch):
    """When opencode is found but fails to start, the real failure reason is
    surfaced -- not masked behind the same generic message as a missing
    binary. This must be text distinguishable from the not-found case."""
    await client.patch("/api/taos-agent/settings", json={"model": "gpt-4o"})
    app.state.llm_proxy = _make_mock_proxy(running=True)

    async def fake_ensure_server(state, model):
        raise TimeoutError("opencode server on port 4188 did not become healthy within 180.0s")

    monkeypatch.setattr(
        "tinyagentos.routes.taos_agent.ensure_taos_opencode_server",
        fake_ensure_server,
    )

    resp = await client.post(
        "/api/taos-agent/chat",
        json={"messages": [{"role": "user", "content": "Hello"}]},
    )
    assert resp.status_code == 503
    error = resp.json().get("error", "")
    # The real failure reason must be present, not swallowed.
    assert "did not become healthy" in error
    assert "install" not in error.lower()


# ---------------------------------------------------------------------------
# Happy-path: two deltas then final → delta, delta, done
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_chat_happy_path_ndjson(client, app, monkeypatch):
    """Two delta replies followed by a final reply → {delta}, {delta}, {done}."""
    await client.patch("/api/taos-agent/settings", json={"model": "gpt-4o"})
    app.state.llm_proxy = _make_mock_proxy(running=True)
    app.state.taos_opencode_password = "testpw"
    app.state.taos_opencode_session_id = None

    server = _fake_server()

    async def fake_ensure_server(state, model):
        return server

    monkeypatch.setattr(
        "tinyagentos.routes.taos_agent.ensure_taos_opencode_server",
        fake_ensure_server,
    )

    class _FakeAdapter:
        def __init__(self, cfg, sink):
            self._sink = sink
            self.session_id = None

        async def ensure_session(self):
            self.session_id = "ses_happy"

        async def prompt(self, text, trace_id=None, attachments=None):
            self._sink({"kind": "delta", "content": "Hello"})
            self._sink({"kind": "delta", "content": " world"})
            self._sink({"kind": "final", "content": "Hello world"})

        async def close(self):
            pass

    monkeypatch.setattr(
        "tinyagentos.routes.taos_agent.OpenCodeAdapter",
        _FakeAdapter,
    )

    resp = await client.post(
        "/api/taos-agent/chat",
        json={"messages": [{"role": "user", "content": "Hi"}]},
    )
    assert resp.status_code == 200
    assert "application/x-ndjson" in resp.headers.get("content-type", "")

    items = _parse_ndjson(resp.text)
    delta_items = [i for i in items if "delta" in i]
    assert len(delta_items) == 2
    assert delta_items[0]["delta"] == "Hello"
    assert delta_items[1]["delta"] == " world"
    done_items = [i for i in items if i.get("done") is True]
    assert len(done_items) == 1
    # done must be the last item
    assert items[-1] == {"done": True}


# ---------------------------------------------------------------------------
# Error path: adapter emits error → {error}, {done}
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_chat_error_path_ndjson(client, app, monkeypatch):
    """Adapter emits an error reply → {error:...}, {done:true}."""
    await client.patch("/api/taos-agent/settings", json={"model": "gpt-4o"})
    app.state.llm_proxy = _make_mock_proxy(running=True)
    app.state.taos_opencode_password = "testpw"
    app.state.taos_opencode_session_id = None

    server = _fake_server()

    async def fake_ensure_server(state, model):
        return server

    monkeypatch.setattr(
        "tinyagentos.routes.taos_agent.ensure_taos_opencode_server",
        fake_ensure_server,
    )

    class _ErrorAdapter:
        def __init__(self, cfg, sink):
            self._sink = sink
            self.session_id = None

        async def ensure_session(self):
            self.session_id = "ses_err"

        async def prompt(self, text, trace_id=None, attachments=None):
            self._sink({"kind": "error", "error": "boom"})

        async def close(self):
            pass

    monkeypatch.setattr(
        "tinyagentos.routes.taos_agent.OpenCodeAdapter",
        _ErrorAdapter,
    )

    resp = await client.post(
        "/api/taos-agent/chat",
        json={"messages": [{"role": "user", "content": "Hi"}]},
    )
    assert resp.status_code == 200
    items = _parse_ndjson(resp.text)
    error_items = [i for i in items if "error" in i]
    assert len(error_items) >= 1
    assert error_items[0]["error"] == "boom"
    assert items[-1] == {"done": True}


@pytest.mark.asyncio
async def test_chat_queued_message_survives_turn_error(client, app, monkeypatch):
    """A message queued mid-turn is surfaced even when the turn ERRORS.

    The sink's error path enqueues _DONE early, which used to strand the
    queued-message frames _drive's finally emits behind it in a queue nobody
    read - the queued user's message silently evaporated on the most common
    failure (a model-proxy error). The generator now drains the settled
    queue after the early _DONE.
    """
    await client.patch("/api/taos-agent/settings", json={"model": "gpt-4o"})
    app.state.llm_proxy = _make_mock_proxy(running=True)
    app.state.taos_opencode_password = "testpw"
    app.state.taos_opencode_session_id = None

    server = _fake_server()

    async def fake_ensure_server(state, model):
        return server

    monkeypatch.setattr(
        "tinyagentos.routes.taos_agent.ensure_taos_opencode_server",
        fake_ensure_server,
    )

    class _QueueThenErrorAdapter:
        def __init__(self, cfg, sink):
            self._sink = sink
            self.session_id = None

        async def ensure_session(self):
            self.session_id = "ses_qerr"

        async def prompt(self, text, trace_id=None, attachments=None):
            # A second user message lands while this turn is in flight...
            loop = app.state.taos_agent_loop
            from tinyagentos.agent_loop import LoopAction
            action = await loop.handle_message("urgent follow-up", msg_id="q1")
            assert action is LoopAction.QUEUED
            # ...and then the turn fails (the common model-proxy shape).
            self._sink({"kind": "error", "error": "proxy exploded"})

        async def close(self):
            pass

    monkeypatch.setattr(
        "tinyagentos.routes.taos_agent.OpenCodeAdapter",
        _QueueThenErrorAdapter,
    )

    resp = await client.post(
        "/api/taos-agent/chat",
        json={"messages": [{"role": "user", "content": "Hi"}]},
    )
    assert resp.status_code == 200
    assert "urgent follow-up" in resp.text
    items = _parse_ndjson(resp.text)
    assert items[-1] == {"done": True}
    # And the loop is back to IDLE - the failed turn must not wedge it.
    assert app.state.taos_agent_loop.state.value == "idle"


# ---------------------------------------------------------------------------
# Claude Code shell rules: queued request should NOT overwrite active turn's rules
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_chat_queued_message_claude_code_shell_rules_overwrites_active_turn(client, app, monkeypatch):
    """RED test: A queued taOS agent chat request overwrites the active turn's shell rules.

    The bug: In chat() (POST /api/taos-agent/chat) the claude_code harness is ONE shared object
    (ensure_taos_claude_code_harness keeps it on app.state), and the line
    `harness.shell_rules = await shell_profile.rules_for(store, shell_user)` runs BEFORE
    `action = await agent_loop.handle_message(text, msg_id=trace_id)`. A second request that
    comes back LoopAction.QUEUED (it never runs a turn) has already replaced the active turn's
    rules with ITS user's allow/deny list, and the active turn's ClaudeCodeHarness.run_turn()
    calls write_settings() from harness.shell_rules, so the active turn can run under the
    other user's shell profile.

    Expected failure before fix: The fake harness.shell_rules is {'allow': ['queued-user-rule'],
    'deny': []} after the queued request, showing it overwrote the active turn's rules.
    """
    # Monkeypatch the imports as specified in the task
    import tinyagentos.routes.taos_agent as ta_module
    from tinyagentos.taos_agent_runtime import FRAMEWORK_CLAUDE_CODE

    monkeypatch.setattr(ta_module, "system_agent_framework", lambda app_state: FRAMEWORK_CLAUDE_CODE)

    # Create a fake harness with active-user rules
    fake_harness = SimpleNamespace(
        shell_rules={'allow': ['active-user-rule'], 'deny': []},
        redact=lambda s: s
    )

    async def fake_ensure_taos_claude_code_harness(app_state, model, system_prompt):
        return fake_harness

    monkeypatch.setattr(ta_module, "ensure_taos_claude_code_harness", fake_ensure_taos_claude_code_harness)

    # Mock shell_profile.rules_for to return queued-user rules
    async def fake_rules_for(store, shell_user):
        return {'allow': ['queued-user-rule'], 'deny': []}

    mock_shell_profile = SimpleNamespace(rules_for=AsyncMock(side_effect=fake_rules_for))
    monkeypatch.setattr(ta_module, "shell_profile", mock_shell_profile)

    # Mock ClaudeCodeCliAdapter with a dummy class (never called on the queued path)
    mock_adapter = MagicMock()
    monkeypatch.setattr(ta_module, "ClaudeCodeCliAdapter", lambda cfg, sink: mock_adapter)

    # Set up the agent loop mid-turn
    from tinyagentos.agent_loop import AgentLoop, LoopAction
    loop = AgentLoop()
    app.state.taos_agent_loop = loop
    # Put the loop mid-turn
    await loop.handle_message('busy', msg_id='t0')

    # Configure the model and password for Claude Code
    await client.patch("/api/taos-agent/settings", json={"model": "claude-3-7-sonnet-20250219"})
    app.state.taos_opencode_password = "testpw"
    app.state.taos_opencode_session_id = None

    # POST /api/taos-agent/chat
    resp = await client.post(
        "/api/taos-agent/chat",
        json={
            "messages": [{"role": "user", "content": "Hello"}],
            "model": "claude-3-7-sonnet-20250219"
        },
    )

    # Assert the response text contains 'queued'
    assert resp.status_code == 200
    assert "queued" in resp.text.lower()
    # Queued turn must NOT load shell profile
    mock_shell_profile.rules_for.assert_not_called()

# ---------------------------------------------------------------------------
# Claude Code shell rules: accepted turn must load the shell profile
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_chat_accepted_claude_code_turn_loads_shell_profile(client, app, monkeypatch):
    """An ACCEPTED claude_code chat turn (turn owns the agent, nothing queued)
    must still load the shell profile, i.e. harness.shell_rules equals what
    shell_profile.rules_for returned for that user."""
    import tinyagentos.routes.taos_agent as ta_module
    from tinyagentos.taos_agent_runtime import FRAMEWORK_CLAUDE_CODE

    monkeypatch.setattr(ta_module, "system_agent_framework", lambda app_state: FRAMEWORK_CLAUDE_CODE)

    expected_rules = {"allow": ["ls", "cat"], "deny": ["curl"]}

    fake_harness = SimpleNamespace(
        shell_rules=None,
        redact=lambda s: s,
    )

    async def fake_ensure_taos_claude_code_harness(app_state, model, system_prompt):
        return fake_harness

    monkeypatch.setattr(ta_module, "ensure_taos_claude_code_harness", fake_ensure_taos_claude_code_harness)

    async def fake_rules_for(store, shell_user):
        # shell_user should be the session user's ID (admin user)
        record = app.state.auth.find_user("admin")
        expected_user = record["id"] if record else "user"
        assert shell_user == expected_user, f"expected shell_user={expected_user}, got {shell_user}"
        return expected_rules

    mock_shell_profile = SimpleNamespace(
        rules_for=AsyncMock(side_effect=fake_rules_for),
        raise_shell_asks=AsyncMock(return_value=[]),
    )
    monkeypatch.setattr(ta_module, "shell_profile", mock_shell_profile)

    class _DummyAdapter:
        def __init__(self, cfg, sink):
            self._sink = sink
            self.session_id = None

        async def ensure_session(self):
            self.session_id = "ses_ok"

        async def prompt(self, text, trace_id=None, attachments=None):
            self._sink({"kind": "final"})

        async def close(self):
            pass

    monkeypatch.setattr(ta_module, "ClaudeCodeCliAdapter", _DummyAdapter)

    from tinyagentos.agent_loop import AgentLoop
    loop = AgentLoop()
    app.state.taos_agent_loop = loop
    await client.patch("/api/taos-agent/settings", json={"model": "claude-3-7-sonnet-20250219"})
    app.state.taos_opencode_password = "testpw"
    app.state.taos_opencode_session_id = None

    resp = await client.post(
        "/api/taos-agent/chat",
        json={"messages": [{"role": "user", "content": "Hi"}], "model": "claude-3-7-sonnet-20250219"},
    )
    assert resp.status_code == 200
    assert fake_harness.shell_rules == expected_rules


# ---------------------------------------------------------------------------
# ensure_taos_opencode_server: key minting and master-key fallback
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_ensure_server_uses_agent_key_when_available(tmp_path, monkeypatch):
    """When create_agent_key returns a key, the server config uses that key."""
    import tinyagentos.taos_agent_runtime as rt

    spawned_cfgs: list = []

    class _FakeServer:
        def __init__(self, cfg):
            spawned_cfgs.append(cfg)
            self._cfg = cfg

        async def ensure_running(self, **kwargs):
            pass

        async def stop(self):
            pass

        @property
        def base_url(self):
            return f"http://127.0.0.1:{self._cfg.port}"

        def is_running(self):
            return True

    monkeypatch.setattr(rt, "OpenCodeServer", _FakeServer)

    mock_proxy = MagicMock()
    mock_proxy.create_agent_key = AsyncMock(return_value="sk-agent-key-123")

    state = SimpleNamespace(
        data_dir=tmp_path,
        llm_proxy=mock_proxy,
        taos_opencode_password=None,
        taos_opencode_server=None,
        taos_opencode_model=None,
        taos_opencode_session_id=None,
    )

    await rt.ensure_taos_opencode_server(state, "gpt-4o")

    assert len(spawned_cfgs) == 1
    assert spawned_cfgs[0].litellm_key == "sk-agent-key-123"
    assert state.taos_opencode_key == "sk-agent-key-123"


@pytest.mark.asyncio
async def test_ensure_server_falls_back_to_a_scoped_key_not_the_master_key(tmp_path, monkeypatch):
    """When create_agent_key returns None, the server gets a key scoped to its
    model from the local key store (LiteLLM removal stage 2a), never the
    LiteLLM master key."""
    import tinyagentos.taos_agent_runtime as rt
    from tinyagentos.litellm_keystore import LiteLLMKeyStore, default_keystore_path
    master_key = "sk-taos-stale-litellm-master-key-0123456789"
    (tmp_path / ".litellm_master_key").write_text(master_key)

    spawned_cfgs: list = []

    class _FakeServer:
        def __init__(self, cfg):
            spawned_cfgs.append(cfg)
            self._cfg = cfg

        async def ensure_running(self, **kwargs):
            pass

        @property
        def base_url(self):
            return f"http://127.0.0.1:{self._cfg.port}"

        def is_running(self):
            return True

    monkeypatch.setattr(rt, "OpenCodeServer", _FakeServer)

    mock_proxy = MagicMock()
    mock_proxy.create_agent_key = AsyncMock(return_value=None)

    state = SimpleNamespace(
        data_dir=tmp_path,
        llm_proxy=mock_proxy,
        taos_opencode_password=None,
        taos_opencode_server=None,
        taos_opencode_model=None,
        taos_opencode_session_id=None,
    )

    await rt.ensure_taos_opencode_server(state, "gpt-4o")

    assert len(spawned_cfgs) == 1
    key = spawned_cfgs[0].litellm_key
    assert key != master_key and state.taos_opencode_key == key
    actual_key_info = LiteLLMKeyStore(default_keystore_path(tmp_path)).lookup(key)
    actual_models = actual_key_info["allowed_models"]
    assert actual_models == ["gpt-4o", "taos-embedding-default"]


@pytest.mark.asyncio
async def test_ensure_server_reuses_persisted_key(tmp_path, monkeypatch):
    """A persisted own-key is reused and re-scoped, never re-minted (the fixed
    key alias would otherwise 400 on the second mint)."""
    import tinyagentos.taos_agent_runtime as rt

    spawned_cfgs: list = []

    class _FakeServer:
        def __init__(self, cfg):
            spawned_cfgs.append(cfg)
            self._cfg = cfg
        async def ensure_running(self, **kwargs):
            pass
        async def stop(self):
            pass
        @property
        def base_url(self):
            return f"http://127.0.0.1:{self._cfg.port}"
        def is_running(self):
            return True

    monkeypatch.setattr(rt, "OpenCodeServer", _FakeServer)

    class _FakeSettings:
        async def get_preference(self, user, ns):
            return {"llm_key": "sk-persisted-9", "permitted_models": ["gpt-4o", "claude"]}
        async def save_preference(self, user, ns, prefs):
            pass

    mock_proxy = MagicMock()
    mock_proxy.create_agent_key = AsyncMock(return_value="sk-NEW-should-not-be-used")
    mock_proxy.update_agent_key = AsyncMock(return_value=True)

    state = SimpleNamespace(
        data_dir=tmp_path,
        llm_proxy=mock_proxy,
        desktop_settings=_FakeSettings(),
        taos_opencode_password=None,
        taos_opencode_server=None,
        taos_opencode_model=None,
        taos_opencode_session_id=None,
    )

    await rt.ensure_taos_opencode_server(state, "gpt-4o")

    # Reused the persisted key, did NOT re-mint, and re-scoped it to the set.
    assert spawned_cfgs[0].litellm_key == "sk-persisted-9"
    assert state.taos_opencode_key == "sk-persisted-9"
    mock_proxy.create_agent_key.assert_not_called()
    mock_proxy.update_agent_key.assert_awaited()


@pytest.mark.asyncio
async def test_ensure_server_rescope_failure_keeps_cached_server(tmp_path, monkeypatch):
    """When a persisted key is not in the local key store (legacy key),
    update_agent_key returns False. The runtime must mint a new local-store
    key, persist it, and use it. The server must NOT be marked as born
    degraded (proxy is running). A second ensure call reuses the cached server."""
    import tinyagentos.taos_agent_runtime as rt
    from tinyagentos.litellm_keystore import LiteLLMKeyStore, default_keystore_path

    spawned_cfgs: list = []

    class _FakeServer:
        def __init__(self, cfg):
            spawned_cfgs.append(cfg)
            self._cfg = cfg
        async def ensure_running(self, **kwargs):
            pass
        async def stop(self):
            pass
        @property
        def base_url(self):
            return f"http://127.0.0.1:{self._cfg.port}"
        def is_running(self):
            return True

    monkeypatch.setattr(rt, "OpenCodeServer", _FakeServer)

    class _FakeSettings:
        async def get_preference(self, user, ns):
            # Legacy key that is NOT in the local store
            return {"llm_key": "sk-legacy-postgres-key", "permitted_models": ["gpt-4o", "claude"]}
        async def save_preference(self, user, ns, prefs):
            pass

    mock_proxy = MagicMock()
    mock_proxy.port = 7834
    mock_proxy.inhouse_keys = True
    mock_proxy.create_agent_key = AsyncMock(return_value="sk-should-not-be-used")
    # update_agent_key returns False because the key is not in the local store
    mock_proxy.update_agent_key = AsyncMock(return_value=False)

    # Gateway enabled but model not routable -> falls back to LiteLLM
    import tinyagentos.llm_gateway as lg
    monkeypatch.setattr(lg, "enabled", lambda: True)
    async def mock_models_problem(*a, **kw):
        return "model 'gpt-4o' is not in the routing table"
    monkeypatch.setattr("tinyagentos.llm_gateway.cutover.models_problem", mock_models_problem)

    state = SimpleNamespace(
        data_dir=tmp_path,
        llm_proxy=mock_proxy,
        desktop_settings=_FakeSettings(),
        taos_opencode_password=None,
        taos_opencode_server=None,
        taos_opencode_model=None,
        taos_opencode_session_id=None,
    )

    # First call: must create the server with a NEW local key, NOT degraded.
    await rt.ensure_taos_opencode_server(state, "gpt-4o")

    assert len(spawned_cfgs) == 1
    key = spawned_cfgs[0].litellm_key
    # The key must be a NEW local-store key, not the legacy one
    assert key != "sk-legacy-postgres-key"
    # The key must exist in the local key store
    store = LiteLLMKeyStore(default_keystore_path(tmp_path))
    rec = store.lookup(key)
    assert rec is not None, f"key {key!r} not found in local store"
    assert rec["agent"] == "taos-agent"
    # Proxy IS running, re-scope failed (legacy key) -> minted local key, NOT degraded.
    mock_proxy.update_agent_key.assert_awaited()
    mock_proxy.create_agent_key.assert_not_called()

    # Second call: must reuse the cached server, no restart churn.
    mock_proxy.update_agent_key.reset_mock()
    await rt.ensure_taos_opencode_server(state, "gpt-4o")
    assert len(spawned_cfgs) == 1


@pytest.mark.asyncio
async def test_ensure_server_serializes_concurrent_different_models(tmp_path, monkeypatch):
    """Two concurrent requests for different models must not both start a
    server on the shared TAOS_OPENCODE_PORT. Regression for the race where the
    existing-server check and ensure_running are separated by several awaits,
    so two requests could both observe `existing is None` and double-start
    (and the stop-on-model-change path can then clobber a server the other is
    still starting)."""
    import tinyagentos.taos_agent_runtime as rt

    alive = {"count": 0, "peak": 0}

    class _FakeServer:
        def __init__(self, cfg):
            self._cfg = cfg
        async def ensure_running(self, **kwargs):
            alive["count"] += 1
            alive["peak"] = max(alive["peak"], alive["count"])
            await asyncio.sleep(0)  # widen the overlap window
        async def stop(self):
            alive["count"] -= 1
        @property
        def base_url(self):
            return f"http://127.0.0.1:{self._cfg.port}"
        def is_running(self):
            return True

    monkeypatch.setattr(rt, "OpenCodeServer", _FakeServer)

    async def _mint_key(*args, **kwargs):
        # Yield here so both coroutines interleave at the key-mint await,
        # before either caches a server — without the lock both then proceed
        # to create a server on the shared port (peak alive == 2).
        await asyncio.sleep(0)
        return "sk-test"

    mock_proxy = MagicMock()
    mock_proxy.create_agent_key = _mint_key

    state = SimpleNamespace(data_dir=tmp_path, llm_proxy=mock_proxy)

    await asyncio.gather(
        rt.ensure_taos_opencode_server(state, "model-a"),
        rt.ensure_taos_opencode_server(state, "model-b"),
    )

    assert alive["peak"] == 1, (
        f"two servers started concurrently (peak alive={alive['peak']}); "
        "the lifecycle must be serialized by the app-state lock"
    )


# ---------------------------------------------------------------------------
# Degraded-birth detection and self-heal
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_ensure_server_model_switch_clears_legacy_session_id(tmp_path, monkeypatch):
    """When the model changes, the legacy ``taos_opencode_session_id`` attr is
    set to None so the desktop chat path does not feed a stale session from the
    previous model into the new server."""
    import tinyagentos.taos_agent_runtime as rt

    stop_calls: list[str] = []
    spawned_cfgs: list = []

    class _FakeServer:
        def __init__(self, cfg):
            spawned_cfgs.append(cfg)
            self._cfg = cfg

        async def ensure_running(self, **kwargs):
            pass

        async def stop(self):
            stop_calls.append(f"stopped:{self._cfg.home}")

        @property
        def base_url(self):
            return f"http://127.0.0.1:{self._cfg.port}"

        def is_running(self):
            return True

    monkeypatch.setattr(rt, "OpenCodeServer", _FakeServer)

    mock_proxy = MagicMock()
    mock_proxy.create_agent_key = AsyncMock(return_value="sk-key-1")

    state = SimpleNamespace(
        data_dir=tmp_path,
        llm_proxy=mock_proxy,
        taos_opencode_password=None,
        taos_opencode_server=None,
        taos_opencode_model=None,
        taos_opencode_session_id=None,
    )

    # First call: create model A's server and simulate a session.
    await rt.ensure_taos_opencode_server(state, "gpt-4o")
    assert len(spawned_cfgs) == 1
    # Simulate the desktop chat path having stored a session id.
    state.taos_opencode_session_id = "ses-old-model"
    state.taos_opencode_sessions["gpt-4o"] = "ses-old-model"

    # Second call: switch to model B — must stop model A and clear the legacy
    # session id so the desktop chat path sees None for the new model.
    await rt.ensure_taos_opencode_server(state, "claude-sonnet")

    assert len(stop_calls) >= 1, "old-model server must have been stopped"
    assert len(spawned_cfgs) == 2, "a new server must have been created"
    assert state.taos_opencode_session_id is None, (
        "legacy session id must be cleared after model switch; got "
        f"{state.taos_opencode_session_id!r}"
    )
    assert "gpt-4o" not in state.taos_opencode_servers
    assert "gpt-4o" not in state.taos_opencode_sessions
    assert "claude-sonnet" in state.taos_opencode_servers


@pytest.mark.asyncio
async def test_ensure_server_model_switch_preserves_home_directory(tmp_path, monkeypatch):
    """Switching models stops the old server but must NOT delete the old
    model's home directory. The per-model home IS the conversation store, so
    deleting it on model switch discards history and re-pays the one-time SQLite
    migration the 180s ensure_running deadline exists to absorb. Regression for
    the stop-on-model-change path that previously ``shutil.rmtree``'d the
    previous model's home."""
    import tinyagentos.taos_agent_runtime as rt

    spawned_cfgs: list = []

    class _FakeServer:
        def __init__(self, cfg):
            spawned_cfgs.append(cfg)
            self._cfg = cfg

        async def ensure_running(self, **kwargs):
            pass

        async def stop(self):
            pass

        @property
        def base_url(self):
            return f"http://127.0.0.1:{self._cfg.port}"

        def is_running(self):
            return True

    monkeypatch.setattr(rt, "OpenCodeServer", _FakeServer)

    mock_proxy = MagicMock()
    mock_proxy.create_agent_key = AsyncMock(return_value="sk-key-1")

    state = SimpleNamespace(
        data_dir=tmp_path,
        llm_proxy=mock_proxy,
        taos_opencode_password=None,
        taos_opencode_server=None,
        taos_opencode_model=None,
        taos_opencode_session_id=None,
    )

    # Start model A, then drop a marker file into its home directory.
    await rt.ensure_taos_opencode_server(state, "gpt-4o")
    home_a = Path(spawned_cfgs[0].home)
    home_a.mkdir(parents=True, exist_ok=True)
    marker = home_a / "conversation-history.sqlite"
    marker.write_text("precious conversation history")

    # Switch to model B (stops A), then switch back to A.
    await rt.ensure_taos_opencode_server(state, "claude-sonnet")
    await rt.ensure_taos_opencode_server(state, "gpt-4o")

    assert marker.exists(), (
        "model A's home directory was deleted on model switch; the per-model "
        "home is the conversation store and must survive a stop-on-model-change"
    )


# ---------------------------------------------------------------------------
# Silent-stream guard
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_chat_empty_stream_yields_error_frame(client, app, monkeypatch):
    """When the runtime stream is empty (only done), an error frame is emitted."""
    await client.patch("/api/taos-agent/settings", json={"model": "gpt-4o"})
    app.state.llm_proxy = _make_mock_proxy(running=True)
    app.state.taos_opencode_password = "testpw"
    app.state.taos_opencode_session_id = None

    server = _fake_server()

    async def fake_ensure_server(state, model):
        return server

    monkeypatch.setattr(
        "tinyagentos.routes.taos_agent.ensure_taos_opencode_server",
        fake_ensure_server,
    )

    class _EmptyAdapter:
        def __init__(self, cfg, sink):
            self._sink = sink
            self.session_id = None

        async def ensure_session(self):
            self.session_id = "ses_empty"

        async def prompt(self, text, trace_id=None, attachments=None):
            # Emit only final with no deltas — simulates degraded opencode.
            self._sink({"kind": "final", "content": ""})

        async def close(self):
            pass

    monkeypatch.setattr(
        "tinyagentos.routes.taos_agent.OpenCodeAdapter",
        _EmptyAdapter,
    )

    resp = await client.post(
        "/api/taos-agent/chat",
        json={"messages": [{"role": "user", "content": "Hi"}]},
    )
    assert resp.status_code == 200
    items = _parse_ndjson(resp.text)
    error_items = [i for i in items if "error" in i]
    assert len(error_items) >= 1
    assert "warming" in error_items[0]["error"] or "proxy" in error_items[0]["error"]
    assert items[-1] == {"done": True}


@pytest.mark.asyncio
async def test_chat_normal_stream_no_spurious_error(client, app, monkeypatch):
    """A normal stream with deltas must NOT emit the empty-stream error frame."""
    await client.patch("/api/taos-agent/settings", json={"model": "gpt-4o"})
    app.state.llm_proxy = _make_mock_proxy(running=True)
    app.state.taos_opencode_password = "testpw"
    app.state.taos_opencode_session_id = None

    server = _fake_server()

    async def fake_ensure_server(state, model):
        return server

    monkeypatch.setattr(
        "tinyagentos.routes.taos_agent.ensure_taos_opencode_server",
        fake_ensure_server,
    )

    class _NormalAdapter:
        def __init__(self, cfg, sink):
            self._sink = sink
            self.session_id = None

        async def ensure_session(self):
            self.session_id = "ses_normal"

        async def prompt(self, text, trace_id=None, attachments=None):
            self._sink({"kind": "delta", "content": "pong"})
            self._sink({"kind": "final", "content": "pong"})

        async def close(self):
            pass

    monkeypatch.setattr(
        "tinyagentos.routes.taos_agent.OpenCodeAdapter",
        _NormalAdapter,
    )

    resp = await client.post(
        "/api/taos-agent/chat",
        json={"messages": [{"role": "user", "content": "Hi"}]},
    )
    assert resp.status_code == 200
    items = _parse_ndjson(resp.text)
    error_items = [i for i in items if "error" in i]
    assert len(error_items) == 0
    delta_items = [i for i in items if "delta" in i]
    assert len(delta_items) == 1
    assert delta_items[0]["delta"] == "pong"
    assert items[-1] == {"done": True}


# ---------------------------------------------------------------------------
# AgentLoop serialization: concurrent POSTs no longer race on the shared
# opencode session (tsk-icpt4i)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_chat_concurrent_second_request_queued_and_surfaced(client, app, monkeypatch):
    """While a turn is in flight, a second POST gets a single queued-notice
    frame + done, and after the first turn completes its message is surfaced
    in the first stream's tail before the final done."""
    await client.patch("/api/taos-agent/settings", json={"model": "gpt-4o"})
    app.state.llm_proxy = _make_mock_proxy(running=True)
    app.state.taos_opencode_password = "testpw"
    app.state.taos_opencode_session_id = None

    server = _fake_server()

    async def fake_ensure_server(state, model):
        return server

    monkeypatch.setattr(
        "tinyagentos.routes.taos_agent.ensure_taos_opencode_server",
        fake_ensure_server,
    )

    started = asyncio.Event()
    release = asyncio.Event()

    class _BlockingAdapter:
        def __init__(self, cfg, sink):
            self._sink = sink
            self.session_id = None

        async def ensure_session(self):
            self.session_id = "ses_block"

        async def prompt(self, text, trace_id=None, attachments=None):
            self._sink({"kind": "delta", "content": f"reply:{text}"})
            started.set()
            await release.wait()
            self._sink({"kind": "final", "content": f"reply:{text}"})

        async def close(self):
            pass

    monkeypatch.setattr(
        "tinyagentos.routes.taos_agent.OpenCodeAdapter",
        _BlockingAdapter,
    )

    first = asyncio.create_task(client.post(
        "/api/taos-agent/chat",
        json={"messages": [{"role": "user", "content": "first message"}]},
    ))
    await asyncio.wait_for(started.wait(), timeout=5)

    # Second request while the first turn is mid-flight → queued notice.
    resp2 = await client.post(
        "/api/taos-agent/chat",
        json={"messages": [{"role": "user", "content": "second message"}]},
    )
    assert resp2.status_code == 200
    items2 = _parse_ndjson(resp2.text)
    assert len(items2) == 2
    assert "queued" in items2[0]["delta"].lower()
    assert items2[-1] == {"done": True}

    # Let the first turn complete: its stream tail surfaces the queued message.
    release.set()
    resp1 = await asyncio.wait_for(first, timeout=5)
    assert resp1.status_code == 200
    items1 = _parse_ndjson(resp1.text)
    tail = [
        i for i in items1
        if "queued message received while working" in i.get("delta", "")
    ]
    assert len(tail) == 1
    assert "second message" in tail[0]["delta"]
    assert items1[-1] == {"done": True}
    # The queued frame comes after the turn's own reply delta.
    assert items1.index(tail[0]) > items1.index({"delta": "reply:first message"})


@pytest.mark.asyncio
async def test_chat_loop_idle_again_after_turn(client, app, monkeypatch):
    """After a completed turn the loop is IDLE, so the next POST is driven
    immediately (no stale queued notice)."""
    from tinyagentos.agent_loop import LoopState

    await client.patch("/api/taos-agent/settings", json={"model": "gpt-4o"})
    app.state.llm_proxy = _make_mock_proxy(running=True)
    app.state.taos_opencode_password = "testpw"
    app.state.taos_opencode_session_id = None

    server = _fake_server()

    async def fake_ensure_server(state, model):
        return server

    monkeypatch.setattr(
        "tinyagentos.routes.taos_agent.ensure_taos_opencode_server",
        fake_ensure_server,
    )

    class _NormalAdapter:
        def __init__(self, cfg, sink):
            self._sink = sink
            self.session_id = None

        async def ensure_session(self):
            self.session_id = "ses_seq"

        async def prompt(self, text, trace_id=None, attachments=None):
            self._sink({"kind": "delta", "content": "pong"})
            self._sink({"kind": "final", "content": "pong"})

        async def close(self):
            pass

    monkeypatch.setattr(
        "tinyagentos.routes.taos_agent.OpenCodeAdapter",
        _NormalAdapter,
    )

    for _ in range(2):
        resp = await client.post(
            "/api/taos-agent/chat",
            json={"messages": [{"role": "user", "content": "Hi"}]},
        )
        assert resp.status_code == 200
        items = _parse_ndjson(resp.text)
        assert {"delta": "pong"} in items
        assert not any("queued" in i.get("delta", "").lower() for i in items)
    assert app.state.taos_agent_loop.state is LoopState.IDLE


# ---------------------------------------------------------------------------
# GET /api/taos-agent/status — scoped payload (tsk-icpt4i)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_status_defaults_to_idle_without_loop(client):
    resp = await client.get("/api/taos-agent/status")
    assert resp.status_code == 200
    assert resp.json() == {
        "state": "idle",
        "current_turn_id": None,
        "queued_count": 0,
        "subagents": [],
    }


@pytest.mark.asyncio
async def test_status_scopes_subagent_fields(client, app):
    """result/error stay server-side: subagent dicts expose ONLY
    id/task/state/started_at."""
    from tinyagentos.agent_loop import AgentLoop

    loop = AgentLoop()
    app.state.taos_agent_loop = loop

    async def ok_worker(progress):
        return {"secret": "server-side result payload"}

    async def bad_worker(progress):
        raise RuntimeError("server-side error detail")

    ok_id = await loop.spawn_subagent("index files", ok_worker)
    bad_id = await loop.spawn_subagent("doomed job", bad_worker)
    await loop.await_subagent(ok_id)
    with pytest.raises(RuntimeError, match="server-side error detail"):
        await loop.await_subagent(bad_id)

    resp = await client.get("/api/taos-agent/status")
    assert resp.status_code == 200
    data = resp.json()
    assert set(data.keys()) == {"state", "current_turn_id", "queued_count", "subagents"}
    assert data["state"] == "idle"
    assert data["queued_count"] == 0
    assert len(data["subagents"]) == 2
    by_id = {s["id"]: s for s in data["subagents"]}
    assert by_id[ok_id]["state"] == "completed"
    assert by_id[bad_id]["state"] == "failed"
    for sub in data["subagents"]:
        assert set(sub.keys()) == {"id", "task", "state", "started_at"}
        assert "result" not in sub
        assert "error" not in sub
    # The payloads must not leak anywhere in the response body.
    assert "server-side" not in resp.text


# ---------------------------------------------------------------------------
# Kilo harness: a kilo turn runs kilo, not the opencode adapter with server=None
# ---------------------------------------------------------------------------

_KILO_STUB = r'''#!/bin/bash
test -n "$KILO_API_KEY" || { echo "KILO_API_KEY is not set" >&2; exit 1; }
[ -t 0 ] && { echo "stdin is a tty" >&2; exit 1; }
echo '{"type":"step_start","sessionID":"ses-1"}'
echo '{"type":"text","sessionID":"ses-1","part":{"type":"text","text":"pong"}}'
echo '{"type":"step_finish","sessionID":"ses-1"}'
'''


@pytest.mark.asyncio
async def test_chat_kilo_turn_runs_kilo_not_opencode(client, app, monkeypatch, tmp_path):
    """A kilo turn builds a KiloCliAdapter and streams "pong"; the opencode
    server is never touched (the old bug built an OpenCode adapter with
    server=None and died on server.base_url)."""
    import tinyagentos.routes.taos_agent as ta_module
    from tinyagentos.kilo_runtime import KiloHarness
    from tinyagentos.taos_agent_runtime import FRAMEWORK_KILO

    monkeypatch.setattr(ta_module, "system_agent_framework", lambda app_state: FRAMEWORK_KILO)

    # Stub the kilo binary with the three success lines from test_kilo_runtime.py.
    stub = tmp_path / "kilo"
    stub.write_text(_KILO_STUB)
    stub.chmod(0o755)

    harness = KiloHarness(
        home=tmp_path / "kilo-home", key="sk-kilo-test", model="kilo/kilo-auto/free",
        binary=str(stub),
    )
    harness.write_home()

    async def fake_ensure_taos_kilo_harness(app_state, model, system_prompt):
        return harness

    monkeypatch.setattr(ta_module, "ensure_taos_kilo_harness", fake_ensure_taos_kilo_harness)

    # The opencode path must not be called at all for a kilo turn.
    opencode_calls: list = []

    async def fake_ensure_opencode_server(state, model):
        opencode_calls.append(model)
        return _fake_server()

    monkeypatch.setattr(
        "tinyagentos.routes.taos_agent.ensure_taos_opencode_server",
        fake_ensure_opencode_server,
    )

    # A kilo_api_key secret is present (the readiness check reads it).
    app.state.secrets = SimpleNamespace(get=AsyncMock(return_value={"value": "sk-kilo-test"}))

    await client.patch("/api/taos-agent/settings", json={"model": "kilo/kilo-auto/free"})
    app.state.taos_opencode_password = "testpw"
    app.state.taos_opencode_session_id = None

    resp = await client.post(
        "/api/taos-agent/chat",
        json={"messages": [{"role": "user", "content": "ping"}]},
    )
    assert resp.status_code == 200
    assert "pong" in resp.text
    assert opencode_calls == [], "ensure_taos_opencode_server must not be called for a kilo turn"


# ---------------------------------------------------------------------------
# Kilo session prompt change: changed system prompt must start a new session
# ---------------------------------------------------------------------------

_KILO_STUB_CAPTURE = r'''#!/bin/bash
test -n "$KILO_API_KEY" || { echo "KILO_API_KEY is not set" >&2; exit 1; }
[ -t 0 ] && { echo "stdin is a tty" >&2; exit 1; }
# Echo the argv so the test can inspect session_id and message prefix
echo "ARGV: $@" > "$KILO_CAPTURE_FILE"
echo '{"type":"step_start","sessionID":"ses-new"}'
echo '{"type":"text","sessionID":"ses-new","part":{"type":"text","text":"pong"}}'
echo '{"type":"step_finish","sessionID":"ses-new"}'
'''


@pytest.mark.asyncio
async def test_chat_kilo_changed_prompt_starts_new_session(client, app, monkeypatch, tmp_path):
    """When the system prompt changes, a new kilo session must be started.

    The bug: KiloCliAdapter prefixes the system prompt only when session_id is
    None, but chat() restores app_state.taos_kilo_session_id on every turn and
    saves it after the turn. After the taOS Agent persona changes, the old
    session is resumed and the NEW system prompt never reaches kilo.

    This test sets taos_kilo_session_id="old-session" with a saved
    taos_kilo_session_prompt different from the current persona prompt, sends
    one chat turn, and asserts the adapter received session_id=None (so the
    stub kilo argv has no "-s old-session" and the message starts with the
    current system prompt). Also asserts the unchanged-prompt case still
    resumes "old-session".
    """
    import tinyagentos.routes.taos_agent as ta_module
    from tinyagentos.kilo_runtime import KiloHarness
    from tinyagentos.taos_agent_runtime import FRAMEWORK_KILO

    monkeypatch.setattr(ta_module, "system_agent_framework", lambda app_state: FRAMEWORK_KILO)

    # Capture file for the stub to write argv
    capture_file = tmp_path / "capture.txt"

    # Stub the kilo binary that captures argv to a file.
    stub = tmp_path / "kilo"
    stub.write_text(_KILO_STUB_CAPTURE.replace('$KILO_CAPTURE_FILE', str(capture_file)))
    stub.chmod(0o755)

    harness = KiloHarness(
        home=tmp_path / "kilo-home", key="sk-kilo-test", model="kilo/kilo-auto/free",
        binary=str(stub),
    )
    harness.write_home()

    async def fake_ensure_taos_kilo_harness(app_state, model, system_prompt):
        return harness

    monkeypatch.setattr(ta_module, "ensure_taos_kilo_harness", fake_ensure_taos_kilo_harness)

    # The opencode path must not be called at all for a kilo turn.
    opencode_calls: list = []

    async def fake_ensure_opencode_server(state, model):
        opencode_calls.append(model)
        return _fake_server()

    monkeypatch.setattr(
        "tinyagentos.routes.taos_agent.ensure_taos_opencode_server",
        fake_ensure_opencode_server,
    )

    # A kilo_api_key secret is present (the readiness check reads it).
    app.state.secrets = SimpleNamespace(get=AsyncMock(return_value={"value": "sk-kilo-test"}))

    await client.patch("/api/taos-agent/settings", json={"model": "kilo/kilo-auto/free"})
    app.state.taos_opencode_password = "testpw"
    app.state.taos_opencode_session_id = None

    # --- Case 1: Changed prompt should start a new session ---
    # Set up old session with a DIFFERENT prompt
    app.state.taos_kilo_session_id = "old-session"
    app.state.taos_kilo_session_prompt = "OLD PROMPT"

    # Set a persona (current prompt) that differs from the saved one
    persona_resp = await client.put("/api/taos-agent/persona", json={"persona": "NEW PROMPT"})
    assert persona_resp.status_code == 200, f"Persona patch failed: {persona_resp.text}"
    assert persona_resp.json()["persona"] == "NEW PROMPT"

    resp = await client.post(
        "/api/taos-agent/chat",
        json={"messages": [{"role": "user", "content": "ping"}]},
    )
    assert resp.status_code == 200
    assert "pong" in resp.text

    # Successful turn must not carry an error frame.
    items = _parse_ndjson(resp.text)
    error_items = [i for i in items if "error" in i]
    assert len(error_items) == 0

    assert opencode_calls == [], "ensure_taos_opencode_server must not be called for a kilo turn"

    # Read the captured argv from the file
    stderr_output = capture_file.read_text()

    # The stub should NOT have been called with "-s old-session"
    assert "-s old-session" not in stderr_output, (
        f"Expected new session (no -s old-session), but capture shows: {stderr_output}"
    )
    # The message should start with the NEW prompt "NEW PROMPT"
    assert "NEW PROMPT" in stderr_output, (
        f"Expected message to start with new prompt 'NEW PROMPT', capture: {stderr_output}"
    )

    # --- Case 2: Unchanged prompt should resume the old session ---
    # New capture file for second call
    capture_file2 = tmp_path / "capture2.txt"

    # Reset the stub call count by creating a new harness with a fresh stub
    stub2 = tmp_path / "kilo2"
    stub2.write_text(_KILO_STUB_CAPTURE.replace('$KILO_CAPTURE_FILE', str(capture_file2)))
    stub2.chmod(0o755)

    harness2 = KiloHarness(
        home=tmp_path / "kilo-home2", key="sk-kilo-test", model="kilo/kilo-auto/free",
        binary=str(stub2),
    )
    harness2.write_home()

    async def fake_ensure_taos_kilo_harness2(app_state, model, system_prompt):
        return harness2

    monkeypatch.setattr(ta_module, "ensure_taos_kilo_harness", fake_ensure_taos_kilo_harness2)

    # Now the saved prompt matches the current prompt
    app.state.taos_kilo_session_id = "old-session"
    app.state.taos_kilo_session_prompt = "SAME PROMPT"

    # Set persona to the same prompt
    persona_resp2 = await client.put("/api/taos-agent/persona", json={"persona": "SAME PROMPT"})
    assert persona_resp2.status_code == 200

    resp2 = await client.post(
        "/api/taos-agent/chat",
        json={"messages": [{"role": "user", "content": "ping2"}]},
    )
    assert resp2.status_code == 200

    # Successful turn must not carry an error frame.
    items2 = _parse_ndjson(resp2.text)
    error_items2 = [i for i in items2 if "error" in i]
    assert len(error_items2) == 0

    stderr_output2 = capture_file2.read_text()

    # The stub SHOULD have been called with "-s old-session"
    assert "-s old-session" in stderr_output2, (
        f"Expected resumed session with -s old-session, but capture shows: {stderr_output2}"
    )
    # The message should NOT have the system prompt prefixed (since it's a resume)
    assert "SAME PROMPT" not in stderr_output2, (
        f"Expected no prompt prefix on resume, capture: {stderr_output2}"
    )


# ---------------------------------------------------------------------------
# ensure_taos_opencode_server: legacy key re-scope failure remints locally
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_taos_agent_legacy_key_rescope_fail_remints(tmp_path, monkeypatch):
    """Stored legacy key (not in local store), update_agent_key returns False,
    gateway routable -> the key handed to opencode must be a local-store key
    (store.lookup(key) is not None), not the legacy one."""
    import tinyagentos.taos_agent_runtime as rt
    from tinyagentos.litellm_keystore import LiteLLMKeyStore, default_keystore_path

    spawned_cfgs: list = []

    class _FakeServer:
        def __init__(self, cfg):
            spawned_cfgs.append(cfg)
            self._cfg = cfg
        async def ensure_running(self, **kwargs):
            pass
        async def stop(self):
            pass
        @property
        def base_url(self):
            return f"http://127.0.0.1:{self._cfg.port}"
        def is_running(self):
            return True

    monkeypatch.setattr(rt, "OpenCodeServer", _FakeServer)

    class _FakeSettings:
        async def get_preference(self, user, ns):
            # Legacy key that is NOT in the local store
            return {"llm_key": "sk-legacy-postgres-key", "permitted_models": ["gpt-4o"]}
        async def save_preference(self, user, ns, prefs):
            pass

    mock_proxy = MagicMock()
    mock_proxy.port = 7834
    # update_agent_key returns False because the key is not in the local store
    mock_proxy.update_agent_key = AsyncMock(return_value=False)
    # create_agent_key should NOT be called - we want to test _mint_local_taos_agent_key
    mock_proxy.create_agent_key = AsyncMock(return_value="sk-should-not-be-used")

    state = SimpleNamespace(
        data_dir=tmp_path,
        llm_proxy=mock_proxy,
        desktop_settings=_FakeSettings(),
        taos_opencode_password=None,
        taos_opencode_server=None,
        taos_opencode_model=None,
        taos_opencode_session_id=None,
    )

    # Gateway is enabled and can serve the model
    import tinyagentos.llm_gateway as lg
    monkeypatch.setattr(lg, "enabled", lambda: True)
    async def mock_models_problem(*a, **kw):
        return None
    monkeypatch.setattr("tinyagentos.llm_gateway.cutover.models_problem", mock_models_problem)

    await rt.ensure_taos_opencode_server(state, "gpt-4o")

    assert len(spawned_cfgs) == 1
    key = spawned_cfgs[0].litellm_key
    # The key must be a NEW local-store key, not the legacy one
    assert key != "sk-legacy-postgres-key"
    # The key must exist in the local key store
    store = LiteLLMKeyStore(default_keystore_path(tmp_path))
    rec = store.lookup(key)
    assert rec is not None, f"key {key!r} not found in local store"
    assert rec["agent"] == "taos-agent"
    assert "gpt-4o" in rec["allowed_models"]
    assert "taos-embedding-default" in rec["allowed_models"]
    # The legacy key must NOT be in the store
    assert store.lookup("sk-legacy-postgres-key") is None
