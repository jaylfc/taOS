"""An app or theme that is being replaced is never lost, whenever it stops."""

from __future__ import annotations

import asyncio
import os
import shutil
from pathlib import Path

import pytest

from tests.test_package_install_guards import _app_pkg, _theme_pkg, _upload, ready, stubs  # noqa: F401
from tinyagentos import safe_archive
from tinyagentos.safe_archive import put_in_place, staging_dir, sweep_work_dirs


def _installed(root: Path, name: str = "app") -> Path:
    folder = root / name
    (folder / "files").mkdir(parents=True)
    (folder / "index.html").write_text("one")
    (folder / "files" / "note.txt").write_text("mine")
    return folder


def _replace(root: Path, body=lambda: None) -> None:
    with staging_dir(root) as staged:
        (staged / "index.html").write_text("two")
        with put_in_place(staged, root / "app", keep="files"):
            body()


def _record_every_step(monkeypatch, root: Path, shots: Path) -> list[Path]:
    """Copy the whole folder after every rename, as a power cut would leave it."""
    taken: list[Path] = []
    real = os.rename

    def rename(src, dst, **kw):
        real(src, dst, **kw)
        shot = shots / str(len(taken))
        shutil.copytree(root, shot)
        taken.append(shot)

    monkeypatch.setattr(os, "rename", rename)
    monkeypatch.setattr(Path, "rename", lambda self, dst: (rename(self, dst), Path(dst))[1])
    return taken


@pytest.mark.parametrize("fails", [False, True], ids=["update", "rolled-back"])
def test_whenever_it_stops_the_app_and_its_files_come_back(tmp_path, monkeypatch, fails):
    root = tmp_path / "apps"
    _installed(root)
    taken = _record_every_step(monkeypatch, root, tmp_path)

    def body():
        if fails:
            raise RuntimeError("store is down")

    try:
        _replace(root, body)
    except RuntimeError:
        assert fails
    monkeypatch.undo()
    assert len(taken) >= 3
    for shot in [*taken, root]:
        sweep_work_dirs(shot)
        assert [p.name for p in shot.iterdir()] == ["app"], shot
        assert (shot / "app" / "files" / "note.txt").read_text() == "mine", shot
        assert (shot / "app" / "index.html").read_text() in ("one", "two"), shot
    assert (root / "app" / "index.html").read_text() == ("one" if fails else "two")


def test_an_update_that_was_not_registered_is_taken_back(tmp_path):
    root = tmp_path / "apps"
    _installed(root)
    _replace(root, lambda: shutil.copytree(root, tmp_path / "cut"))
    sweep_work_dirs(tmp_path / "cut")
    assert (tmp_path / "cut" / "app" / "index.html").read_text() == "one"


def test_the_sweep_touches_only_names_taos_made(tmp_path):
    for name in (".work-notes", ".work-" + "a" * 31, ".work-" + "A" * 32, "x.work-" + "a" * 32):
        (tmp_path / name).mkdir()
    (tmp_path / (".work-" + "a" * 32)).mkdir()
    sweep_work_dirs(tmp_path)
    assert not (tmp_path / (".work-" + "a" * 32)).exists()
    assert len(list(tmp_path.iterdir())) == 4


def test_a_second_old_copy_is_kept_not_deleted(tmp_path):
    for letter in "ab":
        old = tmp_path / f".work-{letter * 32}.app"
        old.mkdir()
        (old / "who").write_text(letter)
    sweep_work_dirs(tmp_path)
    assert (tmp_path / "app").is_dir()
    assert len(list(tmp_path.iterdir())) == 2


def test_saved_files_are_on_the_disk_before_the_old_ones_go(tmp_path, monkeypatch):
    root = tmp_path / "apps"
    _installed(root)
    log: list[tuple[str, str]] = []
    real_sync, real_rename = os.fsync, os.rename

    def fsync(fd):
        log.append(("sync", Path(os.readlink(f"/proc/self/fd/{fd}")).name))
        real_sync(fd)

    def rename(src, dst, **kw):
        log.append(("rename", Path(src).name))
        real_rename(src, dst, **kw)

    monkeypatch.setattr(os, "fsync", fsync)
    monkeypatch.setattr(os, "rename", rename)
    monkeypatch.setattr(Path, "rename", lambda self, dst: (rename(self, dst), Path(dst))[1])
    _replace(root)
    moved = log.index(("rename", "app"))
    assert ("sync", "note.txt") in log[:moved]
    assert ("sync", "index.html") in log[:moved]
    assert ("sync", "apps") in log[moved:]


