"""An install with shared folders from before members had ids, updated in place."""
from __future__ import annotations

import sqlite3

import pytest
import yaml

from shared_folders_world import BASE, add_person, bearer, jwt_client, names, session
from tinyagentos.agent_registry_store import AgentRegistryStore
from tinyagentos.app import create_app
from tinyagentos.auth import AuthManager

OLD_SCHEMA = """
CREATE TABLE shared_folders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    description TEXT DEFAULT '',
    owner_type TEXT NOT NULL DEFAULT 'global',
    owner_name TEXT DEFAULT '',
    created_at REAL NOT NULL
);
CREATE TABLE folder_access (
    folder_id INTEGER NOT NULL,
    agent_name TEXT NOT NULL,
    permission TEXT NOT NULL DEFAULT 'read',
    PRIMARY KEY (folder_id, agent_name),
    FOREIGN KEY (folder_id) REFERENCES shared_folders(id) ON DELETE CASCADE
);
INSERT INTO shared_folders (id, name, created_at) VALUES (1, 'docs', 1.0), (2, 'empty', 1.0);
INSERT INTO folder_access VALUES
    (1, 'writer', 'readwrite'), (1, 'reader', 'read'),
    (1, 'ghost', 'readwrite'), (1, 'twin', 'readwrite');
"""


async def _old_install(data_dir) -> dict:
    auth = AuthManager(data_dir)
    auth.setup_user("admin", "Test Admin", "", "testpass")
    owner = auth.find_user("admin")["id"]
    registry = AgentRegistryStore(data_dir / "agent_registry.db")
    await registry.init()
    ids, agents = {}, []
    for name in ("writer", "reader", "twin"):
        record = await registry.register(
            framework="openclaw", display_name=name, handle=name, user_id=owner)
        ids[name] = record["canonical_id"]
        agents.append({"name": name, "registry_canonical_id": record["canonical_id"],
                       "host": "127.0.0.1"})
    await registry.close()
    config = yaml.safe_load((data_dir / "config.yaml").read_text())
    config["agents"] = agents
    # an earlier "twin" sits in the archive, so the old row names two agents
    config["archived_agents"] = [
        {"id": "arc1", "original": {"name": "twin", "registry_canonical_id": "twin-old"}}]
    (data_dir / "config.yaml").write_text(yaml.dump(config))
    db = sqlite3.connect(data_dir / "shared_folders.db")
    db.executescript(OLD_SCHEMA)
    db.commit()
    db.close()
    docs = data_dir / "shared-folders" / "docs"
    (docs / "sub").mkdir(parents=True)
    (docs / "a.txt").write_text("alpha")
    (docs / "sub" / "b.txt").write_text("beta")
    return ids


async def _check(app, ids) -> None:
    owner = app.state.auth.find_user("admin")["id"]
    async with session(app, owner) as admin:
        assert await names(admin) == ["docs", "empty"]
        assert (await admin.get(f"{BASE}/docs/files/sub/b.txt")).text == "beta"
        members = (await admin.get(f"{BASE}/1/access")).json()["members"]
        rows = {(m["member_type"], m["member_id"]): (m["permission"], m["owner"], m["status"])
                for m in members}
        assert rows == {
            ("person", owner): ("change", True, "active"),
            ("agent", ids["writer"]): ("change", False, "active"),
            ("agent", ids["reader"]): ("view", False, "active"),
            ("unknown", "ghost"): ("change", False, "unknown"),
            ("unknown", "twin"): ("change", False, "unknown"),
        }
    token = app.state.auth.mint_agent_local_token("writer", ids["writer"])
    async with bearer(app, token) as writer:
        assert await names(writer) == ["docs"]
        assert (await writer.get(f"{BASE}/docs/files/a.txt")).text == "alpha"
    async with jwt_client(app, ids["reader"], owner) as reader:
        assert await names(reader) == ["docs"]
    async with jwt_client(app, ids["twin"], owner) as twin:
        assert await names(twin) == []


@pytest.mark.asyncio
async def test_an_old_database_and_its_files_survive_two_starts(tmp_data_dir):
    ids = await _old_install(tmp_data_dir)
    for _start in range(2):
        app = create_app(data_dir=tmp_data_dir)
        async with app.router.lifespan_context(app):
            app.state._startup_complete = True
            await _check(app, ids)
    docs = tmp_data_dir / "shared-folders" / "docs"
    assert (docs / "a.txt").read_text() == "alpha"
    assert (docs / "sub" / "b.txt").read_text() == "beta"


