"""Per-person agent view: names, labels, colours, and what a write must not touch."""
from __future__ import annotations

import json

import pytest

pytest_plugins = ["agent_view_helpers"]

from agent_view_helpers import (
    _by_id,
    _owned_world,
    _register_agent,
    _view,
    dump_view_db,
)


@pytest.mark.asyncio
class TestRules:
    async def test_name_label_colour_rules(self, view_client):
        world = await _owned_world(view_client)
        cid = world["owner"]

        r = await view_client.patch(f"/api/agents/view/agents/{cid}", json={"shown_name": "x" * 41})
        assert r.status_code == 400
        r = await view_client.patch(f"/api/agents/view/agents/{cid}", json={"shown_name": "x" * 40})
        assert r.status_code == 200
        r = await view_client.patch(f"/api/agents/view/agents/{cid}", json={"colour": "chartreuse"})
        assert r.status_code == 400
        r = await view_client.patch(f"/api/agents/view/agents/{cid}", json={"shown_name": ""})
        assert r.status_code == 200
        by_id = _by_id(await _view(view_client))
        assert by_id[cid]["shown_name"] == "Owner Agent"

        r = await view_client.post("/api/agents/view/labels", json={"text": "y" * 17})
        assert r.status_code == 400
        r = await view_client.post("/api/agents/view/labels", json={"text": "ok", "colour": "neon"})
        assert r.status_code == 400
        ids = []
        for i in range(5):
            ids.append((await view_client.post("/api/agents/view/labels", json={"text": f"l{i}"})).json()["labels"][-1]["id"])
        r = await view_client.patch(f"/api/agents/view/agents/{cid}", json={"labels": ids})
        assert r.status_code == 200
        r6 = await view_client.post("/api/agents/view/labels", json={"text": "sixth"})
        assert r6.status_code == 200
        r = await view_client.patch(
            f"/api/agents/view/agents/{cid}", json={"labels": ids + [r6.json()["labels"][-1]["id"]]},
        )
        assert r.status_code == 400

    async def test_control_and_bidi_chars_rejected(self, view_client):
        world = await _owned_world(view_client)
        cid = world["owner"]
        r = await view_client.patch(f"/api/agents/view/agents/{cid}", json={"shown_name": "a\u202eb"})
        assert r.status_code == 400
        r = await view_client.post("/api/agents/view/labels", json={"text": "a\x00b"})
        assert r.status_code == 400

    async def test_lone_surrogate_is_refused_and_stored_nowhere(self, view_client):
        world = await _owned_world(view_client)
        cid = world["owner"]
        store = view_client._app.state.agent_view
        before = await dump_view_db(store)
        lone = "a\ud800b"

        async def post_json(method, url, payload):
            # json.dumps escapes the surrogate as ASCII \\ud800. httpx's json=
            # argument encodes the raw character and cannot leave the client.
            raw = json.dumps(payload).encode()
            return await getattr(view_client, method)(
                url, content=raw, headers={"content-type": "application/json"},
            )

        r = await post_json("patch", f"/api/agents/view/agents/{cid}", {"shown_name": lone})
        assert r.status_code == 400, r.text
        r = await post_json("post", "/api/agents/view/groups", {"name": lone})
        assert r.status_code == 400, r.text
        r = await post_json("post", "/api/agents/view/labels", {"text": lone})
        assert r.status_code == 400, r.text
        assert await dump_view_db(store) == before

    @pytest.mark.parametrize("mark", ["\x80", "\x9b", "\x9f"])
    async def test_c1_control_characters_are_refused(self, view_client, mark):
        world = await _owned_world(view_client)
        store = view_client._app.state.agent_view
        before = await dump_view_db(store)
        text = f"a{mark}b"
        r = await view_client.patch(f"/api/agents/view/agents/{world['owner']}", json={"shown_name": text})
        assert r.status_code == 400, r.text
        r = await view_client.post("/api/agents/view/groups", json={"name": text})
        assert r.status_code == 400, r.text
        r = await view_client.post("/api/agents/view/labels", json={"text": text})
        assert r.status_code == 400, r.text
        assert await dump_view_db(store) == before

    async def test_blank_shown_name_is_null_and_own_name_is_returned(self, view_client):
        world = await _owned_world(view_client)
        cid = world["owner"]
        r = await view_client.patch(f"/api/agents/view/agents/{cid}", json={"shown_name": "Nick"})
        assert r.status_code == 200, r.text
        agent = _by_id(r.json())[cid]
        assert agent["shown_name"] == "Nick"
        assert agent["own_name"] == "Owner Agent"
        assert agent["renamed"] is True
        r = await view_client.patch(f"/api/agents/view/agents/{cid}", json={"shown_name": "   "})
        assert r.status_code == 200, r.text
        agent = _by_id(await _view(view_client))[cid]
        assert agent["shown_name"] == "Owner Agent"
        assert agent["own_name"] == "Owner Agent"
        assert agent["renamed"] is False
        rows = await view_client._app.state.agent_view.all_rows(view_client._test_admin_uid)
        stored = next(row for row in rows if row["agent_id"] == cid)
        assert stored["shown_name"] is None


