"""Unit tests for userspace boot-seeding of first-party bundled apps."""
from __future__ import annotations

import asyncio
import shutil
import threading
from pathlib import Path

import pytest

from tinyagentos.userspace.seed import _DEFAULT_SEED_DIR, seed_at_boot, seed_bundled_apps
from tinyagentos.userspace.store import UserspaceAppStore


def _write_seed_app(seed_dir: Path, app_id: str, version: str = "1.0.0") -> Path:
    app_dir = seed_dir / app_id
    app_dir.mkdir(parents=True, exist_ok=True)
    (app_dir / "manifest.yaml").write_text(
        f"id: {app_id}\nname: Test App\nversion: {version}\n"
        "app_type: web\nentry: index.html\nicon: \"\"\npermissions:\n  - app.kv\n"
    )
    (app_dir / "index.html").write_text("<h1>hello</h1>")
    return app_dir


async def _store(tmp_path) -> UserspaceAppStore:
    s = UserspaceAppStore(tmp_path / "userspace_apps.db")
    await s.init()
    return s


@pytest.mark.asyncio
async def test_seed_installs_app_as_first_party(tmp_path):
    seed_dir = tmp_path / "seed"
    apps_root = tmp_path / "apps"
    _write_seed_app(seed_dir, "my-app")
    store = await _store(tmp_path)
    try:
        await seed_bundled_apps(store, apps_root, seed_dir)

        row = await store.get("my-app")
        assert row is not None
        assert row["trust"] == "first-party"
        assert row["version"] == "1.0.0"
        assert row["app_type"] == "web"
        assert "app.kv" in row["permissions_requested"]
        assert (apps_root / "my-app" / "index.html").exists()
    finally:
        await store.close()


@pytest.mark.asyncio
async def test_seed_is_idempotent_for_same_version(tmp_path):
    seed_dir = tmp_path / "seed"
    apps_root = tmp_path / "apps"
    _write_seed_app(seed_dir, "my-app", version="1.0.0")
    store = await _store(tmp_path)
    try:
        await seed_bundled_apps(store, apps_root, seed_dir)
        first = await store.get("my-app")
        installed_at = first["installed_at"]

        await seed_bundled_apps(store, apps_root, seed_dir)
        second = await store.get("my-app")

        assert second["trust"] == "first-party"
        assert second["version"] == "1.0.0"
        assert second["installed_at"] == installed_at
        assert len([a for a in await store.list_installed() if a["app_id"] == "my-app"]) == 1
    finally:
        await store.close()


@pytest.mark.asyncio
async def test_seed_reseeds_on_version_bump(tmp_path):
    seed_dir = tmp_path / "seed"
    apps_root = tmp_path / "apps"
    _write_seed_app(seed_dir, "my-app", version="1.0.0")
    store = await _store(tmp_path)
    try:
        await seed_bundled_apps(store, apps_root, seed_dir)
        assert (await store.get("my-app"))["version"] == "1.0.0"

        (seed_dir / "my-app" / "manifest.yaml").write_text(
            "id: my-app\nname: Test App\nversion: 2.0.0\n"
            "app_type: web\nentry: index.html\nicon: \"\"\npermissions:\n  - app.kv\n"
        )
        await seed_bundled_apps(store, apps_root, seed_dir)

        row = await store.get("my-app")
        assert row["version"] == "2.0.0"
        assert row["trust"] == "first-party"
    finally:
        await store.close()


@pytest.mark.asyncio
async def test_seed_reseeds_non_first_party_same_version(tmp_path):
    seed_dir = tmp_path / "seed"
    apps_root = tmp_path / "apps"
    _write_seed_app(seed_dir, "my-app", version="1.0.0")
    store = await _store(tmp_path)
    try:
        await store.install(
            app_id="my-app",
            name="Impostor",
            version="1.0.0",
            app_type="web",
            entry="index.html",
            icon="",
            permissions_requested=[],
            trust="community",
        )

        await seed_bundled_apps(store, apps_root, seed_dir)

        row = await store.get("my-app")
        assert row["trust"] == "first-party"
        assert row["version"] == "1.0.0"
    finally:
        await store.close()


@pytest.mark.asyncio
async def test_seed_missing_seed_dir_is_noop(tmp_path):
    apps_root = tmp_path / "apps"
    store = await _store(tmp_path)
    try:
        await seed_bundled_apps(store, apps_root, tmp_path / "missing-seed")
        assert await store.list_installed() == []
    finally:
        await store.close()


@pytest.mark.asyncio
async def test_real_bundled_welcome_app_seeds(tmp_path):
    apps_root = tmp_path / "apps"
    store = await _store(tmp_path)
    try:
        await seed_bundled_apps(store, apps_root, _DEFAULT_SEED_DIR)

        row = await store.get("taos-welcome")
        assert row is not None
        assert row["trust"] == "first-party"
        assert row["version"] == "1.0.0"
        assert "app.kv" in row["permissions_requested"]
        assert "app.notify" in row["permissions_requested"]
        assert (apps_root / "taos-welcome" / "index.html").exists()
    finally:
        await store.close()

