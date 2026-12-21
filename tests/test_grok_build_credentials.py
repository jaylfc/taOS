"""Grok Build per-agent credentials (mirrors tests/test_kilo_credentials.py).

The optional xAI API key reaches the container only as a 0600 env file
(/root/.config/taos/grok.env, ``XAI_API_KEY=...``) that the bridge reads per
turn into grok's child environment. It is never container env, argv or a log
line. A rotation is a file rewrite: no unit restarts (every turn is a fresh
grok process). A person's own Grok/SuperGrok login (``grok login``) needs no
secret at all.
"""
from __future__ import annotations

import logging
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from kilo_fake_container import FakeContainer

from tinyagentos.grok_build_agent.credentials import (
    GROK_ENV_PATH,
    GrokCredentialError,
    is_grok_key_name,
    rotate_grok_key,
    scrub_bridge_env,
    write_grok_env,
)
from tinyagentos.grok_build_agent.provision import split_grok_secret

KEY = "xai-9f8e7d6c5b4a3210fedcba"


@pytest.fixture
def fc(tmp_path):
    return FakeContainer(tmp_path / "ctr")


@pytest.mark.asyncio
async def test_grok_env_file_mode_0600(fc):
    await write_grok_env("c1", KEY, push=fc.push, run=fc.run)
    assert GROK_ENV_PATH == "/root/.config/taos/grok.env"
    assert fc.real(GROK_ENV_PATH).read_text() == f"XAI_API_KEY={KEY}\n"
    assert fc.mode(GROK_ENV_PATH) == 0o600
    assert fc.mode(str(Path(GROK_ENV_PATH).parent)) == 0o700


@pytest.mark.asyncio
async def test_grok_key_never_in_argv_or_logs(fc, caplog):
    caplog.set_level(logging.DEBUG)
    await write_grok_env("c1", KEY, push=fc.push, run=fc.run)
    await rotate_grok_key("c1", KEY + "2", push=fc.push, run=fc.run)
    for argv in fc.argv:
        assert not any(KEY in a for a in argv)
    assert KEY not in caplog.text
    assert all(not Path(local).exists() for local, _ in fc.pushed)


@pytest.mark.asyncio
async def test_grok_key_not_leaked_when_push_fails(fc, caplog):
    caplog.set_level(logging.DEBUG)
    fc.push_rc, fc.push_out = 1, f"cannot write {KEY}"
    with pytest.raises(GrokCredentialError) as ei:
        await write_grok_env("c1", KEY, push=fc.push, run=fc.run)
    assert KEY not in str(ei.value) and KEY not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", ["", "a b", "k\nLD_PRELOAD=/x", "k\r", 'k"q', "k$HOME", "k`id`", "x" * 600])
async def test_grok_key_rejects_env_file_injection(fc, bad):
    with pytest.raises(GrokCredentialError):
        await write_grok_env("c1", bad, push=fc.push, run=fc.run)
    assert fc.pushed == []


def test_key_names():
    for name in ("XAI_API_KEY", "xai_api_key", "XAI_API_KEY_2", "GROK_CODE_XAI_API_KEY"):
        assert is_grok_key_name(name), name
    for name in ("KILO_API_KEY", "OPENAI_API_KEY", "XAI", "MY_XAI_API_KEY"):
        assert not is_grok_key_name(name), name


def test_bridge_env_has_no_grok_key():
    env = {"XAI_API_KEY": KEY, "GROK_CODE_XAI_API_KEY": KEY, "TAOS_AGENT_NAME": "a"}
    out = scrub_bridge_env(env)
    assert out == {"TAOS_AGENT_NAME": "a"}


@pytest.mark.asyncio
async def test_rotation_rewrites_file_and_restarts_nothing(fc):
    await rotate_grok_key("c1", KEY, push=fc.push, run=fc.run)
    assert not [a for a in fc.argv if "systemctl" in a]
    assert fc.real(GROK_ENV_PATH).read_text() == f"XAI_API_KEY={KEY}\n"


def test_split_only_for_grok_build():
    secrets = [{"name": "XAI_API_KEY", "value": KEY}, {"name": "OTHER", "value": "o"}]
    assert split_grok_secret("kilo", secrets) == (None, secrets)
    key, rest = split_grok_secret("grok-build", secrets)
    assert key == KEY and rest == [{"name": "OTHER", "value": "o"}]


async def _deploy(tmp_path, secrets):
    from tinyagentos.deployer import DeployRequest, deploy_agent

    fc = FakeContainer(tmp_path / "ctr")

    async def mock_exec(name, cmd, **kw):
        if "hostname -I" in " ".join(cmd):
            return (0, "10.0.0.5")
        return await fc.run(name, cmd)

    store = AsyncMock()
    store.get_agent_secrets = AsyncMock(return_value=secrets)
    req = DeployRequest(
        name="grok-1", framework="grok-build", model=None, data_dir=tmp_path,
        secrets_store=store, extra_config={"agent_controller_port": 6972},
    )
    with patch("tinyagentos.deployer.create_container", new_callable=AsyncMock) as create, \
         patch("tinyagentos.deployer.exec_in_container", side_effect=mock_exec), \
         patch("tinyagentos.deployer.push_file", side_effect=fc.push), \
         patch("tinyagentos.deployer.add_proxy_device", new_callable=AsyncMock,
               return_value={"success": True, "output": ""}):
        create.return_value = {"success": True, "name": "taos-agent-grok-1"}
        result = await deploy_agent(req)
    return result, create, fc


@pytest.mark.asyncio
async def test_deploy_keeps_key_out_of_container_env_and_writes_env_file(tmp_path):
    result, create, fc = await _deploy(tmp_path, [{"name": "XAI_API_KEY", "value": KEY}])
    assert result["success"] is True, result
    env = create.call_args.kwargs["env"]
    assert not any(KEY in str(v) for v in env.values())
    assert "XAI_API_KEY" not in env
    assert fc.real(GROK_ENV_PATH).read_text() == f"XAI_API_KEY={KEY}\n"
    assert fc.mode(GROK_ENV_PATH) == 0o600
    for argv in fc.argv:
        assert not any(KEY in a for a in argv)
    # The shared git author guard and bus identity modules are installed too.
    assert "git_guard" in result["steps"] and "kilo_identity" in result["steps"]
    assert "grok_env" in result["steps"]
    remotes = [r for _, r in fc.pushed]
    assert any(r.startswith("/tmp/grok_build_bridge/") for r in remotes), remotes
    assert "/tmp/install_grok-build.sh" in remotes


@pytest.mark.asyncio
async def test_deploy_without_key_still_provisions(tmp_path):
    result, _create, fc = await _deploy(tmp_path, [])
    assert result["success"] is True, result
    assert "grok_env" not in result["steps"]
    assert "git_guard" in result["steps"]
    assert not fc.real(GROK_ENV_PATH).exists()
