"""Notification mirroring between a person's own controllers (Card A, tsk-tvnvp4).

Drives three real in-process FastAPI apps A, B, C, each with its own private
data directory, real session auth + CSRF, and ASGI transport so HTTP routes,
auth middleware, Ed25519 signatures, durable outbox, and state sync run end
to end.
"""
from __future__ import annotations

import time

import pytest
import pytest_asyncio
from helpers.device_link_harness import admin_client as _admin_client
from helpers.device_link_harness import close_mesh, link, make_mesh


@pytest_asyncio.fixture
async def three_nodes(tmp_path):
    nodes, mesh, http_client = await make_mesh(tmp_path)
    try:
        yield (*nodes, mesh)
    finally:
        await close_mesh(nodes, http_client)


async def _pair(origin, peer, *, opt_in_both: bool = True):
    """Link *origin* and *peer* with a bundle; return dids and the two bearer tokens."""
    a_did, b_did = await link(origin, peer, send=opt_in_both, receive=opt_in_both)
    ab = (await origin.app.state.device_link._get_peer_raw(b_did))["outbound_token"]
    ba = (await peer.app.state.device_link._get_peer_raw(a_did))["outbound_token"]
    return a_did, b_did, ab, ba


@pytest.mark.asyncio
async def test_mirror_add_on_a_lists_on_b_and_c_and_never_remirrors(three_nodes):
    a, b, c, _mesh = three_nodes
    a_did, _b_did, _ab, _ba = await _pair(a, b, opt_in_both=True)
    await _pair(a, c, opt_in_both=True)
    # Link B <-> C too: proves B never re-mirrors A's mirrored row to C.
    await _pair(b, c, opt_in_both=True)

    webhooks_b: list[tuple] = []

    class _FakeWebhook:
        async def notify(self, title, message, level):
            webhooks_b.append((title, message, level))

    b.app.state.notifications.set_webhook_notifier(_FakeWebhook())

    notif_id = await a.app.state.notifications.add(
        title="Build finished",
        message="PR merged cleanly",
        level="info",
        source="taos:agents",
        user_id=a.owner_user_id,
    )
    assert notif_id is not None

    async with _admin_client(a) as ca, _admin_client(b) as cb:
        fl = await ca.post("/api/settings/device-link/flush")
        assert fl.status_code == 200, fl.text
        await cb.post("/api/settings/device-link/flush")

    b_rows = await b.app.state.notifications.list(user_id=b.owner_user_id)
    c_rows = await c.app.state.notifications.list(user_id=c.owner_user_id)
    assert len(b_rows) == 1
    assert len(c_rows) == 1
    assert b_rows[0]["title"] == "Build finished"
    assert b_rows[0]["source"] == f"mirror:{a_did}"
    assert b_rows[0]["data"]["mirror"]["origin_did"] == a_did
    assert str(b_rows[0]["data"]["mirror"]["origin_id"]) == str(notif_id)
    assert webhooks_b == []


@pytest.mark.asyncio
async def test_dismiss_on_b_clears_a_and_c(three_nodes):
    a, b, c, _mesh = three_nodes
    await _pair(a, b, opt_in_both=True)
    await _pair(a, c, opt_in_both=True)

    notif_id = await a.app.state.notifications.add(
        title="Disk check",
        message="All clear",
        level="info",
        source="taos:agents",
        user_id=a.owner_user_id,
    )
    async with _admin_client(a) as ca:
        await ca.post("/api/settings/device-link/flush")

    b_rows = await b.app.state.notifications.list(user_id=b.owner_user_id)
    assert len(b_rows) == 1
    b_local_id = b_rows[0]["id"]

    # Dismiss on B via the real archive route.
    async with _admin_client(b) as cb:
        res = await cb.post(f"/api/notifications/{b_local_id}/archive")
        assert res.status_code == 200, res.text
        await cb.post("/api/settings/device-link/flush")

    # Origin A fans out the state change to C.
    async with _admin_client(a) as ca:
        await ca.post("/api/settings/device-link/flush")

    assert await a.app.state.notifications.list(user_id=a.owner_user_id) == []
    assert await b.app.state.notifications.list(user_id=b.owner_user_id) == []
    assert await c.app.state.notifications.list(user_id=c.owner_user_id) == []
    a_archived = await a.app.state.notifications.list_archived(user_id=a.owner_user_id)
    assert any(r["id"] == notif_id for r in a_archived)


