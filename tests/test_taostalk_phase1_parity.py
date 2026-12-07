"""taOStalk P1a: per-user unread/mute/mentions + unread_tick fanout (tsk-qf).

RED-first against pre-change dev:
- get_unread/mark_read used the hardcoded "user" id; they must use the
  authenticated caller's id (matching rewind_read_cursor_endpoint), falling
  back to "user" only when auth is disabled (no authenticated user id).
- Per-user channel notification level ('all'|'mentions'|'muted', default
  'all') with GET/PUT /api/chat/channels/{channel_id}/notification-level,
  400 on invalid level, channel read access enforced.
- GET /api/chat/unread also returns mentions:{cid:n} and
  notification_levels:{cid:level} while preserving unread:{cid:n}.
- Lightweight unread_tick WS frames {channel_id, mention} emitted to
  connected user sockets that can read the channel; never to sockets whose
  user cannot read it (private channels never leak).

Membership note: channel members are compared as id strings by
caller_can_read_channel, so every channel here is created with REAL user ids
(the invite flow mints token_urlsafe ids), not usernames.
"""
from __future__ import annotations

import queue
import threading
import time

import pytest
import yaml
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from taos_test_csrf import arm_test_client, csrf_event_hooks


def _make_app(tmp_path):
    from tinyagentos.app import create_app

    config = {
        "server": {"host": "0.0.0.0", "port": 6969},
        "backends": [],
        "qmd": {"url": "http://localhost:7832"},
        "agents": [],
        "metrics": {"poll_interval": 30, "retention_days": 30},
    }
    (tmp_path / "config.yaml").write_text(yaml.dump(config))
    (tmp_path / ".setup_complete").touch()
    app = create_app(data_dir=tmp_path)
    # Nothing listens here; turn-ingest rows stay queued instead of erroring.
    app.state.taosmd_url = "http://127.0.0.1:9"
    return app


def _invite(auth, username):
    """Create *username* through the invite flow; return the full user record."""
    rec = auth.find_user(username)
    if rec is None:
        code = auth.add_user_invite(username, "admin")
        auth.complete_invite(username, code, username.title(), "", "testpass")
        rec = auth.find_user(username)
    return rec


def _session_client(app, username, password="***"):
    """A session client for *username*. Returns (AsyncClient, user_id)."""
    auth = app.state.auth
    rec = _invite(auth, username)
    token = auth.create_session(user_id=rec["id"], long_lived=True)
    client = AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        cookies={"taos_session": token},
        event_hooks=csrf_event_hooks(),
    )
    return client, rec["id"]


async def _init_stores(app):
    await app.state.chat_channels.init()
    await app.state.chat_messages.init()


def _member_ids(*usernames, extra=None):
    """Placeholder docstring keeper; real member lists are built per-test."""
    return list(extra or [])


# ── 1. caller-id fixes ────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_mark_read_stores_under_caller_id_not_literal_user(tmp_path):
    """mark-read must write the caller's user id, not the hardcoded "user"."""
    app = _make_app(tmp_path)
    await _init_stores(app)
    client, uid = _session_client(app, "alice")
    async with client:
        ch = await app.state.chat_channels.create_channel(
            name="g", type="group", description="", topic="",
            members=[uid], created_by="user",
        )
        ch_id = ch["id"]
        await app.state.chat_messages.send_message(
            channel_id=ch_id, author_id=uid, author_type="user", content="m1",
        )
        r = await client.post(f"/api/chat/channels/{ch_id}/mark-read", json={})
        assert r.status_code == 200, r.text
        async with app.state.chat_channels._db.execute(
            "SELECT user_id FROM chat_read_positions WHERE channel_id = ?", (ch_id,)
        ) as cursor:
            rows = await cursor.fetchall()
        user_ids = {row[0] for row in rows}
        assert uid in user_ids, f"expected read position under caller id {uid}, got {user_ids}"
        assert "user" not in user_ids, "read position written under hardcoded 'user'"


