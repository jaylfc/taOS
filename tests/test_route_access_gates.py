"""Access gates for music, agent images, coding workspaces and shortcut launch.

Every case goes through the real AuthMiddleware: a chat-only member session and
a per-agent local token (which acts for the agent's registry owner, never admin).
"""
from __future__ import annotations

import os
import sqlite3
import stat
import uuid
from unittest.mock import patch

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from taos_test_csrf import csrf_event_hooks


@pytest_asyncio.fixture(autouse=True)
async def _stores(client):
    app = client._transport.app
    for attr in ("agent_registry", "coding_workspaces", "agent_grants"):
        store = getattr(app.state, attr, None)
        if store is not None and getattr(store, "_db", None) is None:
            await store.init()
    app.state._startup_complete = True
    yield


def _member(app, username: str, caps=("chat",)) -> dict:
    auth = app.state.auth
    rec = auth.find_user(username)
    if rec:
        return rec
    code = auth.add_user_invite(username, "admin")
    auth.complete_invite(username, code, username, "", "memberpass12345")
    data = auth._read_users()
    for u in data["users"]:
        if u.get("username") == username:
            u["capabilities"] = list(caps)
    auth._write_users(data)
    return auth.find_user(username)


def _session_client(app, username: str, caps=("chat",)) -> AsyncClient:
    rec = _member(app, username, caps)
    token = app.state.auth.create_session(user_id=rec["id"], long_lived=True)
    return AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test",
        cookies={"taos_session": token}, event_hooks=csrf_event_hooks(),
    )


async def _agent_client(app, owner_username: str, name: str) -> AsyncClient:
    """Client carrying the per-agent local token of an agent owned by that user."""
    owner = app.state.auth.find_user(owner_username)
    rec = await app.state.agent_registry.register(
        framework="none", display_name=name, user_id=owner["id"]
    )
    app.state.config.agents.append(
        {"name": name, "id": name, "host": "", "qmd_index": name,
         "registry_canonical_id": rec["canonical_id"], "framework": "none"}
    )
    token = app.state.auth.mint_agent_local_token(name)
    return AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    )


def _all_callers(app):
    """name -> client factory for the two hostile callers."""
    return {
        "member": lambda: _session_client(app, "chatmember"),
    }


# ---------------------------------------------------------------- music

@pytest.fixture
def fake_musicgpt(tmp_path, monkeypatch):
    bindir = tmp_path / "fakebin"
    bindir.mkdir()
    log = tmp_path / "argv.log"
    exe = bindir / "musicgpt"
    exe.write_text(
        "#!/bin/sh\n"
        f"for a in \"$@\"; do printf '%s\\n' \"$a\" >> {log}; done\n"
        "out=''\nprev=''\nfor a in \"$@\"; do [ \"$prev\" = \"--output\" ] && out=\"$a\"; prev=\"$a\"; done\n"
        "[ -n \"$out\" ] && printf RIFF > \"$out\"\nexit 0\n"
    )
    exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{bindir}:{os.environ['PATH']}")
    return log


@pytest.mark.asyncio
@pytest.mark.parametrize("who", ["member", "agent"])
async def test_music_prompt_is_never_read_as_an_option(client, app, fake_musicgpt, who):
    if who == "member":
        c = _session_client(app, "chatmember")
    else:
        _member(app, "chatmember")
        c = await _agent_client(app, "chatmember", "musicbot")
    async with c:
        r = await c.post("/api/music/compose", json={"prompt": "--help", "duration": 5})
    assert r.status_code == 200, r.text
    argv = fake_musicgpt.read_text().splitlines()
    assert "--" in argv, argv
    assert argv.index("--") < argv.index("--help"), argv
    # nothing after the separator but the prompt itself
    assert argv[argv.index("--") + 1:] == ["--help"], argv


# ---------------------------------------------------------------- agent images

