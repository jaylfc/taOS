# ruff: noqa: F811 - pytest hands a fixture over by the name it was imported under
"""The lead's review-2 probes for tsk-22mzqu (bus 18115), kept as tests.

Each test states one defect of the first delivery and the behaviour the
review asked for. The stand-in is Strict, the lead's: a second `device add`
of the same name is refused ("The device already exists") and a `device set`
can fail, like the real incus. Source: deliveries/22mzqu-r2-probe.py, kept
as written but for this docstring and the file name.
"""
import pytest
from test_shared_folder_containers_engine import FakeIncus, World, _person, world, TAOS_UID  # noqa: F401
from tinyagentos.shared_folder_containers import ShareContainerError

A = "taos-agent-alpha"


class Strict(FakeIncus):
    """Like the real one: a second add of the same device is refused; a set can fail."""
    fail_set = False

    async def __call__(self, cmd, timeout=120):
        if cmd[:4] == ["incus", "config", "device", "add"] and (cmd[4], cmd[5]) in self.devices:
            return (1, "Error: The device already exists\n")
        if cmd[:4] == ["incus", "config", "device", "set"] and self.fail_set:
            return (1, "Error: busy\n")
        return await super().__call__(cmd, timeout)


@pytest.fixture
def w(world):
    import asyncio
    return asyncio.get_event_loop().run_until_complete(_ready(world))


async def _ready(world):
    world.incus = Strict()
    world.engine._run = world.incus
    world.app.state.share_containers = world.engine
    world.admin = world.app.state.auth.find_user("admin")["id"]
    await world.agent("alpha", world.admin)
    world.f = await world.folder("docs")
    await world.grant(world.f, "alpha", "change")
    return world


def dev(w): return w.incus.device(A, f"nas-{w.f}")


@pytest.mark.asyncio
async def test_change_to_view_takes_the_writing_away(w):
    assert dev(w)["readonly"] is False
    await w.grant(w.f, "alpha", "view")
    assert dev(w)["readonly"] is True


@pytest.mark.asyncio
async def test_attach_after_the_grant_is_no_error(w):
    assert (await w.engine.attach(_person(w, "admin"), w.f, "alpha"))["status"] == "attached"


async def member_id(w):
    rows = await w.app.state.shared_folders.members(w.f)
    return next(r["member_id"] for r in rows if r["member_type"] == "agent")


@pytest.mark.asyncio
async def test_a_failed_removal_is_said_and_tried_again(w):
    m = await member_id(w)
    w.incus.fail_remove = True
    r = await w.client.delete(f"/api/shared-folders/{w.f}/access/agent/{m}")
    assert dev(w) is not None
    assert w.engine._retry, "nobody tries again"
    assert r.json().get("status") != "removed" or r.status_code >= 400, r.text


@pytest.mark.asyncio
async def test_a_failed_change_to_view_is_not_called_done(w):
    w.incus.fail_set = True
    await w.app.state.shared_folders.put_member(w.f, "agent", await member_id(w), "view")
    got = await w.engine.reconcile_folder(w.f)
    assert got and got[0]["status"] == "failed", got


@pytest.mark.asyncio
async def test_the_bin_takes_the_folder_out_of_the_container(w):
    r = await w.client.delete(f"/api/shared-folders/{w.f}")
    assert r.status_code == 200, r.text
    assert dev(w) is None


@pytest.mark.asyncio
async def test_another_owner_means_other_containers(w):
    """alpha belongs to admin; the folder goes to another person."""
    r = await w.client.put(f"/api/shared-folders/{w.f}/owner", json={"username": "other"})
    assert r.status_code == 200, r.text
    assert dev(w) is None


@pytest.mark.asyncio
async def test_a_detached_folder_stays_out(w):
    """The owner took it out by hand: the next member change or start must not put it back."""
    await w.engine.detach(_person(w, "admin"), w.f, "alpha")
    await w.engine.reconcile_all()
    assert dev(w) is None


@pytest.mark.asyncio
async def test_a_new_name_is_seen_inside(w):
    r = await w.client.patch(f"/api/shared-folders/{w.f}", json={"name": "papers"})
    assert r.status_code == 200, r.text
    assert dev(w)["path"] == "/shared/papers"


@pytest.mark.asyncio
async def test_the_member_list_tells_what_incus_has(w):
    w.incus.devices.clear()
    rows = (await w.client.get(f"/api/shared-folders/{w.f}/access")).json()["members"]
    row = next(r for r in rows if r["member_type"] == "agent")
    assert row["attached"] is False and row["not_attached_because"]


@pytest.mark.asyncio
async def test_a_container_without_a_row_loses_the_device_too(w):
    """Containers made before taOS kept app_containers have no row there."""
    async def resolve(name, display_name=None): return A
    w.monkeypatch.setattr("tinyagentos.containers.resolve_agent_container", resolve)
    db = w.app.state.app_containers._db
    await db.execute("DELETE FROM app_containers"); await db.commit()
    r = await w.client.delete(f"/api/shared-folders/{w.f}/access/agent/{await member_id(w)}")
    assert r.status_code == 200, r.text
    assert dev(w) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("idmap", [f"both {TAOS_UID} 01", f"both {TAOS_UID} 0-5", f"uid 5 5\nboth {TAOS_UID} 07"])
async def test_only_the_exact_mapping_counts(w, idmap):
    w.incus.devices.clear(); w.incus.idmap[A] = idmap
    with pytest.raises(ShareContainerError):
        await w.engine.attach(_person(w, "admin"), w.f, "alpha")


@pytest.mark.asyncio
async def test_the_last_decision_wins(w):
    """The right is taken away while an attach is on its way."""
    import asyncio
    m = await member_id(w); w.incus.devices.clear()
    gate = asyncio.Event(); plain = w.engine._check_idmap

    async def slow(target): await plain(target); await gate.wait()
    w.engine._check_idmap = slow
    job = asyncio.create_task(w.engine.attach(_person(w, "admin"), w.f, "alpha"))
    await asyncio.sleep(0.2); w.engine._check_idmap = plain
    gone = asyncio.create_task(w.client.delete(f"/api/shared-folders/{w.f}/access/agent/{m}"))
    await asyncio.wait({gone}, timeout=3); gate.set()   # a lock may hold it back until the attach is through
    await asyncio.gather(job, gone, return_exceptions=True)
    assert dev(w) is None