@pytest.mark.asyncio
async def test_unread_uses_caller_id_and_per_user_positions(tmp_path):
    """get_unread must count from the caller's own read positions."""
    app = _make_app(tmp_path)
    await _init_stores(app)
    alice, alice_uid = _session_client(app, "alice")
    bob, bob_uid = _session_client(app, "bob")
    async with alice, bob:
        ch = await app.state.chat_channels.create_channel(
            name="g", type="group", description="", topic="",
            members=[alice_uid, bob_uid], created_by="user",
        )
        ch_id = ch["id"]
        await app.state.chat_messages.send_message(
            channel_id=ch_id, author_id=alice_uid, author_type="user", content="m1",
        )
        # bob marks read; alice has not -> alice 1 unread, bob 0
        r = await bob.post(f"/api/chat/channels/{ch_id}/mark-read", json={})
        assert r.status_code == 200, r.text
        alice_unread = (await alice.get("/api/chat/unread")).json()["unread"]
        bob_unread = (await bob.get("/api/chat/unread")).json()["unread"]
        assert alice_unread.get(ch_id) == 1, alice_unread
        assert bob_unread.get(ch_id) == 0, bob_unread


def test_caller_id_helper_falls_back_to_user_when_auth_disabled(tmp_path):
    """The caller-id helper returns "user" only when auth is disabled.

    Exercised at the helper level: an unauthenticated HTTP call cannot reach
    the route (the onboarding guard 401s first), so the fallback contract is
    pinned here. Pre-change the routes hardcoded "user" with no helper at all,
    so this import fails RED.
    """
    from tinyagentos.routes.chat import _chat_caller_id

    class _State:
        user_id = None
        via = "session"

    class _Req:
        state = _State()

    # auth disabled: no user id -> literal "user"
    assert _chat_caller_id(_Req()) == "user"
    # authenticated: the caller's own id
    _Req.state.user_id = "abc123"
    assert _chat_caller_id(_Req()) == "abc123"


# ── 2. notification levels ────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_notification_level_put_get_roundtrip(tmp_path):
    app = _make_app(tmp_path)
    await _init_stores(app)
    client, uid = _session_client(app, "alice")
    async with client:
        ch = await app.state.chat_channels.create_channel(
            name="g", type="group", description="", topic="",
            members=[uid], created_by="user",
        )
        ch_id = ch["id"]
        # default is "all"
        r = await client.get(f"/api/chat/channels/{ch_id}/notification-level")
        assert r.status_code == 200, r.text
        assert r.json() == {"level": "all"}, r.json()
        # put "mentions"
        r = await client.put(
            f"/api/chat/channels/{ch_id}/notification-level",
            json={"level": "mentions"},
        )
        assert r.status_code == 200, r.text
        r = await client.get(f"/api/chat/channels/{ch_id}/notification-level")
        assert r.json() == {"level": "mentions"}, r.json()
        # put "muted"
        r = await client.put(
            f"/api/chat/channels/{ch_id}/notification-level",
            json={"level": "muted"},
        )
        assert r.status_code == 200, r.text
        r = await client.get(f"/api/chat/channels/{ch_id}/notification-level")
        assert r.json() == {"level": "muted"}, r.json()


@pytest.mark.asyncio
async def test_notification_level_invalid_returns_400(tmp_path):
    app = _make_app(tmp_path)
    await _init_stores(app)
    client, uid = _session_client(app, "alice")
    async with client:
        ch = await app.state.chat_channels.create_channel(
            name="g", type="group", description="", topic="",
            members=[uid], created_by="user",
        )
        ch_id = ch["id"]
        for bad in ("loud", "", "ALL", 42):
            r = await client.put(
                f"/api/chat/channels/{ch_id}/notification-level",
                json={"level": bad},
            )
            assert r.status_code == 400, f"level={bad!r} -> {r.status_code} {r.text}"
        # missing level key
        r = await client.put(f"/api/chat/channels/{ch_id}/notification-level", json={})
        assert r.status_code == 400, r.text


@pytest.mark.asyncio
async def test_notification_level_requires_read_access(tmp_path):
    """A non-member (no read access) must not read or write the level."""
    app = _make_app(tmp_path)
    await _init_stores(app)
    alice, alice_uid = _session_client(app, "alice")
    mallory, _mallory_uid = _session_client(app, "mallory")
    async with alice, mallory:
        ch = await app.state.chat_channels.create_channel(
            name="g", type="group", description="", topic="",
            members=[alice_uid], created_by="user",
        )
        ch_id = ch["id"]
        r = await mallory.get(f"/api/chat/channels/{ch_id}/notification-level")
        assert r.status_code == 403, r.text
        r = await mallory.put(
            f"/api/chat/channels/{ch_id}/notification-level",
            json={"level": "muted"},
        )
        assert r.status_code == 403, r.text


