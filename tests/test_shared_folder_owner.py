"""Shared folders belong to the person who made them.

Real app, real AuthMiddleware and CSRF. Alice and Bob are members with one
agent each; the other callers are an administrator, the host token, their
agents' tokens, a paired phone and nobody.
"""
from __future__ import annotations

import sqlite3

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from shared_folders_world import add_agent
from taos_test_csrf import csrf_event_hooks

ROOT = "/api/shared-folders"


def _member(app, name: str) -> str:
    auth = app.state.auth
    code = auth.add_user_invite(name, invited_by_username="admin")
    auth.complete_invite(username=name, invite_code=code, full_name=name,
                         email=f"{name}@t.local", password=f"{name}-pass-123")
    return auth.find_user(name)["id"]


def _session(app, uid: str) -> AsyncClient:
    token = app.state.auth.create_session(user_id=uid, long_lived=True)
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                       cookies={"taos_session": token}, event_hooks=csrf_event_hooks())


def _bearer(app, token: str) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                       headers={"Authorization": f"Bearer {token}"})


@pytest_asyncio.fixture
async def home(client):
    app = client._transport.app
    ids = {n: _member(app, n) for n in ("alice", "bob")}
    ids["admin"] = app.state.auth.find_user("admin")["id"]
    registry = app.state.agent_registry
    if registry._db is None:
        await registry.init()
    for owner in ("alice", "bob"):
        name = f"{owner}-agent"
        row = await registry.register(framework="openclaw", display_name=name,
                                      handle=name, user_id=ids[owner])
        app.state.config.agents.append(
            {"name": name, "registry_canonical_id": row["canonical_id"], "framework": "openclaw"})
    c = {n: _session(app, uid) for n, uid in ids.items()}
    c["host"] = _bearer(app, app.state.auth.get_local_token())
    for owner in ("alice", "bob"):
        c[f"{owner}_agent"] = _bearer(
            app, app.state.auth.mint_agent_local_token(f"{owner}-agent"))
    phone = await app.state.device_store.register(user_id=ids["alice"], platform="ios")
    c["phone"] = _bearer(app, phone["scoped_token"])
    c["nobody"] = AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                              event_hooks=csrf_event_hooks())
    yield {"app": app, "ids": ids, "c": c, "mgr": app.state.shared_folders}
    for one in c.values():
        await one.aclose()


async def _make(client, name="bobs", **body) -> int:
    r = await client.post(ROOT, json={"name": name, **body})
    assert r.status_code == 200, r.text
    return r.json()["id"]


async def _names(client, **params) -> set[str]:
    r = await client.get(ROOT, params=params)
    assert r.status_code == 200, r.text
    return {f["name"] for f in r.json()}


async def _upload(client, name="bobs", file="note.txt") -> int:
    return (await client.post(f"{ROOT}/{name}/upload",
                              files={"file": (file, b"hello")})).status_code


