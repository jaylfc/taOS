"""PR #4876 review fixes.

1. The controller-host taOS Agent harness never auto-approves grok tools: it
   runs with grok's own confinement (read-only tool allowlist, the `strict`
   filesystem/network sandbox, default permission mode) and refuses to run
   when the sandbox cannot be enforced (no bubblewrap).
2. A grok-build or kilo harness preference survives a controller restart
   (the lifespan re-decides once the Secrets store is open).
3. A failed resume drops the session on the controller adapters (grok, kilo).
"""
from __future__ import annotations

import logging

import pytest
import yaml
from grok_fake_cli import ERROR_NOT_SIGNED_IN, dumped_argv, ok_json, write_stub

from tinyagentos.grok_build_runtime import GrokBuildHarness, ensure_taos_grok_build_harness

SECRET = "xai-REVIEWFIX0000000001"


# ---------------------------------------------------------------- 1. confinement
@pytest.mark.asyncio
async def test_controller_argv_never_auto_approves(tmp_path):
    d = tmp_path / "bin"
    h = GrokBuildHarness(home=tmp_path / "home", key=SECRET, binary=write_stub(d, ok_json()))
    h.write_home()
    await h.run_turn("hi", None)
    argv = dumped_argv(d)
    assert "--always-approve" not in argv
    assert "--yolo" not in argv and "bypassPermissions" not in argv
    assert argv[argv.index("--permission-mode") + 1] == "default"
    assert argv[argv.index("--tools") + 1] == "read_file,grep,list_dir"
    assert argv[argv.index("--sandbox") + 1] == "strict"
    assert "--no-subagents" in argv and "--disable-web-search" in argv


def test_bridge_argv_still_auto_approves():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tinyagentos" / "scripts"))
    from grok_build_bridge import grok_cli

    argv = grok_cli.build_argv("grok", prompt_file="/p", workspace="/w")
    assert "--always-approve" in argv


class _Secrets:
    async def get(self, name, **_kwargs):
        return {"value": SECRET} if name == "xai_api_key" else None


class _State:
    def __init__(self, data_dir):
        self.secrets = _Secrets()
        self.data_dir = data_dir
        self.taos_grok_build_harness = None


@pytest.mark.asyncio
async def test_no_bubblewrap_means_no_harness(tmp_path, monkeypatch):
    import tinyagentos.grok_build_runtime as gr
    from tinyagentos.grok_build_runtime import GrokSandboxUnavailableError

    monkeypatch.setattr(gr, "resolve_grok_binary", lambda: "/usr/bin/grok")
    monkeypatch.setattr(gr, "resolve_bwrap", lambda: None, raising=False)
    with pytest.raises(GrokSandboxUnavailableError):
        await ensure_taos_grok_build_harness(_State(tmp_path), "", None)
    monkeypatch.setattr(gr, "resolve_bwrap", lambda: "/usr/bin/bwrap")
    assert await ensure_taos_grok_build_harness(_State(tmp_path), "", None) is not None


@pytest.mark.asyncio
async def test_chat_route_503_names_bubblewrap(monkeypatch):
    import tinyagentos.taos_agent_cli_harnesses as helpers
    from tinyagentos.grok_build_runtime import GrokSandboxUnavailableError

    async def no_sandbox(app_state, model, system_prompt):
        raise GrokSandboxUnavailableError("bwrap")

    monkeypatch.setattr(helpers, "ensure_taos_grok_build_harness", no_sandbox)
    harness, problem = await helpers.grok_build_harness_or_problem(object(), "", None)
    assert harness is None and problem.status_code == 503
    assert b"bubblewrap" in problem.body


# ---------------------------------------------------------------- 2. restart
def _app(tmp_path, framework):
    config = {"server": {"host": "0.0.0.0", "port": 6969}, "backends": [],
              "qmd": {"url": "http://localhost:7832"}, "agents": [],
              "metrics": {"poll_interval": 30, "retention_days": 30},
              "taos_agent": {"framework": framework}}
    (tmp_path / "config.yaml").write_text(yaml.dump(config))
    (tmp_path / ".setup_complete").touch()
    from tinyagentos.app import create_app
    return create_app(data_dir=tmp_path)