@pytest.mark.asyncio
async def test_notification_level_per_user_isolation(tmp_path):
    """alice's level must not change bob's default."""
    app = _make_app(tmp_path)
    await _init_stores(app)
    alice, alice_uid = _session_client(app, "alice")
    bob, bob_uid = _session_client(app, "bob")
    async with alice, bob:
        ch = await app.state.chat_channels.create_channel(
            name="g", type="group", description="", topic="",
            members=[alice_uid, bob_uid], created_by="user",
        )
        ch_id = ch["id"]
        r = await alice.put(
            f"/api/chat/channels/{ch_id}/notification-level",
            json={"level": "muted"},
        )
        assert r.status_code == 200, r.text
        r = await bob.get(f"/api/chat/channels/{ch_id}/notification-level")
        assert r.json() == {"level": "all"}, r.json()


@pytest.mark.asyncio
async def test_notification_level_unknown_channel_404(tmp_path):
    app = _make_app(tmp_path)
    await _init_stores(app)
    client, uid = _session_client(app, "alice")
    async with client:
        r = await client.get("/api/chat/channels/nope/notification-level")
        assert r.status_code == 404, r.text
        r = await client.put(
            "/api/chat/channels/nope/notification-level", json={"level": "muted"}
        )
        assert r.status_code == 404, r.text


# ── 3. unread response extension ──────────────────────────────────────────────


@pytest.mark.asyncio
async def test_unread_returns_mentions_and_notification_levels(tmp_path):
    app = _make_app(tmp_path)
    await _init_stores(app)
    client, uid = _session_client(app, "alice")
    async with client:
        ch = await app.state.chat_channels.create_channel(
            name="g", type="group", description="", topic="",
            members=[uid], created_by="user",
        )
        ch_id = ch["id"]
        body = (await client.get("/api/chat/unread")).json()
        # preserved shape
        assert "unread" in body, body
        # new keys
        assert "mentions" in body, body
        assert "notification_levels" in body, body
        assert body["notification_levels"].get(ch_id) == "all", body


@pytest.mark.asyncio
async def test_unread_mentions_count_since_cursor(tmp_path):
    """mentions:{cid:n} counts unread messages that @-mention the caller."""
    app = _make_app(tmp_path)
    await _init_stores(app)
    alice, alice_uid = _session_client(app, "alice")
    bob, bob_uid = _session_client(app, "bob")
    async with alice, bob:
        ch = await app.state.chat_channels.create_channel(
            name="g", type="group", description="", topic="",
            members=[alice_uid, bob_uid], created_by="user",
        )
        ch_id = ch["id"]
        await app.state.chat_messages.send_message(
            channel_id=ch_id, author_id=bob_uid, author_type="user",
            content="hi @alice",
        )
        await app.state.chat_messages.send_message(
            channel_id=ch_id, author_id=bob_uid, author_type="user",
            content="no ping",
        )
        body = (await alice.get("/api/chat/unread")).json()
        assert body["unread"].get(ch_id) == 2, body
        assert body["mentions"].get(ch_id) == 1, body


# ── 4. unread_tick WS frames ──────────────────────────────────────────────────


def _collect_frames(ws, seconds=3.0):
    """Collect WS frames for *seconds*, then stop. Returns the frame list.

    The product must only emit unread_tick to sockets that can read the
    channel, so a negative case expects silence: a blocking receive_json()
    would hang the suite. A daemon reader thread bounds the wait; frames the
    product sent before the thread starts are still buffered by the transport.
    """
    q: queue.Queue = queue.Queue()

    def _reader():
        try:
            while True:
                q.put(ws.receive_json())
        except Exception:
            q.put(None)

    t = threading.Thread(target=_reader, daemon=True)
    t.start()
    frames = []
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            frame = q.get(timeout=0.1)
        except queue.Empty:
            continue
        if frame is None:
            break
        frames.append(frame)
    return frames


