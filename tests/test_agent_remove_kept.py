"""Remove an agent when Incus refuses snapshots: the stopped container is the
archive. Everything goes through the web routes, against a stateful fake of
``incus``.
"""
from __future__ import annotations

import pytest
import pytest_asyncio

from tests.fakes.remove_agent import (
    MARKS, add_agent, entry_for, install_fake, live, remove, restore, saved,
)

REASON = "Removing did not finish. Try Remove again."


@pytest_asyncio.fixture
async def grants(client, app):
    store = app.state.agent_grants
    opened = store._db is None
    if opened:
        await store.init()
    yield store
    if opened:
        await store.close()


async def _setup(app, monkeypatch, *, allowed=False, container="Running",
                 autostart="true", status="running"):
    fake = install_fake(monkeypatch, snapshots_allowed=allowed)
    await add_agent(app, "gardener", status=status)
    fake.add("taos-agent-gardener", status=container, autostart=autostart)
    return fake, fake.containers["taos-agent-gardener"]


@pytest.mark.asyncio
async def test_01_refused_snapshot_keeps_the_stopped_container(client, app, monkeypatch):
    fake, box = await _setup(app, monkeypatch)
    resp = await remove(client)
    assert resp.status_code == 200, resp.text
    entry = entry_for(app)
    assert box["status"] == "Stopped"
    assert box["config"]["user.taos.archive-id"] == entry["id"]
    assert box["config"]["user.taos.archived-at"]
    assert box["config"]["user.taos.archived-by"] == entry["archived_by"]
    assert box["config"]["boot.autostart"] == "false"
    assert entry["kept_container"] is True
    assert entry["snapshot_name"] is None
    assert entry["autostart_before"] == "true"
    assert entry["original"]["status"] == "running"
    assert live(app) is None
    assert saved(app).archived_agents[-1]["kept_container"] is True
    # Every kept-container command names the project of the found container.
    assert all("--project" in c for c in fake.ran("config", "set"))


@pytest.mark.asyncio
async def test_02_remove_never_changes_a_project_setting(client, app, monkeypatch):
    fake, _ = await _setup(app, monkeypatch)
    await remove(client)
    assert fake.ran("project") == []


@pytest.mark.asyncio
async def test_03_allowed_snapshot_is_archived_as_before(client, app, monkeypatch):
    fake, box = await _setup(app, monkeypatch, allowed=True)
    resp = await remove(client)
    assert resp.status_code == 200, resp.text
    entry = entry_for(app)
    assert entry["snapshot_name"] in box["snapshots"]
    assert not any(m in box["config"] for m in MARKS)
    assert entry["archived_by"]


@pytest.mark.asyncio
@pytest.mark.parametrize("autostart", ["true", "false", None])
async def test_04_remove_then_restore_a_kept_container(client, app, monkeypatch, autostart):
    fake, box = await _setup(app, monkeypatch, autostart=autostart)
    assert (await remove(client)).status_code == 200
    archive_id = entry_for(app)["id"]
    fake.calls.clear()
    resp = await restore(client, archive_id)
    assert resp.status_code == 200, resp.text
    assert fake.ran("snapshot") == []
    assert fake.containers["taos-agent-gardener"] is box
    assert not any(m in box["config"] for m in MARKS)
    assert box["config"].get("boot.autostart") == autostart
    assert box["status"] == "Running"
    assert live(app) is not None and entry_for(app) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("damage", ["other-id", "gone", "running"])
async def test_05_restore_refuses_a_container_that_is_not_this_archive(client, app, monkeypatch, damage):
    fake, box = await _setup(app, monkeypatch)
    resp = await remove(client)
    assert resp.status_code == 200, resp.text
    archive_id = entry_for(app)["id"]
    if damage == "other-id":
        box["config"]["user.taos.archive-id"] = "somebody-else"
    elif damage == "gone":
        del fake.containers["taos-agent-gardener"]
    else:
        box["status"] = "Running"
    fake.calls.clear()
    resp = await restore(client, archive_id)
    assert resp.status_code == 409, resp.text
    assert entry_for(app) is not None and live(app) is None
    assert fake.ran("start") == []


@pytest.mark.asyncio
async def test_06_half_made_agent_is_removed_and_comes_back_failed(client, app, monkeypatch):
    fake, box = await _setup(app, monkeypatch, status="failed", container="Stopped")
    resp = await remove(client)
    assert resp.status_code == 200, resp.text
    fake.calls.clear()
    resp = await restore(client, entry_for(app)["id"])
    assert resp.status_code == 200, resp.text
    assert live(app)["status"] == "failed"
    assert fake.ran("start") == []
    assert box["status"] == "Stopped"


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["missing", "error", "garbage", "timeout"])
async def test_07_no_answer_from_incus_changes_nothing(client, app, monkeypatch, mode):
    fake, box = await _setup(app, monkeypatch)
    token = app.state.auth.mint_agent_local_token("gardener")
    before = app.state.config.config_path.read_bytes()
    fake.fail("list", mode=mode)
    resp = await remove(client)
    assert resp.status_code == 503, resp.text
    assert resp.json()["error"] == "The container service does not answer. Nothing was changed."
    assert app.state.config.config_path.read_bytes() == before
    assert "id" not in live(app)
    assert app.state.auth.validate_local_token(token)
    assert fake.ran("stop") == [] and box["status"] == "Running"


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["error", "noop"])
async def test_08_a_container_that_does_not_stop_is_not_archived(client, app, monkeypatch, mode):
    fake, box = await _setup(app, monkeypatch, allowed=True)
    fake.fail("stop", mode=mode)
    resp = await remove(client)
    assert resp.status_code == 500, resp.text
    assert fake.ran("snapshot") == []
    assert box["status"] == "Running"
    assert live(app)["status"] == "running" and entry_for(app) is None


