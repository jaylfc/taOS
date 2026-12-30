"""convert-to-lxc must know the agents can come back before it deletes one."""
from __future__ import annotations

import types

import pytest


@pytest.mark.asyncio
async def test_convert_deletes_nothing_when_agents_could_not_come_back(monkeypatch, tmp_path, capsys):
    from tinyagentos.cli import worker

    async def port():
        return 7838

    async def cannot(agents):
        return "the Incus project user-999 does not allow proxy devices"

    async def never(agents):
        raise AssertionError("deleted agents that cannot come back")

    monkeypatch.setattr(worker, "_get_verified_gateway_port", port)
    monkeypatch.setattr(worker, "_get_agent_controller_port", port)
    monkeypatch.setattr(worker, "resolve_data_dir", lambda: tmp_path)
    monkeypatch.setattr(worker, "load_config", lambda _p: types.SimpleNamespace(server={}))
    monkeypatch.setattr(worker, "list_flat_mode_agents",
                        lambda: [{"name": "taos-agent-a", "state": "RUNNING"}])
    monkeypatch.setattr(worker, "why_agents_cannot_return", cannot)
    monkeypatch.setattr(worker, "drain_and_delete_agents", never)
    monkeypatch.setattr(worker.subprocess, "run", lambda *a, **k: pytest.fail("installer started"))
    rc = await worker._convert_to_lxc(types.SimpleNamespace(controller_url="http://c.invalid", yes=True))
    assert rc == 1
    assert "Nothing was deleted" in capsys.readouterr().err
