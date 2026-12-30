# ruff: noqa: F811  (pytest fixtures imported from guard_support)
"""Approving, denying and answering are a person's acts, on their own ground."""
from __future__ import annotations

import pytest

from guard_support import _bearer, _clients, init_stores, ownerless_token, w  # noqa: F401

pytestmark = pytest.mark.asyncio

SCOPES = ["project_tasks", "files_read", "a2a_receive"]


async def _ready(w):
    app = w["app"]
    await init_stores(app, "agent_scope_requests", "agent_grants", "auth_requests", "agent_registry",
                      "decision_store", "device_store")
    projects = {}
    for person in ("alice", "bob"):
        row = await app.state.project_store.create_project(
            name=f"{person}proj", slug=f"{person}proj", created_by=w[person], user_id=w[person])
        projects[person] = row["id"]
    cid = next(a["registry_canonical_id"] for a in app.state.config.agents if a["name"] == "alice-agent")
    return app, _clients(w), projects, cid


async def _request(client, cid, project_id, scopes=SCOPES):
    r = await client.post(f"/api/agents/registry/{cid}/scope-requests",
                          json={"requested_scopes": scopes, "project_id": project_id})
    assert r.status_code == 200, r.text
    return f"/api/agents/registry/{cid}/scope-requests/{r.json()['request_id']}"


async def _granted(app, cid):
    return {(g["scope"], g["project_id"]) for g in await app.state.agent_grants.list_grants(cid)}


async def test_an_agent_asks_but_never_decides_its_own_request(w):
    app, c, projects, cid = await _ready(w)
    for target in ("bob", "alice"):
        url = await _request(c["alice_tok"], cid, projects[target])
        body = {"granted_scopes": SCOPES, "project_id": projects[target]}
        r = await c["alice_tok"].post(f"{url}/approve", json=body)
        assert r.status_code == 403, f"{target}: {r.status_code} {r.text}"
        assert (await c["alice_tok"].post(f"{url}/deny")).status_code == 403
        assert (await ownerless_token(app).post(f"{url}/approve", json=body)).status_code in (401, 403)
        assert (await c["alice"].get(url)).json()["status"] == "pending"
    assert await _granted(app, cid) == set()


async def test_the_approver_must_own_the_project_or_administer(w):
    app, c, projects, cid = await _ready(w)
    url = await _request(c["alice"], cid, projects["bob"])
    r = await c["alice"].post(f"{url}/approve", json={"granted_scopes": SCOPES, "project_id": projects["bob"]})
    assert r.status_code == 403, r.text
    r = await c["alice"].post(f"{url}/approve", json={"granted_scopes": ["a2a_receive"], "project_id": projects["bob"]})
    assert r.status_code == 403, "a narrower grant on the same project must be refused too"
    r = await c["alice"].post(f"{url}/approve", json={"granted_scopes": SCOPES, "project_id": "no-such-project"})
    assert r.status_code == 403, r.text
    assert await _granted(app, cid) == set()
    r = await c["admin"].post(f"{url}/approve", json={"granted_scopes": SCOPES, "project_id": projects["bob"]})
    assert r.status_code == 200, r.text
    assert ("files_read", projects["bob"]) in await _granted(app, cid)


@pytest.mark.parametrize("who,target", [("alice", "alice"), ("host", "bob")])
async def test_the_owner_and_the_host_token_still_approve(w, who, target):
    app, c, projects, cid = await _ready(w)
    url = await _request(c["alice"], cid, projects[target])
    r = await c[who].post(f"{url}/approve", json={"granted_scopes": SCOPES, "project_id": projects[target]})
    assert r.status_code == 200, r.text
    assert ("files_read", projects[target]) in await _granted(app, cid)


async def test_an_agent_cannot_decide_a_consent_request(w):
    app, c, _, _ = await _ready(w)
    for verb in ("approve", "deny", "use-existing"):
        r = await c["alice_tok"].post(f"/api/agents/auth-requests/made-up/{verb}", json={"granted_scopes": [], "canonical_id": "x"})
        assert r.status_code == 403, f"{verb}: {r.status_code} {r.text}"


async def _card(app, user_id, kind=None, from_agent="alice-agent"):
    meta = {"_server_raised": True, "kind": kind} if kind else {}
    d = await app.state.decision_store.create(
        from_agent=from_agent, question="may I?", type="approve_deny", user_id=user_id, metadata=meta)
    return d["id"]


async def _status(app, did):
    return (await app.state.decision_store.get(did))["status"]


async def test_a_local_agent_token_neither_creates_nor_answers_a_card(w):
    app, c, _, _ = await _ready(w)
    r = await c["alice_tok"].post("/api/decisions", json={
        "from_agent": "alice-agent", "question": "q", "type": "approve_deny"})
    # Creating takes a registry token; a local agent token was already refused.
    assert r.status_code == 401, r.text
    did = await _card(app, w["alice"])
    for client in (c["alice_tok"], ownerless_token(app)):
        r = await client.post(f"/api/decisions/{did}/answer", json={"value": "approve"})
        assert r.status_code in (401, 403), f"{r.status_code} {r.text}"
        assert await _status(app, did) == "pending"
    assert (await c["bob"].post(f"/api/decisions/{did}/answer", json={"value": "approve"})).status_code == 404


@pytest.mark.parametrize("who", ["alice", "admin", "host"])
async def test_a_person_still_answers(w, who):
    app, c, _, _ = await _ready(w)
    did = await _card(app, w["alice"])
    r = await c[who].post(f"/api/decisions/{did}/answer", json={"value": "approve"})
    assert r.status_code == 200 and r.json()["status"] == "answered", r.text


async def test_device_pairing_is_answered_from_a_signed_in_session(w):
    app, c, _, _ = await _ready(w)
    did = await _card(app, w["admin"], kind="device_pairing", from_agent="@taOSc")
    device = await app.state.device_store.register(user_id=w["admin"], platform="ios", display_name="p")
    for client in (c["host"], c["alice_tok"], _bearer(app, device["scoped_token"])):
        r = await client.post(f"/api/decisions/{did}/answer", json={"value": "deny"})
        assert r.status_code == 403, f"{r.status_code} {r.text}"
        assert await _status(app, did) == "pending"
    r = await c["admin"].post(f"/api/decisions/{did}/answer", json={"value": "deny"})
    assert r.status_code == 200, r.text
