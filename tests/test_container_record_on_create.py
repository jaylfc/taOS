"""Every container taOS creates is written into the controller's record."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
import pytest_asyncio

from tinyagentos import containers
from tinyagentos.app_containers import AppContainersStore
from tinyagentos.container_record import recorder
from tinyagentos.containers import created, lxc


class _Pairing:
    async def get_signing_key(self, name):
        return b"k" * 32 if name == "box" else None

    async def paired_by(self, name):
        return "admin-id"


@pytest_asyncio.fixture
async def store(tmp_path, monkeypatch):
    s = AppContainersStore(tmp_path / "c.db")
    await s.init()

    async def run(cmd, timeout=120):
        if "volatile.uuid" in cmd:
            return 0, "uuid-" + cmd[-2].split(":")[-1] + "\n"
        if cmd[:2] == ["incus", "list"]:
            return 0, "[]"
        return 0, ""

    monkeypatch.setattr(containers, "_run", run)
    monkeypatch.setattr(lxc, "_run", run)
    monkeypatch.setattr(created, "_on_created", recorder(s, _Pairing(), SimpleNamespace()))
    yield s
    await s.close()


@pytest.mark.asyncio
async def test_both_ways_of_creating_write_the_record(store):
    assert (await containers.create_container("one"))["success"]
    assert (await containers.create_container("two", remote="box"))["success"]
    assert (await lxc.LXCBackend().create_container("three"))["success"]
    got = {(r["node"], r["backend_ref"], r["instance_uuid"], r["created_by"])
           for r in await store.list()}
    assert got == {("local", "one", "uuid-one", "user"), ("box", "two", "uuid-two", "user"),
                   ("local", "three", "uuid-three", "user")}


@pytest.mark.asyncio
async def test_a_record_holds_the_owner_and_the_pairing(store):
    await containers.create_container("two", remote="box")
    [record] = await store.list()
    assert record["owner_id"] == "admin-id" and record["pairing_fp"]


@pytest.mark.asyncio
async def test_a_remade_name_is_a_new_record(store):
    await containers.create_container("one", remote="box")
    [first] = await store.list()
    await containers.create_container("one", remote="box")
    [second] = await store.list()
    assert first["id"] != second["id"]


@pytest.mark.asyncio
async def test_a_record_that_cannot_be_written_does_not_fail_the_creation(store):
    await store.close()
    assert (await containers.create_container("one"))["success"]
