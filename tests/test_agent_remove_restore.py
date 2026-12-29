"""Names held by a removed agent, restore failures, and old settings files."""
from __future__ import annotations

import pytest
import yaml

from tests.fakes.remove_agent import (
    MARKS, add_agent, entry_for, install_fake, live, remove, restore,
)


async def _create(client, name="gardener"):
    resp = await client.post("/api/agents", json={"name": name, "host": "", "qmd_index": ""})
    assert resp.status_code == 200, resp.text
    return resp.json()["name"]


async def _removed(client, app, monkeypatch, allowed=False):
    fake = install_fake(monkeypatch, snapshots_allowed=allowed)
    await add_agent(app, "gardener")
    fake.add("taos-agent-gardener")
    resp = await remove(client)
    assert resp.status_code == 200, resp.text
    return fake, entry_for(app)["id"]


@pytest.mark.asyncio
@pytest.mark.parametrize("allowed", [False, True], ids=["kept", "snapshot"])
async def test_11_the_name_of_a_removed_agent_stays_taken(client, app, monkeypatch, allowed):
    fake, archive_id = await _removed(client, app, monkeypatch, allowed)
    assert await _create(client) == "gardener-2"
    assert live(app, "gardener-2")["display_name"] == "gardener"
    resp = await restore(client, archive_id)
    assert resp.status_code == 200, resp.text
    assert resp.json()["name"] == "gardener"
    assert "taos-agent-gardener" in fake.containers
    assert (await remove(client)).status_code == 200
    assert (await client.delete(f"/api/agents/archived/{entry_for(app)['id']}")).status_code == 200
    assert "taos-agent-gardener" not in fake.containers
    assert await _create(client) == "gardener"


@pytest.mark.asyncio
async def test_11b_removing_the_second_agent_leaves_the_first_ones_container(client, app, monkeypatch):
    """``gardener-2`` shows the name ``gardener``; with no container of its own
    it must not be matched to the removed gardener's container."""
    fake, archive_id = await _removed(client, app, monkeypatch)
    assert await _create(client) == "gardener-2"
    box = fake.containers["taos-agent-gardener"]
    marks = dict(box["config"])
    resp = await remove(client, "gardener-2")
    assert resp.status_code == 200 and resp.json()["status"] == "deleted", resp.text
    assert box["config"] == marks
    assert entry_for(app)["id"] == archive_id


@pytest.mark.asyncio
async def test_12_a_failed_rename_stops_the_restore(client, app, monkeypatch):
    fake, archive_id = await _removed(client, app, monkeypatch, allowed=True)
    # An install where the name was handed out again before it was reserved.
    await add_agent(app, "gardener")
    fake.fail("rename")
    resp = await restore(client, archive_id)
    assert resp.status_code == 500, resp.text
    assert entry_for(app)["id"] == archive_id
    assert live(app, "gardener-2") is None and fake.ran("start") == []


@pytest.mark.asyncio
async def test_13_json_import_refuses_the_name_of_a_kept_agent(client, app, monkeypatch):
    await _removed(client, app, monkeypatch, allowed=True)
    resp = await client.post("/api/agents/import", json={"agent": {"name": "gardener"}})
    assert resp.status_code == 409, resp.text
    assert live(app) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("step", ["token", "unmark", "save"])
@pytest.mark.parametrize("renamed", [False, True])
async def test_a_failed_restore_of_a_kept_container_keeps_it_archived(client, app, monkeypatch, step, renamed):
    fake, archive_id = await _removed(client, app, monkeypatch)
    if renamed:
        await add_agent(app, "gardener")
    box = fake.containers["taos-agent-gardener"]
    marks = dict(box["config"])
    with monkeypatch.context() as broken:
        if step == "token":
            fake.fail("config set", contains="environment.TAOS_LOCAL_TOKEN", times=1)
        elif step == "unmark":
            fake.fail("config unset", contains="user.taos.archive-id", times=1)
        else:
            import tinyagentos.config as config_module

            def write(*args, **kwargs):
                raise OSError("disk full")

            broken.setattr(config_module, "atomic_write_text", write)
        resp = await restore(client, archive_id)
    assert resp.status_code == 500, resp.text
    assert fake.containers.get("taos-agent-gardener") is box, "not under its recorded name"
    for key in (*MARKS, "boot.autostart"):
        assert box["config"][key] == marks[key]
    assert box["status"] == "Stopped" and fake.ran("start") == []
    assert entry_for(app)["id"] == archive_id

    resp = await restore(client, archive_id)
    assert resp.status_code == 200, resp.text
    assert resp.json()["name"] == ("gardener-2" if renamed else "gardener")


