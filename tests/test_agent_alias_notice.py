"""The alias notice reaches only the owner and the agent, with the true
previous values, over an authenticated read path (tsk-mqkv4c).

Three guarantees, each tested red-first:

1. Owner-only delivery. A handle change emits the event to the agent's inbox
   AND the owner's stream channel (user:<id>), never to the broadcast channel.
   A record without an owner: agent inbox only, still no broadcast. The
   ``user:`` target is a stream channel: it must not write an extra inbox row.
2. Previous values under the write lock. Two overlapping patches each carry
   the TRUE previous handle of the committed transition (no stale read), and a
   repeated handle emits nothing.
3. An authenticated read path. GET /api/agents/{id}/messages is readable by
   the agent itself: a bound local token for its own canonical id, and a
   registry JWT whose sub equals the path id (active row, rotation cutoff).
   Any other id is refused; unsigned is refused; POST is unchanged.
"""

import json

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from taos_test_csrf import csrf_event_hooks


@pytest_asyncio.fixture
async def client(app, tmp_data_dir):
    """Admin client with registry + messages + event sinks initialised."""
    from tinyagentos.events import EventBus, SystemEventStore

    registry_store = app.state.agent_registry
    if registry_store._db is None:
        await registry_store.init()

    msg_store = app.state.agent_messages
    if msg_store._db is not None:
        await msg_store.close()
    await msg_store.init()

    app.state.event_bus = EventBus()
    system_events = SystemEventStore(tmp_data_dir / "system-events.db")
    await system_events.init()
    app.state.system_events = system_events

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
        c._admin_uid = uid
        yield c

    await registry_store.close()
    await msg_store.close()
    await system_events.close()


async def _register(client, handle, display_name="Test Agent", **extra):
    reg = await client.post(
        "/api/agents/registry/register",
        json={"framework": "openclaw", "display_name": display_name,
              "handle": handle, **extra},
    )
    assert reg.status_code == 200, reg.text
    return reg.json()


# ---------------------------------------------------------------------------
# Item 1: owner-only delivery, never broadcast
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_handle_change_one_inbox_row_one_owner_publish_zero_broadcast(client, app):
    """A handle change: one agent inbox row, one owner-channel publish, and
    the event never reaches the broadcast channel."""
    rec = await _register(client, "@old")
    cid = rec["canonical_id"]
    user_id = rec.get("user_id") or client._admin_uid

    # Subscribe to the agent channel, the owner channel and the broadcast
    # channel BEFORE the change so every publish is observed.
    bus = app.state.event_bus
    agent_q = await bus.subscribe(cid)
    owner_q = await bus.subscribe(f"user:{user_id}")
    broadcast_q = await bus.subscribe("broadcast")

    patch = await client.patch(f"/api/agents/registry/{cid}", json={"handle": "@new"})
    assert patch.status_code == 200, patch.text

    # Exactly one inbox row for the agent.
    msg_store = app.state.agent_messages
    messages = await msg_store.get_messages(cid, limit=10)
    alias_rows = [m for m in messages
                  if m["to"] == cid and "agent.alias.changed" in m["message"]]
    assert len(alias_rows) == 1, f"expected exactly one inbox row, got {len(alias_rows)}"

    # The user:<id> target must NOT write an extra inbox row (it is a stream
    # channel). No row addressed to the owner string may exist.
    owner_rows = [m for m in messages if m["to"] == f"user:{user_id}"]
    assert owner_rows == [], f"user: target wrote an inbox row: {owner_rows}"

    # One publish on the agent channel, one on the owner channel.
    assert agent_q.qsize() == 1, f"agent channel got {agent_q.qsize()} events"
    assert owner_q.qsize() == 1, f"owner channel got {owner_q.qsize()} events"

    # Zero broadcast publishes.
    assert broadcast_q.qsize() == 0, (
        f"broadcast channel received {broadcast_q.qsize()} events (must be 0)"
    )


