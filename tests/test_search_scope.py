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
    ids = {}
    for name, owner in (("alice-zebrafish", alice), ("bob-zebrafish", bob)):
        rec = await reg.register(framework="openclaw", display_name=name, handle=name, user_id=owner)
        ids[name] = rec["canonical_id"]
        app.state.config.agents.append({
            "name": name, "registry_canonical_id": rec["canonical_id"],
            "framework": "openclaw", "framework_update_status": "idle"})
    messages = app.state.agent_messages
    await messages.send("alice-zebrafish", "alice-helper", f"{WORD} from alice")
    for i in range(8):  # newer than alice's: a scope applied after the limit loses hers
        await messages.send("bob-zebrafish", "bob-helper", f"{WORD} from bob {i}")
    folders = app.state.shared_folders
    await folders.create_folder(f"alice-{WORD}", agents=[ids["alice-zebrafish"]])
    await folders.create_folder(f"bob-{WORD}", agents=[ids["bob-zebrafish"]])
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


async def _set_handle(app, agent_name, handle) -> str:
    """Give the agent's registry row *handle*; returns its canonical id."""
    cid = next(a["registry_canonical_id"] for a in app.state.config.agents
               if a["name"] == agent_name)
    await app.state.agent_registry.update(cid, handle=handle)
    return cid


async def _post(http, to, text) -> int:
    """Send a message the way the desktop messages panel does."""
    async with http as c:
        resp = await c.post(f"/api/agents/{to}/messages",
                            json={"from_agent": "user", "message": text})
    return resp.status_code


async def _messages(app, uid) -> set[str]:
    return set((await _search_all(_session(app, uid)))["message"])


async def _search_all(http) -> dict[str, list[str]]:
    async with http as c:
        resp = await c.get(f"/api/search?q={WORD}&limit=50")
    assert resp.status_code == 200, resp.text
    found: dict[str, list[str]] = {"agent": [], "message": [], "folder": []}
    for r in resp.json()["results"]:
        if r["type"] == "message":
            found["message"].append(r["subtitle"])
        elif r["type"] in found:
            found[r["type"]].append(r["title"])
    return found


async def _send_by_id_and_handle(w) -> dict[str, set[str]]:
    app = w["app"]
    sent: dict[str, set[str]] = {}
    for person in ("alice", "bob"):
        cid = await _set_handle(app, f"{person}-zebrafish", f"{person}-handle")
        sent[person] = set()
        for kind, to in (("id", cid), ("handle", f"{person}-handle")):
            text = f"{WORD} {person} by {kind}"
            assert await _post(_session(app, w[person]), to, text) == 200
            sent[person].add(text)
    return sent


@pytest.mark.asyncio
async def test_member_finds_messages_sent_by_canonical_id_and_handle(w):
    app = w["app"]
    sent = await _send_by_id_and_handle(w)

    alice = await _messages(app, w["alice"])
    assert alice == sent["alice"] | {f"{WORD} from alice"}
    bob = await _messages(app, w["bob"])
    assert sent["bob"] <= bob
    assert not bob & (sent["alice"] | {f"{WORD} from alice"})
    everything = await _messages(app, w["admin"])
    assert sent["alice"] | sent["bob"] <= everything


@pytest.mark.asyncio
async def test_share_gives_no_messages_under_any_identifier(w):
    app = w["app"]
    sent = await _send_by_id_and_handle(w)
    shares = app.state.user_shares
    share = await shares.add_share(
        owner_user_id=w["bob"], resource_type="agent", resource_id="bob-zebrafish",
        shared_with_user_id=w["alice"], permission="use")
    await shares.accept_share(share["id"])

    assert not await _messages(app, w["alice"]) & sent["bob"]


@pytest.mark.asyncio
async def test_member_cannot_send_to_another_members_identifiers(w):
    app = w["app"]
    cid = await _set_handle(app, "bob-zebrafish", "bob-handle")
    for to in (cid, "bob-handle"):
        assert await _post(_session(app, w["alice"]), to, f"{WORD} nope") == 403


@pytest.mark.asyncio
async def test_renamed_agent_keeps_its_own_and_not_the_reused_name(w):
    """Alice's agent is renamed (as a restore does when its name is taken):
    same canonical id, and its handle is the name Bob's agent now has."""
    app = w["app"]
    await _set_handle(app, "bob-zebrafish", "bob-handle")  # frees the handle
    cid = await _set_handle(app, "alice-zebrafish", "bob-zebrafish")
    entry = next(a for a in app.state.config.agents if a["name"] == "alice-zebrafish")
    entry["name"] = "alice-zebrafish-2"
    assert await _post(_session(app, w["alice"]), cid, f"{WORD} after rename") == 200
    assert await _post(_session(app, w["bob"]), "bob-zebrafish", f"{WORD} to bob") == 200

    alice = await _messages(app, w["alice"])
    assert alice == {f"{WORD} after rename"}
    bob = await _messages(app, w["bob"])
    assert f"{WORD} to bob" in bob
    assert f"{WORD} after rename" not in bob
    assert {f"{WORD} after rename", f"{WORD} to bob"} <= await _messages(app, w["admin"])
