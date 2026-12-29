"""Who may change what is installed for everyone, and what a refused install leaves behind.

Installing, removing, enabling or granting an app or theme changes the whole
system, so it needs an administrator (or the host local token). The package
checks run before anything that is already installed is touched.
"""
from __future__ import annotations

import io
import zipfile
from unittest.mock import patch

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from taos_test_csrf import csrf_event_hooks
from tinyagentos.themes.package import ThemePackageError, extract_theme_package
from tinyagentos.userspace.package import PackageError, extract_package

# A work folder with a name taOS makes itself.
DEAD = ".work-" + "d" * 32

EVIL = b"<html><script>eval(userInput);</script></html>"


def _zip(files: dict[str, bytes | str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()


def _app_pkg(app_id="guard-app", version="1.0.0", html=b"<html>new</html>", **extra) -> bytes:
    manifest = f"id: {app_id}\nname: Guard\nversion: {version}\napp_type: web\npermissions: [app.kv]\n"
    return _zip({"manifest.yaml": manifest, "index.html": html, **extra})


def _theme_pkg(theme_id="guard-theme", **files) -> bytes:
    return _zip({"theme.yaml": f"id: {theme_id}\nname: Guard\nversion: 1.0.0\n", **files})


def _upload(data: bytes) -> dict:
    return {"files": {"package": ("p.zip", data, "application/zip")}}


@pytest_asyncio.fixture
async def ready(client, app):
    for name in ("userspace_apps", "userspace_data", "themes", "installed_apps", "archive"):
        store = getattr(app.state, name, None)
        if store is not None and hasattr(store, "init") and getattr(store, "_db", None) is None:
            await store.init()
    return client


@pytest_asyncio.fixture
async def member(ready, app):
    auth = app.state.auth
    code = auth.add_user_invite("member", "admin")
    auth.complete_invite("member", code, "Test Member", "", "memberguardpass123")
    token = auth.create_session(user_id=auth.find_user("member")["id"], long_lived=True)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test",
        cookies={"taos_session": token}, event_hooks=csrf_event_hooks(),
    ) as c:
        yield c


@pytest_asyncio.fixture
async def host(ready, app):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test",
        headers={"Authorization": f"Bearer {app.state.auth.get_local_token()}"},
    ) as c:
        yield c


def _calls():
    """(id, method, path, request arguments) of every route only an administrator may use."""
    return [
        ("app-install", "POST", "/api/userspace-apps/install", _upload(_app_pkg())),
        ("app-permissions", "POST", "/api/userspace-apps/seeded/permissions", {"json": {"granted": []}}),
        ("app-enable", "POST", "/api/userspace-apps/seeded/enable", {}),
        ("app-disable", "POST", "/api/userspace-apps/seeded/disable", {}),
        ("app-uninstall", "DELETE", "/api/userspace-apps/seeded", {}),
        ("theme-install", "POST", "/api/themes/install", _upload(_theme_pkg())),
        ("theme-remove", "DELETE", "/api/themes/some-theme", {}),
        ("theme-create", "POST", "/api/mcp/tools/create_theme",
         {"json": {"theme_id": "made", "name": "Made", "config": {}}}),
        ("memory-setup", "POST", "/api/taosmd/setup", {"json": {"device_id": "d", "tier": "lite"}}),
        ("memory-default", "PUT", "/api/taosmd/default", {"json": {"device_id": "d", "tier_id": "lite"}}),
        ("optional-install", "POST", "/api/apps/optional/web-studio/install", {}),
        ("optional-uninstall", "POST", "/api/apps/optional/web-studio/uninstall", {}),
        ("archive-record", "POST", "/api/archive/record", {"json": {"event_type": "note"}}),
        ("archive-events", "GET", "/api/archive/events", {}),
        ("archive-event", "GET", "/api/archive/events/1", {}),
        ("archive-stats", "GET", "/api/archive/stats", {}),
        ("archive-daily", "GET", "/api/archive/daily", {}),
        ("archive-export", "GET", "/api/archive/export/2026-01-01", {}),
        ("archive-tracking-read", "GET", "/api/archive/tracking", {}),
        ("archive-tracking", "POST", "/api/archive/tracking", {"json": {"enabled": True}}),
        ("archive-compress", "POST", "/api/archive/compress", {}),
        ("setup-backend", "POST", "/api/setup/install-backend", {}),
        ("setup-npu", "POST", "/api/setup/install-npu-backend", {}),
    ]