def test_unread_tick_background_case(tmp_path):
    """The lead's spec (bus msg 9073): B not joined gets the tick, B joined gets
    the message and no tick, a user who can't read C gets nothing.

    The message frame goes to JOINED sockets via broadcast, so the tick's job is
    the background case: a user connected to /ws/chat but with no socket joined
    to channel C must get {unread_tick, channel_id: C} when anyone posts in C
    (their sidebar badge updates live). A joined member already has the message
    frame and must NOT also get a tick for it. A user who cannot read C gets
    nothing at all (private channels never leak). Driven through the real product
    path: dana posts over HTTP, the handler fans the tick out; membership uses
    real user ids.
    """
    app = _make_app(tmp_path)
    auth = app.state.auth
    dana = _invite(auth, "dana")    # the poster (A)
    bea = _invite(auth, "bea")      # member, socket JOINED to C
    erin = _invite(auth, "erin")    # member, socket connected but NOT joined
    carol = _invite(auth, "carol")  # cannot read the channel
    dana_token = auth.create_session(user_id=dana["id"], long_lived=True)
    bea_token = auth.create_session(user_id=bea["id"], long_lived=True)
    erin_token = auth.create_session(user_id=erin["id"], long_lived=True)
    carol_token = auth.create_session(user_id=carol["id"], long_lived=True)

    with TestClient(app, raise_server_exceptions=False) as c:
        # CSRF hook so the HTTP post in this test carries a token (the repo's
        # established pattern; without it the post 403s before the fanout runs).
        arm_test_client(c)
        # Entering the TestClient context runs the lifespan, which initialises
        # the chat stores on the app's own event loop (no pre-init here: a store
        # opened on another loop breaks aiosqlite's thread affinity). Channel
        # creation goes through the store via the portal on that loop
        # (POST /api/chat/channels is admin-only; the sockets are regular users).
        # bea and erin are members; dana posts without joining (the HTTP route
        # checks membership only for device bearers); carol is in neither list.
        async def _mk():
            ch = await app.state.chat_channels.create_channel(
                name="g", type="group", description="", topic="",
                members=["user", bea["id"], erin["id"]], created_by="user",
            )
            return ch["id"]
        ch_id = c.portal.call(_mk)

        # Four live sockets, each with its own session cookie per-connection
        # (the pattern tests/test_console_hardening.py uses). Only bea's socket
        # joins the channel; the others stay connected but unjoined.
        with c.websocket_connect("/ws/chat", headers={"cookie": f"taos_session={dana_token}"}) as dws:
            with c.websocket_connect("/ws/chat", headers={"cookie": f"taos_session={bea_token}"}) as bws:
                bws.send_json({"type": "join", "channel_id": ch_id})
                with c.websocket_connect("/ws/chat", headers={"cookie": f"taos_session={erin_token}"}) as eks:
                    with c.websocket_connect("/ws/chat", headers={"cookie": f"taos_session={carol_token}"}) as cws:
                        # dana posts over HTTP with her session cookie on the
                        # client jar (the WS sockets carry per-connection header
                        # cookies); the mention targets erin, so her background
                        # tick carries mention=True.
                        c.cookies.set("taos_session", dana_token)
                        r = c.post(
                            "/api/chat/messages",
                            json={"channel_id": ch_id, "content": "hello @erin"},
                        )
                        assert r.status_code == 200, r.text

                        # erin: connected but NOT joined -> exactly the tick.
                        # (Checked first: this is the lead's core complaint -
                        # the background case never fired in the old fanout.)
                        e_frames = _collect_frames(eks, seconds=3.0)
                        e_ticks = [f for f in e_frames if f.get("type") == "unread_tick"]
                        assert e_ticks, f"background socket never got unread_tick: {e_frames}"
                        assert e_ticks[0].get("channel_id") == ch_id, e_ticks[0]
                        assert e_ticks[0].get("mention") is True, e_ticks[0]

                        # bea: joined, so she gets her message echo and NO tick.
                        b_frames = _collect_frames(bws, seconds=2.0)
                        assert any(
                            f.get("type") == "message" for f in b_frames
                        ), f"bea (joined) never got the message: {b_frames}"
                        assert not any(
                            f.get("type") == "unread_tick" for f in b_frames
                        ), f"bea (joined) leaked a tick: {b_frames}"

                        # dana: connected, not a member, but the poster is
                        # skipped; she must not get a tick for her own message.
                        d_frames = _collect_frames(dws, seconds=2.0)
                        assert not any(
                            f.get("type") == "unread_tick" for f in d_frames
                        ), f"poster leaked a tick for her own message: {d_frames}"

                        # carol: cannot read the channel -> silence (bounded wait).
                        c_frames = _collect_frames(cws, seconds=2.0)
                        assert not c_frames, f"non-reader leaked frames: {c_frames}"