@pytest.mark.asyncio
async def test_seed_at_boot_seeds_and_never_stops_the_start(tmp_path, monkeypatch, caplog):
    store = await _store(tmp_path)
    try:
        await seed_at_boot(store, tmp_path / "apps")
        bundled = [d for d in _DEFAULT_SEED_DIR.iterdir() if (d / "manifest.yaml").exists()]
        assert bundled and list((tmp_path / "apps").iterdir())

        async def broken(*_args):
            raise RuntimeError("no space left")

        monkeypatch.setattr("tinyagentos.userspace.seed.seed_bundled_apps", broken)
        await seed_at_boot(store, tmp_path / "apps")
        assert "bundled app seeding failed" in caplog.text
    finally:
        await store.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("trust", ["first-party", "community"])
async def test_the_files_from_before_come_back_when_the_update_is_not_registered(tmp_path, monkeypatch, trust):
    seed_dir, apps_root = tmp_path / "seed", tmp_path / "apps"
    _write_seed_app(seed_dir, "my-app", version="1.0.0")
    store = await _store(tmp_path)
    try:
        await seed_bundled_apps(store, apps_root, seed_dir)
        row = await store.get("my-app")
        if trust == "community":
            await store.install(app_id="my-app", name=row["name"], version="1.0.0", app_type="web",
                                entry="index.html", icon="old.png", permissions_requested=[], trust=trust)
        (apps_root / "my-app" / "old.png").write_bytes(b"icon")
        (apps_root / "my-app" / "files").mkdir()
        (apps_root / "my-app" / "files" / "note.txt").write_text("mine")
        _write_seed_app(seed_dir, "my-app", version="2.0.0")

        async def full(*_args, **_kwargs):
            raise OSError("disk full")

        with monkeypatch.context() as broken:
            broken.setattr(store, "install", full)
            await seed_bundled_apps(store, apps_root, seed_dir)
        assert (await store.get("my-app"))["version"] == "1.0.0"
        assert (apps_root / "my-app" / "old.png").read_bytes() == b"icon"
        assert "version: 1.0.0" in (apps_root / "my-app" / "manifest.yaml").read_text()

        await seed_bundled_apps(store, apps_root, seed_dir)
        assert (await store.get("my-app"))["version"] == "2.0.0"
        assert not (apps_root / "my-app" / "old.png").exists()
        # what the app itself saved stays; what another app under this id saved does not
        assert (apps_root / "my-app" / "files" / "note.txt").exists() == (trust == "first-party")
        assert [p.name for p in apps_root.iterdir()] == ["my-app"]
    finally:
        await store.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("fresh", [True, False])
async def test_a_cancelled_start_leaves_record_and_folder_the_same(tmp_path, fresh):
    """Cancelled while the record is written: the write goes through all the same."""
    seed_dir, apps_root = tmp_path / "seed", tmp_path / "apps"
    store = await _store(tmp_path)
    try:
        if not fresh:
            _write_seed_app(seed_dir, "my-app", version="1.0.0")
            await seed_bundled_apps(store, apps_root, seed_dir)
        _write_seed_app(seed_dir, "my-app", version="2.0.0")
        commit, waiting = store._db.commit, asyncio.Event()

        async def slow_commit():
            waiting.set()
            await asyncio.sleep(0.05)
            await commit()

        store._db.commit = slow_commit
        task = asyncio.create_task(seed_bundled_apps(store, apps_root, seed_dir))
        await waiting.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        store._db.commit = commit
        assert (await store.get("my-app"))["version"] == "2.0.0"
        assert "version: 2.0.0" in (apps_root / "my-app" / "manifest.yaml").read_text()
        assert [p.name for p in apps_root.iterdir()] == ["my-app"]
    finally:
        await store.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("folder", ["gone", "older"])
async def test_a_folder_that_is_not_the_version_on_record_is_seeded_again(tmp_path, folder):
    seed_dir, apps_root = tmp_path / "seed", tmp_path / "apps"
    _write_seed_app(seed_dir, "my-app", version="2.0.0")
    store = await _store(tmp_path)
    try:
        await seed_bundled_apps(store, apps_root, seed_dir)
        manifest = apps_root / "my-app" / "manifest.yaml"
        if folder == "gone":
            shutil.rmtree(apps_root / "my-app")
        else:
            manifest.write_text(manifest.read_text().replace("2.0.0", "1.0.0"))
        await seed_bundled_apps(store, apps_root, seed_dir)
        assert "version: 2.0.0" in manifest.read_text()
    finally:
        await store.close()


@pytest.mark.asyncio
async def test_seeding_writes_to_the_disk_outside_the_loop(tmp_path, monkeypatch):
    from tinyagentos import safe_archive

    seed_dir = tmp_path / "seed"
    _write_seed_app(seed_dir, "my-app")
    loop_thread, seen = threading.get_ident(), []
    sync, sweep = safe_archive._sync_tree, safe_archive.sweep_work_dirs
    monkeypatch.setattr(safe_archive, "_sync_tree", lambda p: (seen.append(threading.get_ident()), sync(p))[1])
    monkeypatch.setattr(
        "tinyagentos.userspace.seed.sweep_work_dirs",
        lambda *a: (seen.append(threading.get_ident()), sweep(*a))[1],
    )
    store = await _store(tmp_path)
    try:
        await seed_bundled_apps(store, tmp_path / "apps", seed_dir)
    finally:
        await store.close()
    assert len(seen) == 2 and loop_thread not in seen