@pytest.mark.asyncio
@pytest.mark.parametrize("framework,secret", [("grok-build", "xai_api_key"), ("kilo", "kilo_api_key")])
async def test_preference_survives_restart(tmp_path, monkeypatch, framework, secret):
    import tinyagentos.grok_build_runtime as gr
    import tinyagentos.kilo_runtime as kr

    monkeypatch.setattr(gr, "resolve_grok_binary", lambda: "/usr/bin/grok")
    monkeypatch.setattr(gr, "resolve_bwrap", lambda: "/usr/bin/bwrap", raising=False)
    monkeypatch.setattr(kr, "resolve_kilo_binary", lambda: "/usr/bin/kilo")
    # The memory-store probe is not under test (the dev venv's taosmd may not
    # match the pinned one): answer "current" so start-up proceeds.
    from tinyagentos import memory_store_guard

    async def current(data_dir):
        return memory_store_guard.StoreStatus(state="current", exit_code=0, can_serve=True,
                                              message="", next_step="")

    monkeypatch.setattr(memory_store_guard, "check_at_startup", current)
    first = _app(tmp_path, framework)
    async with first.router.lifespan_context(first):
        await first.state.secrets.add(secret, "sk-restart-test-0001")
    second = _app(tmp_path, framework)  # a controller restart
    async with second.router.lifespan_context(second):
        decision = second.state.taos_agent_framework_decision
        assert decision.preference == framework
        assert decision.framework == framework, decision.reason


# ---------------------------------------------------------------- 3. failed resume
@pytest.mark.asyncio
async def test_grok_adapter_failed_resume_then_fresh_turn(tmp_path):
    from tinyagentos.adapters.grok_build_cli_adapter import GrokBuildCliAdapter, GrokBuildCliConfig
    from tinyagentos.taos_agent_cli_harnesses import save_grok_build_session

    d = tmp_path / "bin"
    stub = write_stub(d, ERROR_NOT_SIGNED_IN, rc=1)
    h = GrokBuildHarness(home=tmp_path / "home", key=SECRET, binary=stub)
    h.write_home()
    a = GrokBuildCliAdapter(GrokBuildCliConfig(harness=h), [].append)
    a.session_id = "stale"
    await a.prompt("x")
    argv = dumped_argv(d)
    assert argv[argv.index("--resume") + 1] == "stale"
    assert a.session_id is None
    state = type("S", (), {"taos_grok_build_session_id": "stale"})()
    save_grok_build_session(state, a, None)
    assert state.taos_grok_build_session_id is None
    write_stub(d, ok_json("pong", "fresh"))
    await a.prompt("y")
    assert "--resume" not in dumped_argv(d)
    assert a.session_id == "fresh"


@pytest.mark.asyncio
async def test_kilo_adapter_failed_resume_drops_session(tmp_path):
    from tinyagentos.adapters.kilo_cli_adapter import KiloCliAdapter, KiloCliConfig
    from tinyagentos.kilo_runtime import KiloHarness

    p = tmp_path / "kilo"
    p.write_text('#!/bin/bash\necho \'{"type":"error","error":{"data":{"message":"no such session"}}}\'\nexit 1\n')
    p.chmod(0o755)
    h = KiloHarness(home=tmp_path / "home", key="sk-kilo-x", binary=str(p))
    h.write_home()
    a = KiloCliAdapter(KiloCliConfig(harness=h), [].append)
    a.session_id = "stale"
    await a.prompt("x")
    assert a.session_id is None


# ---------------------------------------------------------------- nits
def test_both_key_names_granted_warns(caplog):
    from tinyagentos.grok_build_agent.provision import split_grok_secret

    caplog.set_level(logging.WARNING)
    key, rest = split_grok_secret("grok-build", [
        {"name": "XAI_API_KEY", "value": "xai-a"}, {"name": "GROK_CODE_XAI_API_KEY", "value": "xai-b"}])
    assert key == "xai-a", "XAI_API_KEY wins over the legacy alias"
    assert rest == []
    assert "GROK_CODE_XAI_API_KEY" in caplog.text and "xai-a" not in caplog.text


def test_bridge_session_map_is_bounded():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tinyagentos" / "scripts"))
    from grok_build_bridge.main import MAX_SESSIONS, remember_session

    sessions: dict[str, str] = {}
    for i in range(MAX_SESSIONS + 10):
        remember_session(sessions, f"c{i}", f"s{i}")
    assert len(sessions) == MAX_SESSIONS
    assert "c0" not in sessions and f"c{MAX_SESSIONS + 9}" in sessions
