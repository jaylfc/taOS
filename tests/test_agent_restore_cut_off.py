"""Restore of a removed agent that is cut off, repeated, or meets a Purge."""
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


async def _removed(client, app, monkeypatch):
    fake = install_fake(monkeypatch, snapshots_allowed=False)
    await add_agent(app, "gardener")
    box = fake.add("taos-agent-gardener")
    assert (await remove(client)).status_code == 200
    return fake, box, entry_for(app)["id"]


async def _cut_off(client, app, monkeypatch, fake, archive_id, *, at: str, after: bool):
    """Restore, stopped before or after the first command that holds *at*."""
    async def run(cmd, timeout=120):
        if at not in cmd:
            return await fake.run(cmd, timeout)
        if after:
            await fake.run(cmd, timeout)
        raise ServiceStopped()

    with monkeypatch.context() as stopped:
        stopped.setattr("tinyagentos.containers._run", run)
        with pytest.raises(BaseException):
            await restore(client, archive_id)
    _start_again(app)


@pytest.mark.asyncio
@pytest.mark.parametrize("then", ["restore", "purge"])
async def test_a_second_rename_that_fails_does_not_lose_the_container(client, app, monkeypatch, then):
    fake, box, archive_id = await _removed(client, app, monkeypatch)
    await add_agent(app, "gardener")
    await _cut_off(client, app, monkeypatch, fake, archive_id, at="rename", after=True)
    assert list(fake.containers) == ["taos-agent-gardener-2"]
    # The agent that had the name is gone, so the old name is free again.
    app.state.config.agents = [a for a in app.state.config.agents if a["name"] != "gardener"]
    fake.fail("rename")
    assert (await restore(client, archive_id)).status_code == 500
    _start_again(app)
    app.state.config.agents = [a for a in app.state.config.agents if a["name"] != "gardener"]
    fake.heal()
    if then == "purge":
        resp = await client.delete(f"/api/agents/archived/{archive_id}")
        assert resp.status_code == 200 and fake.containers == {}
        return
    resp = await restore(client, archive_id)
    assert resp.status_code == 200, resp.text
    assert resp.json()["name"] == "gardener"
    assert fake.containers == {"taos-agent-gardener": box}
    assert box["status"] == "Running" and not any(m in box["config"] for m in MARKS)


@pytest.mark.asyncio
async def test_a_restore_cut_off_after_the_save_is_finished_at_the_next_start(client, app, monkeypatch):
    from tinyagentos.agent_restore_kept import finish_interrupted_restores

    fake, box, archive_id = await _removed(client, app, monkeypatch)
    await _cut_off(client, app, monkeypatch, fake, archive_id, at="unset", after=False)
    assert live(app) is not None and entry_for(app) is None
    assert box["config"]["boot.autostart"] == "false"
    assert await finish_interrupted_restores(app.state, app.state.config) == ["gardener"]
    assert not any(m in box["config"] for m in MARKS)
    assert box["config"]["boot.autostart"] == "true"
    assert "restore_unfinished" not in live(app)
    assert saved(app).agents == app.state.config.agents
    before = len(fake.calls) if hasattr(fake, "calls") else None
    assert await finish_interrupted_restores(app.state, app.state.config) == []
    if before is not None:
        assert len(fake.calls) == before


@pytest.mark.asyncio
async def test_marks_that_stay_on_are_tried_again_at_the_next_start(client, app, monkeypatch):
    from tinyagentos.agent_restore_kept import finish_interrupted_restores

    fake, box, archive_id = await _removed(client, app, monkeypatch)
    fake.fail("config unset", contains="user.taos.archive-id")
    assert "warning" in (await restore(client, archive_id)).json()
    assert await finish_interrupted_restores(app.state, app.state.config) == []
    _start_again(app)
    fake.heal()
    assert await finish_interrupted_restores(app.state, app.state.config) == ["gardener"]
    assert not any(m in box["config"] for m in MARKS)


