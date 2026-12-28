"""PR #4876 bot round: behaviour fixes found by the review bots.

1. A grok reply that is not ok never reads as a successful TurnResult.
2. First-use harness set-up (git init, file I/O) runs off the event loop.
3. A raised adapter turn also drops the session.
4. grok.env / kilo.env are replaced atomically (stage, chmod, mv -f).
5. Rotation uses the deploy selection rule and the stored value, and an
   empty value removes the key file.
6. Shutdown interrupts an idle SSE subscription.
7. A reply that could not be delivered is logged loudly.
"""
from __future__ import annotations

import asyncio
import logging
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from kilo_fake_container import FakeContainer
from test_grok_build_key_rotation_route import _patched

from tinyagentos.grok_build_agent.credentials import GROK_ENV_PATH, rotate_grok_key
from tinyagentos.grok_build_agent.secret_rotation import rotate_for_secret_update
from tinyagentos.grok_build_runtime import GrokBuildHarness, ensure_taos_grok_build_harness
from tinyagentos.kilo_agent.env_file import KILO_ENV_PATH, KiloCredentialError, write_kilo_env

SCRIPTS = Path(__file__).resolve().parent.parent / "tinyagentos" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

KEY = "xai-BOTROUND0000000001"


# ------------------------------------------------------- 1. not-ok reply, rc 0
@pytest.mark.asyncio
async def test_error_reply_with_exit_zero_is_not_a_success(tmp_path, monkeypatch):
    from tinyagentos.scripts.grok_build_bridge import grok_cli

    async def fake_turn(*a, **kw):
        return grok_cli.GrokReply(ok=False, error="model said no", returncode=0)

    monkeypatch.setattr(grok_cli, "run_turn", fake_turn)
    h = GrokBuildHarness(home=tmp_path / "h", key=KEY)
    h.write_home()
    result = await h.run_turn("hi", None)
    assert result.returncode != 0
    assert result.reply == "" and "model said no" in result.detail


# ------------------------------------------------------- 2. off the event loop
@pytest.mark.asyncio
async def test_harness_setup_runs_off_the_event_loop(tmp_path, monkeypatch):
    import tinyagentos.grok_build_runtime as gr

    monkeypatch.setattr(gr, "resolve_grok_binary", lambda: "/usr/bin/grok")
    monkeypatch.setattr(gr, "resolve_bwrap", lambda: "/usr/bin/bwrap")
    seen: list[int] = []
    monkeypatch.setattr(GrokBuildHarness, "write_home", lambda self: seen.append(threading.get_ident()))

    async def get(name, **_kwargs):
        return {"value": KEY}

    state = SimpleNamespace(secrets=SimpleNamespace(get=get), data_dir=tmp_path,
                            taos_grok_build_harness=None)
    await ensure_taos_grok_build_harness(state, "", None)
    assert seen and seen[0] != threading.get_ident()


# ------------------------------------------------------- 3. raised turn
@pytest.mark.asyncio
async def test_adapter_exception_drops_the_session():
    from tinyagentos.adapters.grok_build_cli_adapter import GrokBuildCliAdapter

    class Boom:
        async def run_turn(self, message, session_id):
            raise RuntimeError("spawn failed")

    ad = GrokBuildCliAdapter.__new__(GrokBuildCliAdapter)
    ad._cfg = SimpleNamespace(harness=Boom(), system=None)
    ad.session_id = "stale-session"
    out: list[dict] = []

    async def sink(reply):
        out.append(reply)

    ad._sink = sink
    ad._emit = sink
    await ad.prompt("hello", "t1")
    assert ad.session_id is None
    assert out and out[0]["kind"] == "error"


# ------------------------------------------------------- 4. atomic env write
@pytest.fixture
def fc(tmp_path):
    return FakeContainer(tmp_path / "ctr")


@pytest.mark.asyncio
async def test_env_file_is_staged_then_renamed(fc):
    await rotate_grok_key("c1", KEY, push=fc.push, run=fc.run)
    remotes = [r for _, r in fc.pushed]
    assert remotes and GROK_ENV_PATH not in remotes, "push must target a staged sibling"
    assert Path(remotes[0]).parent == Path(GROK_ENV_PATH).parent
    assert ["mv", "-f", remotes[0], GROK_ENV_PATH] in fc.argv
    assert fc.real(GROK_ENV_PATH).read_text() == f"XAI_API_KEY={KEY}\n"
    assert fc.mode(GROK_ENV_PATH) == 0o600
    assert not fc.real(remotes[0]).exists()


@pytest.mark.asyncio
async def test_failed_stage_leaves_the_old_key_and_cleans_up(fc):
    await rotate_grok_key("c1", "xai-OLD00000000000001", push=fc.push, run=fc.run)
    fc.fail_argv0 = "chown"
    with pytest.raises(Exception) as ei:
        await rotate_grok_key("c1", KEY, push=fc.push, run=fc.run)
    assert KEY not in str(ei.value)
    assert fc.real(GROK_ENV_PATH).read_text() == "XAI_API_KEY=xai-OLD00000000000001\n"
    staged = [r for _, r in fc.pushed][-1]
    assert not fc.real(staged).exists()
    assert ["rm", "-f", staged] in fc.argv


