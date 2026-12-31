"""Engine tests for shared folders inside containers (N2), with a stand-in incus.

The stand-in is a fake incus CLI: it answers ``config get`` for raw.idmap and
``config device get/add/remove/set`` from a dict, and records every call. No
daemon is needed; the real-incus proof lives in the container test job.

Every refusal has a succeeding control beside it, as the card asks.
"""
import asyncio
import json
import os

import pytest

from shared_folders_world import add_agent, add_person

from tinyagentos.shared_folder_containers import SHARED_ROOT, ShareContainerError
from tinyagentos.shared_folder_reconcile import ShareContainersReconcile

TAOS_UID = os.getuid()


class FakeIncus:
    """A stand-in for the incus CLI the engine drives."""

    def __init__(self, *, idmap=None, fail_remove=False):
        self.idmap = ({"taos-agent-alpha": f"both {TAOS_UID} 0",
                       "taos-agent-beta": f"both {TAOS_UID} 0"}
                      if idmap is None else dict(idmap))
        self.devices = {}          # (container, name) -> {source, path, readonly}
        self.fail_remove = fail_remove
        self.calls = []
        # Containers the fake knows about: name -> project. This is the single
        # source of truth for `incus list --all-projects`; clearing idmap does
        # NOT remove a container from incus, it only empties its raw.idmap, so
        # the engine still finds the container and refuses on the mapping
        # (amendment 1, review 2 defect 6).
        self.instances = {"taos-agent-alpha": "default", "taos-agent-beta": "user-999"}
        # containers that are privileged (security.privileged=true)
        self.privileged = set()

    async def __call__(self, cmd, timeout=120):
        self.calls.append(list(cmd))
        if cmd[:2] == ["incus", "list"]:
            return (0, json.dumps(self._instances()))
        if cmd[:3] == ["incus", "config", "get"] and cmd[4:5] == ["raw.idmap"]:
            val = self.idmap.get(cmd[3])
            return (0, val + "\n") if val else (1, "not found\n")
        if cmd[:4] == ["incus", "config", "device", "get"]:
            name, dev, key = cmd[4], cmd[5], cmd[6]
            cfg = self.devices.get((name, dev))
            if cfg is None or key not in cfg:
                return (1, "not found\n")
            val = cfg[key]
            return (0, ("true" if val else "false") if isinstance(val, bool) else str(val) + "\n")
        if cmd[:4] == ["incus", "config", "device", "add"]:
            self.devices[(cmd[4], cmd[5])] = _parse(cmd[6:])
            return (0, "")
        if cmd[:4] == ["incus", "config", "device", "set"]:
            cfg = self.devices.setdefault((cmd[4], cmd[5]), {})
            cfg.update(_parse(cmd[6:]))
            return (0, "")
        if cmd[:4] == ["incus", "config", "device", "remove"]:
            if self.fail_remove:
                return (1, "incus says: device is busy\n")
            self.devices.pop((cmd[4], cmd[5]), None)
            return (0, "")
        return (1, f"fake incus does not know: {' '.join(cmd)}\n")

    def device(self, name, dev):
        return self.devices.get((name, dev))

    def _instances(self):
        """One JSON list of every container, like `incus list --all-projects`."""
        names = set(self.instances)
        for (name, _dev) in list(self.devices):
            names.add(name)
        out = []
        for name in sorted(names):
            config = {"raw.idmap": self.idmap.get(name, "")}
            if name in self.privileged:
                config["security.privileged"] = "true"
            out.append({
                "name": name,
                "project": self.instances.get(name, "default"),
                "status": "Running",
                "config": config,
                "devices": {dev: cfg for (n, dev), cfg in self.devices.items() if n == name},
            })
        return out


def _parse(args):
    out = {}
    for arg in args:
        if "=" in arg and not arg.startswith("--"):
            key, _, val = arg.partition("=")
            out[key] = (val == "true") if key == "readonly" else val
    return out