@pytest.mark.asyncio
async def test_a_container_that_another_archive_marked_is_left_alone(client, app, monkeypatch):
    from tinyagentos.agent_restore_kept import finish_interrupted_restores

    fake, box, archive_id = await _removed(client, app, monkeypatch)
    await _cut_off(client, app, monkeypatch, fake, archive_id, at="unset", after=False)
    box["config"]["user.taos.archive-id"] = "somebody-else"
    marked = dict(box["config"])
    assert await finish_interrupted_restores(app.state, app.state.config) == []
    assert box["config"] == marked


@pytest.mark.asyncio
async def test_remove_after_a_cut_off_restore_keeps_the_real_autostart(client, app, monkeypatch):
    fake, box, archive_id = await _removed(client, app, monkeypatch)
    await _cut_off(client, app, monkeypatch, fake, archive_id, at="unset", after=False)
    assert (await remove(client)).status_code == 200
    entry = entry_for(app)
    assert entry["autostart_before"] == "true"
    assert "restore_unfinished" not in entry["original"]
    assert (await restore(client, entry["id"])).status_code == 200
    assert box["config"]["boot.autostart"] == "true"
    assert "restore_unfinished" not in live(app)


@pytest.mark.asyncio
async def test_purge_waits_for_a_restore_that_is_running(client, app, monkeypatch):
    fake, box, archive_id = await _removed(client, app, monkeypatch)
    waiting, go_on = asyncio.Event(), asyncio.Event()

    async def run(cmd, timeout=120):
        answer = await fake.run(cmd, timeout)
        if any("TAOS_LOCAL_TOKEN" in part for part in cmd):
            waiting.set()
            await go_on.wait()
        return answer

    monkeypatch.setattr("tinyagentos.containers._run", run)
    restoring = asyncio.create_task(restore(client, archive_id))
    await asyncio.wait_for(waiting.wait(), 10)
    purging = asyncio.create_task(client.delete(f"/api/agents/archived/{archive_id}"))
    await asyncio.wait({purging}, timeout=1)
    go_on.set()
    assert (await restoring).status_code == 200
    assert (await purging).status_code == 404
    assert live(app) is not None
    assert fake.containers == {"taos-agent-gardener": box} and box["status"] == "Running"


class _Keys:
    """The key store: every restore gets a new key."""

    def __init__(self):
        self.made = 0

    async def create_agent_key(self, slug, models=None):
        self.made += 1
        return f"key-{self.made}"

    async def delete_agent_key(self, key):
        return True


@pytest.mark.asyncio
@pytest.mark.parametrize("snapshots", [False, True])
async def test_the_container_has_the_key_of_the_record_when_it_is_cut_off(client, app, monkeypatch, snapshots):
    fake = install_fake(monkeypatch, snapshots_allowed=snapshots)
    monkeypatch.setattr(app.state, "llm_proxy", _Keys(), raising=False)
    await add_agent(app, "gardener")
    box = fake.add("taos-agent-gardener")
    assert (await remove(client)).status_code == 200
    # Cut off at the first command after the agent is saved as live.
    await _cut_off(client, app, monkeypatch, fake, entry_for(app)["id"],
                   at="start" if snapshots else "unset", after=False)
    key = live(app)["llm_key"]
    assert key and box["config"]["environment.LITELLM_API_KEY"] == key
    assert box["config"]["environment.OPENAI_API_KEY"] == key