@pytest_asyncio.fixture
async def stubs(ready, app, monkeypatch):
    """A seeded app, a stand-in archive and no real backend installs."""
    from unittest.mock import AsyncMock, MagicMock

    await app.state.userspace_apps.install(
        app_id="seeded", name="Seeded", version="1", app_type="web", entry="index.html",
        icon="", permissions_requested=["app.kv"], trust="community",
    )
    archive = MagicMock()
    for name, value in {
        "record": 1, "query": [], "get_event": {"id": 1}, "stats": {}, "daily_summary": {},
        "export_day": [], "set_user_tracking": None, "compress_old_files": 0,
    }.items():
        setattr(archive, name, AsyncMock(return_value=value))
    archive.user_tracking_enabled = True
    monkeypatch.setattr(app.state, "archive", archive, raising=False)
    # No accelerator: both backend installs answer 400 themselves and start nothing.
    monkeypatch.setattr("tinyagentos.routes.setup._accel_for_profile", lambda profile: "none")
    monkeypatch.setattr(app.state, "hardware_profile", None, raising=False)
    monkeypatch.setattr("tinyagentos.routes.taosmd._run_setup", AsyncMock())


async def _statuses(caller) -> dict[str, int]:
    return {name: (await caller.request(m, p, **kw)).status_code for name, m, p, kw in _calls()}


@pytest.mark.asyncio
async def test_member_is_refused(stubs, member):
    got = await _statuses(member)
    assert {name: code for name, code in got.items() if code != 403} == {}


@pytest.mark.asyncio
async def test_refusal_carries_the_word_the_desktop_looks_for(stubs, member):
    """desktop/src/lib/userspace-apps.ts turns exactly this answer into its message."""
    resp = await member.post("/api/userspace-apps/install", **_upload(_app_pkg()))
    assert (resp.status_code, resp.json()) == (403, {"detail": "forbidden"})


@pytest.mark.asyncio
async def test_admin_and_host_token_still_pass(stubs, ready, host):
    # 400: this machine has no accelerator, answered by the handler itself.
    expected = {name: 400 if name.startswith("setup-") else 200 for name, *_ in _calls()}
    for caller in (ready, host):
        await ready._transport.app.state.userspace_apps.install(
            app_id="seeded", name="Seeded", version="1", app_type="web", entry="index.html",
            icon="", permissions_requested=["app.kv"], trust="community",
        )
        assert await _statuses(caller) == expected


@pytest.mark.asyncio
async def test_member_keeps_reading(stubs, member):
    for path in ("/api/userspace-apps", "/api/userspace-apps/seeded", "/api/themes",
                 "/api/apps/optional/installed"):
        assert (await member.get(path)).status_code == 200, path


# -- a public install never touches what is already installed ----------------


async def _first_party(app, app_id="core-app"):
    folder = app.state.data_dir / "apps" / app_id
    folder.mkdir(parents=True)
    (folder / "index.html").write_bytes(b"trusted")
    await app.state.userspace_apps.install(
        app_id=app_id, name="Core", version="1", app_type="web", entry="index.html", icon="",
        permissions_requested=[], trust="first-party", provenance="first-party",
    )
    return folder


@pytest.mark.asyncio
@pytest.mark.parametrize("html", [b"<html>other</html>", EVIL], ids=["clean", "blocked"])
@pytest.mark.parametrize("app_id", ["core-app", "Core-App"])
async def test_install_over_first_party_leaves_it_untouched(ready, app, html, app_id):
    folder = await _first_party(app)
    resp = await ready.post("/api/userspace-apps/install", **_upload(_app_pkg(app_id, html=html)))
    assert resp.status_code == 409, resp.text
    assert (folder / "index.html").read_bytes() == b"trusted"
    assert sorted(p.name for p in folder.iterdir()) == ["index.html"]
    assert sorted(p.name for p in folder.parent.iterdir()) == ["core-app"]