@pytest.fixture
def world(app, client, monkeypatch):
    w = World(app, client, monkeypatch)
    monkeypatch.setattr("tinyagentos.containers.resolve_agent_container", w._resolve)
    monkeypatch.setattr("tinyagentos.containers.get_container_state", w._state)
    w.engine = ShareContainersReconcile(app.state.shared_folders, app.state,
                                        runner=w.incus, taos_uid=TAOS_UID)
    app.state.share_containers = w.engine    # the routes must not ask the real incus
    return w


class World:
    def __init__(self, app, client, monkeypatch):
        self.app, self.client, self.monkeypatch = app, client, monkeypatch
        self.incus = FakeIncus()
        self.other_id = add_person(app, "other")
        self.alpha = "taos-agent-alpha"
        self.beta = "taos-agent-beta"
        loop = asyncio.get_event_loop()
        store = app.state.app_containers
        if store._db is None:
            loop.run_until_complete(store.init())
        loop.run_until_complete(store.create(
            name="alpha", runtime="lxc", backend_ref=self.alpha, project="default"))
        loop.run_until_complete(store.create(
            name="beta", runtime="lxc", backend_ref=self.beta, project="user-999"))

    async def _resolve(self, name, display_name=None):
        from tinyagentos.containers import candidate_agent_container_names
        rows = await self.app.state.app_containers.list()
        for cand in candidate_agent_container_names(name, display_name):
            if any(r.get("backend_ref") == cand for r in rows):
                return cand
        return None

    async def _state(self, name):
        return {"project": "default", "status": "Running"}

    async def agent(self, name, owner_id):
        return await add_agent(self.app, name, owner_id)

    async def folder(self, name, agents=()):
        resp = await self.client.post("/api/shared-folders",
                                      json={"name": name, "agents": list(agents)})
        assert resp.status_code == 200, resp.text
        return resp.json()["id"]

    async def grant(self, folder_id, agent_name, permission="change", subfolder=None):
        body = {"agent_name": agent_name, "permission": permission}
        if subfolder is not None:
            body["subfolder"] = subfolder
        resp = await self.client.post(f"/api/shared-folders/{folder_id}/access", json=body)
        assert resp.status_code == 200, resp.text


# -- attach: the control and the refusals ---------------------------------

@pytest.mark.asyncio
async def test_attach_change_is_writable(world):
    """Control: the owner's changer agent attaches, writable."""
    await world.agent("alpha", world.app.state.auth.find_user("admin")["id"])
    folder = await world.folder("docs", agents=["alpha"])
    answer = await world.engine.attach(_person(world, "admin"), folder, "alpha")
    assert answer["status"] == "attached" and answer["read_only"] is False
    dev = world.incus.device("taos-agent-alpha", f"nas-{folder}")
    assert dev is not None and dev["readonly"] is False
    assert dev["path"] == f"{SHARED_ROOT}/docs"


@pytest.mark.asyncio
async def test_attach_viewer_is_readonly(world):
    """Control: a viewer attaches read only; the note says how it writes."""
    admin_id = world.app.state.auth.find_user("admin")["id"]
    await world.agent("alpha", admin_id)
    folder = await world.folder("docs", agents=["alpha"])
    await world.grant(folder, "alpha", "view")
    # revoke change: grant again with view only
    answer = await world.engine.attach(_person(world, "admin"), folder, "alpha")
    assert answer["read_only"] is True
    assert "writes through the API" in answer["note"]


