"""tsk-viqom5 item 3: a decision withdrawn by somebody other than its asker
shows the withdrawer as a bare id; it must carry a name beside it.

``withdrawn_by`` stores an actor id (a user id on the session path, an agent
canonical id on the agent path). The list, the one-decision view, the history
chain and DecisionsApp.tsx all rendered that raw id. The card asks for a name
beside it, resolved like ``from_name`` (the notification_labels helpers), in
all four surfaces.

This test pins the API contract: a withdrawn decision returned by list / one /
history carries ``withdrawn_by_name``, a human-readable name for the withdrawer
(not the bare id), resolved through the same agent-then-user lookup the
notification_labels helpers use. The SPA rendering is checked by the web type
check + the component reading ``withdrawn_by_name``.
"""

from __future__ import annotations

import pytest


async def _new_pending(client, question="still needed?"):
    resp = await client.post("/api/decisions", json={
        "from_agent": "@taOS-dev", "question": question, "type": "approve_deny",
    })
    assert resp.status_code == 200, resp.text
    return resp.json()["id"]


@pytest.mark.asyncio
async def test_withdrawn_decision_carries_a_withdrawer_name(client, app):
    """The admin withdraws (a user, not the asking agent): the response and the
    read-back surfaces name the withdrawer, not just the id."""
    did = await _new_pending(client)
    resp = await client.post(
        f"/api/decisions/{did}/withdraw", json={"reason": "moot: satisfied elsewhere"}
    )
    assert resp.status_code == 200, resp.text
    withdrawn_by = resp.json()["withdrawn_by"]
    assert withdrawn_by, "withdrawn_by must be set"

    # The withdraw response itself names the withdrawer.
    assert resp.json().get("withdrawn_by_name"), (
        "the withdraw response must carry a name beside withdrawn_by"
    )

    # The one-decision view names it.
    got = (await client.get(f"/api/decisions/{did}")).json()
    assert got.get("withdrawn_by_name"), "GET /api/decisions/{id} must name the withdrawer"

    # The list view names it.
    listed = (await client.get("/api/decisions?status=withdrawn")).json()["items"]
    row = next(d for d in listed if d["id"] == did)
    assert row.get("withdrawn_by_name"), "the list must name the withdrawer"

    # The history chain names it.
    hist = (await client.get(f"/api/decisions/{did}/history")).json()["items"]
    hrow = next(d for d in hist if d["id"] == did)
    assert hrow.get("withdrawn_by_name"), "the history must name the withdrawer"

    # The name is a NAME, not the bare id repeated.
    admin = app.state.auth.find_user("admin")
    name = resp.json()["withdrawn_by_name"]
    assert name and name != withdrawn_by, (
        f"withdrawn_by_name must resolve to a name, not echo the id ({withdrawn_by!r})"
    )
    assert name in (admin.get("full_name") or admin.get("username") or ""), (
        f"expected the admin's name, got {name!r}"
    )

@pytest.mark.asyncio
async def test_a_long_list_looks_every_name_up_once(monkeypatch):
    from tinyagentos import notification_labels as labels

    asked = []

    async def label(_state, actor_id):
        asked.append(actor_id)
        return actor_id.upper()

    monkeypatch.setattr(labels, "actor_label", label)
    named = await labels.with_asker_names_all(
        [{"from_agent": "a", "withdrawn_by": "b"}, {"from_agent": "a", "withdrawn_by": None}] * 50, None)
    assert asked == ["a", "b"]
    assert named[0]["withdrawn_by_name"] == "B" and "withdrawn_by_name" not in named[1]