@pytest.mark.asyncio
async def test_pinned_pending_consent_only_marks_read_on_origin(three_nodes):
    a, b, _c, _mesh = three_nodes
    await _pair(a, b, opt_in_both=True)

    # Create a real pending auth_request on A and its pinned consent notification.
    rec = await a.app.state.auth_requests.create(
        identity_claim="helper-bot",
        framework="hermes",
        requested_scopes=["chat_session"],
        reason="Need chat access",
    )
    notif_id = await a.app.state.notifications.add(
        title="Agent access request",
        message="helper-bot wants chat_session",
        level="warning",
        source="auth_requests",
        data={"request_id": rec["id"]},
        user_id=a.owner_user_id,
    )
    async with _admin_client(a) as ca:
        await ca.post("/api/settings/device-link/flush")

    b_rows = await b.app.state.notifications.list(user_id=b.owner_user_id)
    assert len(b_rows) == 1
    async with _admin_client(b) as cb:
        res = await cb.post(f"/api/notifications/{b_rows[0]['id']}/archive")
        assert res.status_code == 200, res.text
        await cb.post("/api/settings/device-link/flush")

    # On origin A, the pinned pending consent row MUST remain unarchived (read=True).
    a_active = await a.app.state.notifications.list(user_id=a.owner_user_id)
    assert len(a_active) == 1
    assert a_active[0]["id"] == notif_id
    assert a_active[0]["read"] is True


@pytest.mark.asyncio
async def test_offline_peer_receives_on_reconnect(three_nodes):
    a, b, _c, mesh = three_nodes
    await _pair(a, b, opt_in_both=True)

    mesh.offline.add("node-b.ts.net")
    await a.app.state.notifications.add(
        title="Queued while offline",
        message="Should arrive after reconnect",
        level="warning",
        source="taos:decisions",
        user_id=a.owner_user_id,
    )
    async with _admin_client(a) as ca:
        await ca.post("/api/settings/device-link/flush")

    assert await b.app.state.notifications.list(user_id=b.owner_user_id) == []

    mesh.offline.discard("node-b.ts.net")
    async with _admin_client(a) as ca:
        await ca.post("/api/settings/device-link/flush")

    b_rows = await b.app.state.notifications.list(user_id=b.owner_user_id)
    assert len(b_rows) == 1
    assert b_rows[0]["title"] == "Queued while offline"


