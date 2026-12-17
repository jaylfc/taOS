"""Updating the KILO_API_KEY secret rewrites kilo.env and restarts kilo-serve
only, in the Kilo agents that hold the secret (card tsk-phh4no)."""
from __future__ import annotations

from unittest.mock import patch

import pytest
from kilo_fake_container import FakeContainer

from tinyagentos.kilo_agent.env_file import KILO_ENV_PATH

NEW = "kilo-sk-rotated-0001"


@pytest.mark.asyncio
async def test_secret_update_rotates_key_for_kilo_holders_only(client, app, tmp_path):
    app.state.config.agents.append({"name": "kilo-1", "framework": "kilo"})
    app.state.config.agents.append({"name": "other", "framework": "hermes"})
    r = await client.post("/api/secrets", json={
        "name": "KILO_API_KEY", "value": "kilo-sk-old", "agents": ["kilo-1", "other"]})
    assert r.status_code == 200
    fcs: dict[str, FakeContainer] = {}

    def fc_for(name):
        return fcs.setdefault(name, FakeContainer(tmp_path / name))

    async def push(name, local, remote):
        return await fc_for(name).push(name, local, remote)

    async def run(name, argv, **kw):
        return await fc_for(name).run(name, argv)

    with patch("tinyagentos.kilo_agent.secret_rotation.push_file", push), \
         patch("tinyagentos.kilo_agent.secret_rotation.exec_in_container", run):
        r = await client.put("/api/secrets/KILO_API_KEY", json={"value": NEW})
    assert r.status_code == 200
    assert list(fcs) == ["taos-agent-kilo-1"]
    fc = fcs["taos-agent-kilo-1"]
    assert fc.real(KILO_ENV_PATH).read_text() == f"KILO_API_KEY={NEW}\n"
    assert fc.mode(KILO_ENV_PATH) == 0o600
    assert [a for a in fc.argv if "systemctl" in a] == [["systemctl", "restart", "kilo-serve.service"]]
    assert NEW not in r.text


@pytest.mark.asyncio
async def test_other_secret_update_touches_no_container(client, app):
    app.state.config.agents.append({"name": "kilo-1", "framework": "kilo"})
    await client.post("/api/secrets", json={"name": "OTHER", "value": "a", "agents": ["kilo-1"]})
    with patch("tinyagentos.kilo_agent.secret_rotation.exec_in_container") as ex:
        r = await client.put("/api/secrets/OTHER", json={"value": "b"})
    assert r.status_code == 200
    ex.assert_not_called()


@pytest.mark.asyncio
async def test_suffixed_and_lowercase_key_names_rotate_too(client, app, tmp_path):
    app.state.config.agents.append({"name": "kilo-2", "framework": "kilo"})
    await client.post("/api/secrets", json={
        "name": "kilo_api_key_2", "value": "kilo-sk-old", "agents": ["kilo-2"]})
    fc = FakeContainer(tmp_path / "c2")

    async def push(name, local, remote):
        return await fc.push(name, local, remote)

    async def run(name, argv, **kw):
        return await fc.run(name, argv)

    with patch("tinyagentos.kilo_agent.secret_rotation.push_file", push), \
         patch("tinyagentos.kilo_agent.secret_rotation.exec_in_container", run):
        r = await client.put("/api/secrets/kilo_api_key_2", json={"value": NEW})
    assert r.status_code == 200
    assert fc.real(KILO_ENV_PATH).read_text() == f"KILO_API_KEY={NEW}\n"
    assert [a for a in fc.argv if "systemctl" in a] == [["systemctl", "restart", "kilo-serve.service"]]