@pytest.mark.asyncio
async def test_nested_id_cannot_write_into_another_app(ready, app):
    folder = await _first_party(app)
    resp = await ready.post("/api/userspace-apps/install", **_upload(_app_pkg("core-app/sub")))
    assert resp.status_code == 400, resp.text
    assert not (folder / "sub").exists()
    served = await ready.get("/api/userspace-apps/core-app/bundle/sub/index.html")
    assert served.status_code == 404


@pytest.mark.asyncio
async def test_blocked_update_keeps_the_installed_version(ready, app):
    assert (await ready.post("/api/userspace-apps/install", **_upload(_app_pkg()))).status_code == 200
    folder = app.state.data_dir / "apps" / "guard-app"
    resp = await ready.post("/api/userspace-apps/install", **_upload(_app_pkg(version="2.0.0", html=EVIL)))
    assert resp.status_code == 422
    assert (folder / "index.html").read_bytes() == b"<html>new</html>"
    assert (await app.state.userspace_apps.get("guard-app"))["version"] == "1.0.0"
    assert [p.name for p in folder.parent.iterdir()] == ["guard-app"]


@pytest.mark.asyncio
async def test_update_drops_stale_code_and_keeps_saved_files(ready, app):
    first = _app_pkg(**{"old.js": "1"})
    assert (await ready.post("/api/userspace-apps/install", **_upload(first))).status_code == 200
    folder = app.state.data_dir / "apps" / "guard-app"
    (folder / "files" / "deep").mkdir(parents=True)
    (folder / "files" / "deep" / "note.txt").write_text("mine")
    second = _app_pkg(version="2.0.0", html=b"<html>two</html>")
    assert (await ready.post("/api/userspace-apps/install", **_upload(second))).status_code == 200
    assert (folder / "index.html").read_bytes() == b"<html>two</html>"
    assert not (folder / "old.js").exists()
    assert (folder / "files" / "deep" / "note.txt").read_text() == "mine"
    assert [p.name for p in folder.parent.iterdir()] == ["guard-app"]


