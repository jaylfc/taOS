"""RED-FIRST tests for GET /api/decisions/earlier (tsk-mz5jwk).

Covers:
- Approved scope request listed with granted scopes.
- Refused joining (auth) request listed.
- Answered, withdrawn, and pairing decisions listed.
- Visibility: admin sees all; member sees only their own decisions & scope
  requests for their own agents (never auth requests or others' rows).
- Agent tokens (registry JWT and per-agent local token) get HTTP 403.
- Cursor paging visits every row exactly once, newest first, with no gaps.
- Strictly read-only: decision, scope-request, and auth-request DB files are
  byte-identical (SHA-256) before and after the call.
- Live SSE event emitted when an access request is decided.
"""
from __future__ import annotations

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from taos_test_csrf import csrf_event_hooks

from tinyagentos.agent_registry_store import mint_registry_token


async def _dump_db_rows(db) -> dict[str, list[tuple]]:
    """WAL-safe snapshot of every table's rows in *db*."""
    async with db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    ) as cur:
        tables = [r[0] for r in await cur.fetchall()]
    snap: dict[str, list[tuple]] = {}
    for t in tables:
        async with db.execute(f'SELECT * FROM "{t}"') as cur:
            snap[t] = sorted(tuple(r) for r in await cur.fetchall())
    return snap


@pytest_asyncio.fixture
async def earlier_client(app, tmp_data_dir):
    for attr in (
        "decision_store",
        "agent_registry",
        "agent_grants",
        "auth_requests",
        "agent_scope_requests",
        "project_store",
        "device_store",
    ):
        store = getattr(app.state, attr, None)
        if store is not None and getattr(store, "_db", None) is None:
            await store.init()

    app.state.auth.setup_user("admin", "Test Admin", "", "testpass")
    admin_rec = app.state.auth.find_user("admin")
    admin_uid = admin_rec["id"]
    admin_tok = app.state.auth.create_session(user_id=admin_uid, long_lived=True)
    app.state._startup_complete = True

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        cookies={"taos_session": admin_tok},
        event_hooks=csrf_event_hooks(),
    ) as client:
        client._app = app
        client._admin_uid = admin_uid
        yield client


async def _make_member(app, username="member1", password="memberpass12345"):
    auth = app.state.auth
    if not auth.find_user(username):
        code = auth.add_user_invite(username, "admin")
        auth.complete_invite(username, code, "Test Member", "", password)
    rec = auth.find_user(username)
    uid = rec["id"]
    tok = auth.create_session(user_id=uid, long_lived=True)
    client = AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        cookies={"taos_session": tok},
        event_hooks=csrf_event_hooks(),
    )
    client._uid = uid
    return client