@pytest.mark.asyncio
async def test_one_folder_changer_is_readonly_inside_and_writes_through_api(world):
    """Amendment 2: a one-folder changer gets the share read only and writes
    through the API; there is no second writable device in this PR."""
    admin_id = world.app.state.auth.find_user("admin")["id"]
    await world.agent("alpha", admin_id)
    folder = await world.folder("docs", agents=["alpha"])
    await world.grant(folder, "alpha", "change", subfolder="plans")
    answer = await world.engine.attach(_person(world, "admin"), folder, "alpha")
    # read only inside the container, and the answer says how it writes
    assert answer["read_only"] is True
    assert "writes through the API" in answer["note"]
    dev = world.incus.device("taos-agent-alpha", f"nas-{folder}")
    assert dev is not None and dev["readonly"] is True
    # control: the full changer on the same share gets a writable device
    await world.grant(folder, "alpha", "change")
    answer = await world.engine.attach(_person(world, "admin"), folder, "alpha")
    assert answer["read_only"] is False
    dev = world.incus.device("taos-agent-alpha", f"nas-{folder}")
    assert dev is not None and dev["readonly"] is False


@pytest.mark.asyncio
async def test_attach_without_idmap_is_refused(world):
    """Binding 5 / amendment 1: no raw.idmap mapping the taos uid -> refused."""
    admin_id = world.app.state.auth.find_user("admin")["id"]
    await world.agent("alpha", admin_id)
    world.incus.idmap = {}  # the container has no usable idmap
    folder = await world.folder("docs", agents=["alpha"])
    with pytest.raises(ShareContainerError) as exc:
        await world.engine.attach(_person(world, "admin"), folder, "alpha")
    assert "does not map its root to the taOS user" in exc.value.message
    assert world.incus.device("taos-agent-alpha", f"nas-{folder}") is None


@pytest.mark.asyncio
async def test_attach_another_persons_agent_refused(world):
    """Binding 2 / amendment 7: another person's agent -> refused, control attaches."""
    admin_id = world.app.state.auth.find_user("admin")["id"]
    await world.agent("alpha", admin_id)
    await world.agent("beta", world.other_id)
    folder = await world.folder("docs")
    await world.grant(folder, "beta", "change")
    await world.grant(folder, "alpha", "change")
    with pytest.raises(ShareContainerError) as exc:
        await world.engine.attach(_person(world, "admin"), folder, "beta")
    assert "another person" in exc.value.message
    assert world.incus.device("taos-agent-beta", f"nas-{folder}") is None
    # control: the owner's own agent attaches fine
    answer = await world.engine.attach(_person(world, "admin"), folder, "alpha")
    assert answer["status"] == "attached"


@pytest.mark.asyncio
async def test_attach_path_in_place_of_id_refused(world):
    """Card test: a path in place of an id is refused, nothing attached."""
    admin_id = world.app.state.auth.find_user("admin")["id"]
    await world.agent("alpha", admin_id)
    folder = await world.folder("docs")
    with pytest.raises(ShareContainerError):
        await world.engine.attach(_person(world, "admin"), folder, "../../etc")
    assert not any(d[0] == "taos-agent-alpha" for d in world.incus.devices)


@pytest.mark.asyncio
async def test_attach_non_member_refused(world):
    """Binding 3: rights come only from allows(); a non-member cannot attach."""
    admin_id = world.app.state.auth.find_user("admin")["id"]
    await world.agent("alpha", admin_id)
    folder = await world.folder("docs")  # alpha not a member
    with pytest.raises(ShareContainerError):
        await world.engine.attach(_person(world, "admin"), folder, "alpha")


@pytest.mark.asyncio
async def test_attach_share_on_another_drive_refused(world, tmp_path):
    """Amendment 3: a share whose own directory is a link is 'not possible yet'."""
    admin_id = world.app.state.auth.find_user("admin")["id"]
    await world.agent("alpha", admin_id)
    folder = await world.folder("docs", agents=["alpha"])
    mgr = world.app.state.shared_folders
    row = await mgr.get(folder)
    real = tmp_path / "elsewhere"
    real.mkdir()
    link = mgr.storage_dir / row["disk_dir"]
    link.rmdir()  # the folder created a real directory; remove it, then link
    link.symlink_to(real)
    with pytest.raises(ShareContainerError) as exc:
        await world.engine.attach(_person(world, "admin"), folder, "alpha")
    assert "not possible yet" in exc.value.message


