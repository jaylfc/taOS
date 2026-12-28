"""A data folder copied to another machine keeps devices and collectors working."""
from __future__ import annotations

import shutil

import pytest

from tinyagentos.coding_live.store import CodingLiveStore
from tinyagentos.coding_live.wire import parse
from tinyagentos.device_store import DeviceStore

_FULL = (b'{"full": true, "sessions": [{"instance": "i", "run": "r", "id": "1",'
         b' "tool": "claude", "state": "idle"}]}')


@pytest.mark.asyncio
async def test_credentials_and_rights_survive_a_copied_data_folder(tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    old.mkdir()
    live, devices = CodingLiveStore(old / "coding_sessions.db"), DeviceStore(old / "devices.db")
    await live.init()
    await devices.init()
    made = await live.create_collector("u1", "workbench")
    await live.approve("u1", made["collector_id"])
    device = await devices.register(user_id="u1", platform="embedded", scopes={"sessions:read"})
    await live.apply(made["collector_id"], parse(_FULL))
    before = await live.list_sessions("u1")
    await live.close()
    await devices.close()

    shutil.copytree(old, new)
    shutil.rmtree(old)

    live, devices = CodingLiveStore(new / "coding_sessions.db"), DeviceStore(new / "devices.db")
    await live.init()
    await devices.init()
    try:
        who = await live.by_credential(made["credential"])
        assert who["user_id"] == "u1" and who["approved_at"] is not None
        await live.apply(who["collector_id"], parse(_FULL))
        assert [s["id"] for s in await live.list_sessions("u1")] == [s["id"] for s in before]
        found = await devices.get_by_token(device["scoped_token"])
        assert found["scopes"] == "sessions:read"
    finally:
        await live.close()
        await devices.close()