@pytest.mark.asyncio
class TestLabelsAndIntegrity:
    async def test_delete_label_leaves_agents(self, view_client):
        world = await _owned_world(view_client)
        cid = world["owner"]
        lab = (await view_client.post("/api/agents/view/labels", json={"text": "tag"})).json()["labels"][0]
        r = await view_client.patch(f"/api/agents/view/agents/{cid}", json={"labels": [lab["id"]]})
        assert r.status_code == 200
        assert lab["id"] in next(a for a in r.json()["agents"] if a["agent_id"] == cid)["labels"]
        r = await view_client.delete(f"/api/agents/view/labels/{lab['id']}")
        assert r.status_code == 200
        after = next(a for a in r.json()["agents"] if a["agent_id"] == cid)
        assert lab["id"] not in after["labels"]

    async def test_registry_handle_and_grants_byte_identical(self, view_client):
        app = view_client._app
        world = await _owned_world(view_client)
        registry = app.state.agent_registry
        grants = app.state.agent_grants

        async def snap():
            rows = {}
            for cid in (world["owner"], world["member"]):
                rec = await registry.get(cid)
                rows[cid] = {
                    k: rec.get(k)
                    for k in ("canonical_id", "display_name", "handle", "user_id",
                              "status", "capabilities", "role", "title")
                }
                rows[cid]["grants"] = await grants.list_grants(cid)
            return rows

        before = await snap()
        cid = world["owner"]
        await view_client.patch(f"/api/agents/view/agents/{cid}", json={"shown_name": "Renamed", "colour": "red"})
        await view_client.post("/api/agents/view/groups", json={"name": "G", "agents": [cid]})
        await view_client.post("/api/agents/view/labels", json={"text": "t"})
        await view_client.put("/api/agents/view/layout", json={
            "revision": (await _view(view_client))["revision"],
            "groups": [], "ungrouped": [cid],
        })
        assert before == await snap()

    async def test_restart_keeps_the_view(self, view_client):
        world = await _owned_world(view_client)
        cid = world["owner"]
        await view_client.patch(f"/api/agents/view/agents/{cid}", json={"shown_name": "Persisted"})
        store = view_client._app.state.agent_view
        await store.close()
        await store.init()
        assert _by_id(await _view(view_client))[cid]["shown_name"] == "Persisted"


@pytest.mark.asyncio
async def test_group_name_cap_and_person_label_cap(view_client):
    await _owned_world(view_client)
    r = await view_client.post("/api/agents/view/groups", json={"name": "g" * 24})
    assert r.status_code == 200, r.text
    r = await view_client.post("/api/agents/view/groups", json={"name": "g" * 25})
    assert r.status_code == 400
    for i in range(50):
        r = await view_client.post("/api/agents/view/labels", json={"text": f"l{i}"})
        assert r.status_code == 200, r.text
    r = await view_client.post("/api/agents/view/labels", json={"text": "one-too-many"})
    assert r.status_code == 400


@pytest.mark.asyncio
async def test_view_route_not_swallowed_by_agent_named_view(view_client):
    """An agent literally named 'view' must not capture /api/agents/view."""
    app = view_client._app
    cid, _ = await _register_agent(
        app, display_name="View Agent", handle="@view", user_id=view_client._test_admin_uid
    )
    r = await view_client.get("/api/agents/view")
    assert r.status_code == 200, r.text
    body = r.json()
    assert "revision" in body and "agents" in body and "groups" in body and "labels" in body
    assert not (set(body) == {"canonical_id", "handle", "display_name"})
    r2 = await view_client.get(f"/api/agents/registry/{cid}")
    assert r2.status_code == 200
    # own_name is part of the view, even for an agent whose handle is view.
    assert "own_name" in _by_id(body)[cid]
    assert json.dumps(body)