@pytest.mark.asyncio
async def test_handle_change_no_owner_agent_inbox_only_no_broadcast(client, app):
    """A record with no owner: the notice lands in the agent inbox and is
    NOT broadcast (agent inbox only, still no broadcast)."""
    # Over the route a record always gets the signed-in person as its owner.
    registry = app.state.agent_registry
    rec = await registry.register(
        framework="openclaw", display_name="Test Agent", handle="@old", user_id="",
    )
    cid = rec["canonical_id"]
    assert not (await registry.get(cid)).get("user_id")

    bus = app.state.event_bus
    agent_q = await bus.subscribe(cid)
    broadcast_q = await bus.subscribe("broadcast")

    patch = await client.patch(f"/api/agents/registry/{cid}", json={"handle": "@new"})
    assert patch.status_code == 200, patch.text

    msg_store = app.state.agent_messages
    messages = await msg_store.get_messages(cid, limit=10)
    alias_rows = [m for m in messages
                  if m["to"] == cid and "agent.alias.changed" in m["message"]]
    assert len(alias_rows) == 1, f"expected the inbox row, got {messages}"
    assert agent_q.qsize() == 1
    assert broadcast_q.qsize() == 0, (
        f"broadcast channel received {broadcast_q.qsize()} events (must be 0)"
    )


@pytest.mark.asyncio
async def test_old_user_target_emitters_write_no_inbox_rows(app, tmp_data_dir):
    """The bus change is general: an event targeting user:<id> publishes to
    that user's channel and writes NO inbox row (the old user:<id> emitters
    keep their behaviour, minus a stray inbox row)."""
    from tinyagentos.events import EventBus, SystemEvent, SystemEventStore

    bus = EventBus()
    trace = SystemEventStore(tmp_data_dir / "se2.db")
    await trace.init()

    sent = []

    class FakeAgentMessages:
        async def send(self, **kw):
            sent.append(kw)

    class FakeNotifications:
        async def add(self, *a, **kw):
            pass

    user_q = await bus.subscribe("user:u-42")
    broadcast_q = await bus.subscribe("broadcast")

    await bus.emit(
        SystemEvent(kind="x.changed", source="test", targets=["user:u-42"],
                    payload={"a": 1}),
        notifications=FakeNotifications(),
        agent_messages=FakeAgentMessages(),
        trace_store=trace,
    )
    assert sent == [], f"user: target wrote an inbox row: {sent}"
    assert user_q.qsize() == 1
    assert broadcast_q.qsize() == 0
    await trace.close()


# ---------------------------------------------------------------------------
# Item 2: previous values under the write lock
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_route_uses_true_previous_under_lock_not_stale_read(client, app, monkeypatch):
    """The stale-read race, made deterministic.

    Patch 1 commits @old->@new (DB now @new). Patch 2 reverts to @old, but
    its handler's pre-lock read is STALE and still shows @old (as if it read
    before patch 1 committed). The route must use the TRUE previous handle
    (@new, read under the write lock), so the committed transition @new->@old
    still fires one event. On the old code the route took @old from the stale
    read, saw @old==@old, and emitted nothing.
    """
    from tinyagentos.routes import agent_registry as ar_mod

    rec = await _register(client, "@old")
    cid = rec["canonical_id"]
    msg_store = app.state.agent_messages

    # Commit @old -> @new for real (unpatched).
    p1 = await client.patch(f"/api/agents/registry/{cid}", json={"handle": "@new"})
    assert p1.status_code == 200, p1.text

    # A store wrapper whose direct get() is STALE (shows @old) but whose
    # update()/update_with_previous() delegate to the real store (fresh, under
    # the write lock). This is exactly the race: the handler's pre-lock read
    # predates the committed @new.
    real_store = app.state.agent_registry

    class _StaleReadStore:
        async def get(self, canonical_id):
            row = await real_store.get(canonical_id)
            if row is not None:
                row = dict(row)
                row["handle"] = "@old"  # stale view: patch 1 not seen
            return row

        def __getattr__(self, name):
            return getattr(real_store, name)

    monkeypatch.setattr(ar_mod, "_get_store", lambda request: _StaleReadStore())

    # Patch 2 reverts to @old, decided from the stale read.
    p2 = await client.patch(f"/api/agents/registry/{cid}", json={"handle": "@old"})
    assert p2.status_code == 200, p2.text

    messages = await msg_store.get_messages(cid, limit=20)
    events = [json.loads(m["message"]) for m in messages
              if m["to"] == cid and "agent.alias.changed" in m["message"]]
    pairs = [(e["payload"]["old_handle"], e["payload"]["new_handle"])
             for e in events]
    # The committed @new->@old transition must fire with the TRUE previous.
    assert ("@new", "@old") in pairs, (
        f"true-previous event @new->@old missing; got {pairs} "
        "(stale read leaked into the notification)"
    )
    assert all(old != new for old, new in pairs), f"stale self-pair: {pairs}"