@pytest.mark.asyncio
async def test_restore_of_an_agent_that_never_had_a_container(client, app, monkeypatch):
    install_fake(monkeypatch, snapshots_allowed=False)
    await add_agent(app, "gardener", status="failed")
    trace = app.state.data_dir / "trace" / "gardener"
    trace.mkdir(parents=True)
    (trace / "t.jsonl").write_text("{}")
    assert (await remove(client)).status_code == 200
    resp = await restore(client, entry_for(app)["id"])
    assert resp.status_code == 409, resp.text
    assert resp.json()["error"] == "This agent never had a container. Create it again."
    assert entry_for(app) is not None


@pytest.mark.asyncio
async def test_purge_of_a_kept_container(client, app, monkeypatch):
    fake, archive_id = await _removed(client, app, monkeypatch)
    assert (await client.delete(f"/api/agents/archived/{archive_id}")).status_code == 200
    assert fake.containers == {} and entry_for(app) is None


@pytest.mark.asyncio
async def test_purge_without_a_container_destroys_no_namesake(client, app, monkeypatch):
    """An old entry that never had a container must not take down the
    container a later agent of that name owns."""
    fake = install_fake(monkeypatch, snapshots_allowed=False)
    fake.add("taos-agent-gardener")
    app.state.config.archived_agents.append(_entry("t1", "gardener", snapshot_name=None))
    await add_agent(app, "gardener")
    assert (await client.delete("/api/agents/archived/t1")).status_code == 200
    assert "taos-agent-gardener" in fake.containers


def _entry(archive_id, slug, **extra):
    """An archive entry in the shape the beta.63 code wrote."""
    return {
        "id": archive_id, "archived_at": "20261001T000000", "archived_slug": slug,
        "export_path": None, "archive_dir": f"archive/{slug}-20261001T000000",
        "original": {"name": slug, "display_name": slug, "status": "running"},
        **extra,
    }


class TestSettingsFileFromBeta63:
    """Built from v1.0.0-beta.63's ``agent_archive``, its orphan reconcile and
    the older legacy shape that code still carried."""

    @pytest.fixture
    def tmp_data_dir(self, tmp_data_dir):
        path = tmp_data_dir / "config.yaml"
        data = yaml.safe_load(path.read_text())
        data["archived_agents"] = [
            _entry("snap", "alpha", container_name="taos-agent-alpha",
                   snapshot_name="taos-archive-20261001T000000"),
            _entry("tomb", "bravo", snapshot_name=None),
            _entry("legacy", "charlie", archive_container="taos-archived-charlie-1"),
            _entry("orphan", "delta", container_name="taos-delta",
                   snapshot_name="taos-archive-20261001T000000", orphan_reconciled=True),
        ]
        path.write_text(yaml.dump(data))
        return tmp_data_dir

    @pytest.mark.asyncio
    async def test_loads_lists_restores_and_purges(self, client, app, monkeypatch):
        fake = install_fake(monkeypatch, snapshots_allowed=True)
        for name in ("taos-agent-alpha", "taos-delta"):
            fake.add(name, status="Stopped")["snapshots"].add("taos-archive-20261001T000000")
        listed = (await client.get("/api/agents/archived")).json()
        assert [e["id"] for e in listed] == ["snap", "tomb", "legacy", "orphan"]

        for archive_id in ("snap", "orphan"):
            resp = await restore(client, archive_id)
            assert resp.status_code == 200, resp.text
        assert live(app, "alpha") and live(app, "delta")

        resp = await restore(client, "legacy")
        assert resp.status_code == 500
        assert "legacy archive path" in resp.json()["error"]

        for archive_id in ("tomb", "legacy"):
            resp = await client.delete(f"/api/agents/archived/{archive_id}")
            assert resp.status_code == 200, resp.text
        assert app.state.config.archived_agents == []
