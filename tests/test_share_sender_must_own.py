"""Only the owner of a thing (or an administrator) may share it.

Real app, real AuthMiddleware and CSRF. Alice, Bob and Mallory are members;
Bob owns ``bob-agent`` and a project, the others own nothing of his.
"""
from __future__ import annotations

import sqlite3

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from taos_test_csrf import csrf_event_hooks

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
    ids = {n: _member(app, n) for n in ("alice", "bob", "mallory")}
    ids["admin"] = app.state.auth.find_user("admin")["id"]
    registry = app.state.agent_registry
    if registry._db is None:
        await registry.init()
    for owner in ("bob", "mallory"):
        name = f"{owner}-agent"
        row = await registry.register(framework="openclaw", display_name=name,
                                      handle=name, user_id=ids[owner])
        app.state.config.agents.append(
            {"name": name, "registry_canonical_id": row["canonical_id"], "framework": "openclaw"})
    project = await app.state.project_store.create_project(
        name="Bob's", slug="bobs", created_by="bob", user_id=ids["bob"])
    c = {n: _session(app, uid) for n, uid in ids.items()}
    c["host"] = _bearer(app, app.state.auth.get_local_token())
    c["bob_agent"] = _bearer(app, app.state.auth.mint_agent_local_token("bob-agent"))
    phone = await app.state.device_store.register(user_id=ids["mallory"], platform="ios")
    c["phone"] = _bearer(app, phone["scoped_token"])
    yield {"app": app, "ids": ids, "c": c, "project": project["id"],
           "shares": app.state.user_shares}
    for one in c.values():
        await one.aclose()


def _body(resource_id="bob-agent", kind="agent", to="alice"):
    return {"resource_type": kind, "resource_id": resource_id,
            "to_username": to, "permission": "read"}


async def _status(home, who="alice"):
    """200 when the accepted share gives *who* the agent, else 403.

    This line has no route that reads a share yet, so the check every such route
    must use (``user_can_access``) is asked directly.
    """
    allowed = await home["app"].state.user_shares.user_can_access(
        "agent", "bob-agent", home["ids"][who])
    return 200 if allowed else 403


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["agent", "project"])
async def test_a_member_cannot_share_what_somebody_else_owns(home, kind):
    c = home["c"]
    thing = "bob-agent" if kind == "agent" else home["project"]
    refused = await c["mallory"].post("/api/shares", json=_body(thing, kind))
    assert refused.status_code == 403
    unknown = await c["mallory"].post("/api/shares", json=_body("no-such-thing", kind))
    assert (unknown.status_code, unknown.json()) == (403, refused.json())
    assert (await c["alice"].get("/api/shares?direction=in")).json() == []
    assert (await c["bob"].post("/api/shares", json=_body(thing, kind))).status_code == 200


@pytest.mark.asyncio
async def test_a_kind_without_an_owner_cannot_be_shared(home):
    for who in ("bob", "admin"):
        r = await home["c"][who].post("/api/shares", json=_body("x", "shared_folder"))
        assert r.status_code == 400, who


@pytest.mark.asyncio
@pytest.mark.parametrize("sharer", ["bob", "admin", "host"])
async def test_a_share_by_the_owner_or_an_admin_works(home, sharer):
    c = home["c"]
    assert await _status(home) == 403
    r = await c[sharer].post("/api/shares", json=_body())
    assert r.status_code == 200
    assert await _status(home) == 403, "a pending share grants nothing"
    assert (await c["alice"].post(f"/api/shares/{r.json()['id']}/accept")).status_code == 200
    assert await _status(home) == 200
    assert await _status(home, "mallory") == 403


@pytest.mark.asyncio
async def test_agent_tokens_and_phones_cannot_share(home):
    c = home["c"]
    r = await c["bob_agent"].post("/api/shares", json=_body())
    assert r.status_code == 403
    r = await c["phone"].post("/api/shares", json=_body("mallory-agent"))
    assert r.status_code == 401
    assert (await c["alice"].get("/api/shares?direction=in")).json() == []


@pytest.mark.asyncio
async def test_the_recipient_cannot_pass_a_share_on(home):
    c = home["c"]
    share = (await c["bob"].post("/api/shares", json=_body())).json()["id"]
    await c["alice"].post(f"/api/shares/{share}/accept")
    assert (await c["alice"].post("/api/shares", json=_body(to="mallory"))).status_code == 403


@pytest.mark.asyncio
async def test_a_share_ends_when_the_agent_changes_hands(home):
    c, app = home["c"], home["app"]
    share = (await c["bob"].post("/api/shares", json=_body())).json()["id"]
    await c["alice"].post(f"/api/shares/{share}/accept")
    assert await _status(home) == 200
    row = await app.state.agent_registry.register(
        framework="openclaw", display_name="bob-agent", user_id=home["ids"]["mallory"])
    entry = next(a for a in app.state.config.agents if a["name"] == "bob-agent")
    entry["registry_canonical_id"] = row["canonical_id"]
    assert await _status(home) == 403


_OLD_TABLE = """
CREATE TABLE user_shares (
    id INTEGER PRIMARY KEY AUTOINCREMENT, owner_user_id TEXT NOT NULL,
    resource_type TEXT NOT NULL, resource_id TEXT NOT NULL,
    shared_with_user_id TEXT NOT NULL, permission TEXT NOT NULL,
    tier TEXT NOT NULL DEFAULT 'once', granted_at TEXT NOT NULL, expires_at TEXT,
    {status}
    UNIQUE(owner_user_id, resource_type, resource_id, shared_with_user_id, permission));
"""


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["", "status TEXT NOT NULL DEFAULT 'pending',"])
@pytest.mark.parametrize("sharer, expected", [("mallory", 403), ("bob", 200), ("admin", 200)])
async def test_shares_in_an_existing_database(home, status, sharer, expected):
    """After the update a stranger's old share is dead and a real one still works."""
    store, ids = home["shares"], home["ids"]
    path = store.db_path
    await store.close()
    for leftover in path.parent.glob(path.name + "*"):
        leftover.unlink()
    db = sqlite3.connect(path)
    db.executescript(_OLD_TABLE.format(status=status))
    db.execute("INSERT INTO user_shares (owner_user_id, resource_type, resource_id,"
               " shared_with_user_id, permission, granted_at)"
               " VALUES (?, 'agent', 'bob-agent', ?, 'read', '2026-09-01T00:00:00+00:00')",
               (ids[sharer], ids["alice"]))
    if status:
        db.execute("UPDATE user_shares SET status = 'accepted'")
    db.commit()
    db.close()
    await store.init()
    assert await _status(home) == expected
    rows = (await home["c"]["alice"].get("/api/shares?direction=in")).json()
    assert len(rows) == 1, "the record is kept"


@pytest.mark.asyncio
async def test_an_old_pending_share_by_a_stranger_cannot_be_accepted(home):
    ids = home["ids"]
    row = await home["shares"].add_share(ids["mallory"], "agent", "bob-agent", ids["alice"], "read")
    r = await home["c"]["alice"].post(f"/api/shares/{row['id']}/accept")
    assert r.status_code == 403
    assert await _status(home) == 403