@pytest.mark.asyncio
async def test_repeated_handle_emits_nothing(client, app):
    """Patch with the handle it already has: no event (control)."""
    rec = await _register(client, "@same")
    cid = rec["canonical_id"]
    msg_store = app.state.agent_messages

    patch = await client.patch(f"/api/agents/registry/{cid}", json={"handle": "@same"})
    assert patch.status_code == 200, patch.text

    messages = await msg_store.get_messages(cid, limit=10)
    events = [m for m in messages
              if m["to"] == cid and "agent.alias.changed" in m["message"]]
    assert events == [], f"repeated handle emitted {len(events)} events"


# ---------------------------------------------------------------------------
# Item 3: authenticated read path over HTTP with real credentials
# ---------------------------------------------------------------------------

def _mint_registry_token(cid, priv, user_id="u", framework="openclaw"):
    from tinyagentos.agent_registry_store import mint_registry_token

    return mint_registry_token(cid, priv, user_id=user_id, framework=framework)


def _bound_local_token(app, agent_name):
    """A per-agent bound local token (via local_token + agent_name)."""
    return app.state.auth.mint_agent_local_token(agent_name=agent_name)


@pytest.mark.asyncio
async def test_registry_jwt_reads_own_canonical_inbox(client, app):
    """A registry JWT whose sub equals the path id reads its own inbox (200),
    with the notice in it."""
    rec = await _register(client, "@old")
    cid = rec["canonical_id"]
    priv = app.state.agent_registry_keypair[0]

    # Put a notice in the agent's inbox.
    await client.patch(f"/api/agents/registry/{cid}", json={"handle": "@new"})

    token = _mint_registry_token(cid, priv)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as bare:
        resp = await bare.get(
            f"/api/agents/{cid}/messages",
            headers={"Authorization": f"Bearer {token}"},
        )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    texts = json.dumps(body)
    assert "agent.alias.changed" in texts, f"notice not in inbox read: {body}"


@pytest.mark.asyncio
async def test_registry_jwt_other_agent_id_is_refused(client, app):
    """A registry JWT asking for ANOTHER agent's inbox is refused (403 or the
    same answer an unknown id gets)."""
    rec_a = await _register(client, "@alpha")
    rec_b = await _register(client, "@beta")
    priv = app.state.agent_registry_keypair[0]

    token = _mint_registry_token(rec_a["canonical_id"], priv)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as bare:
        resp = await bare.get(
            f"/api/agents/{rec_b['canonical_id']}/messages",
            headers={"Authorization": f"Bearer {token}"},
        )
    assert resp.status_code in (401, 403, 404), resp.text


