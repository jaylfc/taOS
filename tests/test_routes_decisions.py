import asyncio
import json
import time

import pytest

from tinyagentos.agent_registry_store import mint_registry_token
from tinyagentos.controller_service_identity import controller_token_path
from tinyagentos.routes.decisions import SERVER_RAISED_KEY


async def _write_controller_token(app):
    """The answer post-back is sent as the controller's service identity; with
    no token on disk nothing is posted (there is no unauthenticated fallback)."""
    registry = app.state.agent_registry
    if registry._db is None:
        await registry.init()
    priv, _pub = app.state.agent_registry_keypair
    rec = await registry.register(
        framework="taos", display_name="controller", allow_reserved=True,
        origin="internal", handle="@taos-controller", allow_service_handle=True,
    )
    tok = mint_registry_token(rec["canonical_id"], priv, principal_type="service")
    path = controller_token_path(app.state.data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(tok)


@pytest.mark.asyncio
async def test_post_list_get_answer_flow(client):
    resp = await client.post("/api/decisions", json={
        "from_agent": "@taOS-dev",
        "question": "Which engine?",
        "type": "single_select",
        "options": [{"label": "Excalidraw", "value": "excalidraw", "recommended": True, "rationale": "MIT"},
                    {"label": "Konva", "value": "konva"}],
        "context": "canvas replacement",
        "project_id": "prj-x",
    })
    assert resp.status_code == 200
    d = resp.json()
    assert d["id"].startswith("dec-") and d["status"] == "pending"

    resp = await client.get("/api/decisions?status=pending")
    assert resp.status_code == 200
    assert any(x["id"] == d["id"] for x in resp.json()["items"])

    resp = await client.get(f"/api/decisions/{d['id']}")
    assert resp.status_code == 200
    assert resp.json()["question"] == "Which engine?"

    resp = await client.post(f"/api/decisions/{d['id']}/answer", json={"value": "excalidraw"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "answered"
    assert resp.json()["answer"]["value"] == "excalidraw"

    # cannot answer twice
    resp = await client.post(f"/api/decisions/{d['id']}/answer", json={"value": "konva"})
    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_select_requires_options(client):
    resp = await client.post("/api/decisions", json={
        "from_agent": "@a", "question": "q", "type": "single_select", "options": [],
    })
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_free_text_and_approve_deny_need_no_options(client):
    for t in ("free_text", "approve_deny"):
        resp = await client.post("/api/decisions", json={"from_agent": "@a", "question": "q", "type": t})
        assert resp.status_code == 200, t


@pytest.mark.asyncio
async def test_invalid_type_400(client):
    resp = await client.post("/api/decisions", json={"from_agent": "@a", "question": "q", "type": "nope"})
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_get_unknown_404(client):
    resp = await client.get("/api/decisions/dec-missing")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_answer_must_match_options(client):
    resp = await client.post("/api/decisions", json={
        "from_agent": "@a", "question": "q", "type": "single_select",
        "options": [{"label": "A", "value": "a"}, {"label": "B", "value": "b"}],
    })
    d = resp.json()
    # A value outside the declared options is rejected.
    resp = await client.post(f"/api/decisions/{d['id']}/answer", json={"value": "zzz"})
    assert resp.status_code == 400
    # The decision is still answerable with a valid option.
    resp = await client.post(f"/api/decisions/{d['id']}/answer", json={"value": "a"})
    assert resp.status_code == 200
    assert resp.json()["answer"]["value"] == "a"


@pytest.mark.asyncio
async def test_multi_select_answer_must_be_subset(client):
    resp = await client.post("/api/decisions", json={
        "from_agent": "@a", "question": "q", "type": "multi_select",
        "options": [{"label": "A", "value": "a"}, {"label": "B", "value": "b"}],
    })
    d = resp.json()
    resp = await client.post(f"/api/decisions/{d['id']}/answer", json={"value": ["a", "nope"]})
    assert resp.status_code == 400
    resp = await client.post(f"/api/decisions/{d['id']}/answer", json={"value": ["a", "b"]})
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_select_options_without_value_default_to_label(client):
    # An agent may declare options with only a label (value is optional in the
    # API). Every option must still get a distinct, non-null value, otherwise
    # the inbox cannot tell them apart (a multi_select would check all at once)
    # and answer validation silently no-ops on an empty valid set.
    resp = await client.post("/api/decisions", json={
        "from_agent": "@a", "question": "pick apps", "type": "multi_select",
        "options": [{"label": "Images"}, {"label": "Observatory"}, {"label": "Decisions"}],
    })
    assert resp.status_code == 200
    d = resp.json()
    values = [o["value"] for o in d["options"]]
    assert values == ["Images", "Observatory", "Decisions"]
    # Answer validation now has a populated valid set keyed on those values.
    resp = await client.post(f"/api/decisions/{d['id']}/answer", json={"value": ["Images", "Decisions"]})
    assert resp.status_code == 200
    resp2 = await client.post("/api/decisions", json={
        "from_agent": "@a", "question": "pick one", "type": "single_select",
        "options": [{"label": "A"}, {"label": "B"}],
    })
    d2 = resp2.json()
    # A label that was not declared is still rejected.
    bad = await client.post(f"/api/decisions/{d2['id']}/answer", json={"value": "C"})
    assert bad.status_code == 400


@pytest.mark.asyncio
async def test_duplicate_labels_get_distinct_values(client):
    # Two value-less options sharing a label must NOT collapse to one identity,
    # otherwise the multi_select would check both at once again. Collisions are
    # disambiguated with a suffix so every option keeps a distinct value.
    resp = await client.post("/api/decisions", json={
        "from_agent": "@a", "question": "pick", "type": "multi_select",
        "options": [{"label": "Other"}, {"label": "Other"}, {"label": "Other"}],
    })
    assert resp.status_code == 200
    d = resp.json()
    values = [o["value"] for o in d["options"]]
    assert len(set(values)) == 3, f"values must be distinct, got {values}"
    # Selecting one colliding option does not implicitly select the others.
    one = values[0]
    resp = await client.post(f"/api/decisions/{d['id']}/answer", json={"value": [one]})
    assert resp.status_code == 200
    assert resp.json()["answer"]["value"] == [one]


@pytest.mark.asyncio
async def test_metadata_echoed_on_create(client):
    resp = await client.post("/api/decisions", json={
        "from_agent": "@a", "question": "q", "type": "free_text",
        "metadata": {"kind": "note_ref", "app_id": "x", "capabilities": ["app.net"]},
    })
    assert resp.status_code == 200
    assert resp.json()["metadata"]["app_id"] == "x"


@pytest.mark.asyncio
async def test_app_grant_answer_writes_grants(client):
    # An app-grant consent Decision (metadata.kind == app_grant): answering the
    # multi_select with a subset writes granted for the picked caps and denied
    # for the rest to the app_grants ledger.
    app = client._transport.app
    user_id = _admin_uid(app)
    d = await app.state.decision_store.create(
        from_agent="@taos-app-install",
        question="stream-chat permissions",
        type="multi_select",
        options=[{"label": "Net", "value": "app.net"},
                 {"label": "Memory", "value": "app.memory"}],
        user_id=user_id,
        metadata={SERVER_RAISED_KEY: True, "kind": "app_grant", "app_id": "stream-chat",
                  "capabilities": ["app.net", "app.memory"]},
    )
    resp = await client.post(f"/api/decisions/{d['id']}/answer", json={"value": ["app.net"]})
    assert resp.status_code == 200
    granted = await app.state.app_grants.granted_capabilities(user_id, "stream-chat")
    assert granted == {"app.net"}
    grants = {g["capability"]: g["decision"]
              for g in await app.state.app_grants.list_grants(user_id, "stream-chat")}
    assert grants == {"app.net": "granted", "app.memory": "denied"}


@pytest.mark.asyncio
async def test_execution_gate_approve_writes_grant(client):
    # An execution-gate Decision (agent governance #160 slice 1, metadata.kind
    # == execution_gate): approving it writes a live execution grant for the
    # (agent, action_class) pair so the agent's retry passes the policy gate.
    app = client._transport.app
    d = await app.state.decision_store.create(
        from_agent="agent-a",
        question="Agent agent-a wants to run code_exec (code-exec)",
        type="approve_deny", priority="blocking",
        user_id=_admin_uid(app),
        metadata={SERVER_RAISED_KEY: True, "kind": "execution_gate", "agent_name": "agent-a",
                  "action_class": "code-exec", "tool": "code_exec"},
    )
    resp = await client.post(f"/api/decisions/{d['id']}/answer", json={"value": "approve"})
    assert resp.status_code == 200
    assert await app.state.execution_policies.has_live_grant("agent-a", "code-exec") is True


@pytest.mark.asyncio
async def test_execution_gate_deny_writes_no_grant(client):
    app = client._transport.app
    d = await app.state.decision_store.create(
        from_agent="agent-a",
        question="Agent agent-a wants to run code_exec (code-exec)",
        type="approve_deny", priority="blocking",
        user_id=_admin_uid(app),
        metadata={SERVER_RAISED_KEY: True, "kind": "execution_gate", "agent_name": "agent-a",
                  "action_class": "code-exec", "tool": "code_exec"},
    )
    resp = await client.post(f"/api/decisions/{d['id']}/answer", json={"value": "deny"})
    assert resp.status_code == 200
    assert await app.state.execution_policies.has_live_grant("agent-a", "code-exec") is False


@pytest.mark.asyncio
async def test_execution_gate_grant_scoped_to_its_own_agent_and_class(client):
    app = client._transport.app
    d = await app.state.decision_store.create(
        from_agent="agent-a",
        question="q", type="approve_deny", priority="blocking",
        user_id=_admin_uid(app),
        metadata={SERVER_RAISED_KEY: True, "kind": "execution_gate", "agent_name": "agent-a",
                  "action_class": "code-exec", "tool": "code_exec"},
    )
    await client.post(f"/api/decisions/{d['id']}/answer", json={"value": "approve"})
    # Neither a different agent nor a different action class picks up the grant.
    assert await app.state.execution_policies.has_live_grant("agent-b", "code-exec") is False
    assert await app.state.execution_policies.has_live_grant("agent-a", "external-network") is False


@pytest.mark.asyncio
async def test_app_grant_payload_builder():
    from tinyagentos.routes.app_permissions import app_grant_decision_payload
    payload = app_grant_decision_payload("stream-chat", ["app.net", "app.memory"])
    assert payload["type"] == "multi_select"
    assert payload["metadata"] == {SERVER_RAISED_KEY: True,
                                   "kind": "app_grant", "app_id": "stream-chat",
                                   "capabilities": ["app.net", "app.memory"]}
    assert [o["value"] for o in payload["options"]] == ["app.net", "app.memory"]
    assert payload["options"][0]["label"]


@pytest.mark.asyncio
async def test_answer_routes_back_to_bus_agent(client, monkeypatch):
    import tinyagentos.routes.decisions as dmod

    await _write_controller_token(client._transport.app)

    posted = {}

    class _FakeClient:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, json=None, headers=None):
            posted["url"] = url
            posted["json"] = json
            return None

    monkeypatch.setattr(dmod.httpx, "AsyncClient", _FakeClient)

    resp = await client.post("/api/decisions", json={
        "from_agent": "@taOSmd-dev", "question": "Use arctic?", "type": "approve_deny",
    })
    d = resp.json()
    resp = await client.post(f"/api/decisions/{d['id']}/answer", json={"value": "approve"})
    assert resp.status_code == 200
    # The answer was routed back to the asking agent on the 'decisions' thread.
    assert posted["url"].endswith("/a2a/send")
    assert posted["json"]["thread"] == "decisions"
    assert "@taOSmd-dev" in posted["json"]["body"]
    assert "approve" in posted["json"]["body"]


@pytest.mark.asyncio
async def test_answer_succeeds_when_bus_unreachable(client, monkeypatch):
    import tinyagentos.routes.decisions as dmod

    class _BrokenClient:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, *a, **k):
            raise RuntimeError("bus down")

    monkeypatch.setattr(dmod.httpx, "AsyncClient", _BrokenClient)

    resp = await client.post("/api/decisions", json={
        "from_agent": "@taOSmd-dev", "question": "q", "type": "approve_deny",
    })
    d = resp.json()
    # Best-effort delivery: a bus failure must not fail the answer.
    resp = await client.post(f"/api/decisions/{d['id']}/answer", json={"value": "deny"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "answered"


@pytest.mark.asyncio
async def test_answer_no_route_for_non_agent_sender(client, monkeypatch):
    import tinyagentos.routes.decisions as dmod

    calls = {"n": 0}

    class _CountingClient:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, *a, **k):
            calls["n"] += 1
            return None

    monkeypatch.setattr(dmod.httpx, "AsyncClient", _CountingClient)

    # from_agent without a leading @ is not an agent handle -> no bus post.
    resp = await client.post("/api/decisions", json={
        "from_agent": "system", "question": "q", "type": "free_text",
    })
    d = resp.json()
    resp = await client.post(f"/api/decisions/{d['id']}/answer", json={"value": "ok"})
    assert resp.status_code == 200
    assert calls["n"] == 0


@pytest.mark.asyncio
async def test_create_with_parent_supersedes_it(client):
    # Original decision.
    r = await client.post("/api/decisions", json={
        "from_agent": "@taOS-dev", "question": "Canvas engine?", "type": "single_select",
        "options": [{"label": "Konva", "value": "konva"}], "project_id": "prj-x",
    })
    old = r.json()
    # A replacement that revisits it going forward.
    r = await client.post("/api/decisions", json={
        "from_agent": "@taOS-dev", "question": "Canvas engine (revisited)?", "type": "single_select",
        "options": [{"label": "Excalidraw", "value": "excalidraw"}], "project_id": "prj-x",
        "parent_decision_id": old["id"],
    })
    new = r.json()
    assert r.status_code == 200
    assert new["parent_decision_id"] == old["id"]
    # The old decision is now superseded.
    r = await client.get(f"/api/decisions/{old['id']}")
    assert r.json()["status"] == "superseded"


@pytest.mark.asyncio
async def test_create_with_unknown_parent_rejected(client):
    r = await client.post("/api/decisions", json={
        "from_agent": "@taOS-dev", "question": "q", "type": "free_text",
        "parent_decision_id": "dec-missing",
    })
    assert r.status_code == 400


@pytest.mark.asyncio
async def test_history_returns_lineage_oldest_first(client):
    ids = []
    parent = None
    for i in range(3):
        body = {"from_agent": "@taOS-dev", "question": f"q{i}", "type": "free_text"}
        if parent:
            body["parent_decision_id"] = parent
        r = await client.post("/api/decisions", json=body)
        parent = r.json()["id"]
        ids.append(parent)
    # History of the newest walks back through both ancestors.
    r = await client.get(f"/api/decisions/{ids[-1]}/history")
    assert r.status_code == 200
    chain = [d["id"] for d in r.json()["items"]]
    assert chain == ids  # oldest first


@pytest.mark.asyncio
async def test_human_answer_rejects_mirrored_from_chat_source(client):
    """A human answer with source=mirrored_from_chat must be rejected as
    spoofing the audit trail. The human path only records in_app."""
    resp = await client.post("/api/decisions", json={
        "from_agent": "@a", "question": "q", "type": "free_text",
    })
    d = resp.json()
    resp = await client.post(
        f"/api/decisions/{d['id']}/answer",
        json={"value": "ok", "source": "mirrored_from_chat"},
    )
    assert resp.status_code == 400
    assert "mirrored_from_chat" in resp.json()["error"]


@pytest.mark.asyncio
async def test_human_answer_source_field_in_response(client):
    """A normal human answer includes source and answered_by in its answer JSON."""
    resp = await client.post("/api/decisions", json={
        "from_agent": "@a", "question": "q", "type": "free_text",
    })
    d = resp.json()
    resp = await client.post(
        f"/api/decisions/{d['id']}/answer",
        json={"value": "ok", "answered_by": "Jay"},
    )
    assert resp.status_code == 200
    ans = resp.json()["answer"]
    assert ans["source"] == "in_app"
    assert ans["answered_by"] == "Jay"


@pytest.mark.asyncio
async def test_single_select_handles_non_hashable_value(client):
    """A list or dict submitted as a single_select answer must return 400,
    not 500, by catching the TypeError from set membership."""
    resp = await client.post("/api/decisions", json={
        "from_agent": "@a", "question": "q", "type": "single_select",
        "options": [{"label": "A", "value": "a"}],
    })
    d = resp.json()
    # A list as the value is non-hashable and must not 500.
    resp = await client.post(
        f"/api/decisions/{d['id']}/answer",
        json={"value": ["a"]},
    )
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_multi_select_handles_non_iterable_value(client):
    """A non-iterable value for a multi_select answer must 400."""
    resp = await client.post("/api/decisions", json={
        "from_agent": "@a", "question": "q", "type": "multi_select",
        "options": [{"label": "A", "value": "a"}],
    })
    d = resp.json()
    # An integer (not a list) should 400 for multi_select.
    resp = await client.post(
        f"/api/decisions/{d['id']}/answer",
        json={"value": 42},
    )
    assert resp.status_code == 400


# --------------------------------------------------------------------------- #
# Device-bearer self-service tests
# --------------------------------------------------------------------------- #

def _bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _admin_uid(app) -> str:
    return app.state.auth.find_user("admin")["id"]


async def _register_device(app, user_id: str) -> dict:
    return await app.state.device_store.register(
        user_id=user_id, platform="ios", display_name="lock-screen"
    )


async def _decision_for_user(app, user_id: str, **extra) -> dict:
    defaults = {
        "from_agent": "@taOS-dev",
        "question": "device-bearer test",
        "type": "approve_deny",
    }
    defaults.update(extra)
    return await app.state.decision_store.create(
        from_agent=defaults["from_agent"],
        question=defaults["question"],
        type=defaults["type"],
        user_id=user_id,
    )


def _bearer_only_client(app, token):
    """AsyncClient with ONLY a device Bearer header, no session cookie."""
    from httpx import ASGITransport, AsyncClient
    return AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers=_bearer(token),
    )


@pytest.mark.asyncio
async def test_device_bearer_lists_only_own_user_decisions(client, app):
    """Invariant (a): a device paired to an ADMIN user must NOT inherit
    admin scope.  GET /api/decisions with the device bearer must return only
    that user's decisions, never uid=None (which lists EVERY user's).

    This test FAILS if is_admin were copied from the user record, because the
    admin decision AND the other-user decision would both be returned.
    """
    admin_uid = _admin_uid(app)
    admin_decision = await _decision_for_user(app, admin_uid)
    other_decision = await _decision_for_user(app, "other-user-abc")
    device = await _register_device(app, admin_uid)

    resp = await client.get("/api/decisions", headers=_bearer(device["scoped_token"]))
    assert resp.status_code == 200
    ids = {d["id"] for d in resp.json()["items"]}
    assert admin_decision["id"] in ids
    assert other_decision["id"] not in ids


@pytest.mark.asyncio
async def test_device_bearer_cannot_get_other_user_decision(client, app):
    """Invariants (a) + (d): an admin-paired device bearer cannot read another
    user's decision -- the ownership gate on get_decision must fire because
    is_admin is False and the decision's user_id differs."""
    admin_uid = _admin_uid(app)
    other_decision = await _decision_for_user(app, "other-user-xyz")
    device = await _register_device(app, admin_uid)

    resp = await client.get(
        f"/api/decisions/{other_decision['id']}",
        headers=_bearer(device["scoped_token"]),
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_device_bearer_cannot_answer_other_user_decision(client, app):
    """Invariants (a) + (d): an admin-paired device bearer cannot answer
    another user's decision.  answered_by stays attribution-only; the decider
    check (existing["user_id"] != user.user_id) blocks it."""
    admin_uid = _admin_uid(app)
    other_decision = await _decision_for_user(app, "other-user-qrs")
    device = await _register_device(app, admin_uid)

    resp = await client.post(
        f"/api/decisions/{other_decision['id']}/answer",
        json={"value": "approve"},
        headers=_bearer(device["scoped_token"]),
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_device_bearer_lists_gets_answers_own_decision(client, app):
    """Criterion 3: a device bearer can list/get/answer a decision addressed to
    its own user."""
    admin_uid = _admin_uid(app)
    device = await _register_device(app, admin_uid)
    decision = await _decision_for_user(app, admin_uid, question="Lock screen?")
    token = device["scoped_token"]

    # List (pending only)
    resp = await client.get(
        "/api/decisions?status=pending", headers=_bearer(token)
    )
    assert resp.status_code == 200
    assert any(d["id"] == decision["id"] for d in resp.json()["items"])

    # Get
    resp = await client.get(
        f"/api/decisions/{decision['id']}", headers=_bearer(token)
    )
    assert resp.status_code == 200
    assert resp.json()["question"] == "Lock screen?"

    # Answer
    resp = await client.post(
        f"/api/decisions/{decision['id']}/answer",
        json={"value": "approve"},
        headers=_bearer(token),
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "answered"
    assert resp.json()["answer"]["value"] == "approve"


@pytest.mark.asyncio
async def test_device_bearer_answer_routes_back_to_bus(client, app, monkeypatch):
    """The device bearer answer must route back to the asking agent on the
    A2A bus identically to a user-session answer."""
    import tinyagentos.routes.decisions as dmod

    await _write_controller_token(app)

    posted = {}

    class _FakeAsyncClient:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, json=None, headers=None):
            posted["url"] = url
            posted["json"] = json
            return None

    monkeypatch.setattr(dmod.httpx, "AsyncClient", _FakeAsyncClient)

    admin_uid = _admin_uid(app)
    device = await _register_device(app, admin_uid)
    decision = await _decision_for_user(
        app, admin_uid, from_agent="@taOS-dev", question="Unlock?",
    )
    resp = await client.post(
        f"/api/decisions/{decision['id']}/answer",
        json={"value": "approve"},
        headers=_bearer(device["scoped_token"]),
    )
    assert resp.status_code == 200
    assert posted["url"].endswith("/a2a/send")
    assert posted["json"]["thread"] == "decisions"
    assert "@taOS-dev" in posted["json"]["body"]


@pytest.mark.asyncio
async def test_device_bearer_401_on_unrelated_routes(client, app):
    """Invariant (c): a device bearer must 401 on routes that are NOT carded
    for device auth -- proving the dependency is per-route and no
    request.state.user_id injection happened."""
    admin_uid = _admin_uid(app)
    device = await _register_device(app, admin_uid)

    async with _bearer_only_client(app, device["scoped_token"]) as dc:
        # GET /api/devices is session-only (list own devices).
        assert (await dc.get("/api/devices")).status_code == 401
        # POST /api/decisions is agent/session-only (create).
        assert (
            await dc.post("/api/decisions", json={
                "from_agent": "@a", "question": "q", "type": "free_text",
            })
        ).status_code == 401


@pytest.mark.asyncio
async def test_device_bearer_history_parity(client, app):
    """LOW: /history parity -- a device bearer can read the history of a
    decision addressed to its own user."""
    admin_uid = _admin_uid(app)
    device = await _register_device(app, admin_uid)
    decision = await _decision_for_user(app, admin_uid)

    resp = await client.get(
        f"/api/decisions/{decision['id']}/history",
        headers=_bearer(device["scoped_token"]),
    )
    assert resp.status_code == 200
    assert "items" in resp.json()


@pytest.mark.asyncio
async def test_device_bearer_history_rejects_other_user(client, app):
    """LOW: /history parity -- a device bearer cannot read another user's
    decision history."""
    admin_uid = _admin_uid(app)
    device = await _register_device(app, admin_uid)
    other_decision = await _decision_for_user(app, "other-user-hist")

    resp = await client.get(
        f"/api/decisions/{other_decision['id']}/history",
        headers=_bearer(device["scoped_token"]),
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_device_bearer_execution_gate_refused(client, app):
    """A device bearer must not approve an execution_gate decision: the phone
    is a notification surface, not an approval channel for agent execution."""
    admin_uid = _admin_uid(app)
    device = await _register_device(app, admin_uid)
    # Gate kinds are server-owned (tsk-mul5pa): raise it the way the internal
    # raiser does, not via POST /api/decisions.
    d = await app.state.decision_store.create(
        from_agent="agent-a",
        question="Agent agent-a wants to run code_exec (code-exec)",
        type="approve_deny",
        priority="blocking",
        user_id=admin_uid,
        metadata={SERVER_RAISED_KEY: True, "kind": "execution_gate", "agent_name": "agent-a",
                  "action_class": "code-exec", "tool": "code_exec"},
    )
    resp = await client.post(
        f"/api/decisions/{d['id']}/answer",
        json={"value": "approve"},
        headers=_bearer(device["scoped_token"]),
    )
    assert resp.status_code == 409
    assert await app.state.execution_policies.has_live_grant("agent-a", "code-exec") is False


@pytest.mark.asyncio
async def test_device_bearer_delegation_gate_refused(client, app):
    """A device bearer must not approve a delegation_gate decision."""
    admin_uid = _admin_uid(app)
    device = await _register_device(app, admin_uid)
    # Gate kinds are server-owned (tsk-mul5pa): raise it the way the internal
    # raiser does, not via POST /api/decisions.
    d = await app.state.decision_store.create(
        from_agent="agent-a",
        question="Delegate task to agent-b?",
        type="approve_deny",
        priority="blocking",
        user_id=admin_uid,
        metadata={SERVER_RAISED_KEY: True, "kind": "delegation_gate", "from_agent": "agent-a",
                  "to_agent": "agent-b", "task_id": "task-1", "task_title": "Task 1"},
    )
    resp = await client.post(
        f"/api/decisions/{d['id']}/answer",
        json={"value": "approve"},
        headers=_bearer(device["scoped_token"]),
    )
    assert resp.status_code == 409
    # No delegate grant must be written.
    policies = getattr(app.state, "execution_policies", None)
    if policies is not None:
        assert await policies.has_live_grant("agent-a", "delegate") is False


@pytest.mark.asyncio
async def test_device_bearer_collab_delegation_gate_refused(client, app):
    """A device bearer must not approve a collab_delegation_gate decision.

    This is the D1 cross-user delegation card: approving it mints a sponsored
    project invite that grants a remote agent the default scope tier.  It is a
    privileged grant, so the phone (a notification surface, not an approval
    channel) must get a 409 — the same invariant that guards execution_gate,
    delegation_gate and app_grant.  If ``collab_delegation_gate`` ever falls out
    of GATE_DECISION_KINDS again this test returns 200 instead of 409, so it is
    coverage against a re-drift, not a tautology."""
    admin_uid = _admin_uid(app)
    device = await _register_device(app, admin_uid)
    # Gate kinds are server-owned (tsk-mul5pa): raise it the way the internal
    # raiser does, not via POST /api/decisions.
    d = await app.state.decision_store.create(
        from_agent="hub:sponsor",
        question="hub:sponsor wants to delegate agent 'assistant' (assistant) to this project",
        type="approve_deny",
        priority="blocking",
        user_id=admin_uid,
        metadata={SERVER_RAISED_KEY: True, "kind": "collab_delegation_gate",
                  "contact_id": "hub:sponsor",
                  "agent_slug": "assistant",
                  "display_name": "assistant",
                  "granted_scopes": ["a2a_send"],
                  "elevated_scopes": [],
                  "denied_scopes": [],
                  "project_id": None},
    )
    resp = await client.post(
        f"/api/decisions/{d['id']}/answer",
        json={"value": "approve"},
        headers=_bearer(device["scoped_token"]),
    )
    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_device_bearer_ordinary_consent_still_answered(client, app):
    """Control: a device bearer can still answer a non-gate consent decision
    (e.g. a plain approve_deny with no gate kind)."""
    admin_uid = _admin_uid(app)
    device = await _register_device(app, admin_uid)
    decision = await _decision_for_user(
        app, admin_uid, question="Notify me?", type="approve_deny",
    )
    resp = await client.post(
        f"/api/decisions/{decision['id']}/answer",
        json={"value": "approve"},
        headers=_bearer(device["scoped_token"]),
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "answered"
    assert resp.json()["answer"]["value"] == "approve"


@pytest.mark.asyncio
async def test_session_user_execution_gate_still_approved(client, app):
    """Control: a real session user can still approve an execution_gate."""
    d = await app.state.decision_store.create(
        from_agent="agent-a",
        question="Agent agent-a wants to run code_exec (code-exec)",
        type="approve_deny",
        priority="blocking",
        user_id=_admin_uid(app),
        metadata={SERVER_RAISED_KEY: True, "kind": "execution_gate", "agent_name": "agent-a",
                  "action_class": "code-exec", "tool": "code_exec"},
    )
    resp = await client.post(
        f"/api/decisions/{d['id']}/answer", json={"value": "approve"},
    )
    assert resp.status_code == 200
    assert await app.state.execution_policies.has_live_grant("agent-a", "code-exec") is True


# --------------------------------------------------------------------------- #
# Other / free-text answer tests
# --------------------------------------------------------------------------- #


@pytest.mark.asyncio
async def test_single_select_other_answer_accepted(client):
    """A free-text Other answer on a single_select decision is accepted and
    stored distinguishably."""
    resp = await client.post("/api/decisions", json={
        "from_agent": "@a", "question": "q", "type": "single_select",
        "options": [{"label": "A", "value": "a"}, {"label": "B", "value": "b"}],
    })
    d = resp.json()
    resp = await client.post(
        f"/api/decisions/{d['id']}/answer",
        json={"value": None, "other_value": "my custom answer"},
    )
    assert resp.status_code == 200
    ans = resp.json()["answer"]
    assert ans["value"] == "my custom answer"
    assert ans["other_value"] == "my custom answer"


@pytest.mark.asyncio
async def test_single_select_other_with_note(client):
    """A free-text Other answer with a note stores both."""
    resp = await client.post("/api/decisions", json={
        "from_agent": "@a", "question": "q", "type": "single_select",
        "options": [{"label": "A", "value": "a"}],
    })
    d = resp.json()
    resp = await client.post(
        f"/api/decisions/{d['id']}/answer",
        json={"value": None, "other_value": "custom", "note": "with caveat"},
    )
    assert resp.status_code == 200
    ans = resp.json()["answer"]
    assert ans["value"] == "custom"
    assert ans["other_value"] == "custom"
    assert ans["note"] == "with caveat"


@pytest.mark.asyncio
async def test_single_select_other_and_option_mutually_exclusive(client):
    """Sending both a value and other_value for single_select is rejected."""
    resp = await client.post("/api/decisions", json={
        "from_agent": "@a", "question": "q", "type": "single_select",
        "options": [{"label": "A", "value": "a"}],
    })
    d = resp.json()
    resp = await client.post(
        f"/api/decisions/{d['id']}/answer",
        json={"value": "a", "other_value": "custom"},
    )
    assert resp.status_code == 400
    assert "cannot combine value with other_value" in resp.json()["error"]


@pytest.mark.asyncio
async def test_single_select_option_still_rejects_invalid_with_other_support(client):
    """An invalid option value is still rejected even when Other is available."""
    resp = await client.post("/api/decisions", json={
        "from_agent": "@a", "question": "q", "type": "single_select",
        "options": [{"label": "A", "value": "a"}, {"label": "B", "value": "b"}],
    })
    d = resp.json()
    # A value outside the declared options is still rejected.
    resp = await client.post(
        f"/api/decisions/{d['id']}/answer",
        json={"value": "zzz"},
    )
    assert resp.status_code == 400
    # The decision is still answerable with a valid option.
    resp = await client.post(f"/api/decisions/{d['id']}/answer", json={"value": "a"})
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_multi_select_other_answer_accepted(client):
    """A free-text Other answer on a multi_select decision is accepted."""
    resp = await client.post("/api/decisions", json={
        "from_agent": "@a", "question": "q", "type": "multi_select",
        "options": [{"label": "A", "value": "a"}, {"label": "B", "value": "b"}],
    })
    d = resp.json()
    resp = await client.post(
        f"/api/decisions/{d['id']}/answer",
        json={"value": ["a"], "other_value": "custom"},
    )
    assert resp.status_code == 200
    ans = resp.json()["answer"]
    assert ans["value"] == ["a", "custom"]
    assert ans["other_value"] == "custom"


@pytest.mark.asyncio
async def test_multi_select_other_only_accepted(client):
    """A multi_select with only other_value and empty value is accepted."""
    resp = await client.post("/api/decisions", json={
        "from_agent": "@a", "question": "q", "type": "multi_select",
        "options": [{"label": "A", "value": "a"}, {"label": "B", "value": "b"}],
    })
    d = resp.json()
    resp = await client.post(
        f"/api/decisions/{d['id']}/answer",
        json={"value": [], "other_value": "custom"},
    )
    assert resp.status_code == 200, resp.text
    ans = resp.json()["answer"]
    assert ans["value"] == ["custom"]
    assert ans["other_value"] == "custom"


@pytest.mark.asyncio
async def test_multi_select_empty_value_and_blank_other_rejected(client):
    """A multi_select with empty value and blank other_value is rejected 400."""
    resp = await client.post("/api/decisions", json={
        "from_agent": "@a", "question": "q", "type": "multi_select",
        "options": [{"label": "A", "value": "a"}, {"label": "B", "value": "b"}],
    })
    d = resp.json()
    resp = await client.post(
        f"/api/decisions/{d['id']}/answer",
        json={"value": [], "other_value": "   "},
    )
    assert resp.status_code == 400, resp.text


@pytest.mark.asyncio
async def test_multi_select_other_plus_option_works(client):
    """multi_select with Other plus a real option stores both."""
    resp = await client.post("/api/decisions", json={
        "from_agent": "@a", "question": "q", "type": "multi_select",
        "options": [{"label": "A", "value": "a"}, {"label": "B", "value": "b"}],
    })
    d = resp.json()
    resp = await client.post(
        f"/api/decisions/{d['id']}/answer",
        json={"value": ["a", "b"], "other_value": "also this"},
    )
    assert resp.status_code == 200
    ans = resp.json()["answer"]
    assert ans["value"] == ["a", "b", "also this"]


@pytest.mark.asyncio
async def test_multi_select_invalid_option_still_rejected(client):
    """An invalid option value in multi_select is still rejected."""
    resp = await client.post("/api/decisions", json={
        "from_agent": "@a", "question": "q", "type": "multi_select",
        "options": [{"label": "A", "value": "a"}, {"label": "B", "value": "b"}],
    })
    d = resp.json()
    resp = await client.post(
        f"/api/decisions/{d['id']}/answer",
        json={"value": ["a", "nope"]},
    )
    assert resp.status_code == 400


# --------------------------------------------------------------------------- #
# tsk-zmltwu: empty multi_select answer must be rejected with 400
# --------------------------------------------------------------------------- #

@pytest.mark.asyncio
async def test_empty_multi_select_answer_is_rejected(client):
    """An empty list as a multi_select answer is rejected: it would otherwise
    record the decision as answered with no selections, indistinguishable from
    a real choice downstream."""
    resp = await client.post("/api/decisions", json={
        "from_agent": "@a", "question": "q", "type": "multi_select",
        "options": [{"label": "A", "value": "a"}, {"label": "B", "value": "b"}],
    })
    d = resp.json()
    resp = await client.post(f"/api/decisions/{d['id']}/answer", json={"value": []})
    assert resp.status_code == 400
    assert resp.json()["error"] == "answer must be a subset of the options"


@pytest.mark.asyncio
async def test_multi_select_valid_subset_still_accepted(client):
    """A valid non-empty subset of multi_select options still returns 200."""
    resp = await client.post("/api/decisions", json={
        "from_agent": "@a", "question": "q", "type": "multi_select",
        "options": [{"label": "A", "value": "a"}, {"label": "B", "value": "b"}],
    })
    d = resp.json()
    resp = await client.post(f"/api/decisions/{d['id']}/answer", json={"value": ["a"]})
    assert resp.status_code == 200
    assert resp.json()["answer"]["value"] == ["a"]


@pytest.mark.asyncio
async def test_multi_select_invalid_option_still_rejected_tsk_zmltwu(client):
    """A multi_select answer containing a value not in the options is still 400."""
    resp = await client.post("/api/decisions", json={
        "from_agent": "@a", "question": "q", "type": "multi_select",
        "options": [{"label": "A", "value": "a"}, {"label": "B", "value": "b"}],
    })
    d = resp.json()
    resp = await client.post(
        f"/api/decisions/{d['id']}/answer",
        json={"value": ["a", "nope"]},
    )
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_single_select_list_answer_still_rejected(client):
    """A list submitted as a single_select answer must still 400 (TypeError
    from unhashable list in set membership is caught and returned as 400)."""
    resp = await client.post("/api/decisions", json={
        "from_agent": "@a", "question": "q", "type": "single_select",
        "options": [{"label": "A", "value": "a"}],
    })
    d = resp.json()
    resp = await client.post(
        f"/api/decisions/{d['id']}/answer",
        json={"value": ["a"]},
    )
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_single_select_valid_scalar_still_accepted(client):
    """A valid scalar single_select answer still returns 200."""
    resp = await client.post("/api/decisions", json={
        "from_agent": "@a", "question": "q", "type": "single_select",
        "options": [{"label": "A", "value": "a"}, {"label": "B", "value": "b"}],
    })
    d = resp.json()
    resp = await client.post(f"/api/decisions/{d['id']}/answer", json={"value": "a"})
    assert resp.status_code == 200
    assert resp.json()["answer"]["value"] == "a"


@pytest.mark.asyncio
async def test_other_answer_routes_to_agent_with_note(client, monkeypatch):
    """A free-text Other answer with a note reaches the agent in the same
    shape as an option answer, with the note appended."""
    import tinyagentos.routes.decisions as dmod

    await _write_controller_token(client._transport.app)

    posted = {}

    class _FakeClient:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, json=None, headers=None):
            posted["url"] = url
            posted["json"] = json
            return None

    monkeypatch.setattr(dmod.httpx, "AsyncClient", _FakeClient)

    resp = await client.post("/api/decisions", json={
        "from_agent": "@taOS-dev", "question": "Pick one", "type": "single_select",
        "options": [{"label": "A", "value": "a"}],
    })
    d = resp.json()
    resp = await client.post(
        f"/api/decisions/{d['id']}/answer",
        json={"value": None, "other_value": "custom", "note": "caveat"},
    )
    assert resp.status_code == 200
    assert posted["url"].endswith("/a2a/send")
    assert "@taOS-dev" in posted["json"]["body"]
    assert "custom" in posted["json"]["body"]
    assert "(note: caveat)" in posted["json"]["body"]


# ---------------------------------------------------------------------------
# W2: first-answer-wins + live propagation
# --------------------------------------------------------------------------- #


class _NoOpAsyncClient:
    """Stub httpx.AsyncClient so _route_answer_to_agent does not hit the network."""

    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def post(self, url, json=None):
        return None


@pytest.mark.asyncio
async def test_concurrent_double_answer_first_wins(client, monkeypatch):
    """First-answer-wins hard requirement: two answers fired concurrently to
    the same decision must record exactly one answer; the loser is rejected
    cleanly with 409, never a 500, a silent overwrite, or a duplicate row."""
    import tinyagentos.routes.decisions as dmod

    monkeypatch.setattr(dmod.httpx, "AsyncClient", _NoOpAsyncClient)

    resp = await client.post("/api/decisions", json={
        "from_agent": "@taOS-dev", "question": "deploy?", "type": "approve_deny",
    })
    assert resp.status_code == 200, resp.text
    did = resp.json()["id"]

    # Fire both answers concurrently. Both pass the store.get() auth gate (they
    # see status='pending'), but only one UPDATE ... WHERE status='pending' can
    # commit at the SQLite layer; the loser gets rowcount=0 -> None -> 409.
    r1, r2 = await asyncio.gather(
        client.post(f"/api/decisions/{did}/answer", json={"value": "approve"}),
        client.post(f"/api/decisions/{did}/answer", json={"value": "deny"}),
    )

    statuses = sorted([r1.status_code, r2.status_code])
    assert statuses == [200, 409], (
        f"expected one 200 and one 409, got {statuses}: {r1.text} / {r2.text}"
    )

    # Exactly one answer persisted in the store.
    app = client._transport.app
    stored = await app.state.decision_store.get(did)
    assert stored["status"] == "answered"
    winner = "approve" if r1.status_code == 200 else "deny"
    assert stored["answer"]["value"] == winner
    assert stored["answer"]["answered_by"]  # attributed to a real user


@pytest.mark.asyncio
async def test_answer_publishes_decision_answered_to_owner_channel(client, monkeypatch):
    """Answering a decision publishes a 'decision.answered' event on the
    OWNER's user:<id> channel (which their SSE stream subscribes to), and
    NOT on the broadcast channel: the payload is the full decision record,
    and broadcast + the replay buffer would hand it to every other
    authenticated user."""
    from tinyagentos.events.bus import EventBus

    import tinyagentos.routes.decisions as dmod

    monkeypatch.setattr(dmod.httpx, "AsyncClient", _NoOpAsyncClient)

    app = client._transport.app
    bus = EventBus()
    app.state.event_bus = bus
    bcast_q = await bus.subscribe("broadcast")

    resp = await client.post("/api/decisions", json={
        "from_agent": "@taOS-dev", "question": "q", "type": "approve_deny",
    })
    did = resp.json()["id"]
    owner = (await app.state.decision_store.get(did))["user_id"]
    assert owner  # the decision must be owned for this test to mean anything
    owner_q = await bus.subscribe(f"user:{owner}")

    resp = await client.post(f"/api/decisions/{did}/answer", json={"value": "approve"})
    assert resp.status_code == 200

    ev = owner_q.get_nowait()
    assert ev.kind == "decision.answered"
    assert ev.payload["decision_id"] == did
    assert ev.payload["answer"]["value"] == "approve"
    assert ev.targets == ["user"]

    # Scoping: nothing decision-shaped may reach the broadcast channel.
    while not bcast_q.empty():
        assert bcast_q.get_nowait().kind != "decision.answered"


@pytest.mark.asyncio
async def test_second_answer_409_no_duplicate_event(client, monkeypatch):
    """A rejected (second) answer must not broadcast a second event.
    Only the winning answer publishes decision.answered; the 409 loser is silent."""
    from tinyagentos.events.bus import EventBus

    import tinyagentos.routes.decisions as dmod

    monkeypatch.setattr(dmod.httpx, "AsyncClient", _NoOpAsyncClient)

    app = client._transport.app
    bus = EventBus()
    app.state.event_bus = bus

    resp = await client.post("/api/decisions", json={
        "from_agent": "@taOS-dev", "question": "q", "type": "approve_deny",
    })
    did = resp.json()["id"]
    owner = (await app.state.decision_store.get(did))["user_id"]
    owner_q = await bus.subscribe(f"user:{owner}")

    first = await client.post(f"/api/decisions/{did}/answer", json={"value": "approve"})
    assert first.status_code == 200
    second = await client.post(f"/api/decisions/{did}/answer", json={"value": "deny"})
    assert second.status_code == 409

    # Exactly one decision.answered event was published.
    count = 0
    while not owner_q.empty():
        ev = owner_q.get_nowait()
        if ev.kind == "decision.answered":
            count += 1
    assert count == 1


@pytest.mark.asyncio
async def test_dec_sfdooy_wake_budget_decision_created_and_closed(client, app):
    """Create the dec-sfdooy decision card for wake-budget design and close it."""
    store = app.state.decision_store
    await store.init()
    now = time.time()
    await store._db.execute(
        """INSERT INTO decisions
           (id, from_agent, project_id, user_id, question, type, options, context,
            priority, status, created_at, deadline, parent_decision_id,
            checkpoint_ref, timeline_id, metadata)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?, ?)""",
        (
            "dec-sfdooy",
            "@taOS-dev",
            None,
            "admin",
            "Wake-budget config: per-agent + global default + per-project override, OS-enforced",
            "approve_deny",
            json.dumps([
                {"label": "Approve", "value": "approve", "recommended": True, "rationale": "Matches Jay direction on dec-sfdooy"},
                {"label": "Deny", "value": "deny"},
            ]),
            "Fleet default stays at 2/day until this ships. Most specific wins: per-project > per-agent > global_default. Mention wakes exempt but countable.",
            "normal",
            now,
            None,
            None,
            None,
            None,
            json.dumps({"kind": "design_decision", "card": "dec-sfdooy"}),
        ),
    )
    await store._db.commit()
    decision = await store.get("dec-sfdooy")
    assert decision is not None
    assert decision["status"] == "pending"

    updated = await store.answer("dec-sfdooy", "approve", answered_by="admin", source="in_app")
    assert updated is not None
    assert updated["status"] == "answered"
    answer_value = updated["answer"]
    if isinstance(answer_value, str):
        answer_value = json.loads(answer_value)
    assert answer_value["value"] == "approve"


@pytest.mark.asyncio
async def test_create_decision_notification_enriches_data(client, app):
    notifs = app.state.notifications
    await notifs.close()
    await notifs.init()
    resp = await client.post("/api/decisions", json={
        "from_agent": "@taOS-dev",
        "question": "Pick engine",
        "type": "single_select",
        "options": [{"label": "A", "value": "a"}, {"label": "B", "value": "b"}],
    })
    assert resp.status_code == 200
    items = await notifs.list()
    assert len(items) == 1
    data = items[0]["data"]
    assert data["decision_type"] == "single_select"
    assert data["decision_id"] == resp.json()["id"]
    assert data["url"] == f"/decisions/{resp.json()['id']}"
    assert data["priority"] == "normal"
    assert data["from_agent"] == "@taOS-dev"
    assert data["kind"] == "decision"
    assert len(data["options"]) <= 4


# --------------------------------------------------------------------------- #
# tsk-u72wpc: decision notes
# --------------------------------------------------------------------------- #


@pytest.mark.asyncio
async def test_note_only_body_to_answer_route_rejected(client):
    """A note-only body to /answer 422s because value is required. This proves
    the gap: the client cannot use /answer as an annotation path."""
    resp = await client.post("/api/decisions", json={
        "from_agent": "@a", "question": "q", "type": "free_text",
    })
    d = resp.json()
    resp = await client.post(f"/api/decisions/{d['id']}/answer", json={"text": "just a note"})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_post_note_route_exists(client):
    """POST /api/decisions/{id}/note records a note and returns it. FAILS with
    404 before the route is implemented."""
    resp = await client.post("/api/decisions", json={
        "from_agent": "@a", "question": "q", "type": "free_text",
    })
    d = resp.json()
    resp = await client.post(f"/api/decisions/{d['id']}/note", json={"text": "a note"})
    assert resp.status_code == 200
    assert len(resp.json()["notes"]) == 1
    assert resp.json()["notes"][0]["text"] == "a note"


@pytest.mark.asyncio
async def test_note_empty_text_rejected(client):
    """An empty or whitespace-only note text is rejected with 400."""
    resp = await client.post("/api/decisions", json={
        "from_agent": "@a", "question": "q", "type": "free_text",
    })
    d = resp.json()
    for bad in ("", "   "):
        resp = await client.post(f"/api/decisions/{d['id']}/note", json={"text": bad})
        assert resp.status_code == 400


@pytest.mark.asyncio
async def test_device_bearer_can_note_gate_decision(client, app):
    """A device bearer may post a note on a gate-kind decision: a note carries
    no grant, so the phone notification-surface restriction from answer_decision
    does not apply. FAILS with 404 before the route is implemented."""
    admin_uid = _admin_uid(app)
    device = await _register_device(app, admin_uid)
    # Gate kinds are server-owned (tsk-mul5pa): raise it the way the internal
    # raiser does, not via POST /api/decisions.
    d = await app.state.decision_store.create(
        from_agent="agent-a",
        question="Agent agent-a wants to run code_exec (code-exec)",
        type="approve_deny",
        priority="blocking",
        user_id=admin_uid,
        metadata={SERVER_RAISED_KEY: True, "kind": "execution_gate", "agent_name": "agent-a",
                  "action_class": "code-exec", "tool": "code_exec"},
    )
    resp = await client.post(
        f"/api/decisions/{d['id']}/note",
        json={"text": "checking this"},
        headers=_bearer(device["scoped_token"]),
    )
    assert resp.status_code == 200
    assert len(resp.json()["notes"]) == 1


@pytest.mark.asyncio
async def test_note_on_answered_decision_preserves_state(client):
    """Posting a note on an answered decision must not change status, answer
    or answered_at. FAILS with 404 before the route is implemented."""
    resp = await client.post("/api/decisions", json={
        "from_agent": "@a", "question": "q", "type": "free_text",
    })
    d = resp.json()
    await client.post(f"/api/decisions/{d['id']}/answer", json={"value": "yes"})
    answered = await client.get(f"/api/decisions/{d['id']}")
    answered = answered.json()
    before_status = answered["status"]
    before_answer = json.dumps(answered["answer"], sort_keys=True)
    before_answered_at = answered["answered_at"]

    resp = await client.post(f"/api/decisions/{d['id']}/note", json={"text": "after answer"})
    assert resp.status_code == 200

    after = await client.get(f"/api/decisions/{d['id']}")
    after = after.json()
    assert after["status"] == before_status
    assert json.dumps(after["answer"], sort_keys=True) == before_answer
    assert after["answered_at"] == before_answered_at


@pytest.mark.asyncio
async def test_notes_appear_in_get_and_list(client):
    """Notes are returned from GET /api/decisions/{id} and list."""
    resp = await client.post("/api/decisions", json={
        "from_agent": "@a", "question": "q", "type": "free_text",
    })
    d = resp.json()
    await client.post(f"/api/decisions/{d['id']}/note", json={"text": "first"})
    await client.post(f"/api/decisions/{d['id']}/note", json={"text": "second"})

    got = await client.get(f"/api/decisions/{d['id']}")
    assert got.status_code == 200
    notes = got.json()["notes"]
    assert len(notes) == 2
    assert [n["text"] for n in notes] == ["first", "second"]

    items = await client.get("/api/decisions?status=pending")
    assert items.status_code == 200
    d2 = next(x for x in items.json()["items"] if x["id"] == d["id"])
    assert len(d2["notes"]) == 2


@pytest.mark.asyncio
async def test_note_publishes_event(client, monkeypatch):
    """Posting a note publishes a decision.note event on the owner's channel."""
    from tinyagentos.events.bus import EventBus

    import tinyagentos.routes.decisions as dmod

    monkeypatch.setattr(dmod.httpx, "AsyncClient", _NoOpAsyncClient)

    app = client._transport.app
    bus = EventBus()
    app.state.event_bus = bus

    resp = await client.post("/api/decisions", json={
        "from_agent": "@taOS-dev", "question": "q", "type": "approve_deny",
    })
    did = resp.json()["id"]
    owner = (await app.state.decision_store.get(did))["user_id"]
    assert owner
    owner_q = await bus.subscribe(f"user:{owner}")

    resp = await client.post(f"/api/decisions/{did}/note", json={"text": "note"})
    assert resp.status_code == 200

    ev = owner_q.get_nowait()
    assert ev.kind == "decision.note"
    assert ev.payload["decision_id"] == did


@pytest.mark.asyncio
async def test_project_create_approve_refuses_auth_request_when_accepted_returns_none(
    client, monkeypatch, tmp_path
):
    """When set_decision('accepted') returns None, the auth request is refused
    and the agent gets a specific failure reply, not the generic 'approve'."""
    import tinyagentos.routes.decisions as dmod

    routed_calls = []

    async def recording_route(decision, value, note=None):
        routed_calls.append((decision.get("id"), value))
        return None

    monkeypatch.setattr(dmod, "_route_answer_to_agent", recording_route)

    app = client._transport.app

    from tinyagentos.auth_requests_store import AuthRequestsStore
    from tinyagentos.agent_grants_store import AgentGrantsStore
    from tinyagentos.projects.project_store import ProjectStore

    auth_store = AuthRequestsStore(tmp_path / "auth-refused-none.db")
    await auth_store.init()
    pstore = ProjectStore(tmp_path / "projects-refused-none.db")
    await pstore.init()
    grants = AgentGrantsStore(tmp_path / "grants-refused-none.db")
    await grants.init()

    monkeypatch.setattr(app.state, "auth_requests", auth_store)
    monkeypatch.setattr(app.state, "project_store", pstore)
    monkeypatch.setattr(app.state, "agent_grants", grants)

    auth_request = await auth_store.create(
        identity_claim="@agent-a",
        framework="openclaw",
        requested_scopes=[],
        requested_skills=[],
        reason="",
        kind="project_create",
        requested_project_name="Test Project",
        requested_project_slug="test-refused-none",
        purpose="test",
    )
    auth_request_id = auth_request["id"]

    d = await app.state.decision_store.create(
        from_agent="@agent-a",
        question="Create test project?",
        type="approve_deny",
        user_id="u",
        metadata={
            dmod.SERVER_RAISED_KEY: True,
            "kind": "project_create",
            "auth_request_id": auth_request_id,
            "requested_name": "Test Project",
            "requested_slug": "test-refused-none",
            "from_agent": "@agent-a",
        },
    )

    original_set_decision = auth_store.set_decision

    async def fake_set_decision(request_id, status, **kwargs):
        if status == "accepted":
            return None
        return await original_set_decision(request_id, status, **kwargs)

    monkeypatch.setattr(auth_store, "set_decision", fake_set_decision)

    resp = await client.post(f"/api/decisions/{d['id']}/answer", json={"value": "approve"})
    assert resp.status_code == 200, resp.text

    auth_record = await auth_store.get(auth_request_id)
    assert auth_record["status"] == "refused", f"expected refused, got {auth_record['status']}"

    generic_routed = any(
        v == "approve" for did, v in routed_calls if did == d["id"]
    )
    assert not generic_routed, f"generic approve was routed: {routed_calls}"


@pytest.mark.asyncio
async def test_project_create_grant_failure_routes_specific_reply_and_deletes_project(
    client, monkeypatch, tmp_path
):
    """When add_grant raises, the agent gets a specific failure reply mentioning
    failure, the project is deleted, and the generic 'approve' is not sent."""
    import tinyagentos.routes.decisions as dmod

    routed_calls = []

    async def recording_route(decision, value, note=None):
        routed_calls.append((decision.get("id"), value))
        return None

    monkeypatch.setattr(dmod, "_route_answer_to_agent", recording_route)

    app = client._transport.app

    from tinyagentos.auth_requests_store import AuthRequestsStore
    from tinyagentos.agent_grants_store import AgentGrantsStore
    from tinyagentos.projects.project_store import ProjectStore

    auth_store = AuthRequestsStore(tmp_path / "auth-grant-fail.db")
    await auth_store.init()
    pstore = ProjectStore(tmp_path / "projects-grant-fail.db")
    await pstore.init()
    grants = AgentGrantsStore(tmp_path / "grants-grant-fail.db")
    await grants.init()

    monkeypatch.setattr(app.state, "auth_requests", auth_store)
    monkeypatch.setattr(app.state, "project_store", pstore)
    monkeypatch.setattr(app.state, "agent_grants", grants)

    auth_request = await auth_store.create(
        identity_claim="@agent-a",
        framework="openclaw",
        requested_scopes=[],
        requested_skills=[],
        reason="",
        kind="project_create",
        requested_project_name="Test Project",
        requested_project_slug="test-grant-fail",
        purpose="test",
    )
    auth_request_id = auth_request["id"]

    d = await app.state.decision_store.create(
        from_agent="@agent-a",
        question="Create test project?",
        type="approve_deny",
        user_id="u",
        metadata={
            dmod.SERVER_RAISED_KEY: True,
            "kind": "project_create",
            "auth_request_id": auth_request_id,
            "requested_name": "Test Project",
            "requested_slug": "test-grant-fail",
            "from_agent": "@agent-a",
        },
    )

    async def failing_add_grant(*args, **kwargs):
        raise RuntimeError("simulated grant failure")

    monkeypatch.setattr(grants, "add_grant", failing_add_grant)

    resp = await client.post(f"/api/decisions/{d['id']}/answer", json={"value": "approve"})
    assert resp.status_code == 200, resp.text

    auth_record = await auth_store.get(auth_request_id)
    assert auth_record["status"] == "refused", f"expected refused, got {auth_record['status']}"

    project = await pstore.get_project_by_slug("test-grant-fail")
    assert project is not None
    assert project.get("status") == "deleted", f"expected deleted, got {project.get('status')}"

    generic_routed = any(
        v == "approve" for did, v in routed_calls if did == d["id"]
    )
    assert not generic_routed, f"generic approve was routed: {routed_calls}"

    failure_routed = any(
        "fail" in str(v).lower() for did, v in routed_calls if did == d["id"]
    )
    assert failure_routed, f"no failure reply was routed: {routed_calls}"


# --------------------------------------------------------------------------- #
# tsk-5dulr5: asker-side withdraw (session path)
# --------------------------------------------------------------------------- #


def _member_client(app, username: str = "member"):
    """A non-admin session client (cookie auth) for a fresh member user."""
    from httpx import ASGITransport, AsyncClient
    from taos_test_csrf import csrf_event_hooks

    auth = app.state.auth
    invite_code = auth.add_user_invite(username, invited_by_username="admin")
    auth.complete_invite(
        username=username,
        invite_code=invite_code,
        full_name="Member User",
        email=f"{username}@test.local",
        password="memberpass1",
    )
    uid = auth.find_user(username)["id"]
    token = auth.create_session(user_id=uid, long_lived=True)
    return AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        cookies={"taos_session": token},
        event_hooks=csrf_event_hooks(),
    )


async def _new_pending(client, question="still needed?"):
    resp = await client.post("/api/decisions", json={
        "from_agent": "@taOS-dev", "question": question, "type": "approve_deny",
    })
    assert resp.status_code == 200, resp.text
    return resp.json()["id"]


async def _governance_events(app, decision_id):
    ts = await app.state.trace_registry.get("taos-governance")
    events = await ts.list(kind="governance", limit=200)
    return [
        e["payload"] for e in events
        if isinstance(e.get("payload"), dict)
        and e["payload"].get("decision_id") == decision_id
    ]


@pytest.mark.asyncio
async def test_withdraw_session_owner_leaves_pending_keeps_history(client, app, tmp_data_dir):
    from tinyagentos.trace_store import TraceStoreRegistry
    app.state.trace_registry = TraceStoreRegistry(tmp_data_dir)
    try:
        did = await _new_pending(client)
        resp = await client.post(
            f"/api/decisions/{did}/withdraw", json={"reason": "moot: satisfied by dec-other"}
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["status"] == "withdrawn"
        assert body["withdraw_reason"] == "moot: satisfied by dec-other"
        assert body["withdrawn_by"] == _admin_uid(app)

        pending = (await client.get("/api/decisions?status=pending")).json()["items"]
        assert all(d["id"] != did for d in pending)
        withdrawn = (await client.get("/api/decisions?status=withdrawn")).json()["items"]
        assert [d["id"] for d in withdrawn] == [did]
        got = (await client.get(f"/api/decisions/{did}")).json()
        assert got["status"] == "withdrawn"
        assert got["withdraw_reason"] == "moot: satisfied by dec-other"

        events = await _governance_events(app, did)
        assert len(events) == 1, events
        ev = events[0]
        assert ev["action"] == "decision-withdraw"
        assert ev["before_status"] == "pending" and ev["after_status"] == "withdrawn"
        assert ev["actor_user_id"] == _admin_uid(app)
        assert ev["canonical_id"] == "@taOS-dev"
        assert ev["reason"] == "moot: satisfied by dec-other"
        assert ev["via"] == "session"
    finally:
        await app.state.trace_registry.close_all()
        app.state.trace_registry = None


@pytest.mark.asyncio
@pytest.mark.parametrize("payload", [{"reason": ""}, {"reason": "   "}, {}])
async def test_withdraw_requires_reason(client, payload):
    did = await _new_pending(client)
    resp = await client.post(f"/api/decisions/{did}/withdraw", json=payload)
    assert resp.status_code == 400, resp.text
    got = (await client.get(f"/api/decisions/{did}")).json()
    assert got["status"] == "pending"


@pytest.mark.asyncio
async def test_withdraw_answered_decision_409(client):
    did = await _new_pending(client)
    resp = await client.post(f"/api/decisions/{did}/answer", json={"value": "approve"})
    assert resp.status_code == 200, resp.text
    resp = await client.post(f"/api/decisions/{did}/withdraw", json={"reason": "moot"})
    assert resp.status_code == 409, resp.text
    got = (await client.get(f"/api/decisions/{did}")).json()
    assert got["status"] == "answered"
    assert got.get("withdraw_reason") is None


@pytest.mark.asyncio
async def test_withdraw_already_withdrawn_409(client):
    did = await _new_pending(client)
    resp = await client.post(f"/api/decisions/{did}/withdraw", json={"reason": "moot"})
    assert resp.status_code == 200, resp.text
    resp = await client.post(f"/api/decisions/{did}/withdraw", json={"reason": "again"})
    assert resp.status_code == 409, resp.text
    # A withdrawn decision cannot be answered afterwards either.
    resp = await client.post(f"/api/decisions/{did}/answer", json={"value": "approve"})
    assert resp.status_code == 409, resp.text
    got = (await client.get(f"/api/decisions/{did}")).json()
    assert got["status"] == "withdrawn" and got["withdraw_reason"] == "moot"


@pytest.mark.asyncio
async def test_withdraw_by_non_owner_session_refused(client, app):
    """Refusing direction: a non-admin session user who is not the decision's
    owner cannot withdraw it (404, no existence oracle), and it stays pending."""
    did = await _new_pending(client)  # owned by the admin session
    async with _member_client(app) as mc:
        resp = await mc.post(f"/api/decisions/{did}/withdraw", json={"reason": "not mine"})
    assert resp.status_code == 404, resp.text
    assert resp.json() == {"error": "not found"}
    got = await app.state.decision_store.get(did)
    assert got["status"] == "pending"
    assert got["withdraw_reason"] is None


@pytest.mark.asyncio
async def test_withdraw_unknown_decision_404(client):
    resp = await client.post("/api/decisions/dec-nope/withdraw", json={"reason": "x"})
    assert resp.status_code == 404, resp.text


@pytest.mark.asyncio
async def test_withdraw_device_bearer_refused(client, app):
    """A device bearer is a notification surface, not the asker: the withdraw
    route is not on the device allowlist, so it never authenticates."""
    admin_uid = _admin_uid(app)
    device = await _register_device(app, admin_uid)
    d = await _decision_for_user(app, admin_uid)
    async with _bearer_only_client(app, device["scoped_token"]) as bc:
        resp = await bc.post(f"/api/decisions/{d['id']}/withdraw", json={"reason": "x"})
    assert resp.status_code == 401, resp.text
    assert (await app.state.decision_store.get(d["id"]))["status"] == "pending"


@pytest.mark.asyncio
async def test_project_create_approve_creates_a2a_channel(client, monkeypatch, tmp_path):
    """taOS #2115: approving a project_create decision must create the project's
    A2A channel, not just the project row."""
    import tinyagentos.routes.decisions as dmod

    app = client._transport.app

    from tinyagentos.auth_requests_store import AuthRequestsStore
    from tinyagentos.agent_grants_store import AgentGrantsStore
    from tinyagentos.projects.project_store import ProjectStore
    from tinyagentos.chat.channel_store import ChatChannelStore
    from tinyagentos.projects.a2a import A2A_KIND

    auth_store = AuthRequestsStore(tmp_path / "auth-a2a.db")
    await auth_store.init()
    pstore = ProjectStore(tmp_path / "projects-a2a.db")
    await pstore.init()
    grants = AgentGrantsStore(tmp_path / "grants-a2a.db")
    await grants.init()
    channels = ChatChannelStore(tmp_path / "chat-a2a.db")
    await channels.init()

    monkeypatch.setattr(app.state, "auth_requests", auth_store)
    monkeypatch.setattr(app.state, "project_store", pstore)
    monkeypatch.setattr(app.state, "agent_grants", grants)
    monkeypatch.setattr(app.state, "chat_channels", channels)
    # No-op the agent reply routing; we only care about the channel.
    async def _noop_route(decision, value, note=None):
        return None
    monkeypatch.setattr(dmod, "_route_answer_to_agent", _noop_route)

    auth_request = await auth_store.create(
        identity_claim="@agent-a",
        framework="openclaw",
        requested_scopes=[],
        requested_skills=[],
        reason="",
        kind="project_create",
        requested_project_name="A2A Test Project",
        requested_project_slug="a2a-test-project",
        purpose="test",
    )

    d = await app.state.decision_store.create(
        from_agent="@agent-a",
        question="Create test project?",
        type="approve_deny",
        user_id="u",
        metadata={
            dmod.SERVER_RAISED_KEY: True,
            "kind": "project_create",
            "auth_request_id": auth_request["id"],
            "requested_name": "A2A Test Project",
            "requested_slug": "a2a-test-project",
            "from_agent": "@agent-a",
        },
    )

    resp = await client.post(f"/api/decisions/{d['id']}/answer", json={"value": "approve"})
    assert resp.status_code == 200, resp.text

    # Find the created project and check its A2A channel exists.
    projects = await pstore.list_projects(status="active")
    created = [p for p in projects if p["slug"] == "a2a-test-project"]
    assert len(created) == 1, f"expected one project, got {len(created)}"
    project_id = created[0]["id"]

    all_channels = await channels.list_channels(project_id=project_id)
    a2a = [c for c in all_channels if (c.get("settings") or {}).get("kind") == A2A_KIND]
    assert len(a2a) == 1, f"expected one A2A channel, got {len(a2a)}"

    await channels.close()
    await grants.close()
    await pstore.close()
    await auth_store.close()
