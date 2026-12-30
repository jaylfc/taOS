"""Remove and Restore when something else happens in the middle: a stop of the
service, another Remove, a changed snapshot permission, another project."""
from __future__ import annotations

import asyncio

import pytest

from fakes.remove_agent import (
    MARKS, add_agent, entry_for, install_fake, live, remove, restore, saved,
)


class ServiceStopped(BaseException):
    """Not an ``Exception``: no handler of the route may see it."""


def _start_again(app) -> None:
    """What a fresh start of the service knows: the settings file only."""
    on_disk = saved(app)
    app.state.config.agents = on_disk.agents
    app.state.config.archived_agents = on_disk.archived_agents


async def _removed(client, app, monkeypatch, *, allowed=False, project="user-988"):
    fake = install_fake(monkeypatch, snapshots_allowed=allowed)
    await add_agent(app, "gardener")
    box = fake.add("taos-agent-gardener", project=project)
    resp = await remove(client)
    assert resp.status_code == 200, resp.text
    return fake, box, entry_for(app)["id"]


@pytest.mark.asyncio
@pytest.mark.parametrize("allowed", [False, True], ids=["kept", "snapshot"])
async def test_restore_with_a_new_name_in_another_project(client, app, monkeypatch, allowed):
    fake, box, archive_id = await _removed(
        client, app, monkeypatch, allowed=allowed, project="elsewhere")
    await add_agent(app, "gardener")
    resp = await restore(client, archive_id)
    assert resp.status_code == 200, resp.text
    assert resp.json()["name"] == "gardener-2"
    assert fake.containers == {"taos-agent-gardener-2": box}
    assert box["config"]["environment.TAOS_LOCAL_TOKEN"]
    assert box["status"] == "Running"


@pytest.mark.asyncio
@pytest.mark.parametrize("moment", ["before-save", "after-rename"])
@pytest.mark.parametrize("then", ["restore", "purge"])
async def test_an_interrupted_restore_can_be_repeated(client, app, monkeypatch, moment, then):
    fake, box, archive_id = await _removed(client, app, monkeypatch)
    if moment == "after-rename":
        await add_agent(app, "gardener")
    with monkeypatch.context() as stopped:
        if moment == "before-save":
            import tinyagentos.config as config_module

            def write(*args, **kwargs):
                raise ServiceStopped()

            stopped.setattr(config_module, "atomic_write_text", write)
        else:
            async def run(cmd, timeout=120):
                answer = await fake.run(cmd, timeout)
                if "rename" in cmd:
                    raise ServiceStopped()
                return answer

            stopped.setattr("tinyagentos.containers._run", run)
        with pytest.raises(BaseException):
            await restore(client, archive_id)
    _start_again(app)
    assert entry_for(app)["id"] == archive_id
    assert box["config"]["user.taos.archive-id"] == archive_id
    assert box["config"]["boot.autostart"] == "false" and box["status"] == "Stopped"

    if then == "purge":
        resp = await client.delete(f"/api/agents/archived/{archive_id}")
        assert resp.status_code == 200 and fake.containers == {}
        return
    resp = await restore(client, archive_id)
    assert resp.status_code == 200, resp.text
    name = resp.json()["name"]
    assert name == ("gardener-2" if moment == "after-rename" else "gardener")
    assert fake.containers == {f"taos-agent-{name}": box}
    assert not any(m in box["config"] for m in MARKS)
    assert box["config"]["boot.autostart"] == "true" and box["status"] == "Running"


@pytest.mark.asyncio
async def test_the_new_name_of_an_interrupted_restore_is_not_given_away(client, app, monkeypatch):
    _fake, _box, _id = await _removed(client, app, monkeypatch)
    entry_for(app)["restore_name"] = "taos-agent-gardener-2"
    resp = await client.post("/api/agents", json={"name": "gardener", "host": "", "qmd_index": ""})
    assert resp.status_code == 200 and resp.json()["name"] == "gardener-3", resp.text


@pytest.mark.asyncio
async def test_marks_that_cannot_be_removed_are_reported_after_the_restore(client, app, monkeypatch):
    fake, box, archive_id = await _removed(client, app, monkeypatch)
    fake.fail("config unset", contains="user.taos.archive-id")
    resp = await restore(client, archive_id)
    assert resp.status_code == 200, resp.text
    assert "user.taos.archive-id" in resp.json()["warning"]
    assert live(app) is not None and entry_for(app) is None
    # One setting that fails does not keep the others from being put back.
    assert box["config"]["boot.autostart"] == "true" and box["status"] == "Running"
    fake.heal()
    assert (await remove(client)).status_code == 200


@pytest.mark.asyncio
async def test_a_failed_remove_does_not_bring_another_agent_back(client, app, monkeypatch):
    fake = install_fake(monkeypatch, snapshots_allowed=True)
    for slug in ("gardener", "cook"):
        await add_agent(app, slug)
        fake.add(f"taos-agent-{slug}")
    import tinyagentos.routes.agent_remove as module

    waiting, go_on = asyncio.Event(), asyncio.Event()
    real = module._revoke_shelf_grants

    async def revoke(request, agent, slug):
        if slug != "gardener":
            return await real(request, agent, slug)
        waiting.set()
        await go_on.wait()
        raise OSError("boom")

    monkeypatch.setattr(module, "_revoke_shelf_grants", revoke)
    first = asyncio.create_task(remove(client, "gardener"))
    await asyncio.wait_for(waiting.wait(), 10)
    second = asyncio.create_task(remove(client, "cook"))
    await asyncio.wait({second}, timeout=0.5)
    go_on.set()
    assert (await first).status_code == 500
    assert (await second).status_code == 200
    for config in (app.state.config, saved(app)):
        names = [a["name"] for a in config.agents]
        assert names.count("gardener") == 1 and "cook" not in names
        assert [e["archived_slug"] for e in config.archived_agents] == ["cook"]