@pytest.mark.asyncio
async def test_an_update_stopped_halfway_runs_again(tmp_data_dir):
    ids = await _old_install(tmp_data_dir)
    stopped = create_app(data_dir=tmp_data_dir)
    # the store is updated, then the process ends before names are matched
    await stopped.state.shared_folders.init()
    await stopped.state.shared_folders.close()
    app = create_app(data_dir=tmp_data_dir)
    async with app.router.lifespan_context(app):
        app.state._startup_complete = True
        await _check(app, ids)


@pytest.mark.asyncio
async def test_a_name_nobody_had_is_not_given_to_a_later_agent(tmp_data_dir):
    from shared_folders_world import add_agent

    await _old_install(tmp_data_dir)
    app = create_app(data_dir=tmp_data_dir)
    async with app.router.lifespan_context(app):
        app.state._startup_complete = True
        owner = app.state.auth.find_user("admin")["id"]
        ghost = await add_agent(app, "ghost", owner)
    app = create_app(data_dir=tmp_data_dir)
    async with app.router.lifespan_context(app):
        app.state._startup_complete = True
        async with jwt_client(app, ghost, owner) as newcomer:
            assert await names(newcomer) == []
        async with session(app, add_person(app, "later")) as person:
            assert await names(person) == []


@pytest.mark.asyncio
async def test_an_old_database_gains_the_detached_column(tmp_data_dir):
    """Review 2, defect 7: a folder_members table from before the detach record.

    The upgrade adds the column with default 0, so every member counts as
    attached until the owner takes the folder out by hand; nothing else about
    the old rows changes.
    """
    await _old_install(tmp_data_dir)
    # A members table from before the detach record: everything but `detached`.
    db = sqlite3.connect(tmp_data_dir / "shared_folders.db")
    db.executescript("""
CREATE TABLE IF NOT EXISTS folder_members (
    folder_id INTEGER NOT NULL,
    member_type TEXT NOT NULL,
    member_id TEXT NOT NULL,
    permission TEXT NOT NULL DEFAULT 'view',
    subfolder TEXT NOT NULL DEFAULT '',
    is_owner INTEGER NOT NULL DEFAULT 0,
    deployed INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (folder_id, member_type, member_id),
    FOREIGN KEY (folder_id) REFERENCES shared_folders(id) ON DELETE CASCADE
);
""")
    db.commit()
    db.close()
    app = create_app(data_dir=tmp_data_dir)
    async with app.router.lifespan_context(app):
        app.state._startup_complete = True
        store = app.state.shared_folders
        rows = await store.members(1)
        assert rows and all(row["detached"] is False for row in rows)
        agent_id = next(r["member_id"] for r in rows if r["member_type"] == "agent")
        await store.set_detached(1, "agent", agent_id, True)
        assert (await store.member_row(1, "agent", agent_id))["detached"] is True
        # a permission change writes the row back and keeps the detach record
        await store.set_member(1, "agent", agent_id, "view")
        assert (await store.member_row(1, "agent", agent_id))["detached"] is True


@pytest.mark.asyncio
async def test_a_grant_waits_for_an_agent_whose_identity_is_not_registered_yet(tmp_data_dir, monkeypatch):
    ids = await _old_install(tmp_data_dir)
    config = yaml.safe_load((tmp_data_dir / "config.yaml").read_text())
    (writer,) = [a for a in config["agents"] if a["name"] == "writer"]
    del writer["registry_canonical_id"]
    (tmp_data_dir / "config.yaml").write_text(yaml.dump(config))
    old = AgentRegistryStore(tmp_data_dir / "agent_registry.db")
    await old.init()
    await old._db.execute("DELETE FROM agent_registry WHERE canonical_id = ?", (ids["writer"],))
    await old._db.commit()
    await old.close()
    app = create_app(data_dir=tmp_data_dir)
    real = app.state.agent_registry.register

    async def refuse(*args, **kwargs):
        raise RuntimeError("no registration at this start")

    app.state.agent_registry.register = refuse
    async with app.router.lifespan_context(app):
        store = app.state.shared_folders
        await store.bind()
        assert "writer" not in [m["member_id"] for m in await store.members(1)]
        app.state.agent_registry.register = real
        record = await real(framework="openclaw", display_name="writer", handle="writer",
                            user_id=app.state.auth.find_user("admin")["id"])
        (entry,) = [a for a in app.state.config.agents if a["name"] == "writer"]
        entry["registry_canonical_id"] = record["canonical_id"]
        await store.bind()
        assert (await store.member_row(1, "agent", record["canonical_id"]))["permission"] == "change"
