"""Additional server invariants for GET /api/decisions/earlier (tsk-mz5jwk).

Covers stored decision_notes loading (including with ?q=), required outcome
arguments on request-retire helpers (including sweeps and use-existing),
owner+decider SSE delivery with no stored notification, and plain-word scope
label search + parity with desktop/src/apps/decisions/EarlierDetail.tsx.
"""
from __future__ import annotations

import asyncio
from pathlib import Path
import re
import time

import pytest

pytest_plugins = ["test_decisions_earlier"]
from test_decisions_earlier import _make_member  # noqa: E402


@pytest.mark.asyncio
async def test_earlier_returns_stored_decision_notes_and_matches_plain_scope_labels(earlier_client):
    app = earlier_client._app
    admin_uid = earlier_client._admin_uid

    d = await app.state.decision_store.create(
        from_agent="bot-notes", question="Ship release?", type="free_text", user_id=admin_uid,
    )
    await app.state.decision_store.answer(d["id"], "yes", admin_uid)
    await app.state.decision_store.add_note(d["id"], author="jay", text="Verified on staging")

    bot = await app.state.agent_registry.register(
        framework="taosmd", display_name="Files Bot", user_id=admin_uid,
        origin="taos-deployed", handle="@filesbot", allow_reserved=True,
    )
    sr = await app.state.agent_scope_requests.create(
        canonical_id=bot["canonical_id"], requested_scopes=["files_read", "decisions_write"], reason="work",
    )
    await app.state.agent_scope_requests.set_decision(
        sr["id"], status="accepted", decided_by=admin_uid, granted_scopes=["files_read"],
    )

    # Without q: stored decision_notes are attached in one query
    r1 = await earlier_client.get("/api/decisions/earlier")
    assert r1.status_code == 200, r1.text
    by_id = {it["id"]: it for it in r1.json()["items"]}
    assert [n["text"] for n in by_id[d["id"]]["notes"]] == ["Verified on staging"]

    # With q: stored decision_notes are ALSO attached
    r2 = await earlier_client.get("/api/decisions/earlier?q=Ship%20release")
    assert r2.status_code == 200, r2.text
    assert [n["text"] for n in r2.json()["items"][0]["notes"]] == ["Verified on staging"]

    # Plain-word scope label search matches both granted ("Read files") and requested ("Ask you for decisions")
    r_plain = await earlier_client.get("/api/decisions/earlier?q=Read%20files")
    assert r_plain.status_code == 200, r_plain.text
    assert [it["id"] for it in r_plain.json()["items"]] == [sr["id"]]

    r_req = await earlier_client.get("/api/decisions/earlier?q=Ask%20you%20for%20decisions")
    assert r_req.status_code == 200, r_req.text
    assert [it["id"] for it in r_req.json()["items"]] == [sr["id"]]


@pytest.mark.asyncio
async def test_request_decided_sse_reaches_owner_without_notification_and_sweep_emits_expired(earlier_client):
    from types import SimpleNamespace
    from tinyagentos.agent_request_sweep import sweep_auth_requests, sweep_scope_requests
    from tinyagentos.decision_events import retire_request_and_notify
    from tinyagentos.events.bus import EventBus
    from tinyagentos.routes.agent_auth_requests import (
        _retire_request_notification,
        _retire_scope_request_notification,
    )

    app = earlier_client._app
    admin_uid = earlier_client._admin_uid
    if getattr(app.state, "event_bus", None) is None:
        app.state.event_bus = EventBus()
    bus = app.state.event_bus

    # outcome is required (no default) on all retire helpers
    fake_req = SimpleNamespace(app=app, state=SimpleNamespace(user_id=admin_uid))
    with pytest.raises(TypeError):
        await retire_request_and_notify(fake_req, source="auth_requests", kind="auth_request", request_id="x")  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        await _retire_request_notification(fake_req, "x")  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        await _retire_scope_request_notification(fake_req, "x")  # type: ignore[call-arg]

    # Scope request owned by member, decided by admin with NO notification row stored ->
    # BOTH owner (member) and admin receive request.decided.
    member = await _make_member(app)
    member_uid = member._uid
    mem_bot = await app.state.agent_registry.register(
        framework="taosmd", display_name="Owned Bot", user_id=member_uid,
        origin="taos-deployed", handle="@ownedbot", allow_reserved=True,
    )
    sr = await app.state.agent_scope_requests.create(
        canonical_id=mem_bot["canonical_id"], requested_scopes=["memory_read"], reason="owned",
    )
    q_mem = await bus.subscribe(f"user:{member_uid}")
    q_adm = await bus.subscribe(f"user:{admin_uid}")
    try:
        r_deny = await earlier_client.post(
            f"/api/agents/registry/{mem_bot['canonical_id']}/scope-requests/{sr['id']}/deny",
            json={},
        )
        assert r_deny.status_code == 200, r_deny.text
        ev_mem = await asyncio.wait_for(q_mem.get(), timeout=1.0)
        ev_adm = await asyncio.wait_for(q_adm.get(), timeout=1.0)
        assert ev_mem.kind == "request.decided" and ev_mem.payload["outcome"] == "refused"
        assert ev_adm.kind == "request.decided" and ev_adm.payload["outcome"] == "refused"

        # Expiry sweeps emit outcome="expired" (never "allowed").
        ar_old = await app.state.auth_requests.create(
            identity_claim="stale-join", framework="ext", requested_scopes=["a2a_send"], reason="old",
        )
        sr_old = await app.state.agent_scope_requests.create(
            canonical_id=mem_bot["canonical_id"], requested_scopes=["files_read"], reason="old",
        )
        past = "2020-01-01T00:00:00+00:00"
        await app.state.auth_requests._db.execute(
            "UPDATE auth_requests SET created_ts = ? WHERE id = ?", (past, ar_old["id"])
        )
        await app.state.auth_requests._db.commit()
        await app.state.agent_scope_requests._db.execute(
            "UPDATE agent_scope_requests SET created_ts = ? WHERE id = ?", (past, sr_old["id"])
        )
        await app.state.agent_scope_requests._db.commit()

        await sweep_auth_requests(fake_req)
        await sweep_scope_requests(fake_req)
        seen = []
        deadline = time.monotonic() + 1.0
        while len(seen) < 2 and time.monotonic() < deadline:
            ev = await asyncio.wait_for(q_adm.get(), timeout=0.5)
            if ev.kind == "request.decided":
                seen.append((ev.payload["kind"], ev.payload["request_id"], ev.payload["outcome"]))
        assert ("auth_request", ar_old["id"], "expired") in seen
        assert ("scope_request", sr_old["id"], "expired") in seen
    finally:
        await bus.unsubscribe(f"user:{member_uid}", q_mem)
        await bus.unsubscribe(f"user:{admin_uid}", q_adm)


