"""Trouble with the places stays with the places: the list for the collectors goes
out, and a machine can be taken away."""
from __future__ import annotations

import json

import pytest

from .real_places import GONE, LIST, UUID, _real  # noqa: F401 (the fixture "real")

pytestmark = pytest.mark.asyncio


def full_disk(real, monkeypatch):
    async def broken(*_a, **_k):
        raise RuntimeError("disk is full")
    for name in ("_write", "_read", "_rows"):
        monkeypatch.setattr(real.store, name, broken)


async def test_the_list_for_the_collectors_goes_out_all_the_same(real, monkeypatch):
    rid = await real.container()
    await real.ready(rid)

    async def listed():
        r = await real.signed(LIST)
        assert r.status_code == 200, r.text
        return json.loads(r.json()["body"])

    before = await listed()
    assert len(before["containers"]) == len(before["files"]) == 1
    with monkeypatch.context() as m:
        full_disk(real, m)
        got = await listed()
        assert got["containers"] == before["containers"] and got["files"] == []
        r = await real.signed("/api/cluster/coding-collector/credential", id=rid, instance_uuid=UUID, file_sha256="")
        assert r.status_code == 200, r.text
    assert (await listed())["files"] == before["files"]


async def test_one_place_that_cannot_be_looked_at_leaves_the_others_on_the_list(real, monkeypatch):
    bad, good = await real.container(), await real.container("other")
    await real.w.device(places=(bad, good))
    settle = real.store.settle

    async def one_is_broken(place_id, standing):
        if place_id == bad:
            raise RuntimeError("x")
        return await settle(place_id, standing)

    monkeypatch.setattr(real.store, "settle", one_is_broken)
    assert await real.files() == [good]


@pytest.mark.parametrize("how", ["given back", "revoked", "removed"])
async def test_taking_a_machine_away_works_all_the_same(real, monkeypatch, how):
    rid = await real.container()
    _d, cred = await real.ready(rid)
    with monkeypatch.context() as m:
        full_disk(real, m)
        if how == "given back":
            r = await real.w.admin.delete(f"/api/cluster/workers/box/containers/{rid}")
        elif how == "revoked":
            r = await real.w.admin.post("/api/cluster/workers/box/revoke")
        else:
            r = await real.w.admin.delete("/api/cluster/workers/box")
        assert r.status_code in ((200, 404) if how == "removed" else (200,)), r.text
        assert (await real.state.app_containers.get(rid) is None) == (how != "revoked")
    assert await real.poll(cred) == GONE
