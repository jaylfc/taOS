"""Decisions in two places (TA09): repeat-safe create, decider from the asker's
registration, mirrored answers recorded as the owner's "reported by" the asker,
repeat-safe mirror, later answers kept as notes, notification archived by
Decision reference, and the bus post-back through the authenticated path.

Owner ruling D75: the first answer wins; a differing later answer is kept as a
note and the lead asks once more.
"""
import aiosqlite
import pytest
from httpx import ASGITransport, AsyncClient

from tinyagentos.agent_registry_store import mint_registry_token
from tinyagentos.controller_service_identity import controller_token_path
from tinyagentos.decisions.decision_store import DecisionStore
from tinyagentos.events.bus import EventBus


async def _mint_agent(app, scopes=("decisions_write",), handle="@taOS-dev", owner=""):
    registry = app.state.agent_registry
    grants = app.state.agent_grants
    for store in (registry, grants):
        if store._db is None:
            await store.init()
    priv, _pub = app.state.agent_registry_keypair
    rec = await registry.register(
        framework="claude-code", display_name="taOS dev", allow_reserved=True,
        origin="internal", handle=handle, user_id=owner,
    )
    cid = rec["canonical_id"]
    if rec.get("status") != "active":
        await registry.set_status(cid, "active")
    for scope in scopes:
        await grants.add_grant(cid, scope, project_id=None)
    token = mint_registry_token(cid, priv, user_id=owner, framework="claude-code", project_id=None)
    return cid, token


def _agent_client(app, token):
    return AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    )


def _body(**over):
    b = {"from_agent": "x", "question": "Ship it?", "type": "single_select",
         "options": [{"label": "Yes", "value": "yes"}, {"label": "No", "value": "no"}]}
    b.update(over)
    return b


def _member(app, name="bob"):
    auth = app.state.auth
    code = auth.add_user_invite(name, "admin")
    return auth.complete_invite(name, code, "Bob", "", "passw0rd-long")["id"]


def _is_ref(n, decision_id):
    return n["source"] == "decisions" and (n.get("data") or {}).get("decision_id") == decision_id


async def _active_notifs(app, decision_id):
    rows = await app.state.notifications.list(limit=100)
    return [n for n in rows if _is_ref(n, decision_id)]


async def _archived_notifs(app, decision_id):
    rows = await app.state.notifications.list_archived(limit=100)
    return [n for n in rows if _is_ref(n, decision_id)]


async def _asked(app, token, **over):
    async with _agent_client(app, token) as ac:
        r = await ac.post("/api/decisions", json=_body(**over))
    assert r.status_code == 200, r.text
    return r.json()


# -- repeat-safe create ------------------------------------------------------

@pytest.mark.asyncio
async def test_create_with_same_key_returns_same_decision(client):
    app = client._transport.app
    _cid, token = await _mint_agent(app)
    async with _agent_client(app, token) as ac:
        a = await ac.post("/api/decisions", json=_body(idempotency_key="k-1"))
        b = await ac.post("/api/decisions", json=_body(idempotency_key="k-1"))
        c = await ac.post("/api/decisions", json=_body(idempotency_key="k-2"))
    assert a.status_code == b.status_code == c.status_code == 200
    assert a.json()["id"] == b.json()["id"]
    assert c.json()["id"] != a.json()["id"]
    pending = await app.state.decision_store.list(status="pending")
    assert len(pending) == 2
    # One notification for the repeated create, not two.
    assert len(await _active_notifs(app, a.json()["id"])) == 1


@pytest.mark.asyncio
async def test_create_key_does_not_read_another_agents_decision(client):
    app = client._transport.app
    _c1, t1 = await _mint_agent(app, handle="@one")
    _c2, t2 = await _mint_agent(app, handle="@two")
    async with _agent_client(app, t1) as a1, _agent_client(app, t2) as a2:
        first = await a1.post("/api/decisions", json=_body(idempotency_key="shared", question="mine"))
        second = await a2.post("/api/decisions", json=_body(idempotency_key="shared", question="theirs"))
    assert first.json()["id"] != second.json()["id"]
    assert second.json()["question"] == "theirs"


