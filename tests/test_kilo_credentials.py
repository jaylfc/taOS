"""Kilo per-agent credentials (card tsk-phh4no): the API key reaches only the
kilo-serve unit, through a 0600 env file, and never argv, logs or the bridge."""
from __future__ import annotations

import logging
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from kilo_fake_container import FakeContainer

from tinyagentos.kilo_agent.bridge_env import scrub_bridge_env
from tinyagentos.kilo_agent.env_file import (
    KILO_ENV_PATH,
    KiloCredentialError,
    write_kilo_env,
)
from tinyagentos.kilo_agent.rotation import rotate_kilo_key

KEY = "kilo-sk-9f8e7d6c5b4a3210"


@pytest.fixture
def fc(tmp_path):
    return FakeContainer(tmp_path / "ctr")


@pytest.mark.asyncio
async def test_kilo_env_file_mode_0600(fc):
    await write_kilo_env("c1", KEY, push=fc.push, run=fc.run)
    assert fc.real(KILO_ENV_PATH).read_text() == f"KILO_API_KEY={KEY}\n"
    assert fc.mode(KILO_ENV_PATH) == 0o600
    assert fc.mode(str(Path(KILO_ENV_PATH).parent)) == 0o700


@pytest.mark.asyncio
async def test_kilo_key_never_in_argv_or_logs(fc, caplog):
    caplog.set_level(logging.DEBUG)
    await write_kilo_env("c1", KEY, push=fc.push, run=fc.run)
    await rotate_kilo_key("c1", KEY + "2", push=fc.push, run=fc.run)
    assert fc.argv, "nothing was run"
    for argv in fc.argv:
        assert not any(KEY in a for a in argv)
    assert KEY not in caplog.text
    # the host-side temp file that carried it is gone
    assert all(not Path(local).exists() for local, _ in fc.pushed)


@pytest.mark.asyncio
async def test_kilo_key_not_leaked_when_push_fails(fc, caplog):
    caplog.set_level(logging.DEBUG)
    fc.push_rc, fc.push_out = 1, f"cannot write {KEY}"
    with pytest.raises(KiloCredentialError) as ei:
        await write_kilo_env("c1", KEY, push=fc.push, run=fc.run)
    assert KEY not in str(ei.value)
    assert KEY not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", ["", "a b", "k\nLD_PRELOAD=/x", "k\r", 'k"q', "k$HOME", "x" * 600])
async def test_kilo_key_rejects_env_file_injection(fc, bad):
    with pytest.raises(KiloCredentialError) as ei:
        await write_kilo_env("c1", bad, push=fc.push, run=fc.run)
    assert bad.strip() == "" or bad not in str(ei.value)
    assert fc.pushed == []


def test_bridge_env_has_no_kilo_key():
    env = {"KILO_API_KEY": KEY, "KILO_API_KEY_2": KEY, "TAOS_AGENT_NAME": "a", "OPENAI_API_KEY": "x"}
    out = scrub_bridge_env(env)
    assert "KILO_API_KEY" not in out and "KILO_API_KEY_2" not in out
    assert out["TAOS_AGENT_NAME"] == "a" and out["OPENAI_API_KEY"] == "x"
    assert KEY not in repr(out)


@pytest.mark.asyncio
async def test_key_rotation_restarts_kilo_serve_only(fc):
    await rotate_kilo_key("c1", KEY, push=fc.push, run=fc.run)
    restarts = [a for a in fc.argv if "systemctl" in a]
    assert restarts == [["systemctl", "restart", "kilo-serve.service"]]
    assert fc.real(KILO_ENV_PATH).read_text() == f"KILO_API_KEY={KEY}\n"


@pytest.mark.asyncio
async def test_failed_write_does_not_restart_kilo_serve(fc):
    fc.push_rc = 1
    with pytest.raises(KiloCredentialError):
        await rotate_kilo_key("c1", KEY, push=fc.push, run=fc.run)
    assert not [a for a in fc.argv if "systemctl" in a]


@pytest.mark.asyncio
async def test_deploy_keeps_kilo_key_out_of_container_env_and_writes_env_file(tmp_path):
    """The real deploy path: a KILO_API_KEY secret must not become container
    env (the bridge would inherit it); it lands only in kilo.env, 0600."""
    from tinyagentos.deployer import DeployRequest, deploy_agent

    fc = FakeContainer(tmp_path / "ctr")

    async def mock_exec(name, cmd, **kw):
        if "hostname -I" in " ".join(cmd):
            return (0, "10.0.0.5")
        return await fc.run(name, cmd)

    store = AsyncMock()
    store.get_agent_secrets = AsyncMock(return_value=[{"name": "KILO_API_KEY", "value": KEY}])
    req = DeployRequest(
        name="kilo-1", framework="kilo", model=None, data_dir=tmp_path,
        secrets_store=store, extra_config={"agent_controller_port": 6972},
    )
    with patch("tinyagentos.deployer.create_container", new_callable=AsyncMock) as create, \
         patch("tinyagentos.deployer.exec_in_container", side_effect=mock_exec), \
         patch("tinyagentos.deployer.push_file", side_effect=fc.push), \
         patch("tinyagentos.deployer.add_proxy_device", new_callable=AsyncMock,
               return_value={"success": True, "output": ""}):
        create.return_value = {"success": True, "name": "taos-agent-kilo-1"}
        result = await deploy_agent(req)
    assert result["success"] is True, result
    env = create.call_args.kwargs["env"]
    assert not any(KEY in str(v) for v in env.values())
    assert "KILO_API_KEY" not in env
    assert fc.real(KILO_ENV_PATH).read_text() == f"KILO_API_KEY={KEY}\n"
    assert fc.mode(KILO_ENV_PATH) == 0o600
    for argv in fc.argv:
        assert not any(KEY in a for a in argv)
