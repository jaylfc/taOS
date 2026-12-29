"""GET /api/events: a person reads their own events, an admin all (tsk-gs5qe4)."""

from __future__ import annotations

import pytest

from tinyagentos.events import SystemEvent, emit_event


def _event(target: str, n: int, kind: str = "agent.list.changed") -> SystemEvent:
    return SystemEvent(kind=kind, source="todo", targets=[target], payload={"n": n}, ts=float(n))


@pytest.mark.asyncio
async def test_a_list_change_is_in_the_trace_of_its_person_only(env, as_person):
    app = env["app"]
    person, user = await as_person(app, "member")
    stranger, _ = await as_person(app, "stranger")
    agent = await app.state.agent_registry.register(
        framework="none", display_name="Mine", user_id=user["id"]
    )
    async with person, stranger:
        r = await person.post(
            f"/api/agents/{agent['canonical_id']}/list/items", json={"text": "x"}
        )
        assert r.status_code == 200, r.text
        counts = {}
        for name, client in (("person", person), ("stranger", stranger), ("admin", env["owner_client"])):
            for query in ("", "?kind=agent.list.changed"):
                resp = await client.get(f"/api/events{query}")
                assert resp.status_code == 200, resp.text
                body = resp.json()
                assert body["count"] == len(body["events"])
                counts[name, query] = sum(
                    e["payload"].get("item_id") == r.json()["id"] for e in body["events"]
                )
    assert {name for (name, _q), n in counts.items() if n} == {"person", "admin"}
    assert [n for (name, _q), n in counts.items() if name != "stranger"] == [1, 1, 1, 1]


@pytest.mark.asyncio
async def test_the_limit_counts_only_the_persons_own_events(env, as_person):
    app = env["app"]
    person, user = await as_person(app, "member")
    await emit_event(app.state, _event(f"user:{user['id']}", 1))
    # Newer events of others, of the whole system, and one whose id only begins alike.
    for n, target in enumerate((f"user:{user['id']}0", "user:someone-else", "user", "broadcast"), 2):
        await emit_event(app.state, _event(target, n))
    async with person:
        own = (await person.get("/api/events?limit=1")).json()["events"]
    assert [e["payload"]["n"] for e in own] == [1]
    admin = (await env["owner_client"].get("/api/events?kind=agent.list.changed")).json()["events"]
    assert [e["payload"]["n"] for e in admin] == [5, 4, 3, 2, 1]


@pytest.mark.asyncio
async def test_the_one_password_install_keeps_the_whole_trace(env, as_person, monkeypatch):
    """Such an install has no accounts; its one person is the owner of it."""
    from tinyagentos import auth_context

    await emit_event(env["app"].state, _event("user", 1))
    person, _user = await as_person(env["app"], "member")
    async with person:
        url = "/api/events?kind=agent.list.changed"
        assert (await person.get(url)).json()["count"] == 0
        monkeypatch.setattr(auth_context, "is_legacy_owner", lambda _r: True)
        assert (await person.get(url)).json()["count"] == 1