_BEFORE_REVOKE = {
    "mark": ({"command": "config set", "contains": "user.taos.archived-at"}, 500),
    "autostart": ({"command": "config set", "contains": "boot.autostart=false"}, 500),
    "snapshot-error": ({"command": "snapshot create"}, 500),
    "snapshot-timeout": ({"command": "snapshot create", "mode": "timeout"}, 504),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("was", ["Running", "Stopped", "Frozen"])
@pytest.mark.parametrize("step", list(_BEFORE_REVOKE))
async def test_09_a_failure_before_the_revoke_is_undone(client, app, monkeypatch, step, was):
    fake, box = await _setup(app, monkeypatch, container=was)
    token = app.state.auth.mint_agent_local_token("gardener")
    rule, status = _BEFORE_REVOKE[step]
    fake.fail(**rule)
    resp = await remove(client)
    assert resp.status_code == status, resp.text
    # A paused container is left stopped, and the error says so.
    assert box["status"] == ("Running" if was == "Running" else "Stopped")
    assert ("paused" in resp.json()["error"]) is (was == "Frozen")
    assert not any(m in box["config"] for m in MARKS)
    assert box["config"]["boot.autostart"] == "true"
    assert live(app)["status"] == "running" and entry_for(app) is None
    assert app.state.auth.validate_local_token(token)


@pytest.mark.asyncio
async def test_09b_a_failed_start_during_the_undo_is_reported(client, app, monkeypatch):
    fake, _ = await _setup(app, monkeypatch)
    fake.fail("snapshot create")
    fake.fail("start")
    resp = await remove(client)
    assert resp.status_code == 500
    assert "could not be started again" in resp.json()["error"]


def _break(app, monkeypatch, grants, step):
    """Make one step between the first revoke and the save fail."""
    def boom(*args, **kwargs):
        raise OSError("boom")

    async def aboom(*args, **kwargs):
        raise OSError("boom")

    if step == "token":
        monkeypatch.setattr("tinyagentos.auth.AuthManager.unbind_local_token_agent", boom)
    elif step == "shelf":
        monkeypatch.setattr(grants, "revoke_shelf_grants_on_shelf", aboom)
    else:
        import tinyagentos.config as config_module

        real = config_module.atomic_write_text
        left = [1 if step == "save" else 99]

        def write(*args, **kwargs):
            if left[0]:
                left[0] -= 1
                raise OSError("disk full")
            return real(*args, **kwargs)

        monkeypatch.setattr(config_module, "atomic_write_text", write)


@pytest.mark.asyncio
@pytest.mark.parametrize("allowed", [True, False])
@pytest.mark.parametrize("step", ["token", "shelf", "save"])
async def test_10_a_failure_after_the_revoke_can_be_repeated(client, app, monkeypatch, grants, step, allowed):
    fake, box = await _setup(app, monkeypatch, allowed=allowed)
    with monkeypatch.context() as broken:
        _break(app, broken, grants, step)
        resp = await remove(client)
    assert resp.status_code == 500, resp.text
    assert box["status"] == "Stopped" and fake.ran("start") == []
    agent = next(a for a in saved(app).agents if a["name"] == "gardener")
    assert (agent["status"], agent["status_reason"]) == ("failed", REASON)
    assert saved(app).archived_agents == [] and entry_for(app) is None

    resp = await remove(client)
    assert resp.status_code == 200, resp.text
    entry = entry_for(app)
    # The archive holds what the agent was before the first attempt.
    assert entry["original"]["status"] == "running"
    assert "status_reason" not in entry["original"]
    assert "remove_pending" not in entry["original"]
    if not allowed:
        assert entry["autostart_before"] == "true"
    assert (await restore(client, entry["id"])).status_code == 200
    assert box["status"] == "Running" and box["config"]["boot.autostart"] == "true"


@pytest.mark.asyncio
async def test_10b_an_unwritable_settings_file_keeps_the_state_in_memory(client, app, monkeypatch, grants):
    await _setup(app, monkeypatch)
    before = app.state.config.config_path.read_bytes()
    with monkeypatch.context() as broken:
        _break(app, broken, grants, "save-always")
        resp = await remove(client)
    assert resp.status_code == 500 and "disk full" in resp.json()["error"]
    assert app.state.config.config_path.read_bytes() == before
    assert (live(app)["status"], live(app)["status_reason"]) == ("failed", REASON)
    assert app.state.config.archived_agents == []
    assert (await remove(client)).status_code == 200


@pytest.mark.asyncio
async def test_10c_a_retry_that_fails_early_does_not_start_or_unmark(client, app, monkeypatch, grants):
    fake, box = await _setup(app, monkeypatch)
    with monkeypatch.context() as broken:
        _break(app, broken, grants, "shelf")
        assert (await remove(client)).status_code == 500
    fake.fail("config set", contains="user.taos.archived-at")
    assert (await remove(client)).status_code == 500
    assert box["status"] == "Stopped" and fake.ran("start") == []
    assert box["config"]["boot.autostart"] == "false"
    fake.heal()
    assert (await remove(client)).status_code == 200
    assert entry_for(app)["autostart_before"] == "true"


@pytest.mark.asyncio
async def test_agent_without_a_container_is_removed_as_before(client, app, monkeypatch):
    install_fake(monkeypatch, snapshots_allowed=False)
    await add_agent(app, "gardener", status="failed")
    resp = await remove(client)
    assert resp.status_code == 200 and resp.json()["status"] == "deleted"
    assert live(app) is None and entry_for(app) is None