@pytest.mark.asyncio
async def test_install_and_removal_of_one_app_take_turns(ready, app, monkeypatch):  # noqa: F811
    store = app.state.userspace_apps
    assert (await ready.post("/api/userspace-apps/install", **_upload(_app_pkg()))).status_code == 200
    inside, go_on = asyncio.Event(), asyncio.Event()
    real = store.install

    async def slow(**kw):
        inside.set()
        await go_on.wait()
        await real(**kw)

    monkeypatch.setattr(store, "install", slow)
    update = asyncio.create_task(
        ready.post("/api/userspace-apps/install", **_upload(_app_pkg(version="2.0.0")))
    )
    await asyncio.wait_for(inside.wait(), 10)
    removal = asyncio.create_task(ready.delete("/api/userspace-apps/guard-app"))
    await asyncio.sleep(0.3)
    assert not removal.done()
    go_on.set()
    assert (await update).status_code == 200
    assert (await removal).json()["removed"] is True
    assert await store.get("guard-app") is None
    assert not (app.state.data_dir / "apps" / "guard-app").exists()


@pytest.mark.asyncio
async def test_a_cancelled_step_is_finished_before_the_cancel_goes_on():
    from tinyagentos.keyed_lock import finish_first

    go_on, done = asyncio.Event(), []

    async def step():
        await go_on.wait()
        done.append(1)

    task = asyncio.create_task(finish_first(step()))
    await asyncio.sleep(0)
    for _ in range(2):
        task.cancel()
        await asyncio.sleep(0.01)
        assert not task.done()
    go_on.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert done == [1]


# -- themes -------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_theme_that_is_not_registered_leaves_the_old_one(ready, app, monkeypatch):  # noqa: F811
    def upload(data):
        return {"files": {"package": ("t.taostheme", data, "application/zip")}}

    first = await ready.post("/api/themes/install", **upload(_theme_pkg(**{"assets/a.png": "one"})))
    assert first.status_code == 200
    folder = app.state.data_dir / "themes" / first.json()["theme_id"]

    async def _fail(**_kw):
        raise RuntimeError("store is down")

    monkeypatch.setattr(app.state.themes, "install", _fail)
    with pytest.raises(RuntimeError, match="store is down"):
        await ready.post("/api/themes/install", **upload(_theme_pkg(**{"assets/a.png": "two"})))
    assert (folder / "assets" / "a.png").read_text() == "one"
    assert [p.name for p in folder.parent.iterdir()] == [folder.name]


@pytest.mark.asyncio
async def test_a_theme_with_a_long_id_from_before_can_be_removed(ready, app):  # noqa: F811
    long_id = "t" * 90
    folder = app.state.data_dir / "themes" / long_id
    (folder / "assets").mkdir(parents=True)
    (folder / "assets" / "a.png").write_bytes(b"P")
    await app.state.themes.install(theme_id=long_id, name="Old", version="1", config={})
    assert (await ready.get(f"/api/themes/{long_id}/assets/a.png")).content == b"P"
    assert (await ready.delete(f"/api/themes/{long_id}")).json()["removed"] is True
    assert not folder.exists()


@pytest.mark.asyncio
async def test_a_picture_outside_the_assets_folder_is_not_served(ready, app):  # noqa: F811
    """A picture, so that only the path check can refuse it."""
    themes = app.state.data_dir / "themes"
    (themes / "one" / "assets").mkdir(parents=True)
    (themes / "one" / "private.png").write_bytes(b"P")
    (themes / "one" / "assets" / "a.png").write_bytes(b"P")
    assert (await ready.get("/api/themes/one/assets/a.png")).status_code == 200
    assert (await ready.get("/api/themes/one/assets/%2e%2e/private.png")).status_code == 404


def test_the_module_still_has_the_old_entry_points():
    assert callable(safe_archive.put_in_place) and callable(safe_archive.staging_dir)
