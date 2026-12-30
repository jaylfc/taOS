"""Saved files and registrations while an app or theme is being updated."""

from __future__ import annotations

import asyncio
import json
import shutil

import pytest

from test_package_install_guards import _app_pkg, _upload, _zip, ready  # noqa: F401
from tinyagentos.themes.package import is_registered_theme, parse_theme_manifest
from tinyagentos.userspace.broker import handle_capability
from tinyagentos.userspace.install import app_lock
from tinyagentos.userspace.package import parse_manifest
from tinyagentos.userspace.seed import seed_at_boot


def _call(folder, capability, **args):
    return handle_capability("guard-app", capability, args, granted=[],
                             data_store=None, app_dir=folder, services={})


@pytest.mark.asyncio
async def test_a_write_looks_at_its_target_after_the_update(tmp_path):
    folder = tmp_path / "guard-app"
    (folder / "files").mkdir(parents=True)
    async with app_lock("guard-app"):
        save = asyncio.create_task(_call(folder, "app.files.write", path="x", content="mine"))
        await asyncio.sleep(0.1)
        (folder / "files" / "x").mkdir()  # what the update brought
    assert await save == {"error": "invalid_path"}


@pytest.mark.asyncio
async def test_a_read_waits_while_the_folder_is_being_swapped(tmp_path):
    folder = tmp_path / "guard-app"
    (folder / "files").mkdir(parents=True)
    (folder / "files" / "note.txt").write_text("mine")
    async with app_lock("guard-app"):
        folder.rename(tmp_path / "aside")
        read = asyncio.create_task(_call(folder, "app.files.read", path="note.txt"))
        await asyncio.sleep(0.1)
        (tmp_path / "aside").rename(folder)
    assert await read == {"result": "mine"}


@pytest.mark.asyncio
@pytest.mark.parametrize("name,version", [("true", "2.0.0"), ("Guard", "2.0")])
async def test_an_app_update_with_a_plain_yaml_value_stays(ready, app, monkeypatch, name, version):  # noqa: F811
    """taOS stops right after the registration of `name: true` or `version: 2.0`."""
    store, root = app.state.userspace_apps, app.state.data_dir / "apps"
    assert (await ready.post("/api/userspace-apps/install", **_upload(_app_pkg()))).status_code == 200
    real, cut = store.install, app.state.data_dir / "cut"

    async def stop(**kw):
        await real(**kw)
        shutil.copytree(root, cut)

    monkeypatch.setattr(store, "install", stop)
    new = _zip({"index.html": b"two", "manifest.yaml":
                f"id: guard-app\nname: {name}\nversion: {version}\napp_type: web\npermissions: [app.kv]\n"})
    assert (await ready.post("/api/userspace-apps/install", **_upload(new))).status_code == 200
    monkeypatch.undo()
    shutil.rmtree(root)
    cut.rename(root)
    await seed_at_boot(store, root)
    row = await store.get("guard-app")
    assert row["version"] == version
    assert (root / "guard-app" / "index.html").read_text() == "two"
    on_disk = parse_manifest((root / "guard-app" / "manifest.yaml").read_text())
    assert (on_disk["name"], on_disk["version"]) == (row["name"], row["version"])


@pytest.mark.asyncio
@pytest.mark.parametrize("line,field,value", [
    ("name: true", "name", "True"), ("version: 2.0", "version", "2.0"),
])
async def test_a_theme_with_a_plain_yaml_value_is_recognised(app, client, tmp_path, line, field, value):
    from tinyagentos.themes.package import theme_config

    lines = {"id": "id: plain", "name": "name: Plain", "version": "version: 1.0.0", field: line}
    text = "\n".join(lines.values()) + "\n"
    (tmp_path / "theme.yaml").write_text(text)
    manifest = parse_theme_manifest(text)
    store = app.state.themes
    await store.install(theme_id="plain", name=manifest["name"], version=manifest["version"],
                        config=json.loads(json.dumps(theme_config(manifest))))
    rows = await store.list_installed()
    assert next(r for r in rows if r["theme_id"] == "plain")[field] == value
    assert is_registered_theme(rows, "plain", tmp_path)