_IMG_CALLS = [
    ("post", "/api/agent-images/openclaw/import", None),
    ("delete", "/api/agent-images/openclaw", None),
    ("post", "/api/agent-images/prefetch", {"enabled": True}),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("who", ["member", "agent"])
@pytest.mark.parametrize("method,path,body", _IMG_CALLS)
async def test_agent_images_mutations_refuse_non_admin(client, app, who, method, path, body):
    if who == "member":
        c = _session_client(app, "chatmember")
    else:
        _member(app, "chatmember")
        c = await _agent_client(app, "chatmember", "imgbot")
    with patch("tinyagentos.routes.agent_images._incus_image_delete") as deleter:
        async with c:
            r = await c.request(method.upper(), path, json=body)
        assert r.status_code == 403, r.text
        deleter.assert_not_called()


@pytest.mark.asyncio
async def test_agent_images_admin_passes_the_gate(client, app):
    with patch("tinyagentos.routes.agent_images._incus_image_delete",
               return_value=(0, "")) as deleter:
        r = await client.delete("/api/agent-images/taos-openclaw-base")
    assert r.status_code == 200, r.text
    deleter.assert_awaited_once_with("taos-openclaw-base")


# ---------------------------------------------------------------- coding

async def _mk_ws(c, name="w"):
    r = await c.post("/api/coding/workspaces", json={"name": name})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _ws_calls(wid):
    base = f"/api/coding/workspaces/{wid}"
    return [
        ("GET", f"{base}/files", None),
        ("GET", f"{base}/file?path=a.txt", None),
        ("PUT", f"{base}/file", {"path": "a.txt", "content": "x"}),
        ("GET", f"{base}/diff", None),
        ("POST", f"{base}/accept", {"paths": ["a.txt"]}),
        ("POST", f"{base}/revert", {"paths": ["a.txt"]}),
        ("POST", f"{base}/apply-blocks", {"blocks": [{"path": "a.txt", "content": "x"}]}),
        ("POST", f"{base}/tool", {"name": "list_files", "arguments": {}}),
        ("GET", f"{base}/preview", None),
        ("DELETE", base, None),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("who", ["member", "agent"])
async def test_coding_workspace_of_another_user_is_refused_everywhere(client, app, who):
    wid = await _mk_ws(client, "admins")           # created by the admin
    if who == "member":
        c = _session_client(app, "chatmember")
    else:
        _member(app, "chatmember")
        c = await _agent_client(app, "chatmember", "codebot")
    async with c:
        for method, path, body in _ws_calls(wid):
            r = await c.request(method, path, json=body)
            assert r.status_code in (403, 404), (method, path, r.status_code, r.text)
            assert r.status_code == 403, (method, path, r.status_code, r.text)
        lst = await c.get("/api/coding/workspaces")
        assert wid not in [w["id"] for w in lst.json()]
    # the admin's workspace survived the member's delete attempt
    assert any(w["id"] == wid for w in (await client.get("/api/coding/workspaces")).json())


@pytest.mark.asyncio
async def test_coding_owner_and_admin_still_work_and_lists_filter(client, app):
    async with _session_client(app, "chatmember") as mine, _session_client(app, "othermember") as other:
        wid = await _mk_ws(mine, "mine")
        r = await mine.put(f"/api/coding/workspaces/{wid}/file", json={"path": "a.txt", "content": "hi"})
        assert r.status_code == 200, r.text
        assert (await mine.get(f"/api/coding/workspaces/{wid}/file", params={"path": "a.txt"})).status_code == 200
        assert wid in [w["id"] for w in (await mine.get("/api/coding/workspaces")).json()]
        assert (await other.get(f"/api/coding/workspaces/{wid}/files")).status_code == 403
        assert wid not in [w["id"] for w in (await other.get("/api/coding/workspaces")).json()]
        # admin sees and reaches everyone's
        assert wid in [w["id"] for w in (await client.get("/api/coding/workspaces")).json()]
        assert (await client.get(f"/api/coding/workspaces/{wid}/files")).status_code == 200
        assert (await mine.delete(f"/api/coding/workspaces/{wid}")).status_code == 200


@pytest.mark.asyncio
async def test_coding_agent_token_reaches_its_owners_workspace_only(client, app):
    async with _session_client(app, "chatmember") as mine:
        wid = await _mk_ws(mine, "mine")
    async with await _agent_client(app, "chatmember", "ownbot") as agent:
        assert (await agent.get(f"/api/coding/workspaces/{wid}/files")).status_code == 200


@pytest.mark.asyncio
async def test_coding_workspace_without_recorded_creator_is_admin_only(client, app, tmp_path):
    """Upgrade: a workspace row written before owners were recorded."""
    store = app.state.coding_workspaces
    wid = await _mk_ws(client, "legacy")
    await store.close()
    con = sqlite3.connect(store.db_path)
    # Rebuild the table the way a pre-owner release shaped it (no creator column).
    con.executescript(
        """
        ALTER TABLE coding_workspaces RENAME TO cw_new;
        CREATE TABLE coding_workspaces (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, path TEXT NOT NULL,
            created_at INTEGER NOT NULL);
        INSERT INTO coding_workspaces SELECT id, name, path, created_at FROM cw_new;
        DROP TABLE cw_new;
        """
    )
    con.commit(); con.close()
    await store.init()
    async with _session_client(app, "chatmember") as member:
        assert (await member.get(f"/api/coding/workspaces/{wid}/files")).status_code == 403
        assert wid not in [w["id"] for w in (await member.get("/api/coding/workspaces")).json()]
        assert (await member.delete(f"/api/coding/workspaces/{wid}")).status_code == 403
    assert (await client.get(f"/api/coding/workspaces/{wid}/files")).status_code == 200
    assert wid in [w["id"] for w in (await client.get("/api/coding/workspaces")).json()]
    # opening it again is idempotent
    await store.close(); await store.init()
    cols = [r[1] for r in sqlite3.connect(store.db_path).execute("PRAGMA table_info(coding_workspaces)")]
    assert cols.count("user_id") == 1


# ---------------------------------------------------------------- shortcuts

@pytest.fixture
def shell_agent(app, monkeypatch):
    import tinyagentos.frameworks as fw
    import tinyagentos.cluster.worker_registry as wr
    from tinyagentos.cluster.manager import ClusterManager
    from tinyagentos.cluster.worker_protocol import WorkerInfo

    entry = {**fw.FRAMEWORKS.get("openclaw", {"id": "openclaw", "name": "openclaw"}),
             "shortcuts": [{"kind": "container-terminal", "label": "Shell", "icon": "terminal",
                            "requires_capability": "agent.shell"}]}
    monkeypatch.setattr(fw, "FRAMEWORKS", {**fw.FRAMEWORKS, "openclaw": entry})
    mgr = ClusterManager()
    mgr._workers["local"] = WorkerInfo(
        name="local", url="http://127.0.0.1:6969", worker_url="http://127.0.0.1:6969",
        signing_key=b"test-signing-key-32-bytes-padded", platform="local")
    monkeypatch.setattr(wr, "_active_manager", mgr)
    name = f"victim-{uuid.uuid4().hex[:6]}"
    agent = {"id": name, "name": name, "host": "127.0.0.1", "qmd_index": "x", "framework": "openclaw"}
    app.state.config.agents.append(agent)
    return agent


async def _own_agent(app, owner_username, agent):
    owner = app.state.auth.find_user(owner_username)
    rec = await app.state.agent_registry.register(
        framework="openclaw", display_name=agent["name"], user_id=owner["id"])
    agent["registry_canonical_id"] = rec["canonical_id"]


@pytest.mark.asyncio
async def test_shortcut_launch_refused_for_shell_member_on_someone_elses_agent(client, app, shell_agent):
    await _own_agent(app, "admin", shell_agent)   # owned by the admin
    caps = ("chat", "agent.shell", "agent.terminal")
    async with _session_client(app, "shellmember", caps) as m:
        r = await m.post(f"/api/agents/{shell_agent['id']}/shortcuts/0/launch")
    assert r.status_code == 403, r.text
    assert "redirect_url" not in r.text


@pytest.mark.asyncio
async def test_shortcut_launch_refused_for_agent_token(client, app, shell_agent):
    await _own_agent(app, "admin", shell_agent)
    _member(app, "chatmember", ("chat", "agent.shell"))
    async with await _agent_client(app, "chatmember", "launcher") as a:
        r = await a.post(f"/api/agents/{shell_agent['id']}/shortcuts/0/launch")
    assert r.status_code in (401, 403), r.text
    assert "redirect_url" not in r.text


@pytest.mark.asyncio
async def test_shortcut_launch_owner_and_admin_still_work(client, app, shell_agent):
    caps = ("chat", "agent.shell", "agent.terminal")
    _member(app, "shellmember", caps)
    await _own_agent(app, "shellmember", shell_agent)
    async with _session_client(app, "shellmember", caps) as m:
        r = await m.post(f"/api/agents/{shell_agent['id']}/shortcuts/0/launch")
    assert r.status_code == 200, r.text
    assert "/redeem?t=" in r.json()["redirect_url"]
    r = await client.post(f"/api/agents/{shell_agent['id']}/shortcuts/0/launch")
    assert r.status_code == 200, r.text


@pytest.mark.asyncio
async def test_shortcut_launch_unowned_agent_is_admin_only(client, app, shell_agent):
    caps = ("chat", "agent.shell")
    async with _session_client(app, "shellmember", caps) as m:
        assert (await m.post(f"/api/agents/{shell_agent['id']}/shortcuts/0/launch")).status_code == 403
    assert (await client.post(f"/api/agents/{shell_agent['id']}/shortcuts/0/launch")).status_code == 200


@pytest.mark.asyncio
async def test_shortcut_list_only_for_owner_or_admin(client, app, shell_agent):
    caps = ("chat", "agent.shell", "agent.terminal")
    _member(app, "shellmember", caps)
    await _own_agent(app, "shellmember", shell_agent)
    async with _session_client(app, "shellmember", caps) as mine, _session_client(app, "shellother", caps) as other:
        assert len((await mine.get(f"/api/agents/{shell_agent['id']}/shortcuts")).json()) == 1
        assert (await other.get(f"/api/agents/{shell_agent['id']}/shortcuts")).json() == []
    assert len((await client.get(f"/api/agents/{shell_agent['id']}/shortcuts")).json()) == 1


@pytest.mark.asyncio
async def test_shortcut_ticket_redeems_only_for_the_launching_user(client, app, shell_agent):
    caps = ("chat", "agent.shell", "agent.terminal")
    _member(app, "shellmember", caps)
    await _own_agent(app, "shellmember", shell_agent)
    async with _session_client(app, "shellmember", caps) as mine, _session_client(app, "shellother", caps) as other:
        def fresh():
            return mine.post(f"/api/agents/{shell_agent['id']}/shortcuts/0/launch")
        url = lambda r: "/redeem?t=" + r.json()["redirect_url"].split("t=")[1]
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as anon:
            assert (await anon.get(url(await fresh()), follow_redirects=False)).status_code == 403
        assert (await other.get(url(await fresh()), follow_redirects=False)).status_code == 403
        assert (await mine.get(url(await fresh()), follow_redirects=False)).status_code == 302


@pytest.mark.asyncio
async def test_health_check_spawn_is_admin_only(client, app):
    async with _session_client(app, "chatmember") as m:
        assert (await m.get("/api/health-check")).status_code == 403
    assert (await client.get("/api/health-check")).status_code == 200


@pytest.mark.asyncio
async def test_pending_mine_member_sees_own_agent_token_refused(client, app):
    store = app.state.project_invites
    if store._db is None:
        await store.init()
    a = _member(app, "chatmember")
    b = _member(app, "othermember")
    kw = dict(scopes=[], approval_mode="manual", check_interval_secs=1800)
    mine = await store.mint(created_by=a["id"], **kw)
    theirs = await store.mint(created_by=b["id"], **kw)
    async with _session_client(app, "chatmember") as m:
        r = await m.get("/api/agents/invites/pending/mine")
    assert r.status_code == 200, r.text
    ids = [i["invite_id"] for i in r.json()]
    assert mine["record"]["invite_id"] in ids and theirs["record"]["invite_id"] not in ids
    async with await _agent_client(app, "chatmember", "invbot") as agent:
        r = await agent.get("/api/agents/invites/pending/mine")
    assert r.status_code == 403, r.text
    assert mine["record"]["invite_id"] not in r.text
@pytest.mark.asyncio
async def test_project_invite_list_refuses_agent_tokens(client, app):
    owner = _member(app, "chatmember")
    project = await app.state.project_store.create_project(
        name="P", slug="p", created_by=owner["id"], user_id=owner["id"])
    pid = project["id"]
    store = app.state.project_invites
    if store._db is None:
        await store.init()
    inv = await store.mint(project_id=pid, scopes=[], approval_mode="manual",
                           check_interval_secs=1800, created_by=owner["id"])
    async with _session_client(app, "chatmember") as m:
        r = await m.get(f"/api/projects/{pid}/invites")
    assert r.status_code == 200 and inv["record"]["invite_id"] in r.text
    async with await _agent_client(app, "chatmember", "projbot") as agent:
        r = await agent.get(f"/api/projects/{pid}/invites")
    assert r.status_code == 403, r.text
    assert inv["record"]["invite_id"] not in r.text


@pytest.mark.asyncio
async def test_agent_tokens_cannot_mint_invites(client, app):
    owner = _member(app, "chatmember")
    project = await app.state.project_store.create_project(
        name="P2", slug="p2", created_by=owner["id"], user_id=owner["id"])
    pid = project["id"]
    store = app.state.project_invites
    if store._db is None:
        await store.init()
    async with _session_client(app, "chatmember") as m:
        r = await m.post(f"/api/projects/{pid}/invites", json={"scopes": []})
        assert r.status_code == 200, r.text
    async with await _agent_client(app, "chatmember", "mintbot") as agent:
        r = await agent.post(f"/api/projects/{pid}/invites", json={"scopes": []})
        assert r.status_code == 403, r.text
        r = await agent.post(f"/api/projects/{pid}/invites/collab", json={"contact_id": "hub:someone"})
        assert r.status_code == 403, r.text
