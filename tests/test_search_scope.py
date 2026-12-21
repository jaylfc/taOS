"""GET /api/search returns only what the signed-in person may see.

Real app, real AuthMiddleware. Two member sessions each own one agent; the
admin session, the host token and an agent-bound token are the other callers.
"""
from __future__ import annotations

import pytest
import pytest_asyncio

from httpx import ASGITransport, AsyncClient
from taos_test_csrf import csrf_event_hooks

WORD = "zebrafish"


def _add_member(app, name):
    auth = app.state.auth
    code = auth.add_user_invite(name, invited_by_username="admin")
    auth.complete_invite(username=name, invite_code=code, full_name=name,
                         email=f"{name}@t.local", password=f"{name}-pass-123")
    return auth.find_user(name)["id"]


def _session(app, uid):
    token = app.state.auth.create_session(user_id=uid, long_lived=True)
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                       cookies={"taos_session": token}, event_hooks=csrf_event_hooks())


def _bearer(app, token):
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                       headers={"Authorization": f"Bearer {token}"})


@pytest_asyncio.fixture
async def w(client):
    app = client._transport.app
    admin = app.state.auth.find_user("admin")["id"]
    alice, bob = _add_member(app, "alice"), _add_member(app, "bob")
    reg = app.state.agent_registry
    if reg._db is None:
        await reg.init()
    for name, owner in (("alice-zebrafish", alice), ("bob-zebrafish", bob)):
        rec = await reg.register(framework="openclaw", display_name=name, handle=name, user_id=owner)
        app.state.config.agents.append({
            "name": name, "registry_canonical_id": rec["canonical_id"],
            "framework": "openclaw", "framework_update_status": "idle"})
    messages = app.state.agent_messages
    await messages.send("alice-zebrafish", "alice-helper", f"{WORD} from alice")
    for i in range(8):  # newer than alice's: a scope applied after the limit loses hers
        await messages.send("bob-zebrafish", "bob-helper", f"{WORD} from bob {i}")
    folders = app.state.shared_folders
    await folders.create_folder(f"alice-{WORD}", agents=["alice-zebrafish"])
    await folders.create_folder(f"bob-{WORD}", agents=["bob-zebrafish"])
    await folders.create_folder(f"nobody-{WORD}")
    app.state._startup_complete = True
    return {"app": app, "alice": alice, "bob": bob, "admin": admin}


async def _search(http) -> dict[str, list[str]]:
    async with http as c:
        resp = await c.get(f"/api/search?q={WORD}")
    assert resp.status_code == 200, resp.text
    found: dict[str, list[str]] = {"agent": [], "message": [], "folder": []}
    for r in resp.json()["results"]:
        if r["type"] == "message":
            found["message"].append(r["subtitle"])
        elif r["type"] in found:
            found[r["type"]].append(r["title"])
    return found


@pytest.mark.asyncio
@pytest.mark.parametrize("person", ["alice", "alice_agent_token"])
async def test_member_finds_only_their_own(w, person):
    app = w["app"]
    if person == "alice":
        http = _session(app, w["alice"])
    else:
        http = _bearer(app, app.state.auth.mint_agent_local_token("alice-zebrafish"))
    found = await _search(http)
    assert found == {
        "agent": ["alice-zebrafish"],
        "message": [f"{WORD} from alice"],
        "folder": [f"alice-{WORD}"],
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("person", ["admin", "host"])
async def test_admin_finds_everything(w, person):
    app = w["app"]
    if person == "admin":
        http = _session(app, w["admin"])
    else:
        http = _bearer(app, app.state.auth.get_local_token())
    found = await _search(http)
    assert found["agent"] == ["alice-zebrafish", "bob-zebrafish"]
    assert any("from bob" in m for m in found["message"])
    assert f"bob-{WORD}" in found["folder"]
    assert f"nobody-{WORD}" in found["folder"]


@pytest.mark.asyncio
async def test_agent_shared_with_a_member_is_listed_without_its_messages(w):
    app = w["app"]
    shares = app.state.user_shares
    share = await shares.add_share(
        owner_user_id=w["bob"], resource_type="agent", resource_id="bob-zebrafish",
        shared_with_user_id=w["alice"], permission="use")
    await shares.accept_share(share["id"])
    found = await _search(_session(app, w["alice"]))
    assert found["agent"] == ["alice-zebrafish", "bob-zebrafish"]
    assert found["message"] == [f"{WORD} from alice"]
    assert found["folder"] == [f"alice-{WORD}"]
