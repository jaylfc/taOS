# ruff: noqa: F811  (pytest fixtures imported from guard_support)
"""Changing installed userspace apps is an administrator action, and an
upload writes nothing until it has been accepted."""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest

from guard_support import _clients, init_stores, outsiders, w  # noqa: F401

pytestmark = pytest.mark.asyncio


def _pkg(app_id, files=None, app_type="web", permissions=("app.kv",), extra=""):
    perms = "".join(f"\n  - {p}" for p in permissions) or " []"
    manifest = (f"id: {app_id}\nname: n\nversion: 1\napp_type: {app_type}\n"
                f"entry: index.html\npermissions:{perms}\n{extra}")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("manifest.yaml", manifest)
        for name, body in (files or {"index.html": "<html>v1</html>"}).items():
            zf.writestr(name, body)
    return buf.getvalue()


def _root(app) -> Path:
    return Path(app.state.data_dir) / "apps"


def _tree(app) -> dict:
    root = _root(app)
    if not root.exists():
        return {}
    return {p.relative_to(root).as_posix(): (p.read_bytes() if p.is_file() else None)
            for p in root.rglob("*")}


async def _install(client, data):
    return await client.post("/api/userspace-apps/install",
                             files={"package": ("x.taosapp", data, "application/zip")})


async def _ready(w):
    app = w["app"]
    await init_stores(app, "userspace_apps")
    return app, _clients(w)


async def test_only_an_administrator_changes_apps(w):
    app, c = await _ready(w)
    assert (await _install(c["admin"], _pkg("keep-me"))).status_code == 200
    before_tree, before_row = _tree(app), await app.state.userspace_apps.get("keep-me")

    for who, client in outsiders(w).items():
        assert (await _install(client, _pkg("mine"))).status_code == 403, who
        r = await client.post("/api/userspace-apps/keep-me/permissions", json={"granted": ["app.kv"]})
        assert r.status_code == 403, who
        assert (await client.post("/api/userspace-apps/keep-me/disable")).status_code == 403, who
        assert (await client.post("/api/userspace-apps/keep-me/enable")).status_code == 403, who
        assert (await client.delete("/api/userspace-apps/keep-me")).status_code == 403, who
    assert _tree(app) == before_tree
    assert await app.state.userspace_apps.get("keep-me") == before_row
    assert await app.state.userspace_apps.get("mine") is None

    for who in ("admin", "host"):
        client, app_id = c[who], f"app-{who}"
        assert (await _install(client, _pkg(app_id))).status_code == 200, who
        r = await client.post(f"/api/userspace-apps/{app_id}/permissions", json={"granted": ["app.kv"]})
        assert r.status_code == 200, who
        assert (await client.post(f"/api/userspace-apps/{app_id}/disable")).status_code == 200, who
        assert (await client.post(f"/api/userspace-apps/{app_id}/enable")).status_code == 200, who
        assert (await client.delete(f"/api/userspace-apps/{app_id}")).status_code == 200, who


@pytest.mark.parametrize("app_id", [".staging", "-x", "Upper", "a/b", "a..b", "x" * 65, "'two words'"])
async def test_an_unsafe_app_id_is_refused_before_anything_is_written(w, app_id):
    app, c = await _ready(w)
    before = _tree(app)
    r = await _install(c["admin"], _pkg(app_id))
    assert r.status_code == 400, f"{app_id!r}: {r.status_code} {r.text}"
    assert _tree(app) == before
    assert not await app.state.userspace_apps.list_installed()


async def test_a_first_party_app_is_refused_before_anything_is_written(w):
    app, c = await _ready(w)
    target = _root(app) / "studio"
    target.mkdir(parents=True)
    (target / "index.html").write_text("trusted")
    await app.state.userspace_apps.install(
        app_id="studio", name="s", version="1", app_type="web", entry="index.html",
        icon="", permissions_requested=[], trust="first-party")
    before = _tree(app)
    r = await _install(c["admin"], _pkg("studio", {"index.html": "replaced", "more.js": "1"}))
    assert r.status_code == 409, r.text
    assert _tree(app) == before


async def test_a_blocked_upgrade_leaves_the_installed_app_alone(w):
    app, c = await _ready(w)
    assert (await _install(c["admin"], _pkg("tool"))).status_code == 200
    before = _tree(app)
    r = await _install(c["admin"], _pkg("tool", {"index.html": "<script>eval(userInput);</script>"}))
    assert r.status_code == 422, r.text
    assert _tree(app) == before


async def test_an_upgrade_replaces_the_app_files(w):
    app, c = await _ready(w)
    assert (await _install(c["admin"], _pkg("tool", {"index.html": "v1", "old.txt": "keep"}))).status_code == 200
    assert (await _install(c["admin"], _pkg("tool", {"index.html": "v2", "sub/a.txt": "new"}))).status_code == 200
    tree = _tree(app)
    assert tree["tool/index.html"] == b"v2"
    # This line replaces the app's files on an upgrade and keeps only what the
    # app saved (files/), so a file the new version dropped is gone.
    assert "tool/old.txt" not in tree and tree["tool/sub/a.txt"] == b"new"
    assert {p.split("/")[0] for p in tree} == {"tool"}, "staging folders left behind"


async def test_an_app_installed_before_the_rule_can_still_be_upgraded(w):
    app, c = await _ready(w)
    await app.state.userspace_apps.install(
        app_id="OldName", name="o", version="1", app_type="web", entry="index.html",
        icon="", permissions_requested=[], trust="community")
    r = await _install(c["admin"], _pkg("OldName", {"index.html": "v2"}))
    assert r.status_code == 200, r.text


async def test_a_bad_member_path_leaves_nothing_behind(w):
    app, c = await _ready(w)
    before = _tree(app)
    r = await _install(c["admin"], _pkg("tool", {"index.html": "v1", "../escape.txt": "no"}))
    assert r.status_code == 400, r.text
    assert _tree(app) == before
