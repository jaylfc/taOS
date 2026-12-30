"""Every list change tells the owner and taOSmd, and answers reopen items
(tsk-2g3oow review round 3), through the real routes."""
from __future__ import annotations

import asyncio

import pytest
import pytest_asyncio

from .conftest import registry_client


class _Memory:
    """What reaches the taOSmd service through the controller's http client."""

    def __init__(self) -> None:
        self.lines: list[str] = []

    async def post(self, url, json=None, **_kw):
        if url.endswith("/ingest"):
            self.lines.append(json["text"])

        class _Ok:
            status_code = 200

        return _Ok()


@pytest_asyncio.fixture
async def memory(env, monkeypatch):
    fake = _Memory()
    client = env["app"].state.http_client
    real_post = client.post

    async def post(url, *args, **kwargs):
        sent = kwargs.get("json") or {}
        if str(sent.get("source_id", "")).startswith("agent-list-"):
            return await fake.post(url, json=sent)
        return await real_post(url, *args, **kwargs)

    monkeypatch.setattr(client, "post", post)
    return fake


async def _effects(env, memory, expected: int) -> tuple[list[str], list[str]]:
    # The taOSmd line is posted by a background task: give it a moment.
    for _ in range(100):
        if len(memory.lines) >= expected:
            break
        await asyncio.sleep(0.05)
    r = await env["owner_client"].get("/api/events?kind=agent.list.changed")
    events = sorted(r.json()["events"], key=lambda e: (e["ts"], e["payload"]["version"]))
    return [e["payload"]["what"] for e in events], memory.lines


async def _call(client, skill: str, args: dict) -> dict:
    r = await client.post(f"/api/skill-exec/{skill}/call", json={"args": args})
    assert r.status_code == 200, f"{r.status_code} {r.text}"
    return r.json()


async def _asked_item(env, asker: str) -> tuple[dict, dict]:
    store = env["store"]
    decision = await env["app"].state.decision_store.create(
        from_agent=asker, question="blue?", type="approve_deny",
        user_id=env["owner_user"]["id"])
    item = await store.add_item(agent_id=env["cid_a"], text="paint",
                                added_by=env["cid_a"], question_id=decision["id"])
    item = await store.change_item(item["id"], by=env["cid_a"],
                                   base_version=item["version"], state="asks")
    return decision, item


# -- point 12 -----------------------------------------------------------------


@pytest.mark.asyncio
async def test_the_three_writing_tools_tell_owner_and_memory(env, memory):
    for skill in ("list_add", "list_change", "list_order"):
        await env["app"].state.skills.assign_skill("agent-a", skill)
    a = env["a"]
    item = (await _call(a, "list_add", {"text": "one"}))["item"]
    item = (await _call(a, "list_change", {
        "item_id": item["id"], "state": "working", "base_version": item["version"]}))["item"]
    assert (await _call(a, "list_order", {"items": [item["id"]]}))["ok"] is True
    whats, lines = await _effects(env, memory, 3)
    assert whats == ["added", "changed", "reordered"]
    assert lines == ["agent list added: one", "agent list changed: one",
                     "agent list reordered: one"]


# -- point 4 ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_reopened_item_tells_owner_and_memory(env, memory):
    decision, item = await _asked_item(env, env["cid_a"])
    r = await env["owner_client"].post(
        f"/api/decisions/{decision['id']}/answer", json={"value": "approve"})
    assert r.status_code == 200, r.text
    assert (await env["store"].get_item(item["id"]))["state"] == "open"
    whats, lines = await _effects(env, memory, 1)
    assert whats == ["changed"]
    assert lines == ["agent list changed: paint"]


# -- point 8 ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_the_agents_own_answer_reopens_the_item_and_again_on_a_repeat(env, memory):
    app, store = env["app"], env["store"]
    await app.state.agent_grants.add_grant(env["cid_a"], "decisions_write", project_id=None)
    decision, item = await _asked_item(env, env["cid_a"])
    url = f"/api/decisions/{decision['id']}/answer/agent"
    async with await registry_client(app, env["cid_a"]) as agent:
        r = await agent.post(url, json={"value": "approve"})
        assert r.status_code == 200, r.text
        now = await store.get_item(item["id"])
        assert now["state"] == "open"
        # Back in asks with the question already answered: the repeat reopens it.
        now = await store.change_item(item["id"], by=env["cid_a"],
                                      base_version=now["version"], state="asks")
        r = await agent.post(url, json={"value": "approve"})
        assert r.status_code == 200, r.text
    assert (await store.get_item(item["id"]))["state"] == "open"
    whats, _lines = await _effects(env, memory, 2)
    assert whats == ["changed", "changed"]