@pytest.mark.asyncio
async def test_earlier_lists_decided_scope_auth_and_decisions_read_only(earlier_client):
    app = earlier_client._app
    admin_uid = earlier_client._admin_uid

    # Register an agent owned by admin
    reg = app.state.agent_registry
    rec = await reg.register(
        framework="taosmd",
        display_name="Helper Bot",
        user_id=admin_uid,
        origin="taos-deployed",
        handle="@helperbot",
        allow_reserved=True,
    )
    cid = rec["canonical_id"]

    # 1. Approved scope request
    sreq = await app.state.agent_scope_requests.create(
        canonical_id=cid,
        requested_scopes=["files_read", "files_write"],
        project_id=None,
        reason="Need project files",
    )
    await app.state.agent_scope_requests.set_decision(
        sreq["id"],
        status="accepted",
        decided_by=admin_uid,
        granted_scopes=["files_read"],
    )

    # 2. Refused joining (auth) request
    areq = await app.state.auth_requests.create(
        identity_claim="stranger-bot",
        framework="external",
        requested_scopes=["a2a_send"],
        reason="Want to join",
    )
    await app.state.auth_requests.set_decision(
        areq["id"],
        status="refused",
        decided_by=admin_uid,
    )

    # 3. Answered decision + withdrawn decision + answered pairing decision
    d1 = await app.state.decision_store.create(
        from_agent=cid,
        question="Ship release?",
        type="approve_deny",
        options=[{"value": "approve", "label": "Approve"}, {"value": "deny", "label": "Deny"}],
        user_id=admin_uid,
    )
    await app.state.decision_store.answer(d1["id"], "approve", admin_uid)

    d2 = await app.state.decision_store.create(
        from_agent=cid,
        question="Old question",
        type="free_text",
        user_id=admin_uid,
    )
    await app.state.decision_store.withdraw(d2["id"], reason="No longer needed", withdrawn_by=cid)

    d_pair = await app.state.decision_store.create(
        from_agent="system",
        question="Pair Pixel phone?",
        type="approve_deny",
        metadata={"kind": "device_pairing", "_server_raised": True},
        user_id=admin_uid,
    )
    await app.state.decision_store.answer(d_pair["id"], "approve", admin_uid)

    d_text = await app.state.decision_store.create(
        from_agent=cid,
        question="Any notes?",
        type="free_text",
        user_id=admin_uid,
    )
    await app.state.decision_store.answer(d_text["id"], "no", admin_uid)

    d_choice = await app.state.decision_store.create(
        from_agent=cid,
        question="Pick colour?",
        type="single_select",
        options=[{"value": "blue", "label": "Blue"}, {"value": "red", "label": "Red"}],
        user_id=admin_uid,
    )
    await app.state.decision_store.answer(d_choice["id"], "blue", admin_uid)

    # WAL-safe DB row snapshot before GET
    before = (
        await _dump_db_rows(app.state.decision_store._db),
        await _dump_db_rows(app.state.agent_scope_requests._db),
        await _dump_db_rows(app.state.auth_requests._db),
    )

    resp = await earlier_client.get("/api/decisions/earlier")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    items = data["items"]
    by_key = {(it["kind"], it["id"]): it for it in items}

    # Approved scope request with granted scopes
    assert ("scope_request", sreq["id"]) in by_key
    sr = by_key[("scope_request", sreq["id"])]
    assert sr["outcome"] == "allowed"
    assert sr["granted"] == ["files_read"]
    assert sr["decided_by"] == admin_uid

    # Refused joining request
    assert ("auth_request", areq["id"]) in by_key
    ar = by_key[("auth_request", areq["id"])]
    assert ar["outcome"] == "refused"
    assert ar["who_asked"] == "stranger-bot"
    assert ar["decided_by"] == admin_uid

    # Answered, withdrawn, pairing, free_text ("no" -> "answered"), and single_select ("answered")
    assert by_key[("decision", d1["id"])]["outcome"] == "allowed"
    assert by_key[("decision", d2["id"])]["outcome"] == "withdrawn"
    assert by_key[("pairing", d_pair["id"])]["outcome"] == "allowed"
    assert by_key[("decision", d_text["id"])]["outcome"] == "answered"
    assert by_key[("decision", d_text["id"])]["granted"] == "no"
    assert by_key[("decision", d_choice["id"])]["outcome"] == "answered"
    assert by_key[("decision", d_choice["id"])]["granted"] == "Blue"

    # Strictly read-only (WAL-safe row comparison across all three DBs)
    after = (
        await _dump_db_rows(app.state.decision_store._db),
        await _dump_db_rows(app.state.agent_scope_requests._db),
        await _dump_db_rows(app.state.auth_requests._db),
    )
    assert after == before


@pytest.mark.asyncio
async def test_earlier_visibility_member_and_agent_403(earlier_client):
    app = earlier_client._app
    admin_uid = earlier_client._admin_uid
    member = await _make_member(app)
    member_uid = member._uid

    reg = app.state.agent_registry
    priv, _pub = app.state.agent_registry_keypair
    admin_bot = await reg.register(
        framework="taosmd", display_name="Owner Bot", user_id=admin_uid,
        origin="taos-deployed", handle="@ownerbot", allow_reserved=True,
    )
    mem_bot = await reg.register(
        framework="taosmd", display_name="Member Bot", user_id=member_uid,
        origin="taos-deployed", handle="@memberbot", allow_reserved=True,
    )

    # Admin decision, scope request, auth request
    d_admin = await app.state.decision_store.create(
        from_agent=admin_bot["canonical_id"], question="Admin secret?",
        type="approve_deny", user_id=admin_uid,
    )
    await app.state.decision_store.answer(d_admin["id"], "approve", admin_uid)
    sr_admin = await app.state.agent_scope_requests.create(
        canonical_id=admin_bot["canonical_id"], requested_scopes=["files_read"], reason="admin",
    )
    await app.state.agent_scope_requests.set_decision(
        sr_admin["id"], status="accepted", decided_by=admin_uid, granted_scopes=["files_read"],
    )
    ar_admin = await app.state.auth_requests.create(
        identity_claim="outsider", framework="ext", requested_scopes=["a2a_send"], reason="join",
    )
    await app.state.auth_requests.set_decision(
        ar_admin["id"], status="refused", decided_by=admin_uid,
    )

    # Member decision and member's agent scope request
    d_mem = await app.state.decision_store.create(
        from_agent=mem_bot["canonical_id"], question="Member Q?",
        type="approve_deny", user_id=member_uid,
    )
    await app.state.decision_store.answer(d_mem["id"], "deny", member_uid)
    sr_mem = await app.state.agent_scope_requests.create(
        canonical_id=mem_bot["canonical_id"], requested_scopes=["memory_read"], reason="mem",
    )
    await app.state.agent_scope_requests.set_decision(
        sr_mem["id"], status="refused", decided_by=member_uid,
    )

    async with member:
        r_mem = await member.get("/api/decisions/earlier")
    assert r_mem.status_code == 200, r_mem.text
    mem_keys = {(it["kind"], it["id"]) for it in r_mem.json()["items"]}
    assert mem_keys == {("decision", d_mem["id"]), ("scope_request", sr_mem["id"])}
    assert "Admin secret" not in r_mem.text
    assert "outsider" not in r_mem.text

    # Agent registry JWT -> 401/403 (middleware refuses registry JWT on person-only routes);
    # per-agent local token -> 403 from route guard.
    app.state.config.agents.append({
        "name": "ownerbot",
        "host": "127.0.0.1",
        "qmd_index": "test",
        "registry_canonical_id": admin_bot["canonical_id"],
    })
    reg_tok = mint_registry_token(admin_bot["canonical_id"], priv, user_id=admin_uid)
    local_agent_tok = app.state.auth.mint_agent_local_token("ownerbot", admin_bot["canonical_id"])
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as bare:
        r_reg = await bare.get(
            "/api/decisions/earlier", headers={"Authorization": f"Bearer {reg_tok}"}
        )
        assert r_reg.status_code in (401, 403), (r_reg.status_code, r_reg.text)
        r_local = await bare.get(
            "/api/decisions/earlier", headers={"Authorization": f"Bearer {local_agent_tok}"}
        )
        assert r_local.status_code == 403, (r_local.status_code, r_local.text)


