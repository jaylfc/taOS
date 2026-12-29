"""What the screensaver may show (tsk-ygd2aw): the row, its three levels and
the person's own switch for it, through the real app and middleware."""
from __future__ import annotations

import sqlite3

import pytest
import pytest_asyncio

from helpers import saver as h


@pytest_asyncio.fixture
async def hub(tmp_path):
    node = await h.make_hub(tmp_path)
    try:
        yield node
    finally:
        await h.close_hub(node)


async def _row(hub, key, user_id, uid=h.UID):
    did = await h.link(hub, key, user_id, uid=uid)
    await hub.app.state.sso.saver_seen(node_did=did, local_uid=uid, user_id=user_id)
    return did


async def _get(hub, did, user_id, uid=h.UID):
    return await hub.app.state.sso.get_saver(node_did=did, local_uid=uid, user_id=user_id)


def test_no_row_or_an_unknown_level_is_none():
    from tinyagentos.sso_saver_store import level_for

    row = {"open_level": "all", "locked_level": "names"}
    assert level_for(row, locked=False) == "all"
    assert level_for(row, locked=True) == "names"
    assert level_for(None, locked=False) == "none"
    assert level_for({}, locked=False) == "none"
    for odd in ("ALL", "", None, "everything", 1):
        assert level_for({"open_level": odd, "locked_level": odd}, locked=False) == "none"
        assert level_for({"open_level": odd, "locked_level": odd}, locked=True) == "none"


@pytest.mark.asyncio
async def test_a_new_row_shows_everything_also_while_locked(hub):
    did = await _row(hub, await h.pair(hub), hub.owner_user_id)
    row = await _get(hub, did, hub.owner_user_id)
    assert (row["shown"], row["open_level"], row["locked_level"]) == (1, "all", "all")
    assert row["last_seen"] > 0


@pytest.mark.asyncio
async def test_a_row_does_not_pass_to_the_next_person_of_an_account(hub):
    bob, _ = h.second_person(hub)
    did = await _row(hub, await h.pair(hub), hub.owner_user_id)
    await hub.app.state.sso.set_saver(node_did=did, local_uid=h.UID, user_id=hub.owner_user_id, locked_level="none")
    await hub.app.state.sso.set_node_link(node_did=did, local_uid=h.UID, user_id=bob)
    assert await _get(hub, did, bob) is None
    await hub.app.state.sso.saver_seen(node_did=did, local_uid=h.UID, user_id=bob)
    assert (await _get(hub, did, bob))["locked_level"] == "all"


@pytest.mark.asyncio
async def test_a_person_sees_and_switches_their_own_rows_only(hub):
    key = await h.pair(hub)
    bob, bob_session = h.second_person(hub)
    did = await _row(hub, key, hub.owner_user_id)
    await _row(hub, key, bob, uid=1001)
    async with h.admin_client(hub) as owner:
        r = await owner.get(h.SETTINGS)
        assert r.status_code == 200, r.text
        [mine] = r.json()["savers"]
        assert mine == {"node_did": did, "computer": "taosdesktop", "local_uid": h.UID, "shown": True,
                        "open_level": "all", "locked_level": "all", "last_seen": mine["last_seen"]}
        r = await owner.put(f"{h.SETTINGS}/{did}/{h.UID}", json={"locked_level": "names", "shown": False})
        assert r.status_code == 200, r.text
        assert (r.json()["locked_level"], r.json()["shown"], r.json()["open_level"]) == ("names", False, "all")
        # another person's account on the same computer is not there for the admin either
        r = await owner.put(f"{h.SETTINGS}/{did}/1001", json={"locked_level": "none"})
        assert r.status_code == 404, r.text
    assert (await _get(hub, did, bob, 1001))["locked_level"] == "all"
    async with h.session_client(hub, bob_session) as c:
        assert [s["local_uid"] for s in (await c.get(h.SETTINGS)).json()["savers"]] == [1001]


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [{"locked_level": "everything"}, {"open_level": None}, {"shown": "no"},
                                  {"shown": None}, {"user_id": "x"}, {}])
async def test_a_bad_change_is_refused_and_changes_nothing(hub, body):
    did = await _row(hub, await h.pair(hub), hub.owner_user_id)
    async with h.admin_client(hub) as owner:
        r = await owner.put(f"{h.SETTINGS}/{did}/{h.UID}", json=body)
    assert r.status_code in (400, 422), r.text
    row = await _get(hub, did, hub.owner_user_id)
    assert (row["shown"], row["open_level"], row["locked_level"]) == (1, "all", "all")


