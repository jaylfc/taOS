"""Updating an XAI_API_KEY secret rewrites grok.env in the Grok Build agents
that hold it (mirrors tests/test_kilo_key_rotation_route.py). Nothing is
restarted: each turn is a fresh grok process that reads the file."""
from __future__ import annotations

from unittest.mock import patch

import pytest
from kilo_fake_container import FakeContainer

from tinyagentos.grok_build_agent.credentials import GROK_ENV_PATH

NEW = "xai-rotated-0001"


def _patched(fcs, tmp_path):
    def fc_for(name):
        return fcs.setdefault(name, FakeContainer(tmp_path / name))

    async def push(name, local, remote):
        return await fc_for(name).push(name, local, remote)

    async def run(name, argv, **kw):
        return await fc_for(name).run(name, argv)

    return (patch("tinyagentos.grok_build_agent.secret_rotation.push_file", push),
            patch("tinyagentos.grok_build_agent.secret_rotation.exec_in_container", run))


@pytest.mark.asyncio
async def test_secret_update_rotates_key_for_grok_build_holders_only(client, app, tmp_path):
    app.state.config.agents.append({"name": "grok-1", "framework": "grok-build"})
    app.state.config.agents.append({"name": "kilo-1", "framework": "kilo"})
    r = await client.post("/api/secrets", json={
        "name": "XAI_API_KEY", "value": "xai-old", "agents": ["grok-1", "kilo-1"]})
    assert r.status_code == 200
    fcs: dict[str, FakeContainer] = {}
    p1, p2 = _patched(fcs, tmp_path)
    with p1, p2:
        r = await client.put("/api/secrets/XAI_API_KEY", json={"value": NEW})
    assert r.status_code == 200
    assert list(fcs) == ["taos-agent-grok-1"]
    fc = fcs["taos-agent-grok-1"]
    assert fc.real(GROK_ENV_PATH).read_text() == f"XAI_API_KEY={NEW}\n"
    assert fc.mode(GROK_ENV_PATH) == 0o600
    assert not [a for a in fc.argv if "systemctl" in a]
    assert r.json()["grok_build_rotation"] == {"grok-1": "rotated"}
    assert NEW not in r.text


@pytest.mark.asyncio
async def test_other_secret_update_touches_no_container(client, app):
    app.state.config.agents.append({"name": "grok-1", "framework": "grok-build"})
    await client.post("/api/secrets", json={"name": "OTHER", "value": "a", "agents": ["grok-1"]})
    with patch("tinyagentos.grok_build_agent.secret_rotation.exec_in_container") as ex:
        r = await client.put("/api/secrets/OTHER", json={"value": "b"})
    assert r.status_code == 200
    ex.assert_not_called()


@pytest.mark.asyncio
async def test_legacy_env_name_rotates_too(client, app, tmp_path):
    app.state.config.agents.append({"name": "grok-2", "framework": "grok-build"})
    await client.post("/api/secrets", json={
        "name": "GROK_CODE_XAI_API_KEY", "value": "xai-old", "agents": ["grok-2"]})
    fcs: dict[str, FakeContainer] = {}
    p1, p2 = _patched(fcs, tmp_path)
    with p1, p2:
        r = await client.put("/api/secrets/GROK_CODE_XAI_API_KEY", json={"value": NEW})
    assert r.status_code == 200
    assert fcs["taos-agent-grok-2"].real(GROK_ENV_PATH).read_text() == f"XAI_API_KEY={NEW}\n"
