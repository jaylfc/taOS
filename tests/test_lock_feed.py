"""Lock-screen feed route: GET /api/cluster/lock-feed (tsk-iwcu2s).

The phone's lock screen polls a pre-sign-in feed on the home controller with
a dedicated revocable read-only token. These tests pin the card's contract:

(a) an explicit allowlist: message previews, models, frameworks and any other
    agent field never reach the response (exact key sets asserted);
(b) the lock_feed token is valid ONLY for this route: every other route
    refuses it;
(c) revocation takes effect immediately;
(d) minting needs an owner session: agent, registry and device tokens cannot
    mint;
(e) the token is returned once and never listed; the store keeps only a hash.

Plus the card's per-owner rule: unread counts are the token owner's view.
"""
from __future__ import annotations

import hashlib

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from taos_test_csrf import csrf_event_hooks

from tinyagentos.agent_registry_store import mint_registry_token
from tinyagentos.config import normalize_agent

FEED_PATH = "/api/cluster/lock-feed"
MINT_PATH = "/api/cluster/lock-feed/tokens"

TOP_LEVEL_KEYS = {"node", "generated_at", "agents", "approvals_pending",
                  "notifications_unread"}
AGENT_KEYS = {"id", "name", "emoji", "avatar_url", "color", "status", "node",
              "unread"}
LISTING_ITEM_KEYS = {"id", "label", "created_at", "last_used_at"}

SECRET_MODEL = "secret-model-x"
SECRET_FRAMEWORK = "secret-framework-y"
SECRET_PREVIEW = "TOPSECRET-***"
SECRET_APPROVAL = "SECRET-APPROVAL-QUESTION"


async def _init_stores(app, names):
    for name in names:
        store = getattr(app.state, name)
        if store._db is not None:
            await store.close()
        await store.init()


async def _close_stores(app, names):
    for name in names:
        store = getattr(app.state, name)
        if store._db is not None:
            await store.close()


@pytest_asyncio.fixture
async def feed_app(app, tmp_data_dir):
    """App with the stores the lock-feed route reads, plus a signed-in owner.

    Mirrors the bus-client fixture pattern: ASGITransport skips the lifespan,
    so every store the route touches is initialised here and closed on teardown.
    """
    store_names = (
        "notifications", "decision_store", "chat_channels", "chat_messages",
        "device_store", "agent_registry", "lock_feed_store",
    )
    await _init_stores(app, store_names)

    app.state.auth.setup_user("admin", "Test Admin", "", "testpass")
    record = app.state.auth.find_user("admin")
    uid = record["id"] if record else ""
    token = app.state.auth.create_session(user_id=uid, long_lived=True)
    app.state._startup_complete = True

    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        cookies={"taos_session": token},
        event_hooks=csrf_event_hooks(),
    ) as c:
        c._app = app
        c._uid = uid
        yield c

    await _close_stores(app, store_names)


def _bare(app):
    transport = ASGITransport(app=app)
    return AsyncClient(transport=transport, base_url="http://test")


async def _mint(c, label="phone"):
    r = await c.post(MINT_PATH, json={"label": label})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body.get("token", "").startswith("lft_")
    return body


async def _seed_agent(app, uid, *, name, status, channel_id=None):
    agent = normalize_agent({
        "name": name,
        "display_name": name.title(),
        "emoji": "Z" if name == "zeta" else None,
        "color": "#3b82f6" if name == "alpha" else "#888888",
        "status": status,
        "model": SECRET_MODEL,
        "framework": SECRET_FRAMEWORK,
        "chat_channel_id": channel_id,
    })
    app.state.config.agents.append(agent)
    return agent


async def _seed_dm(app, uid, *, name, members, owner_user_id):
    channel = await app.state.chat_channels.create_channel(
        name=name,
        type="dm",
        created_by="user",
        members=members,
        description=f"DM with {name}",
        settings={"owner_user_id": owner_user_id},
    )
    return channel["id"]


@pytest.mark.asyncio
async def test_mint_requires_owner_session(feed_app):
    """Card (d): agent, registry and device tokens cannot mint; no session
    cannot mint. The middleware refuses non-session bearers with 401 before
    the route runs; the route itself refuses any non-session caller with 403.
    Both shapes satisfy 'cannot mint', so the assertion accepts either."""
    app = feed_app._app

    # No credential at all.
    async with _bare(app) as anon:
        r = await anon.post(MINT_PATH, json={"label": "x"})
        assert r.status_code in (401, 403), r.text

    # Registry JWT (agent token).
    registry = app.state.agent_registry
    priv, _pub = app.state.agent_registry_keypair
    rec = await registry.register(
        framework="testfw", display_name="Lock Feed Probe",
    )
    jwt = mint_registry_token(rec["canonical_id"], priv, user_id="u",
                              framework="testfw")
    async with _bare(app) as agent_client:
        r = await agent_client.post(
            MINT_PATH, json={"label": "x"},
            headers={"Authorization": f"Bearer {jwt}"},
        )
        assert r.status_code in (401, 403), r.text

    # Device token.
    dev = await app.state.device_store.register(user_id=feed_app._uid,
                                                platform="ios")
    async with _bare(app) as device_client:
        r = await device_client.post(
            MINT_PATH, json={"label": "x"},
            headers={"Authorization": f"Bearer {dev['scoped_token']}"},
        )
        assert r.status_code in (401, 403), r.text

    # A lock_feed token cannot mint more tokens.
    minted = await _mint(feed_app)
    async with _bare(app) as lf_client:
        r = await lf_client.post(
            MINT_PATH, json={"label": "x"},
            headers={"Authorization": f"Bearer {minted['token']}"},
        )
        assert r.status_code in (401, 403), r.text


