"""POST /api/notifications/os from a paired computer (tsk-uypjna).

One controller serves all computers, so a desktop posts from another address.
Only the session the controller gave that paired computer opens the way. Every
session here comes from the real node sign-in route.
"""
from __future__ import annotations

import time

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from helpers.device_link_harness import admin_client, init_node_full
from helpers.two_nodes import close_node
from taos_test_csrf import csrf_event_hooks
from test_cluster_sso_node import NODE_UA, _approved, _ask, _pair, _second_admin

URL = "/api/notifications/os"
FAR = "203.0.113.7"


@pytest_asyncio.fixture
async def hub(tmp_path):
    node = await init_node_full("pi", tmp_path / "pi")
    pairing = node.app.state.cluster_pairing
    if getattr(pairing, "_db", None) is None:
        await pairing.init()
    node.heard = []

    async def _hear(row):
        node.heard.append(row["title"])

    node.app.state.notifications.set_event_emitter(_hear)
    try:
        yield node
    finally:
        await close_node(node)


def _body(**kw) -> dict:
    return {"id": "n-1", "app_name": "Thunderbird", "desktop_entry": "thunderbird", "summary": "New mail",
            "body": "lunch?", "posted_at": int(time.time()), **kw}


def _from(hub, session: str, *, host: str = FAR, ua: str = NODE_UA, bearer: str = "") -> AsyncClient:
    headers = {"User-Agent": ua}
    if bearer:
        headers["Authorization"] = f"Bearer {bearer}"
    return AsyncClient(
        transport=ASGITransport(app=hub.asgi, client=(host, 4321)), base_url="http://pi",
        cookies={"taos_session": session}, headers=headers, event_hooks=csrf_event_hooks(),
    )


async def _rows(client) -> list[dict]:
    r = await client.get("/api/notifications")
    assert r.status_code == 200, r.text
    return [n for n in r.json() if str(n["source"]).startswith("os:")]


@pytest.mark.asyncio
async def test_a_paired_computer_posts_as_its_person_and_is_named(hub):
    session = (await _approved(hub, await _pair(hub)))["session"]
    async with _from(hub, session) as pc:
        r = await pc.post(URL, json=_body())
        assert r.status_code == 200, r.text
        rows = await _rows(pc)
    assert [(n["title"], n["read"], n["user_id"]) for n in rows] == [("New mail", False, hub.owner_user_id)]
    assert rows[0]["data"]["os"]["computer"] == "taosdesktop"
    assert hub.heard == ["New mail"]


@pytest.mark.asyncio
async def test_answered_on_another_screen_is_gone_for_the_computer_too(hub):
    session = (await _approved(hub, await _pair(hub)))["session"]
    async with _from(hub, session) as pc, admin_client(hub) as phone:
        row_id = (await pc.post(URL, json=_body())).json()["id"]
        assert (await phone.post(f"/api/notifications/{row_id}/read")).status_code == 200
        assert [n["read"] for n in await _rows(pc)] == [True]


@pytest.mark.asyncio
async def test_an_ordinary_session_from_another_address_stays_refused(hub):
    await _approved(hub, await _pair(hub))
    session = hub.app.state.auth.create_session(user_id=hub.owner_user_id, long_lived=True, user_agent=NODE_UA)
    async with _from(hub, session) as c:
        r = await c.post(URL, json=_body())
        assert (r.status_code, r.json()["error"]) == (403, "loopback_only")
        assert await _rows(c) == []


@pytest.mark.asyncio
async def test_a_revoked_computer_can_no_longer_post(hub):
    session = (await _approved(hub, await _pair(hub)))["session"]
    async with _from(hub, session) as pc:
        assert (await pc.post(URL, json=_body())).status_code == 200
        async with admin_client(hub) as owner:
            assert (await owner.post("/api/cluster/workers/taosdesktop/revoke")).status_code == 200
        assert (await pc.post(URL, json=_body(id="n-2"))).status_code in (401, 403)
    async with admin_client(hub) as owner:
        assert len(await _rows(owner)) == 1


@pytest.mark.asyncio
async def test_a_bearer_token_does_not_borrow_the_cookies_right(hub):
    """The local token is what agents on the controller hold: from outside it opens nothing."""
    session = (await _approved(hub, await _pair(hub)))["session"]
    async with _from(hub, session, bearer=hub.app.state.auth.get_local_token()) as c:
        r = await c.post(URL, json=_body())
    assert r.status_code in (401, 403), r.text
    async with admin_client(hub) as owner:
        assert await _rows(owner) == []


@pytest.mark.asyncio
async def test_a_session_of_a_linked_controller_is_not_a_paired_computer(hub):
    auth, sso = hub.app.state.auth, hub.app.state.sso
    session = auth.create_session(user_id=hub.owner_user_id, long_lived=False, user_agent=NODE_UA)
    await sso.record_issue(token=session, node_did="did:key:other", user_id=hub.owner_user_id, username="admin")
    async with _from(hub, session) as c:
        assert (await c.post(URL, json=_body())).status_code == 403


@pytest.mark.asyncio
async def test_each_person_of_a_computer_gets_only_their_own(hub):
    key = await _pair(hub)
    owner_session = (await _approved(hub, key))["session"]
    bob, _ = _second_admin(hub)
    sso = hub.app.state.sso
    node_did = (await sso.list_device_approvals(user_id=hub.owner_user_id))[0]["node_did"]
    await sso.set_node_link(node_did=node_did, local_uid=1001, user_id=bob)
    await sso.approve_device(user_id=bob, node_did=node_did)
    r, _ = await _ask(hub, key, uid=1001)
    assert r.status_code == 200, r.text
    async with _from(hub, r.json()["session"]) as bobs, _from(hub, owner_session) as owners:
        assert (await bobs.post(URL, json=_body(summary="For Bob"))).status_code == 200
        assert [n["title"] for n in await _rows(bobs)] == ["For Bob"]
        assert await _rows(owners) == []


@pytest.mark.asyncio
async def test_old_waiting_ones_go_into_the_list_without_an_alarm(hub):
    """A computer that could not deliver for days must not ring every other screen."""
    mirrored = []

    async def _mirror(row):
        mirrored.append(row["title"])

    hub.app.state.notifications.set_mirror_hooks(on_add=_mirror)
    old = int(time.time()) - 2 * 86400
    session = (await _approved(hub, await _pair(hub)))["session"]
    hub.heard.clear()
    async with _from(hub, session) as pc:
        for body in (_body(id="a", summary="Old", posted_at=old),
                     _body(id="b", summary="Old, changed", posted_at=old + 5, replaces="a")):
            assert (await pc.post(URL, json=body)).status_code == 200
        assert [(n["title"], n["read"]) for n in await _rows(pc)] == [("Old, changed", True)]
        assert "Old" not in mirrored and hub.heard == []
        # A fresh one that replaces it rings as usual.
        assert (await pc.post(URL, json=_body(id="c", summary="Now", replaces="b"))).status_code == 200
        assert [(n["title"], n["read"]) for n in await _rows(pc)] == [("Now", False)]
    assert hub.heard == ["Now"]
