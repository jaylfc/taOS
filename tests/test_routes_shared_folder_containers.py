"""Route tests for attaching a shared folder into a container (N2).

POST and DELETE under a folder's ``containers`` address, the owner or an admin
only (card 6). The engine on the state is driven by the stand-in incus, so no
daemon is needed; the real-incus proof lives in the container test job.
"""
import pytest

from shared_folders_world import add_agent

from tinyagentos.shared_folder_containers import SHARED_ROOT

from test_shared_folder_containers_engine import FakeIncus  # noqa: F401

import os

TAOS_UID = os.getuid()


@pytest.fixture
def world(app, client, monkeypatch):
    """The app with the engine on the state driven by a stand-in incus."""
    import asyncio

    from tinyagentos.shared_folder_reconcile import ShareContainersReconcile

    incus = FakeIncus()
    alpha = "taos-agent-alpha"
    loop = asyncio.get_event_loop()
    store = app.state.app_containers
    if store._db is None:
        loop.run_until_complete(store.init())
    loop.run_until_complete(store.create(
        name="alpha", runtime="lxc", backend_ref=alpha, project="default"))

    async def _resolve(name, display_name=None):
        from tinyagentos.containers import candidate_agent_container_names
        rows = await store.list()
        for cand in candidate_agent_container_names(name, display_name):
            if any(r.get("backend_ref") == cand for r in rows):
                return cand
        return None

    async def _state(name):
        return {"project": "default", "status": "Running"}

    monkeypatch.setattr("tinyagentos.containers.resolve_agent_container", _resolve)
    monkeypatch.setattr("tinyagentos.containers.get_container_state", _state)
    engine = ShareContainersReconcile(app.state.shared_folders, app.state,
                                      runner=incus, taos_uid=TAOS_UID)
    app.state.share_containers = engine
    w = _World(app, client, incus, alpha)
    w.engine = engine
    return w


class _World:
    def __init__(self, app, client, incus, alpha):
        self.app, self.client, self.incus, self.alpha = app, client, incus, alpha
        self.engine = None

    async def agent(self, name, owner_id):
        return await add_agent(self.app, name, owner_id)

    async def folder(self, name, agents=()):
        resp = await self.client.post("/api/shared-folders",
                                      json={"name": name, "agents": list(agents)})
        assert resp.status_code == 200, resp.text
        return resp.json()["id"]


def _admin_id(world):
    return world.app.state.auth.find_user("admin")["id"]


def _person(world, username):
    from tinyagentos.shared_folder_directory import Member
    uid = world.app.state.auth.find_user(username)["id"]
    return Member("person", uid)


@pytest.mark.asyncio
async def test_attach_route_owner_attaches(world):
    """Card 6: the owner attaches through the API; the device is a plain disk."""
    await world.agent("alpha", _admin_id(world))
    folder = await world.folder("docs", agents=["alpha"])
    resp = await world.client.post(f"/api/shared-folders/{folder}/containers",
                                   json={"agent": "alpha"})
    assert resp.status_code == 200, resp.text
    answer = resp.json()
    assert answer["status"] == "attached" and answer["read_only"] is False
    dev = world.incus.device("taos-agent-alpha", f"nas-{folder}")
    assert dev is not None and dev["path"] == f"{SHARED_ROOT}/docs"


@pytest.mark.asyncio
async def test_detach_route_removes(world):
    await world.agent("alpha", _admin_id(world))
    folder = await world.folder("docs", agents=["alpha"])
    await world.client.post(f"/api/shared-folders/{folder}/containers",
                            json={"agent": "alpha"})
    resp = await world.client.delete(
        f"/api/shared-folders/{folder}/containers/alpha")
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "detached"
    assert world.incus.device("taos-agent-alpha", f"nas-{folder}") is None


@pytest.mark.asyncio
async def test_attach_route_refusal_is_an_error_not_a_log_line(world):
    """Card 4: a failed attach is an error for the caller, never only a log line."""
    await world.agent("alpha", _admin_id(world))
    folder = await world.folder("docs", agents=["alpha"])
    world.incus.idmap = {}  # no usable mapping -> the engine refuses
    resp = await world.client.post(f"/api/shared-folders/{folder}/containers",
                                   json={"agent": "alpha"})
    assert resp.status_code == 409
    assert "does not map its root" in resp.json()["error"]


@pytest.mark.asyncio
async def test_attach_route_non_member_refused(world):
    """Binding 3: rights come only from allows(); a non-member cannot attach."""
    await world.agent("alpha", _admin_id(world))
    folder = await world.folder("docs")  # alpha not a member
    resp = await world.client.post(f"/api/shared-folders/{folder}/containers",
                                   json={"agent": "alpha"})
    assert resp.status_code == 400
    assert "not a member" in resp.json()["error"]


@pytest.mark.asyncio
async def test_attach_route_other_person_forbidden(world):
    """Card 6: only the owner or an admin. Another person is not found (404)."""
    from shared_folders_world import add_person, session

    other = add_person(world.app, "other")
    await world.agent("alpha", other)
    # the folder belongs to admin, not to other
    folder = await world.folder("docs")
    other_client = session(world.app, other)
    resp = await other_client.post(f"/api/shared-folders/{folder}/containers",
                                   json={"agent": "alpha"})
    assert resp.status_code == 404  # a folder they do not manage is not found
    await other_client.aclose()


@pytest.mark.asyncio
async def test_member_list_shows_not_attached_and_why(world):
    """Amendment 7: the member list shows it is not attached and why."""
    await world.agent("alpha", _admin_id(world))
    folder = await world.folder("docs", agents=["alpha"])
    world.incus.idmap = {}  # alpha's container has no usable mapping
    resp = await world.client.get(f"/api/shared-folders/{folder}/access")
    assert resp.status_code == 200, resp.text
    {m["member_id"]: m for m in resp.json()["members"]}
    agent_row = next(m for m in resp.json()["members"] if m["member_type"] == "agent")
    assert agent_row["attached"] is False
    assert "does not map its root" in agent_row["not_attached_because"]


