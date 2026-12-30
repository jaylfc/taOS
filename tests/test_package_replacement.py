"""An app or theme that is being replaced is never lost, whenever it stops."""

from __future__ import annotations

import asyncio
import os
import shutil
from pathlib import Path

import pytest

from test_package_install_guards import _app_pkg, _theme_pkg, _upload, ready  # noqa: F401
from tinyagentos import safe_archive
from tinyagentos.safe_archive import put_in_place, staging_dir, sweep_work_dirs
from tinyagentos.userspace.broker import handle_capability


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
    # The next start must not take the older copy for an unfinished update.
    (tmp_path / "app" / "since").write_text("saved after the first start")
    sweep_work_dirs(tmp_path)
    assert (tmp_path / "app" / "since").is_file()
    assert len(list(tmp_path.iterdir())) == 2


def test_saved_files_are_on_the_disk_before_the_old_ones_go(tmp_path, monkeypatch):
    root = tmp_path / "apps"
    _installed(root)
    log: list[tuple[str, str]] = []
    real_sync, real_rename, real_open = os.fsync, os.rename, os.open
    names: dict[int, str] = {}

    def opened(path, *args, **kw):
        fd = real_open(path, *args, **kw)
        names[fd] = Path(os.fsdecode(path)).name
        return fd

    def fsync(fd):
        log.append(("sync", names[fd]))
        real_sync(fd)

    def rename(src, dst, **kw):
        log.append(("rename", Path(src).name))
        real_rename(src, dst, **kw)

    monkeypatch.setattr(os, "open", opened)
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
@pytest.mark.parametrize("registered", [True, False], ids=["update", "rolled-back"])
async def test_a_file_saved_during_an_update_is_kept(ready, app, monkeypatch, registered):  # noqa: F811
    """The app keeps running while it is updated. What it was told is saved
    must be there afterwards, whether the update goes through or not."""
    store = app.state.userspace_apps
    assert (await ready.post("/api/userspace-apps/install", **_upload(_app_pkg()))).status_code == 200
    folder = app.state.data_dir / "apps" / "guard-app"
    inside, go_on = asyncio.Event(), asyncio.Event()
    real = store.install

    async def slow(**kw):
        inside.set()
        await go_on.wait()
        if not registered:
            raise RuntimeError("store is down")
        await real(**kw)

    monkeypatch.setattr(store, "install", slow)
    update = asyncio.create_task(
        ready.post("/api/userspace-apps/install", **_upload(_app_pkg(version="2.0.0"))))
    await asyncio.wait_for(inside.wait(), 10)
    save = asyncio.create_task(handle_capability(
        "guard-app", "app.files.write", {"path": "new.txt", "content": "mine"},
        granted=[], data_store=None, app_dir=folder, services={}))
    await asyncio.sleep(0.2)
    go_on.set()
    if registered:
        assert (await update).status_code == 200
    else:
        with pytest.raises(RuntimeError, match="store is down"):
            await update
    assert await save == {"result": True}
    assert (folder / "files" / "new.txt").read_text() == "mine"


@pytest.mark.asyncio
async def test_a_file_saved_after_the_removal_does_not_bring_the_folder_back(ready, app):  # noqa: F811
    folder = app.state.data_dir / "apps" / "gone-app"
    answer = await handle_capability(
        "gone-app", "app.files.write", {"path": "a.txt", "content": "x"},
        granted=[], data_store=None, app_dir=folder, services={})
    assert "error" in answer and not folder.exists()


@pytest.mark.asyncio
@pytest.mark.parametrize("registered", [True, False])
async def test_files_and_registration_agree_after_a_stop(ready, app, monkeypatch, registered):  # noqa: F811
    """taOS stops just before or just after an update was registered."""
    from tinyagentos.userspace.seed import seed_at_boot

    store, root = app.state.userspace_apps, app.state.data_dir / "apps"
    assert (await ready.post("/api/userspace-apps/install", **_upload(_app_pkg()))).status_code == 200
    real, cut = store.install, app.state.data_dir / "cut"

    async def stop(**kw):
        if registered:
            await real(**kw)
        shutil.copytree(root, cut)
        if not registered:
            raise RuntimeError("stopped")

    monkeypatch.setattr(store, "install", stop)
    update = ready.post("/api/userspace-apps/install", **_upload(_app_pkg(version="2.0.0")))
    if registered:
        await update
    else:
        with pytest.raises(RuntimeError, match="stopped"):
            await update
    monkeypatch.undo()
    shutil.rmtree(root)
    cut.rename(root)
    await seed_at_boot(store, root)
    row = await store.get("guard-app")
    assert row["version"] == ("2.0.0" if registered else "1.0.0")
    assert f"version: {row['version']}" in (root / "guard-app" / "manifest.yaml").read_text().replace('"', "").replace("'", "")
    assert not [p.name for p in root.iterdir() if p.name.startswith(".")]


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
async def test_a_theme_that_was_registered_before_a_stop_stays(ready, app):  # noqa: F811
    from tinyagentos.userspace.seed import seed_at_boot

    def upload(data):
        return {"files": {"package": ("t.taostheme", data, "application/zip")}}

    first = await ready.post("/api/themes/install", **upload(_theme_pkg(**{"assets/a.png": "new"})))
    themes, name = app.state.data_dir / "themes", first.json()["theme_id"]
    old = themes / f".work-{'a' * 32}.{name}"
    old.mkdir()
    await seed_at_boot(app.state.userspace_apps, app.state.data_dir / "apps", app.state.themes)
    assert (themes / name / "assets" / "a.png").read_text() == "new"
    assert not old.exists()


@pytest.mark.asyncio
@pytest.mark.parametrize("which", ["themes", "userspace_apps"])
async def test_a_registration_that_could_not_be_saved_is_not_shown(ready, app, monkeypatch, which):  # noqa: F811
    store = getattr(app.state, which)

    async def add(name):
        if which == "themes":
            await store.install(theme_id="t", name=name, version="1", config={})
        else:
            await store.install(app_id="t", name=name, version="1", app_type="web",
                                entry="index.html", icon="", permissions_requested=[])

    async def gone():
        await (store.remove("t") if which == "themes" else store.uninstall("t"))

    async def full():
        raise OSError("disk full")

    await add("old")
    for step in (lambda: add("new"), gone):
        with monkeypatch.context() as broken:
            broken.setattr(store._db, "commit", full)
            with pytest.raises(OSError, match="disk full"):
                await step()
        assert (await store.get("t"))["name"] == "old"


@pytest.mark.asyncio
async def test_disk_work_of_a_theme_does_not_hold_other_requests(ready, app, monkeypatch):  # noqa: F811
    import threading

    here, seen = threading.get_ident(), []
    for name in ("_sync", "remove_folder"):
        def step(path, real=getattr(safe_archive, name)):
            seen.append(threading.get_ident())
            real(path)

        monkeypatch.setattr(safe_archive, name, step)
    data = {"files": {"package": ("t.taostheme", _theme_pkg(**{"assets/a.png": "x"}), "application/zip")}}
    for _ in range(2):
        assert (await ready.post("/api/themes/install", **data)).status_code == 200
    assert seen and here not in seen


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