@pytest.mark.asyncio
async def test_refusals_wrong_token_toggle_off_bad_sig_never_revokes_and_domain_separation(three_nodes):
    a, b, _c, _mesh = three_nodes
    a_did, _b_did, shared_ab, _ba = await _pair(a, b, opt_in_both=False)

    env = a.app.state.device_link.sign_envelope(
        domain="taos-device-link-notifications-v1",
        recipient_did=b.app.state.device_link.device_id,
        payload={
            "origin_did": a_did,
            "items": [
                {
                    "origin_id": "1",
                    "title": "Blocked",
                    "message": "Opt-in is off",
                    "level": "info",
                    "source": "taos:agents",
                    "timestamp": int(time.time()),
                }
            ],
        },
    )
    async with b.client() as cb:
        r_off = await cb.post(
            "/api/device-link/v1/notifications",
            headers={"Authorization": f"Bearer {shared_ab}"},
            json=env,
        )
        assert r_off.status_code == 403, r_off.text

        r_tok = await cb.post(
            "/api/device-link/v1/notifications",
            headers={"Authorization": "Bearer wrong-token"},
            json=env,
        )
        assert r_tok.status_code == 401, r_tok.text

    async with _admin_client(b) as cba:
        t = await cba.patch(
            f"/api/settings/device-link/peers/{a_did}",
            json={"receive_enabled": True},
        )
        assert t.status_code == 200, t.text

    async with b.client() as cb:
        # Tampered signature -> 401 AND must NOT revoke peer (Review Change #1).
        bad_env = dict(env)
        bad_env["sig"] = "AAAA" + bad_env["sig"][4:]
        r_bad = await cb.post(
            "/api/device-link/v1/notifications",
            headers={"Authorization": f"Bearer {shared_ab}"},
            json=bad_env,
        )
        assert r_bad.status_code == 401, r_bad.text

        # Wrong domain separator -> 403.
        wrong_dom = a.app.state.device_link.sign_envelope(
            domain="taos-device-link-notifications-state-v1",
            recipient_did=b.app.state.device_link.device_id,
            payload={"origin_did": a_did, "items": []},
        )
        r_dom = await cb.post(
            "/api/device-link/v1/notifications",
            headers={"Authorization": f"Bearer {shared_ab}"},
            json=wrong_dom,
        )
        assert r_dom.status_code == 403, r_dom.text

        # Peer is STILL active after bad signature: valid envelope succeeds.
        good_env = a.app.state.device_link.sign_envelope(
            domain="taos-device-link-notifications-v1",
            recipient_did=b.app.state.device_link.device_id,
            payload={
                "origin_did": a_did,
                "items": [
                    {
                        "origin_id": "42",
                        "title": "Still active",
                        "message": "Bad sig did not revoke",
                        "level": "info",
                        "source": "taos:agents",
                        "timestamp": int(time.time()),
                    }
                ],
            },
        )
        r_ok = await cb.post(
            "/api/device-link/v1/notifications",
            headers={"Authorization": f"Bearer {shared_ab}"},
            json=good_env,
        )
        assert r_ok.status_code == 200, r_ok.text

        # Replaying the exact same nonce is refused (409).
        r_rep = await cb.post(
            "/api/device-link/v1/notifications",
            headers={"Authorization": f"Bearer {shared_ab}"},
            json=good_env,
        )
        assert r_rep.status_code == 409, r_rep.text

        # Dedupe: a fresh signed envelope with the same (origin_did, origin_id) does not duplicate.
        dup_env = a.app.state.device_link.sign_envelope(
            domain="taos-device-link-notifications-v1",
            recipient_did=b.app.state.device_link.device_id,
            payload={
                "origin_did": a_did,
                "items": [
                    {
                        "origin_id": "42",
                        "title": "Still active",
                        "message": "Duplicate delivery",
                        "level": "info",
                        "source": "taos:agents",
                        "timestamp": int(time.time()),
                    }
                ],
            },
        )
        r_dup = await cb.post(
            "/api/device-link/v1/notifications",
            headers={"Authorization": f"Bearer {shared_ab}"},
            json=dup_env,
        )
        assert r_dup.status_code == 200, r_dup.text

    b_rows = await b.app.state.notifications.list(user_id=b.owner_user_id)
    assert len(b_rows) == 1


@pytest.mark.asyncio
async def test_auto_archive_7_days_and_unlink_deletes_mirrored(three_nodes):
    a, b, _c, _mesh = three_nodes
    a_did, _b_did, _ab, _ba = await _pair(a, b, opt_in_both=True)

    old_ts = int(time.time()) - (8 * 86400)
    await b.app.state.notifications.add_mirrored(
        origin_did=a_did,
        origin_id="old-1",
        title="Old mirror",
        message="8 days old",
        level="info",
        source="taos:agents",
        user_id=b.owner_user_id,
        timestamp=old_ts,
    )
    await b.app.state.notifications.add_mirrored(
        origin_did=a_did,
        origin_id="new-1",
        title="Fresh mirror",
        message="just now",
        level="info",
        source="taos:agents",
        user_id=b.owner_user_id,
    )

    archived_count = await b.app.state.notifications.auto_archive_mirrored(days=7)
    assert archived_count == 1
    active = await b.app.state.notifications.list(user_id=b.owner_user_id)
    assert [r["title"] for r in active] == ["Fresh mirror"]

    async with _admin_client(b) as cba:
        rm = await cba.delete(f"/api/settings/device-link/peers/{a_did}")
        assert rm.status_code == 200, rm.text
    assert await b.app.state.notifications.list(user_id=b.owner_user_id) == []
    assert await b.app.state.notifications.list_archived(user_id=b.owner_user_id) == []
