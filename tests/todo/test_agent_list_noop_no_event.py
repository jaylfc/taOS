"""tsk-viqom5 item 2: a PATCH on a list item that changes nothing must not
wake every open page and agent.

The store already treats a no-op change as a no-op: ``_collect_change``
compares each field to the stored one and returns no SET clauses when nothing
differs, so ``change_item`` returns the item unchanged (no version bump, no
history row). The ROUTE, however, emitted ``agent.list.changed`` unconditionally
after every PATCH, so an identical patch still fanned out to the person's event
stream and every connected page. The event must be skipped when the item did
not actually change.

Harness: the real app lifespan (tests/todo env), a real item, a real PATCH that
changes nothing, then the person's own ``/api/events`` trace (the same surface
test_agent_list_event_trace.py reads).
"""

from __future__ import annotations

import pytest


async def _events_for_item(app, client, item_id):
    # /api/events is the PERSON surface (the event targets user:{owner_id});
    # an agent bearer cannot read it, so the owner client reads the trace.
    resp = await client.get("/api/events?kind=agent.list.changed")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    return [e for e in body["events"] if e["payload"].get("item_id") == item_id]


@pytest.mark.asyncio
async def test_noop_patch_emits_no_event(env):
    """PATCH with the item's current values changes nothing: no event."""
    app = env["app"]
    cid = env["cid_a"]
    created = await env["a"].post(
        f"/api/agents/{cid}/list/items", json={"text": "task", "asked": "do the task"}
    )
    assert created.status_code == 200, created.text
    item = created.json()
    item_id = item["id"]

    # The create itself emits exactly one event for this item.
    before = await _events_for_item(app, env["owner_client"], item_id)
    assert len(before) == 1, f"create should emit one event, got {len(before)}"

    # A PATCH that changes nothing: same state (open -> open is refused, so
    # send the current text back verbatim and a position equal to the current
    # one is skipped by sending no position), same proof/reason absent.
    noop = {"text": item["text"], "base_version": item["version"]}
    resp = await env["a"].patch(f"/api/agents/{cid}/list/items/{item_id}", json=noop)
    assert resp.status_code == 200, resp.text

    after = await _events_for_item(app, env["owner_client"], item_id)
    assert len(after) == len(before), (
        f"a no-op PATCH must not emit an event: before={len(before)} after={len(after)}"
    )


@pytest.mark.asyncio
async def test_real_change_still_emits_one_event(env):
    """Guard: a change that DOES change something still emits exactly one."""
    app = env["app"]
    cid = env["cid_a"]
    created = await env["a"].post(
        f"/api/agents/{cid}/list/items", json={"text": "task", "asked": "do the task"}
    )
    item = created.json()
    item_id = item["id"]
    before = await _events_for_item(app, env["owner_client"], item_id)

    change = {"state": "done", "proof": "ok", "base_version": item["version"]}
    resp = await env["a"].patch(f"/api/agents/{cid}/list/items/{item_id}", json=change)
    assert resp.status_code == 200, resp.text

    after = await _events_for_item(app, env["owner_client"], item_id)
    assert len(after) == len(before) + 1, (
        f"a real change must emit exactly one event: before={len(before)} after={len(after)}"
    )