@pytest.mark.asyncio
@pytest.mark.parametrize("fault", ["store", "first", "second"])
async def test_without_its_new_model_key_nothing_is_restored(client, app, monkeypatch, fault):
    """The old key is revoked: the agent would be listed and never answer."""
    fake, box, archive_id = await _removed(client, app, monkeypatch)
    keys, revoked = _Keys(), []
    make = keys.create_agent_key

    async def no_key(slug, models=None):
        return None

    async def delete(key):
        revoked.append(key)
        return True

    keys.delete_agent_key = delete
    monkeypatch.setattr(app.state, "llm_proxy", keys, raising=False)
    if fault == "store":
        keys.create_agent_key = no_key
    else:
        fake.fail("config set", contains="LITELLM_API_KEY" if fault == "first" else "OPENAI_API_KEY")
    resp = await restore(client, archive_id)
    assert resp.status_code == 500 and "model key" in resp.json()["error"]
    assert live(app) is None and entry_for(app) is not None and box["status"] == "Stopped"
    assert revoked == ([] if fault == "store" else ["key-1"])
    # The same archive again, once the fault is gone.
    fake.heal()
    keys.create_agent_key = make
    assert (await restore(client, archive_id)).status_code == 200
    assert live(app)["status"] == "running"
    assert box["config"]["environment.OPENAI_API_KEY"] == live(app)["llm_key"]


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/api/agents/gardener/stop", "/api/agents/bulk/stop"])
@pytest.mark.parametrize("when", ["during", "before"])
async def test_a_stop_by_the_owner_wins_over_the_rest_of_a_restore(client, app, monkeypatch, path, when):
    from tinyagentos.agent_restore_kept import finish_interrupted_restores

    fake, box, archive_id = await _removed(client, app, monkeypatch)
    await _cut_off(client, app, monkeypatch, fake, archive_id, at="unset", after=False)
    waiting, go_on = asyncio.Event(), asyncio.Event()
    held = "start" if when == "during" else "unset"

    async def run(cmd, timeout=120):
        if held in cmd and not waiting.is_set():
            waiting.set()
            await go_on.wait()
        return await fake.run(cmd, timeout)

    monkeypatch.setattr("tinyagentos.containers._run", run)
    finishing = asyncio.create_task(finish_interrupted_restores(app.state, app.state.config))
    await asyncio.wait_for(waiting.wait(), 10)
    stopping = asyncio.create_task(client.post(path))
    await asyncio.wait({stopping}, timeout=3)  # longer than the two seconds of grace
    go_on.set()
    assert (await stopping).status_code == 200
    assert await finishing == ["gardener"]
    assert box["status"] == "Stopped"
    assert "restore_unfinished" not in saved(app).agents[-1]


@pytest.mark.asyncio
async def test_a_restore_is_not_finished_over_a_later_removal(client, app, monkeypatch):
    from tinyagentos.agent_restore_kept import finish_interrupted_restores

    fake, box, archive_id = await _removed(client, app, monkeypatch)
    await _cut_off(client, app, monkeypatch, fake, archive_id, at="unset", after=False)

    async def broken(*args):
        raise RuntimeError("the grants store is locked")

    with monkeypatch.context() as failing:
        failing.setattr("tinyagentos.routes.agent_remove._revoke_shelf_grants", broken)
        assert (await remove(client)).status_code == 500
    _start_again(app)
    assert await finish_interrupted_restores(app.state, app.state.config) == []
    assert box["config"]["boot.autostart"] == "false" and all(m in box["config"] for m in MARKS)
    # The repeated Remove and a Restore still know the real setting.
    assert (await remove(client)).status_code == 200
    assert (await restore(client, entry_for(app)["id"])).status_code == 200
    assert box["config"]["boot.autostart"] == "true"


@pytest.mark.asyncio
async def test_a_container_under_the_display_name_is_finished_too(client, app, monkeypatch):
    from tinyagentos.agent_restore_kept import finish_interrupted_restores

    fake = install_fake(monkeypatch, snapshots_allowed=False)
    agent = await add_agent(app, "gardener-2")
    agent["display_name"] = "gardener"
    box = fake.add("taos-agent-gardener")
    assert (await remove(client, "gardener-2")).status_code == 200
    await _cut_off(client, app, monkeypatch, fake, entry_for(app, "gardener-2")["id"], at="unset", after=False)
    assert await finish_interrupted_restores(app.state, app.state.config) == ["gardener-2"]
    assert box["config"]["boot.autostart"] == "true" and not any(m in box["config"] for m in MARKS)