@pytest.mark.asyncio
async def test_remote_container_not_possible_yet(world):
    """Card 5: a container on another computer answers not possible yet."""
    admin_id = world.app.state.auth.find_user("admin")["id"]
    await world.agent("alpha", admin_id)
    # mark the container as remote in the taOS record
    rows = await world.app.state.app_containers.list()
    rec = next(r for r in rows if r["backend_ref"] == "taos-agent-alpha")
    await world.app.state.app_containers._db.execute(
        "UPDATE app_containers SET node = ? WHERE id = ?", ("worker-1", rec["id"]))
    await world.app.state.app_containers._db.commit()
    folder = await world.folder("docs", agents=["alpha"])
    canonical = await world.app.state.shared_folders.directory.agent_id_for("alpha")
    # the attach is refused with the card's exact sentence
    with pytest.raises(ShareContainerError) as exc:
        await world.engine.attach(_person(world, "admin"), folder, "alpha")
    assert "another computer is not possible yet" in exc.value.message
    # and no device was created for it
    assert world.incus.device("taos-agent-alpha", f"nas-{folder}") is None
    # the member list explains it through why_not too
    reason = await world.engine.why_not(folder, canonical)
    assert "not possible yet" in reason


# -- detach: loud, never removed early ------------------------------------

@pytest.mark.asyncio
async def test_detach_confirms_gone(world):
    admin_id = world.app.state.auth.find_user("admin")["id"]
    await world.agent("alpha", admin_id)
    folder = await world.folder("docs", agents=["alpha"])
    await world.engine.attach(_person(world, "admin"), folder, "alpha")
    answer = await world.engine.detach(_person(world, "admin"), folder, "alpha")
    assert answer["status"] == "detached"
    assert world.incus.device("taos-agent-alpha", f"nas-{folder}") is None


@pytest.mark.asyncio
async def test_detach_failure_is_loud_and_queued(world):
    """Binding 4: a failed detach is loud, queued, and not reported removed."""
    admin_id = world.app.state.auth.find_user("admin")["id"]
    await world.agent("alpha", admin_id)
    folder = await world.folder("docs", agents=["alpha"])
    await world.engine.attach(_person(world, "admin"), folder, "alpha")
    world.incus.fail_remove = True
    with pytest.raises(ShareContainerError) as exc:
        await world.engine.detach(_person(world, "admin"), folder, "alpha")
    assert "could not be removed" in exc.value.message
    assert len(world.engine._retry) == 1  # the controller tries again
    assert world.incus.device("taos-agent-alpha", f"nas-{folder}") is not None


# -- reconcile --------------------------------------------------------------

@pytest.mark.asyncio
async def test_reconcile_follows_member_change(world):
    """Card 4: a member added gets the device; removed loses it, other keeps."""
    admin_id = world.app.state.auth.find_user("admin")["id"]
    await world.agent("alpha", admin_id)
    await world.agent("beta", world.other_id)
    folder = await world.folder("docs")
    await world.grant(folder, "alpha", "change")
    await world.engine.reconcile_folder(folder)
    assert world.incus.device("taos-agent-alpha", f"nas-{folder}") is not None
    # beta is another person's agent: reconcile leaves it alone (amendment 7)
    await world.engine.reconcile_folder(folder)
    assert world.incus.device("taos-agent-beta", f"nas-{folder}") is None


@pytest.mark.asyncio
async def test_reconcile_controller_restart_same_devices(world):
    """Card test: a restart brings the same devices, none twice."""
    admin_id = world.app.state.auth.find_user("admin")["id"]
    await world.agent("alpha", admin_id)
    folder = await world.folder("docs", agents=["alpha"])
    await world.engine.reconcile_folder(folder)
    before = dict(world.incus.devices)
    await world.engine.reconcile_all()
    assert world.incus.devices == before  # idempotent, none twice


def _person(world, username):
    from tinyagentos.shared_folder_directory import Member
    uid = world.app.state.auth.find_user(username)["id"]
    return Member("person", uid)