# -- MCP / skill-exec call: the same logic as the API (card 6) --------------

async def _seed_skills(app):
    store = app.state.skills
    if store._db is None:
        await store.init()


@pytest.mark.asyncio
async def test_mcp_skill_attach_same_logic_as_api(world):
    """Card 6: the MCP call attaches through the same engine and rules."""
    await _seed_skills(world.app)
    await world.agent("alpha", _admin_id(world))
    folder = await world.folder("docs", agents=["alpha"])
    resp = await world.client.post("/api/skill-exec/shared_folder_attach/call",
                                   json={"args": {"folder_id": folder, "agent": "alpha"}})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "attached"
    assert world.incus.device("taos-agent-alpha", f"nas-{folder}") is not None


@pytest.mark.asyncio
async def test_mcp_skill_detach_same_logic_as_api(world):
    await _seed_skills(world.app)
    await world.agent("alpha", _admin_id(world))
    folder = await world.folder("docs", agents=["alpha"])
    await world.engine.attach(_person(world, "admin"), folder, "alpha")
    resp = await world.client.post("/api/skill-exec/shared_folder_detach/call",
                                   json={"args": {"folder_id": folder, "agent": "alpha"}})
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "detached"
    assert world.incus.device("taos-agent-alpha", f"nas-{folder}") is None


@pytest.mark.asyncio
async def test_mcp_skill_refusal_is_an_error_not_silent(world):
    """Card 4: a refused attach comes back as an error to the caller."""
    await _seed_skills(world.app)
    await world.agent("alpha", _admin_id(world))
    folder = await world.folder("docs", agents=["alpha"])
    world.incus.idmap = {}
    resp = await world.client.post("/api/skill-exec/shared_folder_attach/call",
                                   json={"args": {"folder_id": folder, "agent": "alpha"}})
    assert resp.status_code == 200  # the call ran; the refusal is in the body
    assert "does not map its root" in resp.json()["error"]


@pytest.mark.asyncio
async def test_attach_route_remote_container_not_possible_yet(world):
    """Card 5: the API answers not possible yet for a container on another computer."""
    await world.agent("alpha", _admin_id(world))
    rows = await world.app.state.app_containers.list()
    rec = next(r for r in rows if r["backend_ref"] == "taos-agent-alpha")
    await world.app.state.app_containers._db.execute(
        "UPDATE app_containers SET node = ? WHERE id = ?", ("worker-1", rec["id"]))
    await world.app.state.app_containers._db.commit()
    folder = await world.folder("docs", agents=["alpha"])
    resp = await world.client.post(f"/api/shared-folders/{folder}/containers",
                                   json={"agent": "alpha"})
    assert resp.status_code == 409, resp.text
    assert "another computer is not possible yet" in resp.json()["error"]
    assert world.incus.device("taos-agent-alpha", f"nas-{folder}") is None


# -- amendment 4: a link inside the share leads nowhere ---------------------

@pytest.mark.asyncio
async def test_link_inside_share_points_at_controller_data_not_followed(world, tmp_path):
    """Amendment 4: a link made inside the container that points to a file of
    the controller's data folder is not followed by any shared folder route
    (read, list, write, delete, move), with a normal file as the control."""
    mgr = world.app.state.shared_folders
    await world.agent("alpha", _admin_id(world))
    folder = await world.folder("docs", agents=["alpha"])
    row = await mgr.get(folder)
    share = mgr.storage_dir / row["disk_dir"]

    # a file of the controller's data folder, OUTSIDE the share
    secret = tmp_path / "controller-secret.txt"
    secret.write_text("controller data")

    # a link inside the share pointing at it (what a container can make)
    link = share / "evil.txt"
    link.symlink_to(secret)
    # the control: a normal file in the share
    (share / "good.txt").write_text("share data")

    # read: the link is not followed (O_NOFOLLOW -> 404); the control reads
    resp = await world.client.get(f"/api/shared-folders/{folder}/files/evil.txt")
    assert resp.status_code == 404, resp.text
    resp = await world.client.get(f"/api/shared-folders/{folder}/files/good.txt")
    assert resp.status_code == 200
    assert b"share data" in resp.content

    # list: the link is not shown; the control is
    resp = await world.client.get(f"/api/shared-folders/{folder}/files")
    names = {e["name"] for e in resp.json()}
    assert "evil.txt" not in names
    assert "good.txt" in names

    # write (upload onto the link name): refused, the link target untouched
    resp = await world.client.post(
        f"/api/shared-folders/{folder}/upload?path=evil.txt&overwrite=true",
        files={"file": ("evil.txt", b"pwned", "text/plain")})
    assert resp.status_code == 404, resp.text
    assert secret.read_text() == "controller data"  # the controller's file is untouched

    # the link is still a link, not replaced by the upload
    assert link.is_symlink()

    # delete / move: the folder routes work on the folder row, never on a file
    # path inside it, so a link inside the share cannot make them reach the
    # controller's data. Renaming the folder keeps the files where they are.
    resp = await world.client.patch(f"/api/shared-folders/{folder}",
                                    json={"name": "docs2"})
    assert resp.status_code == 200, resp.text
    assert secret.read_text() == "controller data"
    resp = await world.client.delete(f"/api/shared-folders/{folder}")
    assert resp.status_code == 200, resp.text
    assert secret.read_text() == "controller data"  # delete bins the folder, files stay
    assert link.is_symlink()