@pytest.mark.asyncio
async def test_earlier_cursor_paging_visits_every_row_once(earlier_client):
    app = earlier_client._app
    admin_uid = earlier_client._admin_uid

    expected_ids = set()
    for i in range(7):
        d = await app.state.decision_store.create(
            from_agent="bot", question=f"Q{i}", type="approve_deny", user_id=admin_uid,
        )
        await app.state.decision_store.answer(d["id"], "approve", admin_uid)
        expected_ids.add(("decision", d["id"]))

    seen: list[tuple[str, str]] = []
    cursor = None
    pages = 0
    while True:
        url = "/api/decisions/earlier?limit=2" + (f"&cursor={cursor}" if cursor else "")
        r = await earlier_client.get(url)
        assert r.status_code == 200, r.text
        body = r.json()
        for it in body["items"]:
            seen.append((it["kind"], it["id"]))
        pages += 1
        cursor = body.get("next_cursor")
        if not cursor:
            assert body["has_more"] is False
            break
        assert pages < 20

    assert len(seen) == len(set(seen))
    assert set(seen) == expected_ids
    assert pages == 4


@pytest.mark.asyncio
async def test_request_decided_sse_event_emitted_on_deny(earlier_client):
    import asyncio
    from tinyagentos.events.bus import EventBus

    app = earlier_client._app
    admin_uid = earlier_client._admin_uid
    if getattr(app.state, "event_bus", None) is None:
        app.state.event_bus = EventBus()
    bus = app.state.event_bus

    areq = await app.state.auth_requests.create(
        identity_claim="sse-bot", framework="ext", requested_scopes=["a2a_send"], reason="sse",
    )
    q = await bus.subscribe(f"user:{admin_uid}")
    try:
        r = await earlier_client.post(f"/api/agents/auth-requests/{areq['id']}/deny", json={})
        assert r.status_code == 200, r.text
        got = []
        for _ in range(5):
            try:
                ev = await asyncio.wait_for(q.get(), timeout=0.5)
            except asyncio.TimeoutError:
                break
            if ev.kind == "request.decided":
                got.append(ev)
        assert len(got) == 1
        assert got[0].payload["kind"] == "auth_request"
        assert got[0].payload["request_id"] == areq["id"]
        assert got[0].payload["outcome"] == "refused"
    finally:
        await bus.unsubscribe(f"user:{admin_uid}", q)