@pytest.mark.asyncio
async def test_kilo_env_uses_the_same_atomic_write(fc):
    await write_kilo_env("c1", "kilo-key-0000000001", push=fc.push, run=fc.run)
    assert KILO_ENV_PATH not in [r for _, r in fc.pushed]
    assert ["mv", "-f", [r for _, r in fc.pushed][0], KILO_ENV_PATH] in fc.argv
    with pytest.raises(KiloCredentialError):
        await write_kilo_env("c1", "bad key", push=fc.push, run=fc.run)


# ------------------------------------------------------- 5. rotation
class _Store:
    def __init__(self, by_agent):
        self.by_agent = by_agent

    async def get_agent_secrets(self, agent, **_kwargs):
        return self.by_agent[agent]


def _sec(name, value):
    return {"name": name, "value": value, "category": "x"}


AGENTS = [{"name": "g1", "framework": "grok-build"}]


@pytest.mark.asyncio
async def test_rotation_writes_the_stored_value_not_the_request_value(fc, tmp_path):
    store = _Store({"g1": [_sec("XAI_API_KEY", "xai-STORED-B")]})
    p1, p2 = _patched({"taos-agent-g1": fc}, tmp_path)
    with p1, p2:  # a late request A carries its own, older value
        res = await rotate_for_secret_update("XAI_API_KEY", "xai-STALE-A", ["g1"], AGENTS, store)
    assert res == {"g1": "rotated"}
    assert fc.real(GROK_ENV_PATH).read_text() == "XAI_API_KEY=xai-STORED-B\n"


@pytest.mark.asyncio
async def test_rotation_follows_the_deploy_selection_rule(fc, tmp_path):
    store = _Store({"g1": [_sec("XAI_API_KEY_2", "xai-second"), _sec("XAI_API_KEY", "xai-first"),
                           _sec("GROK_CODE_XAI_API_KEY", "xai-legacy")]})
    p1, p2 = _patched({"taos-agent-g1": fc}, tmp_path)
    with p1, p2:  # an update to a key the agent does not use changes nothing
        assert await rotate_for_secret_update("XAI_API_KEY_2", "x", ["g1"], AGENTS, store) == {}
        assert not fc.real(GROK_ENV_PATH).exists()
        await rotate_for_secret_update("XAI_API_KEY", "x", ["g1"], AGENTS, store)
    assert fc.real(GROK_ENV_PATH).read_text() == "XAI_API_KEY=xai-first\n"


@pytest.mark.asyncio
async def test_empty_key_removes_the_key_file(fc, tmp_path):
    await rotate_grok_key("c1", KEY, push=fc.push, run=fc.run)
    store = _Store({"g1": [_sec("XAI_API_KEY", "")]})
    p1, p2 = _patched({"taos-agent-g1": fc}, tmp_path)
    with p1, p2:
        res = await rotate_for_secret_update("XAI_API_KEY", "", ["g1"], AGENTS, store)
    assert res == {"g1": "rotated"}
    assert not fc.real(GROK_ENV_PATH).exists()


@pytest.mark.asyncio
async def test_route_empty_value_still_rotates(client, app, tmp_path):
    app.state.config.agents.append({"name": "grok-1", "framework": "grok-build"})
    await client.post("/api/secrets", json={"name": "XAI_API_KEY", "value": "xai-old",
                                            "agents": ["grok-1"]})
    fcs: dict[str, FakeContainer] = {}
    p1, p2 = _patched(fcs, tmp_path)
    with p1, p2:
        r = await client.put("/api/secrets/XAI_API_KEY", json={"value": ""})
    assert r.status_code == 200
    assert r.json()["grok_build_rotation"] == {"grok-1": "rotated"}


# ------------------------------------------------------- 6. shutdown vs idle SSE
def _bridge(tmp_path):
    from grok_build_bridge.config import BridgeConfig
    from grok_build_bridge.main import GrokBridge

    cfg = BridgeConfig(bridge_url="http://t", agent_name="a", local_token="x",
                       grok_binary="grok", workspace=str(tmp_path), home=str(tmp_path),
                       key_file=str(tmp_path / "k"), turn_timeout=5.0)
    return GrokBridge(cfg)


@pytest.mark.asyncio
async def test_stop_interrupts_an_idle_subscription(tmp_path):
    bridge = _bridge(tmp_path)
    closed = asyncio.Event()

    async def idle(channel):
        try:
            await asyncio.Event().wait()
            yield {}
        finally:
            closed.set()

    async def boot():
        return {"channel": {}, "agent_name": "a"}

    bridge._taos.fetch_bootstrap = boot
    bridge._taos.subscribe_events = idle
    stop = asyncio.Event()
    task = asyncio.create_task(bridge.run_forever(stop))
    await asyncio.sleep(0.05)
    stop.set()
    await asyncio.wait_for(task, timeout=2)
    assert closed.is_set()
    await bridge.close()


# ------------------------------------------------------- 7. undelivered reply
@pytest.mark.asyncio
async def test_undelivered_reply_is_logged(tmp_path, caplog):
    bridge = _bridge(tmp_path)

    async def failing(*a, **kw):
        return False

    bridge._taos.post_reply = failing
    with caplog.at_level(logging.ERROR, logger="grok-build-bridge"):
        await bridge._post({}, {"id": "m1", "channel_id": "c"}, "final", content="x")
    assert any("not delivered" in r.getMessage() and "m1" in r.getMessage() for r in caplog.records)
    await bridge.close()
