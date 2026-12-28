"""Account removal (tsk-ygd2aw, design 10 D): the person's links, computer
opt-ins, screensaver rows and running keys all go."""
from __future__ import annotations

import pytest
import pytest_asyncio

from helpers import saver as h
from helpers.two_nodes import node_env
from tinyagentos.account_cleanup import remove_account_devices

TABLES = ("sso_node_links", "sso_device_approvals", "sso_node_savers")


@pytest_asyncio.fixture
async def hub(tmp_path):
    node = await h.make_hub(tmp_path)
    try:
        yield node
    finally:
        await h.close_hub(node)


async def _both(hub):
    """The owner and bob, each linked on one computer, each with a running key."""
    bob, _ = h.second_person(hub)
    pair = await h.pair(hub)
    keys = {}
    for user, uid in ((hub.owner_user_id, h.UID), (bob, 1001)):
        await h.link(hub, pair, user, uid=uid)
        r = await h.ask_key(hub, pair, uid=uid)
        assert r.status_code == 200, r.text
        keys[user] = r.json()["key"]
    return bob, keys


async def _count(hub, table, user_id):
    cur = await hub.app.state.sso._db.execute(f"SELECT COUNT(*) FROM {table} WHERE user_id = ?", (user_id,))
    return (await cur.fetchone())[0]


async def _get(hub, key):
    async with h.bare_client(hub) as c:
        return await c.get("/api/saver/v1/activity", params={"locked": "0"},
                           headers={"Authorization": f"Bearer {key}"})


def _gone(hub, user_id, keys):
    return hub.app.state.saver_tokens.resolve(keys[user_id]) is None


@pytest.mark.asyncio
async def test_removing_the_account_over_its_route_ends_everything_of_that_person(hub):
    bob, keys = await _both(hub)
    assert (await _get(hub, keys[bob])).status_code == 200
    if hub.app.state.coding_live_store._db is None:
        await hub.app.state.coding_live_store.init()
    async with h.admin_client(hub) as owner:
        with node_env(hub.data_dir):
            r = await owner.delete("/auth/users/bob")
    assert r.status_code == 200, r.text
    for table in TABLES:
        assert await _count(hub, table, bob) == 0, table
        assert await _count(hub, table, hub.owner_user_id) == 1, table
    assert _gone(hub, bob, keys) and not _gone(hub, hub.owner_user_id, keys)
    assert (await _get(hub, keys[bob])).status_code == 401


@pytest.mark.asyncio
@pytest.mark.parametrize("broken", ["device_store", "notif_push_store"])
async def test_a_failing_neighbour_does_not_keep_them(hub, monkeypatch, broken):
    bob, keys = await _both(hub)

    async def fail(*a, **kw):
        raise RuntimeError("no")

    store = getattr(hub.app.state, broken)
    for name in ("list_for_user", "remove_user", "list_all_for_user"):
        if hasattr(store, name):
            monkeypatch.setattr(store, name, fail)
    await remove_account_devices(hub.app.state, bob)
    for table in TABLES:
        assert await _count(hub, table, bob) == 0, table
    assert _gone(hub, bob, keys)


@pytest.mark.asyncio
async def test_no_user_id_removes_nothing(hub):
    bob, keys = await _both(hub)
    await remove_account_devices(hub.app.state, "")
    for table in TABLES:
        assert await _count(hub, table, bob) == 1, table
    assert not _gone(hub, bob, keys)