@pytest.mark.asyncio
async def test_token_returned_once_and_listing_shape(feed_app, tmp_data_dir):
    """Card (e): the token appears exactly once, in the mint response. The
    listing shows id, label, created_at and last_used_at and never the token
    or its hash; the database file holds the hash only."""
    minted = await _mint(feed_app, label="phone-1")
    token = minted["token"]
    assert minted.get("label") == "phone-1"
    assert minted.get("id")

    # Use it once so last_used_at is stamped.
    async with _bare(feed_app._app) as c:
        r = await c.get(FEED_PATH, headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == 200, r.text

    r = await feed_app.get(MINT_PATH)
    assert r.status_code == 200, r.text
    payload = r.json()
    assert set(payload.keys()) == {"tokens"}
    tokens = payload["tokens"]
    assert len(tokens) == 1
    item = tokens[0]
    assert set(item.keys()) == LISTING_ITEM_KEYS
    assert item["id"] == minted["id"]
    assert item["label"] == "phone-1"
    assert item["last_used_at"] is not None
    assert token not in r.text

    # The store keeps only the hash. WAL mode may park the newest page in the
    # -wal sidecar, so scan both files.
    db_bytes = (tmp_data_dir / "lock_feed_tokens.db").read_bytes()
    wal = tmp_data_dir / "lock_feed_tokens.db-wal"
    if wal.exists():
        db_bytes += wal.read_bytes()
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    assert digest.encode() in db_bytes
    assert token.encode() not in db_bytes


@pytest.mark.asyncio
async def test_token_valid_only_on_the_feed_route(feed_app):
    """Card (b): 200 on GET /api/cluster/lock-feed, refused everywhere else."""
    minted = await _mint(feed_app)
    headers = {"Authorization": f"Bearer {minted['token']}"}
    async with _bare(feed_app._app) as c:
        r = await c.get(FEED_PATH, headers=headers)
        assert r.status_code == 200, r.text

        for path in ("/api/agents", "/api/chat/unread", "/api/decisions"):
            r = await c.get(path, headers=headers)
            assert r.status_code in (401, 403), (path, r.status_code, r.text)

        # A garbage lock_feed-shaped token fails closed.
        r = await c.get(FEED_PATH, headers={"Authorization": "Bearer lft_nope"})
        assert r.status_code == 401, r.text


@pytest.mark.asyncio
async def test_revocation_is_immediate(feed_app):
    """Card (c): after DELETE, the same token gets 401 at once."""
    minted = await _mint(feed_app)
    headers = {"Authorization": f"Bearer {minted['token']}"}
    async with _bare(feed_app._app) as c:
        r = await c.get(FEED_PATH, headers=headers)
        assert r.status_code == 200, r.text

        r = await feed_app.delete(f"{MINT_PATH}/{minted['id']}")
        assert r.status_code == 200, r.text

        r = await c.get(FEED_PATH, headers=headers)
        assert r.status_code == 401, r.text

        # The revoked token is gone from the listing too.
        r = await feed_app.get(MINT_PATH)
        assert r.status_code == 200
        assert r.json()["tokens"] == []


@pytest.mark.asyncio
async def test_feed_allowlist_exact_keys_and_no_leaks(feed_app):
    """Card (a): the response carries exactly the allowed fields. An agent
    record carrying a model, a framework and a DM preview leaks none of them."""
    app = feed_app._app
    uid = feed_app._uid

    dm_id = await _seed_dm(app, uid, name="Alpha", members=[uid, "user"],
                           owner_user_id=uid)
    alpha = await _seed_agent(app, uid, name="alpha", status="running",
                              channel_id=dm_id)
    await _seed_agent(app, uid, name="zeta", status="failed")

    # A message preview in the agent's DM.
    await app.state.chat_messages.send_message(
        channel_id=dm_id, author_id="someone", author_type="agent",
        content=SECRET_PREVIEW,
    )
    # A pending approval whose question must not surface.
    await app.state.decision_store.create(
        from_agent="release-agent", question=SECRET_APPROVAL,
        type="approve_deny", user_id=uid, priority="blocking",
    )
    # An unread notification for the owner.
    await app.state.notifications.add(
        title="T", message="M", user_id=uid, webhook=False,
    )

    minted = await _mint(feed_app)
    async with _bare(app) as c:
        r = await c.get(FEED_PATH,
                        headers={"Authorization": f"Bearer {minted['token']}"})
    assert r.status_code == 200, r.text
    body = r.json()

    assert set(body.keys()) == TOP_LEVEL_KEYS
    assert isinstance(body["node"], str) and body["node"]
    assert isinstance(body["generated_at"], float)
    assert body["generated_at"] > 0
    assert isinstance(body["approvals_pending"], int)
    assert isinstance(body["notifications_unread"], int)
    assert body["approvals_pending"] == 1
    assert body["notifications_unread"] >= 1

    agents = [a for a in body["agents"] if a["name"] in ("Alpha", "Zeta")]
    assert len(agents) == 2
    by_name = {a["name"]: a for a in agents}
    assert set(by_name) == {"Alpha", "Zeta"}
    for entry in agents:
        assert set(entry.keys()) == AGENT_KEYS

    alpha_entry = by_name["Alpha"]
    assert alpha_entry["id"] == alpha["id"]
    assert alpha_entry["emoji"] == ("Z" if alpha.get("emoji") else None)
    assert alpha_entry["status"] == "online"
    assert alpha_entry["unread"] == 1
    assert alpha_entry["node"] == body["node"]

    zeta_entry = by_name["Zeta"]
    assert zeta_entry["status"] == "offline"
    assert zeta_entry["unread"] == 0
    assert zeta_entry["avatar_url"] is None

    # Nothing outside the allowlist reaches the wire.
    for secret in (SECRET_MODEL, SECRET_FRAMEWORK, SECRET_PREVIEW,
                   SECRET_APPROVAL):
        assert secret not in r.text


@pytest.mark.asyncio
async def test_unread_counts_are_per_owner(feed_app):
    """Card item 3: unread is the token owner's view, counted not listed."""
    app = feed_app._app
    uid1 = feed_app._uid

    # Additional users go through the invite flow: setup_user only works
    # during onboarding (tests/test_agent_dm_owner.py pattern).
    def _member(username: str, password: str):
        auth = app.state.auth
        code = auth.add_user_invite(username, "admin")
        auth.complete_invite(username, code, username.title(), "", password)
        rec = auth.find_user(username)
        return rec["id"], auth.create_session(user_id=rec["id"], long_lived=True)

    uid2, token2 = _member("member2", "testpass2")
    uid3, token3 = _member("third", "testpass3")

    # One shared channel, members uid1 + uid2; the agent DM points at it.
    dm_id = await _seed_dm(app, uid1, name="Shared", members=[uid1, uid2],
                           owner_user_id=uid1)
    await _seed_agent(app, uid1, name="beta", status="running",
                      channel_id=dm_id)
    await app.state.chat_messages.send_message(
        channel_id=dm_id, author_id="someone", author_type="agent",
        content="hello",
    )

    minted1 = await _mint(feed_app, label="owner-1")

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test",
        cookies={"taos_session": token2}, event_hooks=csrf_event_hooks(),
    ) as c2:
        minted2 = (await c2.post(MINT_PATH, json={"label": "owner-2"})).json()

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test",
        cookies={"taos_session": token3}, event_hooks=csrf_event_hooks(),
    ) as c3:
        minted3 = (await c3.post(MINT_PATH, json={"label": "owner-3"})).json()

    async with _bare(app) as c:
        r1 = await c.get(FEED_PATH, headers={"Authorization": f"Bearer {minted1['token']}"})
        r2 = await c.get(FEED_PATH, headers={"Authorization": f"Bearer {minted2['token']}"})
        r3 = await c.get(FEED_PATH, headers={"Authorization": f"Bearer {minted3['token']}"})

    a1 = next(a for a in r1.json()["agents"] if a["name"] == "Beta")
    a2 = next(a for a in r2.json()["agents"] if a["name"] == "Beta")
    a3 = next(a for a in r3.json()["agents"] if a["name"] == "Beta")
    assert a1["unread"] == 1
    assert a2["unread"] == 1  # member of the channel
    assert a3["unread"] == 0  # not entitled: sees the count zero, never content


@pytest.mark.asyncio
async def test_feed_refuses_anonymous_and_session_callers(feed_app):
    """The route authenticates with a lock_feed token only: an anonymous call
    and a plain session call both get 401 (fail closed)."""
    app = feed_app._app
    async with _bare(app) as anon:
        r = await anon.get(FEED_PATH)
        assert r.status_code == 401, r.text

    r = await feed_app.get(FEED_PATH)
    assert r.status_code == 401, r.text