@pytest.mark.asyncio
async def test_remove_waits_for_a_restore_that_is_running(client, app, monkeypatch):
    fake, box, archive_id = await _removed(client, app, monkeypatch)
    waiting, go_on = asyncio.Event(), asyncio.Event()

    async def run(cmd, timeout=120):
        if "start" in cmd and not waiting.is_set():
            waiting.set()
            await go_on.wait()
        return await fake.run(cmd, timeout)

    monkeypatch.setattr("tinyagentos.containers._run", run)
    restoring = asyncio.create_task(restore(client, archive_id))
    await asyncio.wait_for(waiting.wait(), 10)
    removing = asyncio.create_task(remove(client))
    await asyncio.wait({removing}, timeout=1)
    go_on.set()
    assert (await restoring).status_code == 200 and (await removing).status_code == 200
    assert box["status"] == "Stopped" and box["config"]["boot.autostart"] == "false"
    assert entry_for(app)["autostart_before"] == "true"


@pytest.mark.asyncio
async def test_a_removal_after_a_cut_off_restore_keeps_the_container(client, app, monkeypatch):
    fake, box, archive_id = await _removed(client, app, monkeypatch)
    await _cut_off(client, app, monkeypatch, fake, archive_id, at="unset", after=False)
    fake.snapshots_allowed = True
    assert (await remove(client)).status_code == 200
    entry = entry_for(app)
    assert entry["kept_container"] and entry["snapshot_name"] is None
    assert (await restore(client, entry["id"])).status_code == 200
    assert box["config"]["boot.autostart"] == "true" and not any(m in box["config"] for m in MARKS)


@pytest.mark.asyncio
@pytest.mark.parametrize("snapshots", [False, True])
@pytest.mark.parametrize("after", [False, True])
async def test_the_next_start_brings_the_agent_and_its_chat_back(client, app, monkeypatch, snapshots, after):
    """Seen on a real machine: the marks were gone, the agent stayed off."""
    from tinyagentos.agent_restore_kept import finish_interrupted_restores

    fake = install_fake(monkeypatch, snapshots_allowed=snapshots)
    agent = await add_agent(app, "gardener")
    channel = await app.state.chat_channels.create_channel(
        name="gardener", type="dm", created_by="user", members=["user", "gardener"],
    )
    agent["chat_channel_id"] = channel["id"]
    box = fake.add("taos-agent-gardener")
    assert (await remove(client)).status_code == 200
    archive_id = entry_for(app)["id"]
    assert (await app.state.chat_channels.get_channel(channel["id"]))["settings"]["archived"]
    await _cut_off(client, app, monkeypatch, fake, archive_id, at="start", after=after)
    assert await finish_interrupted_restores(app.state, app.state.config) == ["gardener"]
    assert box["status"] == "Running" and live(app)["status"] == "running"
    assert not (await app.state.chat_channels.get_channel(channel["id"]))["settings"]["archived"]
    assert "restore_unfinished" not in live(app) and saved(app).agents == app.state.config.agents


@pytest.mark.asyncio
async def test_messages_of_the_archive_come_back_at_the_next_start(client, app, monkeypatch):
    import json
    from tinyagentos.agent_restore_kept import finish_interrupted_restores

    fake, _, archive_id = await _removed(client, app, monkeypatch)
    folder = app.state.data_dir / entry_for(app)["archive_dir"] / "chat"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "chat-export.jsonl").write_text('not json\n' + json.dumps({"id": "m1"}) + "\n")
    seen = []

    async def ensure(message):
        seen.append(message["id"])

    monkeypatch.setattr(app.state.chat_messages, "ensure_message", ensure)
    await _cut_off(client, app, monkeypatch, fake, archive_id, at="start", after=True)
    assert seen == []
    await finish_interrupted_restores(app.state, app.state.config)
    assert seen == ["m1"]


@pytest.mark.asyncio
async def test_a_half_made_agent_is_not_started_at_the_next_start(client, app, monkeypatch):
    from tinyagentos.agent_restore_kept import finish_interrupted_restores

    fake = install_fake(monkeypatch, snapshots_allowed=False)
    await add_agent(app, "gardener", status="failed")
    box = fake.add("taos-agent-gardener", status="Stopped")
    assert (await remove(client)).status_code == 200
    await _cut_off(client, app, monkeypatch, fake, entry_for(app)["id"], at="unset", after=False)
    assert await finish_interrupted_restores(app.state, app.state.config) == ["gardener"]
    assert box["status"] == "Stopped"