def test_taosctl_view_subcommands_send_the_right_request(monkeypatch):
    from tinyagentos.cli.taosctl import __main__ as cli_main

    class _Fake:
        def __init__(self):
            self.calls = []

        def get(self, path, params=None):
            self.calls.append(("GET", path, None))
            return {
                "groups": [{"id": 1, "name": "G", "colour": "red"}],
                "labels": [{"id": 2, "text": "Hello", "colour": "blue", "position": 0}],
            }

        def post(self, path, body=None, params=None, json=None):
            self.calls.append(("POST", path, body if body is not None else json))
            return {"ok": True}

        def patch(self, path, body=None, json=None):
            self.calls.append(("PATCH", path, body if body is not None else json))
            return {"ok": True}

        def delete(self, path, params=None):
            self.calls.append(("DELETE", path, None))
            return {"ok": True}

    fake = _Fake()
    monkeypatch.setattr(cli_main, "TaosClient", lambda **k: fake)
    rendered = []

    def _render(data, as_json=False):
        rendered.append(data)

    monkeypatch.setattr(cli_main.output, "render", _render)

    def run(argv):
        rendered.clear()
        before = len(fake.calls)
        assert cli_main.main(argv) == 0
        new_calls = fake.calls[before:]
        return (rendered[-1] if rendered else None), new_calls

    expect = [
        (["agents", "view", "list"], ("GET", "/api/agents/view", None), None),
        (["agents", "view", "groups", "list"], ("GET", "/api/agents/view", None), None),
        (["agents", "view", "labels", "list"], ("GET", "/api/agents/view", None),
         [{"id": 2, "name": "Hello", "colour": "blue"}]),
        (["agents", "view", "groups", "create", "Team", "--colour", "red", "--agent", "a/1", "--agent", "b"],
         ("POST", "/api/agents/view/groups", {"name": "Team", "colour": "red", "agents": ["a/1", "b"]}), None),
        (["agents", "view", "groups", "rename", "12", "Squad"],
         ("PATCH", "/api/agents/view/groups/12", {"name": "Squad"}), None),
        (["agents", "view", "groups", "colour", "12", "teal"],
         ("PATCH", "/api/agents/view/groups/12", {"colour": "teal"}), None),
        (["agents", "view", "groups", "delete", "12"], ("DELETE", "/api/agents/view/groups/12", None), None),
        (["agents", "view", "labels", "create", "Hello", "--colour", "blue"],
         ("POST", "/api/agents/view/labels", {"text": "Hello", "colour": "blue"}), None),
        (["agents", "view", "labels", "rename", "3", "Later"],
         ("PATCH", "/api/agents/view/labels/3", {"text": "Later"}), None),
        (["agents", "view", "labels", "colour", "3", "pink"],
         ("PATCH", "/api/agents/view/labels/3", {"colour": "pink"}), None),
        (["agents", "view", "labels", "delete", "3"], ("DELETE", "/api/agents/view/labels/3", None), None),
        (["agents", "view", "labels", "set", "ag/1", "4", "5"],
         ("PATCH", "/api/agents/view/agents/ag%2F1", {"labels": [4, 5]}), None),
        (["agents", "view", "rename", "a b/c", "N"],
         ("PATCH", "/api/agents/view/agents/a%20b%2Fc", {"shown_name": "N"}), None),
        (["agents", "view", "colour", "a b", "red"],
         ("PATCH", "/api/agents/view/agents/a%20b", {"colour": "red"}), None),
        (["agents", "view", "hide", "a/b"], ("PATCH", "/api/agents/view/agents/a%2Fb", {"hidden": True}), None),
        (["agents", "view", "show", "a/b"], ("PATCH", "/api/agents/view/agents/a%2Fb", {"hidden": False}), None),
    ]
    for argv, call, returned in expect:
        result, new_calls = run(argv)
        assert new_calls == [call]
        if returned is not None:
            assert result == returned

