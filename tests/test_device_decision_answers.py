"""What a small (embedded) device may answer: an explicit list of ordinary
question kinds. Everything else is refused."""
from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

_TLS = "https://testserver:6974"

_OPTIONS = [{"label": "Yes", "value": "yes"}, {"label": "No", "value": "no"}]
_ORDINARY = [
    ("approve_deny", "approve", []),
    ("single_select", "yes", _OPTIONS),
    ("multi_select", ["yes"], _OPTIONS),
    ("free_text", "soon", []),
]
_REFUSED_KINDS = [
    "device_pairing", "execution_gate", "delegation_gate", "app_grant", "project_create",
    "collab_delegation_gate", "memory_store_convert", "shell_command", "node_signin_link",
    "collector_request",
    "something_new", "",
]
# System questions that carry no "kind".
_REFUSED_METADATA = [
    {"request_id": "crq-1", "canonical_id": "a", "image": None},
    {"share_id": "s1", "resource_type": "project", "permission": "write"},
    {"envelope_kind": "collab_invite", "invite_id": "i1"},
    {"_server_raised": True},
]


async def _setup(app, **metadata_kw):
    owner = app.state.auth.find_user("admin")["id"]
    device = await app.state.device_store.register(user_id=owner, platform="embedded")

    async def raise_one(type="approve_deny", options=(), metadata=None):
        return await app.state.decision_store.create(
            from_agent="@a", question="?", type=type, options=list(options),
            user_id=owner, metadata=metadata)

    async def answer(decision, value="approve"):
        async with AsyncClient(transport=ASGITransport(app=app), base_url=_TLS) as c:
            return await c.post(
                f"/api/decisions/{decision['id']}/answer", json={"value": value},
                headers={"Authorization": f"Bearer {device['scoped_token']}"})

    return raise_one, answer


async def _refused(app, response, decision):
    assert response.status_code == 403, response.text
    assert response.json()["error"].startswith("this device can only answer ordinary questions")
    assert (await app.state.decision_store.get(decision["id"]))["status"] == "pending"


@pytest.mark.asyncio
@pytest.mark.parametrize("type,value,options", _ORDINARY)
async def test_ordinary_questions_are_answered(client, app, type, value, options):
    raise_one, answer = await _setup(app)
    r = await answer(await raise_one(type, options), value)
    assert r.status_code == 200, r.text


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", _REFUSED_KINDS)
async def test_every_other_kind_is_refused(client, app, kind):
    raise_one, answer = await _setup(app)
    decision = await raise_one(metadata={"kind": kind, "_server_raised": True})
    await _refused(app, await answer(decision), decision)


@pytest.mark.asyncio
@pytest.mark.parametrize("metadata", _REFUSED_METADATA)
async def test_a_question_carrying_anything_else_is_refused(client, app, metadata):
    raise_one, answer = await _setup(app)
    decision = await raise_one(metadata=metadata)
    await _refused(app, await answer(decision), decision)


def test_an_unknown_question_type_is_not_ordinary():
    from tinyagentos.device_decisions import embedded_may_answer

    assert embedded_may_answer({"type": "free_text", "metadata": {}})
    assert not embedded_may_answer({"type": "signature", "metadata": {}})
    assert not embedded_may_answer({"metadata": {}})
    assert not embedded_may_answer({"type": "free_text", "metadata": "x"})


def test_every_server_owned_kind_is_covered():
    from tinyagentos.routes.decisions import GATE_DECISION_KINDS, SERVER_OWNED_KINDS

    assert set(SERVER_OWNED_KINDS) | set(GATE_DECISION_KINDS) <= set(_REFUSED_KINDS)


@pytest.mark.asyncio
async def test_the_signed_in_owner_still_answers_a_system_question(client, app):
    raise_one, _ = await _setup(app)
    decision = await raise_one(metadata={"something": "else"})
    r = await client.post(f"/api/decisions/{decision['id']}/answer", json={"value": "approve"})
    assert r.status_code == 200, r.text