@pytest.mark.asyncio
async def test_a_handle_taken_over_does_not_open_the_old_mail(client, app):
    """Messages stay stored under the text they were sent to, so the present
    holder of a handle must not read what its former holder was sent."""
    former = await _register(client, "@post")
    await app.state.agent_messages.send(
        from_agent="someone", to_agent="@post", message="for the former holder")
    await client.patch(
        f"/api/agents/registry/{former['canonical_id']}", json={"handle": "@moved"})
    now = await _register(client, "@post", display_name="Newcomer")
    token = _mint_registry_token(now["canonical_id"], app.state.agent_registry_keypair[0])
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as bare:
        resp = await bare.get(
            "/api/agents/@post/messages", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 403, resp.text
    assert "former holder" not in resp.text


@pytest.mark.asyncio
async def test_bound_local_token_reads_own_canonical_inbox(client, app):
    """A bound local agent token reads its OWN canonical-id inbox (200)."""
    rec = await _register(client, "@old")
    cid = rec["canonical_id"]
    await client.patch(f"/api/agents/registry/{cid}", json={"handle": "@new"})

    # The bound token names the agent; the read path resolves it to the
    # canonical id from the registry/token, never from the request.
    token = _bound_local_token(app, cid)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as bare:
        resp = await bare.get(
            f"/api/agents/{cid}/messages",
            headers={"Authorization": f"Bearer {token}"},
        )
    assert resp.status_code == 200, resp.text


@pytest.mark.asyncio
async def test_unsigned_read_is_refused(client, app):
    """No credential at all: refused (the session gate stands)."""
    rec = await _register(client, "@old")
    cid = rec["canonical_id"]
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as bare:
        resp = await bare.get(f"/api/agents/{cid}/messages")
    assert resp.status_code in (401, 403), resp.text


@pytest.mark.asyncio
async def test_revoked_agent_read_is_refused(client, app):
    """A revoked agent's registry JWT is refused (row not active)."""
    rec = await _register(client, "@old")
    cid = rec["canonical_id"]
    priv = app.state.agent_registry_keypair[0]

    revoke = await client.delete(f"/api/agents/registry/{cid}")
    assert revoke.status_code == 200, revoke.text

    token = _mint_registry_token(cid, priv)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as bare:
        resp = await bare.get(
            f"/api/agents/{cid}/messages",
            headers={"Authorization": f"Bearer {token}"},
        )
    assert resp.status_code in (401, 403, 404), resp.text


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["suspended", "revoked"])
@pytest.mark.parametrize("path", ["name", "canonical"])
async def test_a_bound_token_of_a_withdrawn_agent_reads_nothing(client, app, status, path):
    """The local token stays bound when the agent is suspended or revoked."""
    cid = (await _register(client, "@helper"))["canonical_id"]
    app.state.config.agents.append(
        {"name": "helper", "host": "", "registry_canonical_id": cid})
    await app.state.agent_messages.send(
        from_agent="someone", to_agent="helper", message="for the helper")
    token = _bound_local_token(app, "helper")
    url = f"/api/agents/{'helper' if path == 'name' else cid}/messages"
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    ) as bare:
        before = await bare.get(url)
        assert before.status_code == 200, before.text
        await app.state.agent_registry.set_status(cid, status)
        after = await bare.get(url)
        assert after.status_code == 403 and "for the helper" not in after.text
        if status == "suspended":
            await app.state.agent_registry.set_status(cid, "active")
            assert (await bare.get(url)).status_code == 200


@pytest.mark.asyncio
async def test_post_stays_as_it_is(client, app):
    """POST /api/agents/{name}/messages is unchanged: an admin may still post."""
    rec = await _register(client, "@old")
    cid = rec["canonical_id"]
    post = await client.post(
        f"/api/agents/{cid}/messages",
        json={"from_agent": "admin", "message": "hello"},
    )
    assert post.status_code == 200, post.text


def test_a_row_that_is_gone_stays_none_after_an_update():
    """The patch route answers 404 on None; an empty record would pass as found."""
    from tinyagentos.agent_registry_update import updated_with_previous

    assert updated_with_previous(None, {"handle": "@old"}) is None
    kept = updated_with_previous({"handle": "@new"}, {"handle": "@old"})
    assert (kept, kept.previous_handle) == ({"handle": "@new"}, "@old")