@pytest.mark.asyncio
async def test_an_agent_the_owner_switched_off_stays_off(client, app, monkeypatch):
    """The marks could not be taken off, but the agent did start."""
    from tinyagentos.agent_restore_kept import finish_interrupted_restores

    fake, box, archive_id = await _removed(client, app, monkeypatch)
    fake.fail("config unset", contains="user.taos.archive-id")
    assert "warning" in (await restore(client, archive_id)).json()
    assert box["status"] == "Running"
    box["status"] = "Stopped"
    _start_again(app)
    fake.heal()
    assert await finish_interrupted_restores(app.state, app.state.config) == ["gardener"]
    assert box["status"] == "Stopped"


@pytest.mark.asyncio
async def test_a_removal_after_a_cut_off_snapshot_restore_takes_a_snapshot(client, app, monkeypatch):
    fake = install_fake(monkeypatch, snapshots_allowed=True)
    await add_agent(app, "gardener")
    box = fake.add("taos-agent-gardener")
    assert (await remove(client)).status_code == 200
    await _cut_off(client, app, monkeypatch, fake, entry_for(app)["id"], at="start", after=False)
    before = box["config"].get("boot.autostart")
    assert (await remove(client)).status_code == 200
    entry = entry_for(app)
    assert entry["snapshot_name"] and not entry.get("kept_container")
    assert "restore_unfinished" not in entry["original"]
    assert box["config"].get("boot.autostart") == before


@pytest.mark.asyncio
@pytest.mark.parametrize("snapshots", [False, True])
async def test_a_restored_agent_is_listed_as_running(client, app, monkeypatch, snapshots):
    """Chat answers "is not running" for every other status."""
    fake = install_fake(monkeypatch, snapshots_allowed=snapshots)
    await add_agent(app, "gardener")
    fake.add("taos-agent-gardener")
    assert (await remove(client)).status_code == 200
    assert (await restore(client, entry_for(app)["id"])).status_code == 200
    assert live(app)["status"] == "running" and saved(app).agents[-1]["status"] == "running"


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/api/agents/gardener/start", "/api/agents/bulk/start"])
async def test_start_repairs_an_agent_whose_container_did_not_start(client, app, monkeypatch, path):
    fake, box, archive_id = await _removed(client, app, monkeypatch)
    fake.fail("start")
    assert (await restore(client, archive_id)).status_code == 200
    assert live(app)["status"] == "stopped"
    fake.heal()
    assert (await client.post(path)).status_code == 200
    assert box["status"] == "Running"
    assert live(app)["status"] == "running" and saved(app).agents[-1]["status"] == "running"


@pytest.mark.asyncio
@pytest.mark.parametrize("box_status, status", [("Running", "running"), ("Stopped", "stopped")])
async def test_agents_restored_by_an_older_version_are_repaired_at_the_start(
    app, client, monkeypatch, box_status, status,
):
    from tinyagentos.agent_restore_kept import finish_interrupted_restores

    fake = install_fake(monkeypatch, snapshots_allowed=True)
    await add_agent(app, "gardener", status="stopped")
    fake.add("taos-agent-gardener", status=box_status)
    assert await finish_interrupted_restores(app.state, app.state.config) == []
    assert saved(app).agents[-1]["status"] == status


@pytest.mark.asyncio
async def test_an_agent_without_its_new_credentials_is_not_called_running(client, app, monkeypatch):
    fake, box, archive_id = await _removed(client, app, monkeypatch)
    fake.fail("exec")
    resp = await restore(client, archive_id)
    assert resp.status_code == 200 and "credentials" in resp.json()["warning"]
    assert box["status"] == "Running" and live(app)["status"] == "stopped"
    again = await client.post("/api/agents/gardener/start")
    assert "credentials" in again.json()["warning"] and live(app)["status"] == "stopped"
    fake.heal()
    assert "warning" not in (await client.post("/api/agents/gardener/start")).json()
    assert live(app)["status"] == "running" and saved(app).agents[-1]["status"] == "running"
