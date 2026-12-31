"""What one person, or one agent, may see of another's: browser sessions, the
settings of tool servers, the tools of an agent."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from agent_view_helpers import _member_client, _register_agent, view_client  # noqa: F401

from tinyagentos.browser_sessions import BrowserSessionManager


def _member_id(app, name="member2"):
    return app.state.auth.find_user(name)["id"]


@pytest.mark.asyncio
async def test_a_member_sees_only_the_browsers_of_the_own_agents(view_client, app, tmp_path):  # noqa: F811
    mgr = app.state.browser_sessions = BrowserSessionManager(tmp_path / "sessions.db")
    await mgr.init()
    async with await _member_client(app) as member:
        await _register_agent(app, display_name="Mine", handle="mine", user_id=_member_id(app))
        await _register_agent(app, display_name="Other", handle="other", user_id="somebody-else")
        ids = {}
        for name in ("mine", "other"):
            ids[name] = (await mgr.create_session("agent", name, "about:blank", "default"))["id"]

        seen = {s["id"] for s in (await member.get("/api/browser/sessions")).json()["sessions"]}
        assert seen == {ids["mine"]}
        assert (await member.get(f"/api/browser/sessions/{ids['mine']}")).status_code == 200
        assert (await member.get(f"/api/browser/sessions/{ids['other']}")).status_code == 404
        # an administrator still sees both
        everything = {s["id"] for s in (await view_client.get("/api/browser/sessions")).json()["sessions"]}
        assert everything == set(ids.values())
    await mgr.close()


@pytest.mark.asyncio
async def test_the_list_of_tool_servers_shows_no_key(view_client, app):  # noqa: F811
    app.state.mcp_supervisor = SimpleNamespace(get_status=lambda _server: {"running": False})
    store = app.state.mcp_store
    if store._db is None:
        await store.init()
    await store.register_server(
        "files", "1", "stdio", {"env": {"TOKEN": "s3cret-value"}, "command": "x"}
    )
    async with await _member_client(app) as member:
        for person in (member, view_client):
            r = await person.get("/api/mcp/servers")
            assert r.status_code == 200 and "files" in r.text
            assert "s3cret-value" not in r.text
            assert r.json()["servers"][0]["config"]["command"] == "x"
    await store.close()


@pytest.mark.asyncio
async def test_an_agent_asks_for_its_own_tools_only(view_client, app):  # noqa: F811
    skills = app.state.skills
    if skills._db is None:
        await skills.init()
    _, token = await _register_agent(app, display_name="Me", handle="me", origin="external")
    await _register_agent(app, display_name="You", handle="you", origin="external")
    view_client.cookies.clear()
    head = {"Authorization": f"Bearer {token}"}
    for name, status in (("me", 200), ("you", 403), ("nobody", 403)):
        r = await view_client.get("/api/skill-exec/tools", params={"agent_name": name}, headers=head)
        assert r.status_code == status, (name, r.text)