@pytest.mark.asyncio
async def test_idempotency_key_column_added_to_existing_db(tmp_path):
    """Existing-DB upgrade: a decisions table from before the key column gains it
    on init, old rows are untouched, and the key works on the upgraded table."""
    db_path = tmp_path / "legacy.db"
    async with aiosqlite.connect(db_path) as db:
        await db.execute(
            """CREATE TABLE decisions (
                id TEXT PRIMARY KEY, from_agent TEXT NOT NULL, project_id TEXT,
                user_id TEXT NOT NULL DEFAULT '', question TEXT NOT NULL,
                type TEXT NOT NULL, options TEXT NOT NULL DEFAULT '[]',
                context TEXT NOT NULL DEFAULT '', priority TEXT NOT NULL DEFAULT 'normal',
                status TEXT NOT NULL DEFAULT 'pending', answer TEXT,
                created_at REAL NOT NULL, answered_at REAL, deadline REAL,
                checkpoint_ref TEXT, parent_decision_id TEXT, timeline_id TEXT,
                metadata TEXT NOT NULL DEFAULT '{}', withdraw_reason TEXT,
                withdrawn_at REAL, withdrawn_by TEXT)"""
        )
        await db.execute(
            "INSERT INTO decisions (id, from_agent, user_id, question, type, created_at) "
            "VALUES ('dec-old', '@a', 'u1', 'old q', 'approve_deny', 1.0)"
        )
        await db.commit()
    s = DecisionStore(db_path)
    await s.init()
    try:
        cols = {r[1] for r in await (await s._db.execute("PRAGMA table_info(decisions)")).fetchall()}
        assert "idempotency_key" in cols
        assert (await s.get("dec-old"))["question"] == "old q"
        d1 = await s.create("@a", "q", "approve_deny", user_id="u1", idempotency_key="k")
        d2 = await s.create("@a", "q", "approve_deny", user_id="u1", idempotency_key="k")
        assert d1["id"] == d2["id"]
    finally:
        await s.close()
    # Reopening the upgraded database is a no-op.
    s2 = DecisionStore(db_path)
    await s2.init()
    await s2.close()


# -- decider from the asker's registration -----------------------------------

@pytest.mark.asyncio
async def test_decider_is_the_askers_registered_owner(client):
    app = client._transport.app
    bob = _member(app)
    _cid, token = await _mint_agent(app, owner=bob)
    d = await _asked(app, token)
    assert d["user_id"] == bob
    notifs = await _active_notifs(app, d["id"])
    assert [n["user_id"] for n in notifs] == [bob]


# -- mirror provenance, repeat-safe mirror, later answer as note -------------

@pytest.mark.asyncio
async def test_mirror_records_owner_as_answerer_reported_by_agent(client):
    app = client._transport.app
    bob = _member(app)
    cid, token = await _mint_agent(app, owner=bob)
    d = await _asked(app, token)
    async with _agent_client(app, token) as ac:
        r = await ac.post(f"/api/decisions/{d['id']}/answer/agent", json={"value": "yes"})
    assert r.status_code == 200, r.text
    ans = r.json()["answer"]
    assert ans["answered_by"] == bob
    assert ans["reported_by"] == cid
    assert ans["source"] == "mirrored_from_chat"


@pytest.mark.asyncio
async def test_repeat_mirror_returns_stored_answer(client):
    app = client._transport.app
    _cid, token = await _mint_agent(app)
    d = await _asked(app, token)
    async with _agent_client(app, token) as ac:
        first = await ac.post(f"/api/decisions/{d['id']}/answer/agent", json={"value": "yes"})
        again = await ac.post(f"/api/decisions/{d['id']}/answer/agent", json={"value": "yes"})
    assert first.status_code == 200
    assert again.status_code == 200, again.text
    assert again.json()["answer"] == first.json()["answer"]
    assert again.json()["notes"] == []


@pytest.mark.asyncio
async def test_second_answer_kept_as_note(client):
    app = client._transport.app
    _cid, token = await _mint_agent(app)
    d = await _asked(app, token)
    async with _agent_client(app, token) as ac:
        await ac.post(f"/api/decisions/{d['id']}/answer/agent", json={"value": "yes"})
        # Differing later mirror: conflict, stored answer returned, text kept as a note.
        conflict = await ac.post(f"/api/decisions/{d['id']}/answer/agent", json={"value": "no"})
    assert conflict.status_code == 409
    assert conflict.json()["decision"]["answer"]["value"] == "yes"
    # Differing later answer in the app: first still wins, text kept as a note.
    late = await client.post(f"/api/decisions/{d['id']}/answer", json={"value": "no"})
    assert late.status_code == 409
    got = await app.state.decision_store.get(d["id"])
    assert got["answer"]["value"] == "yes"
    assert len(got["notes"]) == 2
    texts = " ".join(n["text"] for n in got["notes"])
    assert "No" in texts and "in_app" in texts and "mirrored_from_chat" in texts


# -- notification closed by Decision reference --------------------------------

@pytest.mark.asyncio
async def test_answer_archives_notification(client):
    app = client._transport.app
    _cid, token = await _mint_agent(app)
    d = await _asked(app, token)
    assert len(await _active_notifs(app, d["id"])) == 1

    if getattr(app.state, "event_bus", None) is None:
        app.state.event_bus = EventBus()
    q = await app.state.event_bus.subscribe(f"user:{d['user_id']}")
    r = await client.post(f"/api/decisions/{d['id']}/answer", json={"value": "yes"})
    assert r.status_code == 200, r.text

    assert await _active_notifs(app, d["id"]) == []
    assert len(await _archived_notifs(app, d["id"])) == 1
    kinds = []
    while not q.empty():
        kinds.append(q.get_nowait().kind)
    assert "notification.archived" in kinds


