"""What a Restore could not do is tried again, and only that."""
from __future__ import annotations

import pytest

from fakes.remove_agent import add_agent, entry_for, install_fake, live, remove, restore, saved


async def _removed(client, app, monkeypatch):
    fake = install_fake(monkeypatch, snapshots_allowed=False)
    agent = await add_agent(app, "gardener")
    channel = await app.state.chat_channels.create_channel(
        name="gardener", type="dm", created_by="user", members=["user", "gardener"],
    )
    agent["chat_channel_id"] = channel["id"]
    box = fake.add("taos-agent-gardener")
    assert (await remove(client)).status_code == 200
    return fake, box, entry_for(app)["id"], channel["id"]


async def _next_start(app) -> list[str]:
    from tinyagentos.agent_restore_kept import finish_interrupted_restores

    app.state.config.agents = saved(app).agents
    return await finish_interrupted_restores(app.state, app.state.config)


@pytest.mark.asyncio
async def test_a_container_that_did_not_start_is_started_by_the_next_start(client, app, monkeypatch):
    fake, box, archive_id, _ = await _removed(client, app, monkeypatch)
    fake.fail("start")
    assert "could not be started" in (await restore(client, archive_id)).json()["warning"]
    assert await _next_start(app) == []
    assert box["status"] == "Stopped"
    fake.heal()
    assert await _next_start(app) == ["gardener"]
    assert box["status"] == "Running" and live(app)["status"] == "running"


@pytest.mark.asyncio
async def test_an_agent_the_owner_started_and_stopped_is_left_off(client, app, monkeypatch):
    fake, box, archive_id, _ = await _removed(client, app, monkeypatch)
    fake.fail("start")
    await restore(client, archive_id)
    fake.heal()
    assert (await client.post("/api/agents/gardener/start")).status_code == 200
    box["status"] = "Stopped"
    assert await _next_start(app) == ["gardener"]
    assert box["status"] == "Stopped"


@pytest.mark.asyncio
@pytest.mark.parametrize("store, method", [
    ("chat_channels", "set_settings"), ("chat_messages", "ensure_message"),
])
async def test_a_chat_store_that_fails_is_asked_again(client, app, monkeypatch, store, method):
    fake, box, archive_id, channel_id = await _removed(client, app, monkeypatch)
    folder = app.state.data_dir / entry_for(app)["archive_dir"] / "chat"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "chat-export.jsonl").write_text('{"id": "m1"}\n')
    imported = []

    async def ensure(message):
        imported.append(message["id"])

    async def locked(*_args, **_kwargs):
        raise OSError("database is locked")

    monkeypatch.setattr(app.state.chat_messages, "ensure_message", ensure)
    with monkeypatch.context() as broken:
        broken.setattr(getattr(app.state, store), method, locked)
        assert "chat" in (await restore(client, archive_id)).json()["warning"]
    assert live(app)["status"] == "running"
    box["status"] = "Stopped"  # by the owner
    imported.clear()
    assert await _next_start(app) == ["gardener"]
    assert imported == ["m1"] and box["status"] == "Stopped"
    assert not (await app.state.chat_channels.get_channel(channel_id))["settings"]["archived"]


@pytest.mark.asyncio
async def test_bulk_start_repeats_the_credentials_of_a_running_container(client, app, monkeypatch):
    """incus answers "already running" with an error."""
    fake, box, archive_id, _ = await _removed(client, app, monkeypatch)
    fake.fail("exec")
    assert "credentials" in (await restore(client, archive_id)).json()["warning"]
    fake.heal()

    async def already_running(name):
        return {"success": False, "output": "The instance is already running"}

    monkeypatch.setattr("tinyagentos.containers.start_container", already_running)
    answer = (await client.post("/api/agents/bulk/start")).json()
    assert answer["results"]["gardener"] == {"success": True}
    assert live(app)["status"] == "running" and saved(app).agents[-1]["status"] == "running"