@pytest.mark.asyncio
async def test_a_repeated_remove_keeps_the_container_it_already_marked(client, app, monkeypatch):
    import tinyagentos.routes.agent_remove as module

    fake = install_fake(monkeypatch, snapshots_allowed=False)
    await add_agent(app, "gardener")
    box = fake.add("taos-agent-gardener")
    with monkeypatch.context() as broken:
        async def revoke(*args):
            raise OSError("boom")

        broken.setattr(module, "_revoke_shelf_grants", revoke)
        assert (await remove(client)).status_code == 500
    fake.snapshots_allowed = True  # the project setting was changed meanwhile
    assert (await remove(client)).status_code == 200
    entry = entry_for(app)
    assert entry["kept_container"] is True and entry["autostart_before"] == "true"
    assert (await restore(client, entry["id"])).status_code == 200
    assert not any(m in box["config"] for m in MARKS)
    assert box["config"]["boot.autostart"] == "true" and box["status"] == "Running"


@pytest.mark.asyncio
@pytest.mark.parametrize("before", ["true", None])
async def test_autostart_survives_a_remove_cut_off_right_after_the_marks(client, app, monkeypatch, before):
    import tinyagentos.routes.agent_remove as module

    fake = install_fake(monkeypatch, snapshots_allowed=False)
    await add_agent(app, "gardener")
    box = fake.add("taos-agent-gardener")
    box["config"].pop("boot.autostart", None)
    if before:
        box["config"]["boot.autostart"] = before
    real = module.kept.mark_kept

    async def cut(*args, **kwargs):
        await real(*args, **kwargs)
        raise ServiceStopped

    with monkeypatch.context() as broken:
        broken.setattr(module.kept, "mark_kept", cut)
        with pytest.raises(BaseException):  # the client may wrap it
            await remove(client)
    _start_again(app)
    assert box["config"]["boot.autostart"] == "false" and live(app) is not None
    # Even when snapshots work by now, the marked container stays the archive.
    fake.snapshots_allowed = True
    assert (await remove(client, "gardener")).status_code == 200
    entry = entry_for(app)
    assert entry["kept_container"] and entry["autostart_before"] == before
    assert (await restore(client, entry["id"])).status_code == 200
    assert box["config"].get("boot.autostart") == before
    assert not any(key.startswith("user.taos.") for key in box["config"])


@pytest.mark.asyncio
@pytest.mark.parametrize("snapshots", [False, True])
async def test_purge_keeps_the_archive_when_the_container_cannot_be_deleted(client, app, monkeypatch, snapshots):
    fake = install_fake(monkeypatch, snapshots_allowed=snapshots)
    await add_agent(app, "gardener")
    fake.add("taos-agent-gardener")
    assert (await remove(client, "gardener")).status_code == 200
    archive_id = entry_for(app)["id"]
    fake.fail("delete", times=1)
    first = await client.delete(f"/api/agents/archived/{archive_id}")
    assert first.status_code == 500 and "could not delete" in first.json()["error"]
    assert entry_for(app)["id"] == archive_id and "taos-agent-gardener" in fake.containers
    assert (await client.delete(f"/api/agents/archived/{archive_id}")).status_code == 200
    assert entry_for(app) is None and not fake.containers


@pytest.mark.asyncio
async def test_purge_is_fine_when_the_container_is_already_gone(client, app, monkeypatch):
    fake = install_fake(monkeypatch, snapshots_allowed=False)
    await add_agent(app, "gardener")
    fake.add("taos-agent-gardener")
    assert (await remove(client, "gardener")).status_code == 200
    fake.containers.clear()
    assert (await client.delete(f"/api/agents/archived/{entry_for(app)['id']}")).status_code == 200
    assert entry_for(app) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("before,broken", [("true", "config set"), (None, "config unset")])
async def test_taking_back_the_marks_keeps_the_old_autostart_until_it_is_back(monkeypatch, before, broken):
    """A failed or cut off undo must leave the owner's setting readable for the next Remove."""
    from tinyagentos.containers import kept

    fake = install_fake(monkeypatch, snapshots_allowed=False)
    box = fake.add("taos-agent-gardener", status="Stopped", autostart=before)
    await kept.mark_kept(await kept.lookup(["taos-agent-gardener"]), archive_id="a1", archived_by="u1")

    fake.fail(broken, contains="boot.autostart", times=1)
    with pytest.raises(kept.KeptError, match="boot.autostart"):
        await kept.unmark_kept("taos-agent-gardener", autostart_before=before)
    found = await kept.lookup(["taos-agent-gardener"])
    assert kept.autostart_before(found) == before
    assert kept.ARCHIVE_ID not in box["config"]  # not taken for an archive any more

    await kept.unmark_kept("taos-agent-gardener", autostart_before=before)
    assert box["config"] == ({} if before is None else {"boot.autostart": before})