@pytest.mark.asyncio
async def test_withdraw_archives_notification(client):
    app = client._transport.app
    _cid, token = await _mint_agent(app)
    d = await _asked(app, token)
    async with _agent_client(app, token) as ac:
        r = await ac.post(f"/api/decisions/{d['id']}/withdraw", json={"reason": "moot"})
    assert r.status_code == 200, r.text
    assert await _active_notifs(app, d["id"]) == []
    assert len(await _archived_notifs(app, d["id"])) == 1


@pytest.mark.asyncio
async def test_mirror_archives_notification(client):
    app = client._transport.app
    _cid, token = await _mint_agent(app)
    d = await _asked(app, token)
    async with _agent_client(app, token) as ac:
        r = await ac.post(f"/api/decisions/{d['id']}/answer/agent", json={"value": "yes"})
    assert r.status_code == 200, r.text
    assert await _active_notifs(app, d["id"]) == []


# -- bus post-back by registered handle, authenticated -----------------------

class _FakeBus:
    calls: list = []

    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def post(self, url, json=None, headers=None, **k):
        _FakeBus.calls.append({"url": url, "json": json, "headers": headers or {}})

        class _R:
            status_code = 200

            def raise_for_status(self):
                pass

            def json(self):
                return {"ok": True}

        return _R()


async def _write_controller_token(app):
    registry = app.state.agent_registry
    priv, _pub = app.state.agent_registry_keypair
    rec = await registry.register(
        framework="taos", display_name="controller", allow_reserved=True,
        origin="internal", handle="@taos-controller", allow_service_handle=True,
    )
    tok = mint_registry_token(rec["canonical_id"], priv, principal_type="service")
    p = controller_token_path(app.state.data_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(tok)
    return rec["canonical_id"], tok


@pytest.mark.asyncio
async def test_registry_asker_gets_bus_answer(client, monkeypatch):
    app = client._transport.app
    _cid, token = await _mint_agent(app, handle="@taOS-dev")
    ctl_cid, ctl_tok = await _write_controller_token(app)
    d = await _asked(app, token)
    _FakeBus.calls = []
    monkeypatch.setattr("tinyagentos.routes.decisions.httpx.AsyncClient", _FakeBus)
    r = await client.post(f"/api/decisions/{d['id']}/answer", json={"value": "yes"})
    assert r.status_code == 200, r.text
    sends = [c for c in _FakeBus.calls if c["url"].endswith("/a2a/send")]
    assert len(sends) == 1
    sent = sends[0]
    assert sent["json"]["body"].startswith("@taOS-dev ")
    assert d["id"] in sent["json"]["body"]
    assert sent["json"]["from"] == ctl_cid
    assert sent["headers"].get("Authorization") == f"Bearer {ctl_tok}"


@pytest.mark.asyncio
async def test_no_unauthenticated_bus_post_without_controller_token(client, monkeypatch):
    app = client._transport.app
    _cid, token = await _mint_agent(app, handle="@taOS-dev")
    d = await _asked(app, token)
    _FakeBus.calls = []
    monkeypatch.setattr("tinyagentos.routes.decisions.httpx.AsyncClient", _FakeBus)
    r = await client.post(f"/api/decisions/{d['id']}/answer", json={"value": "yes"})
    assert r.status_code == 200
    assert [c for c in _FakeBus.calls if c["url"].endswith("/a2a/send")] == []


@pytest.mark.skip(reason="TODO(T09): needs the bus to enforce senders (a2a_auth_enforce); "
                         "then assert an unauthenticated post is refused and the controller's "
                         "authenticated post-back is accepted")
@pytest.mark.asyncio
async def test_bus_enforced_accepts_controller_post_back():
    raise AssertionError("depends on T09")


# -- ownerless and orphaned askers fail closed --------------------------------

@pytest.mark.asyncio
async def test_agent_whose_owner_was_deleted_fails_closed(client):
    app = client._transport.app
    bob = _member(app)
    _cid, token = await _mint_agent(app, owner=bob)
    app.state.auth.delete_user("bob", "admin")
    async with _agent_client(app, token) as ac:
        r = await ac.post("/api/decisions", json=_body())
    assert r.status_code == 409, r.text
    assert await app.state.decision_store.list() == []


@pytest.mark.asyncio
async def test_ownerless_agent_with_several_people_fails_closed(client):
    app = client._transport.app
    _member(app)
    _cid, token = await _mint_agent(app, owner="")
    async with _agent_client(app, token) as ac:
        r = await ac.post("/api/decisions", json=_body())
    assert r.status_code == 409, r.text


@pytest.mark.asyncio
async def test_ownerless_agent_with_one_person_goes_to_that_person(client):
    app = client._transport.app
    only = app.state.auth.find_user("admin")["id"]
    _cid, token = await _mint_agent(app, owner="")
    async with _agent_client(app, token) as ac:
        r = await ac.post("/api/decisions", json=_body())
    assert r.status_code == 200, r.text
    assert r.json()["user_id"] == only