async def _all_routes(client, fid: int, agent: str, name="bobs") -> dict[str, int]:
    """Every route on one folder, the destructive one last."""
    return {
        "files": (await client.get(f"{ROOT}/{name}/files")).status_code,
        "upload": await _upload(client, name),
        "grant": (await client.post(f"{ROOT}/{fid}/access", json={"agent_name": agent})).status_code,
        "revoke": (await client.delete(f"{ROOT}/{fid}/access/{agent}")).status_code,
        "delete": (await client.delete(f"{ROOT}/{fid}")).status_code,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("who, code", [
    ("alice", 404), ("alice_agent", 404), ("phone", 401), ("nobody", 401)])
async def test_a_stranger_reaches_no_route_of_a_folder(home, who, code):
    c = home["c"]
    fid = await _make(c["bob"])
    assert set((await _all_routes(c[who], fid, "alice-agent")).values()) == {code}
    listed = await c[who].get(ROOT)
    assert listed.status_code == 401 if code == 401 else listed.json() == []
    assert await _names(c["bob"]) == {"bobs"}
    assert (await c["bob"].get(f"{ROOT}/bobs/files")).json() == []
    assert await _names(c["admin"], agent_name="alice-agent") == set()
    # The same answer as for a folder that is not there.
    if code == 404:
        real = await c[who].delete(f"{ROOT}/{fid}")
        missing = await c[who].delete(f"{ROOT}/9999")
        assert (missing.status_code, missing.json()) == (real.status_code, real.json())


@pytest.mark.asyncio
async def test_the_owner_controls_a_folder(home):
    c = home["c"]
    fid = await _make(c["bob"])
    assert await _names(c["bob"]) == {"bobs"}
    assert set((await _all_routes(c["bob"], fid, "bob-agent")).values()) == {200}
    assert await _names(c["bob"]) == set()


@pytest.mark.asyncio
@pytest.mark.parametrize("who", ["admin", "host"])
async def test_an_administrator_manages_a_folder_and_reads_it_as_a_member(home, who):
    c = home["c"]
    fid = await _make(c["bob"])
    assert await _names(c[who]) == set()
    assert await _names(c[who], all="true") == {"bobs"}
    assert await _all_routes(c[who], fid, "bob-agent") == {
        "files": 404, "upload": 404, "grant": 200, "revoke": 200, "delete": 200}
    assert await _names(c["bob"]) == set()


@pytest.mark.asyncio
async def test_giving_access_needs_the_folder_and_the_agent(home):
    c = home["c"]
    fid = await _make(c["bob"])
    grant = f"{ROOT}/{fid}/access"
    assert (await c["bob"].post(grant, json={"agent_name": "alice-agent"})).status_code == 403
    r = await c["bob"].post(ROOT, json={"name": "more", "agents": ["bob-agent", "alice-agent"]})
    assert r.status_code == 403
    assert await _names(c["bob"]) == {"bobs"}, "nothing was made"
    assert await _names(c["alice_agent"]) == set()
    # An administrator controls both, and Alice then has what her agent has.
    r = await c["admin"].post(grant, json={"agent_name": "alice-agent", "permission": "read"})
    assert r.status_code == 200
    for who in ("alice", "alice_agent"):
        assert await _names(c[who]) == {"bobs"}
        assert await _all_routes(c[who], fid, "alice-agent") == {
            "files": 200, "upload": 404, "grant": 404, "revoke": 404, "delete": 404}
    await c["admin"].post(grant, json={"agent_name": "alice-agent"})
    assert await _upload(c["alice"], file="a.txt") == 200
    assert await _upload(c["alice_agent"], file="b.txt") == 200
    # The owner can take it back.
    assert (await c["bob"].delete(f"{grant}/alice-agent")).status_code == 200
    assert await _names(c["alice"]) == await _names(c["alice_agent"]) == set()


@pytest.mark.asyncio
async def test_an_agent_token_makes_folders_for_its_owner_only(home):
    c = home["c"]
    fid = await _make(c["bob_agent"])
    assert await _names(c["bob"]) == await _names(c["bob_agent"]) == {"bobs"}
    assert await _names(c["alice"]) == set()
    assert await _upload(c["bob_agent"]) == 200
    assert (await c["bob_agent"].delete(f"{ROOT}/{fid}")).status_code == 404
    r = await c["bob_agent"].post(ROOT, json={"name": "x", "agents": ["alice-agent"]})
    assert r.status_code == 403
    assert (await c["bob_agent"].get(ROOT, params={"agent_name": "alice-agent"})).status_code == 404


@pytest.mark.asyncio
async def test_a_directory_without_a_record_is_nobodys(home):
    """A folder of that name gets a directory of its own."""
    left_over = home["mgr"].storage_dir / "leftover"
    left_over.mkdir()
    (left_over / "private.txt").write_text("x")
    await _make(home["c"]["alice"], "leftover")
    assert (await home["c"]["alice"].get(f"{ROOT}/leftover/files")).json() == []
    assert await _upload(home["c"]["alice"], "leftover", "private.txt") == 200
    assert (left_over / "private.txt").read_text() == "x"


@pytest.mark.asyncio
async def test_a_grant_to_a_name_that_is_gone_does_not_pass_to_a_handle(home):
    """An old grant names an agent; registering that name later is not enough."""
    mgr = home["mgr"]
    fid = await _make(home["c"]["admin"], "plans")
    await mgr._db.execute(
        "INSERT INTO folder_access (folder_id, agent_name, permission) VALUES (?, ?, ?)",
        (fid, "gone-agent", "readwrite"))
    await mgr._db.commit()
    assert await _names(home["c"]["admin"]) == {"plans"}  # the old grant is matched here
    await home["app"].state.agent_registry.register(
        framework="openclaw", display_name="gone-agent", handle="gone-agent",
        user_id=home["ids"]["alice"])
    assert await _names(home["c"]["alice"]) == set()
    # its line can be taken off the list
    gone = f"{ROOT}/{fid}/access/gone-agent"
    assert (await home["c"]["admin"].delete(gone)).status_code == 200
    assert (await home["c"]["admin"].delete(gone)).status_code == 404


_OLD_TABLES = """
CREATE TABLE shared_folders (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE,
    description TEXT DEFAULT '', owner_type TEXT NOT NULL DEFAULT 'global',
    owner_name TEXT DEFAULT '', created_at REAL NOT NULL);
CREATE TABLE folder_access (
    folder_id INTEGER NOT NULL, agent_name TEXT NOT NULL,
    permission TEXT NOT NULL DEFAULT 'read', PRIMARY KEY (folder_id, agent_name),
    FOREIGN KEY (folder_id) REFERENCES shared_folders(id) ON DELETE CASCADE);
INSERT INTO shared_folders VALUES (1, 'plain', '', 'global', '', 1.0);
INSERT INTO shared_folders VALUES (2, 'with-agent', '', 'global', '', 1.0);
INSERT INTO shared_folders VALUES (3, 'alices', '', 'user', 'ALICE', 1.0);
INSERT INTO shared_folders VALUES (4, 'of-someone-gone', '', 'user', 'no-such-id', 1.0);
INSERT INTO folder_access VALUES (2, 'bob-agent', 'readwrite');
"""


@pytest.mark.asyncio
async def test_folders_in_an_existing_database(home):
    """An owner recorded since beta.65 stays the owner; a folder without one goes
    to this computer's owner. Nobody gets more than before."""
    c, mgr = home["c"], home["mgr"]
    path = mgr.db_path
    await mgr.close()
    for leftover in path.parent.glob(path.name + "*"):
        leftover.unlink()
    db = sqlite3.connect(path)
    db.executescript(_OLD_TABLES.replace("ALICE", home["ids"]["alice"]))
    db.commit()
    db.close()
    for name in ("plain", "with-agent", "alices", "of-someone-gone"):
        (mgr.storage_dir / name).mkdir(parents=True)
        (mgr.storage_dir / name / "kept.txt").write_text("kept")
    await mgr.init()

    for who in ("admin", "host"):
        assert await _names(c[who]) == {"plain", "with-agent", "of-someone-gone"}
    # Alice keeps her folder, Bob keeps what his agent has.
    assert await _names(c["alice"]) == {"alices"}
    assert (await c["alice"].get(f"{ROOT}/3/access")).status_code == 200
    assert (await c["alice"].get(f"{ROOT}/alices/files")).json()[0]["name"] == "kept.txt"
    assert await _names(c["bob"]) == await _names(c["bob_agent"]) == {"with-agent"}
    assert await _upload(c["bob"], "with-agent") == 200
    assert (await c["bob"].delete(f"{ROOT}/2")).status_code == 404
    assert set((await _all_routes(c["alice"], 1, "alice-agent", "plain")).values()) == {404}

    # An administrator gives a folder back to its person; nobody else can.
    for who in ("alice", "bob", "bob_agent"):
        r = await c[who].put(f"{ROOT}/1/owner", json={"username": "bob"})
        assert r.status_code == 403, who
    assert (await c["admin"].put(f"{ROOT}/1/owner", json={"username": "bob"})).status_code == 200
    assert await _names(c["bob"]) == {"plain", "with-agent"}
    assert (await c["bob"].get(f"{ROOT}/plain/files")).json()[0]["name"] == "kept.txt"
    assert await _names(c["alice"]) == {"alices"}
    assert await _names(c["admin"]) == {"with-agent", "of-someone-gone"}, "one owner, not two"


@pytest.mark.asyncio
async def test_a_person_loses_what_their_agent_loses(home):
    c = home["c"]
    fid = await _make(c["bob"])
    grant = {"agent_name": "alice-agent", "permission": "view"}
    assert (await c["admin"].post(f"{ROOT}/{fid}/access", json=grant)).status_code == 200
    assert await _names(c["alice"]) == {"bobs"}
    (entry,) = [a for a in home["app"].state.config.agents if a["name"] == "alice-agent"]
    await home["app"].state.agent_registry.set_status(entry["registry_canonical_id"], "suspended")
    assert await _names(c["alice"]) == set()
    assert (await c["alice"].get(f"{ROOT}/bobs/files")).status_code == 404


@pytest.mark.asyncio
async def test_a_home_with_one_person_works_as_before(client):
    app = client._transport.app
    await add_agent(app, "my-agent", app.state.auth.find_user("admin")["id"])
    fid = await _make(client, "new", agents=["my-agent"])
    assert await _names(client) == await _names(client, agent_name="my-agent") == {"new"}
    async with _bearer(app, app.state.auth.mint_agent_local_token("my-agent")) as agent:
        assert await _names(agent) == {"new"}
        assert await _upload(agent, "new", "from-agent.txt") == 200
        await _make(agent, "by-agent")
        assert await _names(agent) == {"new", "by-agent"}
    assert await _names(client) == {"new", "by-agent"}
    assert set((await _all_routes(client, fid, "my-agent", "new")).values()) == {200}