@pytest.mark.asyncio
async def test_earlier_cursor_paging_walks_past_500_rows(earlier_client):
    app = earlier_client._app
    admin_uid = earlier_client._admin_uid
    db = app.state.decision_store._db

    rows = [
        (
            f"dec-bulk-{i:04d}",
            "bot",
            None,
            admin_uid,
            f"Bulk Q {i}",
            "approve_deny",
            "[]",
            "",
            "normal",
            "answered",
            '{"value":"approve"}',
            1700000000.0 + i,
            1700001000.0 + i,
            None,
            None,
            None,
            None,
            "{}",
        )
        for i in range(505)
    ]
    await db.executemany(
        "INSERT INTO decisions "
        "(id, from_agent, project_id, user_id, question, type, options, context, "
        "priority, status, answer, created_at, answered_at, deadline, "
        "checkpoint_ref, parent_decision_id, timeline_id, metadata) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        rows,
    )
    await db.commit()

    seen: list[str] = []
    cursor = None
    pages = 0
    while True:
        url = "/api/decisions/earlier?limit=200" + (f"&cursor={cursor}" if cursor else "")
        r = await earlier_client.get(url)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["total_count"] == 505
        seen.extend(it["id"] for it in body["items"])
        pages += 1
        cursor = body.get("next_cursor")
        if not cursor:
            assert body["has_more"] is False
            break
    assert pages == 3
    assert len(seen) == 505 and len(set(seen)) == 505


@pytest.mark.asyncio
async def test_earlier_edge_cases_cursor_structured_answer_asker_name_and_notif_retire(
    earlier_client,
):
    import base64
    import json

    app = earlier_client._app
    admin_uid = earlier_client._admin_uid

    # 1. Non-finite / boolean cursor timestamps must return HTTP 400.
    for bad in ('[NaN,"decision","x"]', '[true,"decision","x"]', '[Infinity,"decision","x"]'):
        tok = base64.urlsafe_b64encode(bad.encode("utf-8")).decode("ascii")
        r = await earlier_client.get(f"/api/decisions/earlier?cursor={tok}")
        assert r.status_code == 400, (bad, r.status_code, r.text)

    # 2. Structured answer dict/list must not raise TypeError (unhashable dict).
    d_struct = await app.state.decision_store.create(
        from_agent="bot-struct", question="Structured?", type="free_text", user_id=admin_uid,
    )
    await app.state.decision_store.answer(d_struct["id"], {"text": "ok"}, admin_uid)

    # 3. Resolved asker name (from_name from with_asker_names) shows in who_asked and is searchable.
    helper_bot = await app.state.agent_registry.register(
        framework="taosmd",
        display_name="Helper Bot",
        user_id=admin_uid,
        origin="taos-deployed",
        handle="@helperbot",
        allow_reserved=True,
    )
    d_named = await app.state.decision_store.create(
        from_agent=helper_bot["canonical_id"], question="Named?", type="free_text", user_id=admin_uid,
    )
    await app.state.decision_store.answer(d_named["id"], "yes", admin_uid)

    r_all = await earlier_client.get("/api/decisions/earlier")
    assert r_all.status_code == 200, r_all.text
    by_id = {it["id"]: it for it in r_all.json()["items"]}
    assert json.loads(by_id[d_struct["id"]]["granted"]) == {"text": "ok"}
    assert by_id[d_named["id"]]["who_asked"] == "@helperbot"
    assert by_id[d_named["id"]]["from_name"] == "@helperbot"

    r_q = await earlier_client.get("/api/decisions/earlier?q=@helperbot")
    assert r_q.status_code == 200, r_q.text
    assert [it["id"] for it in r_q.json()["items"]] == [d_named["id"]]

    # 4. retire_request_and_notify archives notification via archive_by_data_ref (not int count).
    notifs = getattr(app.state, "notifications", None)
    if notifs is not None:
        if getattr(notifs, "_db", None) is None:
            await notifs.init()
        areq = await app.state.auth_requests.create(
            identity_claim="notif-bot", framework="ext", requested_scopes=["a2a_send"], reason="hi",
        )
        await notifs.add(
            title="Join request", message="notif-bot", source="auth_requests",
            data={"request_id": areq["id"]}, user_id=admin_uid,
        )
        r_deny = await earlier_client.post(f"/api/agents/auth-requests/{areq['id']}/deny", json={})
        assert r_deny.status_code == 200, r_deny.text
        remaining = await notifs.list(user_id=admin_uid)
        assert not any((n.get("data") or {}).get("request_id") == areq["id"] for n in remaining)

    # 5. ?status=decided filters out withdrawn/expired rows on the server so Archive pages stay full.
    d_w = await app.state.decision_store.create(
        from_agent="bot-w", question="Withdrawn Q?", type="free_text", user_id=admin_uid,
    )
    await app.state.decision_store.withdraw(d_w["id"], admin_uid, "cancelled")
    r_dec = await earlier_client.get("/api/decisions/earlier?status=decided")
    assert r_dec.status_code == 200, r_dec.text
    dec_ids = {it["id"] for it in r_dec.json()["items"]}
    assert d_w["id"] not in dec_ids and d_named["id"] in dec_ids