@pytest.mark.asyncio
async def test_expiry_is_not_sent_to_whoever_opened_the_list(earlier_client):
    """The sweep runs inside anybody's GET: that person decided nothing and may not see the request."""
    from types import SimpleNamespace
    from tinyagentos.agent_request_sweep import sweep_auth_requests, sweep_scope_requests
    from tinyagentos.events.bus import EventBus

    app = earlier_client._app
    admin_uid = earlier_client._admin_uid
    if getattr(app.state, "event_bus", None) is None:
        app.state.event_bus = EventBus()
    bus = app.state.event_bus
    owner_uid = (await _make_member(app))._uid
    bot = await app.state.agent_registry.register(
        framework="taosmd", display_name="Owned Bot", user_id=owner_uid,
        origin="taos-deployed", handle="@expirybot", allow_reserved=True,
    )
    joining = await app.state.auth_requests.create(
        identity_claim="stale-join", framework="ext", requested_scopes=["a2a_send"], reason="old",
    )
    rights = await app.state.agent_scope_requests.create(
        canonical_id=bot["canonical_id"], requested_scopes=["files_read"], reason="old",
    )
    past = "2020-01-01T00:00:00+00:00"
    for store, table, rid in (
        (app.state.auth_requests, "auth_requests", joining["id"]),
        (app.state.agent_scope_requests, "agent_scope_requests", rights["id"]),
    ):
        await store._db.execute(f"UPDATE {table} SET created_ts = ? WHERE id = ?", (past, rid))
        await store._db.commit()

    queues = {uid: await bus.subscribe(f"user:{uid}") for uid in ("outsider", owner_uid, admin_uid)}
    try:
        opened_by = SimpleNamespace(app=app, state=SimpleNamespace(user_id="outsider"))
        await sweep_auth_requests(opened_by)
        await sweep_scope_requests(opened_by)
        got = {
            uid: {(ev.payload["request_id"], ev.payload["outcome"])
                  for ev in [q.get_nowait() for _ in range(q.qsize())] if ev.kind == "request.decided"}
            for uid, q in queues.items()
        }
    finally:
        for uid, q in queues.items():
            await bus.unsubscribe(f"user:{uid}", q)
    assert got[admin_uid] == {(joining["id"], "expired"), (rights["id"], "expired")}
    assert got[owner_uid] == {(rights["id"], "expired")}
    assert got["outsider"] == set()


def test_scope_plain_labels_match_web_earlier_detail():
    """Server SCOPE_PLAIN_LABELS stays in parity with web presets.ts + EarlierDetail.tsx."""
    from tinyagentos.decisions_earlier import SCOPE_PLAIN_LABELS

    root = Path(__file__).resolve().parents[1]
    presets = (root / "desktop/src/apps/ProjectsApp/invite/presets.ts").read_text(encoding="utf-8")
    preset_pairs = dict(re.findall(r'value:\s*"(\w+)"\s*,\s*label:\s*"([^"]+)"', presets))
    assert preset_pairs, "no entries parsed from SCOPE_PRESETS in presets.ts"

    tsx = (root / "desktop/src/apps/decisions/EarlierDetail.tsx").read_text(encoding="utf-8")
    m = re.search(r"EXTRA_SCOPE_LABELS[^=]*=\s*\{(.*?)\};", tsx, re.S)
    assert m, "EXTRA_SCOPE_LABELS not found in EarlierDetail.tsx"
    extra_pairs = dict(re.findall(r"(\w+)\s*:\s*\"([^\"]+)\"", m.group(1)))
    assert extra_pairs, "no entries parsed from EXTRA_SCOPE_LABELS"

    # Web plainScopeLabel checks presets.ts first, then EXTRA_SCOPE_LABELS.
    combined_web = {**extra_pairs, **preset_pairs}
    for scope, label in combined_web.items():
        assert SCOPE_PLAIN_LABELS.get(scope) == label, (scope, label, SCOPE_PLAIN_LABELS.get(scope))
