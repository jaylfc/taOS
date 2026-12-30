"""The data directory is readable by the service account only."""
from __future__ import annotations

import asyncio
import logging
import os
import sqlite3
import stat

import pytest
import yaml

from tinyagentos import data_permissions as dp
from tinyagentos.app import create_app
from tinyagentos.config import load_config, save_config

pytestmark = pytest.mark.skipif(os.name != "posix", reason="file modes")


def mode(path) -> int:
    return stat.S_IMODE(os.lstat(path).st_mode)


@pytest.fixture(autouse=True)
def _usual_umask(tmp_path, monkeypatch):
    monkeypatch.setattr(dp, "QMD_DROPIN", tmp_path / "no-dropin")
    old = os.umask(0o022)
    yield
    os.umask(old)


@pytest.fixture
def old_install(tmp_path):
    """An install as an earlier version left it: everything open to read."""
    data = tmp_path / "data"
    data.mkdir()
    (data / "config.yaml").write_text(yaml.dump({
        "server": {"host": "127.0.0.1", "port": 6969}, "backends": [],
        "qmd": {"url": "http://localhost:7832"},
        "agents": [{"name": "helper", "host": "127.0.0.1", "llm_key": "sk-example"}],
        "metrics": {"poll_interval": 30, "retention_days": 30},
    }))
    con = sqlite3.connect(data / "chat.db")
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE old (x)")
    con.commit()
    for folder in ("archive", "logs", "data-backups", "apps"):
        (data / folder).mkdir()
        (data / folder / "inside.txt").write_text("x")
    for p in [data, *data.rglob("*")]:
        p.chmod(0o755 if p.is_dir() else 0o644)
    yield data
    con.close()


def test_existing_open_install_is_closed_at_start_and_said_so(old_install, caplog):
    assert (old_install / "chat.db-wal").exists()
    with caplog.at_level(logging.WARNING, logger="tinyagentos.data_permissions"):
        create_app(data_dir=old_install)
    assert mode(old_install) == 0o700
    for name in ("config.yaml", "chat.db", "chat.db-wal", "chat.db-shm"):
        assert mode(old_install / name) == 0o600, name
    for name in ("archive", "logs", "data-backups", "apps"):
        assert mode(old_install / name) == 0o700, name
    assert load_config(old_install / "config.yaml").agents[0]["name"] == "helper"
    lines = [r.getMessage() for r in caplog.records if "now closed" in r.getMessage()]
    assert len(lines) == 1 and "config.yaml" in lines[0] and "sk-example" not in lines[0]


@pytest.mark.asyncio
async def test_after_a_full_start_nothing_is_open(old_install, monkeypatch):
    # The memory store check is an external command with its own tests.
    from tinyagentos import memory_store_guard

    async def _ok(_data_dir):
        return None

    monkeypatch.setattr(memory_store_guard, "check_at_startup", _ok)
    app = create_app(data_dir=old_install)
    async with app.router.lifespan_context(app):
        open_entries = [
            p.name for p in old_install.iterdir()
            if not p.is_symlink() and p.name not in dp.MODEL_DIRS and mode(p) & 0o007
        ]
        assert open_entries == []
        assert mode(old_install) & 0o077 == 0
        assert any("keep_closed" in repr(t) for t in app.state._background_tasks)


@pytest.mark.parametrize("before", [None, 0o644, 0o600])
def test_saving_the_config_leaves_it_private(tmp_path, before):
    path = tmp_path / "config.yaml"
    source = tmp_path / "source.yaml"
    source.write_text("server: {host: 127.0.0.1, port: 6969}\nbackends: []\nagents: []\n")
    config = load_config(source)
    if before is not None:
        path.write_text("agents: []\n")
        path.chmod(before)
    save_config(config, path)
    assert mode(path) == 0o600


@pytest.mark.asyncio
async def test_a_new_database_is_private_from_the_first_byte(tmp_path):
    from tinyagentos.chat.message_store import ChatMessageStore

    store = ChatMessageStore(tmp_path / "chat.db")
    await store.init()
    try:
        for path in tmp_path.glob("chat.db*"):
            assert mode(path) == 0o600, path.name
    finally:
        await store.close()


def test_a_model_server_of_another_account_still_reaches_its_models(old_install):
    models = old_install / "models" / "rkllama"
    models.mkdir(parents=True)
    (models / "m.rkllm").write_text("weights")
    dp.close_data_dir(old_install)
    assert mode(old_install) == 0o711  # may pass through, may not list
    assert mode(old_install / "models") == 0o755
    assert mode(models / "m.rkllm") == 0o644
    assert mode(old_install / "config.yaml") == 0o600
    assert mode(old_install / "archive") == 0o700


def test_qmd_keeps_its_group_access(old_install, tmp_path):
    dropin = tmp_path / "50-taos-data.conf"
    dropin.write_text("[Service]\n")
    index = old_install / "agent-memory"
    index.mkdir()
    index.chmod(0o2775)
    dp.close_data_dir(old_install, qmd_dropin=dropin)
    assert mode(old_install) == 0o710
    assert mode(index) == 0o2770
    assert mode(old_install / "config.yaml") == 0o600


def test_rights_are_only_taken_away_and_links_are_not_followed(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir(mode=0o755)
    data = tmp_path / "data"
    data.mkdir(mode=0o700)
    (data / "sealed.db").write_text("x")
    (data / "sealed.db").chmod(0o400)
    (data / "models").mkdir()
    (data / "models" / "m").write_text("x")
    (data / "link").symlink_to(outside)
    assert dp.close_data_dir(data) == []
    assert mode(data) == 0o700
    assert mode(data / "sealed.db") == 0o400
    assert mode(outside) == 0o755


def test_a_failure_does_not_stop_the_start(old_install, monkeypatch, caplog):
    def refuse(*_a, **_k):
        raise PermissionError("no modes here")

    monkeypatch.setattr(dp.os, "chmod", refuse)
    with caplog.at_level(logging.WARNING, logger="tinyagentos.data_permissions"):
        assert dp.close_data_dir(old_install) == []
    assert "could not be changed" in caplog.text
    assert dp.close_data_dir(old_install / "missing") == []


@pytest.mark.asyncio
async def test_entries_made_while_running_are_closed_too(old_install):
    (old_install / "models").mkdir()
    (old_install / "models" / "m").write_text("weights")  # keeps the directory passable
    dp.close_data_dir(old_install)
    task = asyncio.create_task(dp.keep_closed(old_install, interval=0.05))
    try:
        (old_install / "later.db").write_text("x")
        (old_install / "later").mkdir()
        for _ in range(100):
            if mode(old_install / "later") == 0o700 and mode(old_install / "later.db") == 0o600:
                break
            await asyncio.sleep(0.05)
        assert mode(old_install / "later.db") == 0o600
        assert mode(old_install / "later") == 0o700
        assert mode(old_install) == 0o711
    finally:
        task.cancel()


def test_collections_stay_open_to_their_group_only(old_install):
    item = old_install / "collections" / "item"
    item.mkdir(parents=True)
    item.chmod(0o2750)
    (old_install / "collections").chmod(0o755)
    dp.close_data_dir(old_install)
    assert mode(old_install) == 0o710
    assert mode(old_install / "collections") == 0o750
    assert mode(item) == 0o2750


def test_the_owner_keeps_the_right_to_run_a_file(old_install):
    script = old_install / "tool.sh"
    script.write_text("#!/bin/sh\n")
    script.chmod(0o755)
    dp.close_data_dir(old_install)
    assert mode(script) == 0o700