@pytest.mark.asyncio
async def test_package_may_ship_a_file_with_the_work_prefix(ready, app):
    pkg = _app_pkg(**{".work-files/a.txt": "x"})
    for _ in range(2):
        assert (await ready.post("/api/userspace-apps/install", **_upload(pkg))).status_code == 200
        saved = app.state.data_dir / "apps" / "guard-app" / "files"
        saved.mkdir(exist_ok=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("trust,kept", [("first-party", True), ("community", False)])
async def test_bundled_app_update_keeps_only_its_own_saved_files(ready, app, tmp_path, trust, kept):
    from tinyagentos.userspace.seed import seed_bundled_apps

    source = tmp_path / "seed" / "core-app"
    source.mkdir(parents=True)
    (source / "manifest.yaml").write_text("id: core-app\nname: Core\nversion: 2.0.0\napp_type: web\n")
    (source / "index.html").write_text("two")
    root = app.state.data_dir / "apps"
    (root / "core-app" / "files").mkdir(parents=True)
    (root / "core-app" / "files" / "note.txt").write_text("saved")
    (root / "core-app" / "old.js").write_text("1")
    await app.state.userspace_apps.install(
        app_id="core-app", name="Core", version="1", app_type="web", entry="index.html", icon="",
        permissions_requested=[], trust=trust,
    )
    await seed_bundled_apps(app.state.userspace_apps, root, tmp_path / "seed")
    assert (root / "core-app" / "index.html").read_text() == "two"
    assert not (root / "core-app" / "old.js").exists()
    assert (root / "core-app" / "files" / "note.txt").exists() is kept


@pytest.mark.asyncio
async def test_failed_registration_restores_the_old_version(ready, app, monkeypatch):
    assert (await ready.post("/api/userspace-apps/install", **_upload(_app_pkg()))).status_code == 200
    folder = app.state.data_dir / "apps" / "guard-app"

    async def _fail(**_kw):
        raise RuntimeError("store is down")

    monkeypatch.setattr(app.state.userspace_apps, "install", _fail)
    with pytest.raises(RuntimeError, match="store is down"):
        await ready.post("/api/userspace-apps/install", **_upload(_app_pkg(version="2.0.0", html=b"two")))
    assert (folder / "index.html").read_bytes() == b"<html>new</html>"
    assert [p.name for p in folder.parent.iterdir()] == ["guard-app"]


# -- the package readers themselves ------------------------------------------

BAD_IDS = ["core/sub", "../up", ".hidden", "a b", "x" * 65]


@pytest.mark.parametrize("bad", BAD_IDS)
def test_app_id_must_be_a_plain_name(tmp_path, bad):
    with pytest.raises(PackageError):
        extract_package(_app_pkg(f'"{bad}"'), tmp_path)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("bad", [*BAD_IDS, "dotted.id"])
def test_theme_id_must_be_a_plain_name(tmp_path, bad):
    with pytest.raises(ThemePackageError):
        extract_theme_package(_theme_pkg(f'"{bad}"'), tmp_path)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("app_id", ["taos-welcome", "com.example.app", "My_App2", "x"])
def test_ordinary_app_ids_still_install(tmp_path, app_id):
    assert extract_package(_app_pkg(app_id), tmp_path)["id"] == app_id
    assert (tmp_path / app_id / "index.html").is_file()


def test_unsafe_member_leaves_nothing_behind(tmp_path):
    with pytest.raises(PackageError):
        extract_package(_app_pkg(**{"../../evil.txt": "x"}), tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_theme_path_cannot_leave_its_folder(tmp_path):
    with pytest.raises(ThemePackageError, match="unsafe path"):
        extract_theme_package(_theme_pkg(**{"assets/../../evil.png": "x"}), tmp_path)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.asyncio
async def test_start_up_removes_work_left_by_a_crash(ready, app):
    from tinyagentos.userspace.seed import seed_bundled_apps

    root = app.state.data_dir / "apps"
    (root / DEAD).mkdir(parents=True)
    (root / "mine").mkdir()
    await seed_bundled_apps(app.state.userspace_apps, root)
    names = {p.name for p in root.iterdir()}
    assert DEAD not in names
    assert {"mine", "taos-welcome"} <= names


@pytest.mark.asyncio
async def test_start_of_taos_cleans_the_theme_folder_too(app):
    left = app.state.data_dir / "themes" / DEAD
    left.mkdir(parents=True)
    (left.parent / "mine").mkdir()
    # A start registers the agents with taOSmd, which writes data/agents.json in
    # the folder the tests run from.
    with patch("taosmd.agents.register_agent"):
        async with app.router.lifespan_context(app):
            assert not left.exists()
            assert (left.parent / "mine").is_dir()


# -- themes carry pictures and fonts, never pages or scripts -----------------


@pytest.mark.parametrize("name", ["assets/x.html", "assets/x.svg", "assets/x.js", "assets/x", "x.png"])
def test_theme_package_refuses_other_files(tmp_path, name):
    with pytest.raises(ThemePackageError):
        extract_theme_package(_theme_pkg(**{name: "x"}), tmp_path)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("name", ["a.png", "a.jpg", "a.jpeg", "sub/a.webp", "a.WOFF2", "a.ttf"])
def test_theme_package_accepts_pictures_and_fonts(tmp_path, name):
    extract_theme_package(_theme_pkg(**{f"assets/{name}": "x"}), tmp_path)
    assert (tmp_path / "guard-theme" / "assets" / name).is_file()


@pytest.mark.asyncio
async def test_theme_page_already_on_disk_is_not_served(ready, app):
    assets = app.state.data_dir / "themes" / "old-theme" / "assets"
    assets.mkdir(parents=True)
    (assets / "page.html").write_text("<script>1</script>")
    (assets / "wall.png").write_bytes(b"png")
    assert (await ready.get("/api/themes/old-theme/assets/page.html")).status_code == 404
    ok = await ready.get("/api/themes/old-theme/assets/wall.png")
    assert ok.status_code == 200
    assert ok.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in ok.headers["content-security-policy"]