@pytest.mark.asyncio
async def test_only_a_signed_in_person_with_csrf_reaches_the_rows(hub):
    did = await _row(hub, await h.pair(hub), hub.owner_user_id)
    url = f"{h.SETTINGS}/{did}/{h.UID}"
    async with h.bare_client(hub) as c:
        assert (await c.get(h.SETTINGS)).status_code == 401
        assert (await c.put(url, json={"locked_level": "none"})).status_code == 401
        local = hub.app.state.auth.get_local_token()
        headers = {"Authorization": f"Bearer {local}"}
        assert (await c.get(h.SETTINGS, headers=headers)).status_code == 403
        assert (await c.put(url, json={"locked_level": "none"}, headers=headers)).status_code == 403
    async with h.bare_client(hub) as c:  # a session cookie without the CSRF header
        c.cookies.set("taos_session", hub.session_cookie)
        r = await c.put(url, json={"locked_level": "none"})
        assert r.status_code == 403, r.text
    assert (await _get(hub, did, hub.owner_user_id))["locked_level"] == "all"


@pytest.mark.asyncio
@pytest.mark.parametrize("older", ["no table", "no level columns"])
async def test_an_older_database_upgrades_by_itself(tmp_path, older):
    from tinyagentos.sso_store import ClusterSsoStore

    path = tmp_path / "cluster_sso.db"
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE sso_sessions (token TEXT PRIMARY KEY, node_did TEXT NOT NULL, user_id TEXT NOT NULL,"
               " username TEXT NOT NULL DEFAULT '', issued_ts REAL NOT NULL, revoked_ts REAL)")
    if older == "no level columns":
        db.execute("CREATE TABLE sso_node_savers (node_did TEXT NOT NULL, local_uid INTEGER NOT NULL,"
                   " user_id TEXT NOT NULL, shown INTEGER NOT NULL DEFAULT 1, last_seen REAL NOT NULL DEFAULT 0,"
                   " PRIMARY KEY (node_did, local_uid, user_id))")
        db.execute("INSERT INTO sso_node_savers VALUES ('n', 1000, 'u1', 0, 5.0)")
    db.commit()
    db.close()
    store = ClusterSsoStore(path)
    await store.init()
    try:
        if older == "no table":
            await store.saver_seen(node_did="n", local_uid=1000, user_id="u1")
        row = await store.get_saver(node_did="n", local_uid=1000, user_id="u1")
        assert (row["open_level"], row["locked_level"]) == ("all", "all")
        assert row["shown"] == (1 if older == "no table" else 0)
    finally:
        await store.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("trimmed", [False, True])
async def test_a_computer_from_before_gets_the_new_default_once_and_a_choice_stays(tmp_path, trimmed):
    from tinyagentos.sso_store import ClusterSsoStore

    path = tmp_path / "cluster_sso.db"
    store = ClusterSsoStore(path)  # the real audit table, written by the real call
    await store.init()
    for did, user, outcome in (("n", "untouched", "issued"), ("n", "changed", "saver_settings"),
                               ("other", "elsewhere", "saver_settings")):
        await store.record_audit(node_did=did, user_id=user, outcome=outcome)
    await store.close()
    db = sqlite3.connect(path)
    # the table as it was before, with "none" as the default of the column
    db.execute("DROP TABLE sso_node_savers")
    db.execute("CREATE TABLE sso_node_savers (node_did TEXT NOT NULL, local_uid INTEGER NOT NULL,"
               " user_id TEXT NOT NULL, shown INTEGER NOT NULL DEFAULT 1, last_seen REAL NOT NULL DEFAULT 0,"
               " open_level TEXT NOT NULL DEFAULT 'all', locked_level TEXT NOT NULL DEFAULT 'none',"
               " PRIMARY KEY (node_did, local_uid, user_id))")
    db.executemany("INSERT INTO sso_node_savers (node_did, local_uid, user_id, locked_level) VALUES (?, 1000, ?, ?)",
                   [("n", "untouched", "none"), ("n", "changed", "none"), ("n", "names", "names"),
                    ("n", "elsewhere", "none"), ("n", "all", "all")])
    if trimmed:  # the oldest lines are gone, so a change may have been among them
        db.execute("DELETE FROM sso_audit WHERE id = 1")
    db.commit()
    db.close()

    async def levels(store, *users):
        return [(await store.get_saver(node_did="n", local_uid=1000, user_id=u))["locked_level"] for u in users]

    store = ClusterSsoStore(path)
    await store.init()
    try:
        moved = "none" if trimmed else "all"
        assert await levels(store, "untouched", "changed", "names", "elsewhere", "all") == [
            moved, "none", "names", moved, "all"]
        await store.saver_seen(node_did="n", local_uid=1000, user_id="new")
        assert await levels(store, "new") == ["all"]
        assert await store.set_saver(node_did="n", local_uid=1000, user_id="untouched", locked_level="none")
        row = await store.get_saver(node_did="n", local_uid=1000, user_id="untouched")
        assert (row["locked_level"], row["locked_chosen"]) == ("none", 1)
    finally:
        await store.close()
    store = ClusterSsoStore(path)  # the next start leaves the choice alone, and so does the computer asking again
    await store.init()
    try:
        await store.saver_seen(node_did="n", local_uid=1000, user_id="untouched")
        assert await levels(store, "untouched", "changed", "names", "new") == ["none", "none", "names", "all"]
    finally:
        await store.close()
