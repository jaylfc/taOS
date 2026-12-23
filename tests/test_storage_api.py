"""Storage areas phase 1a: adopt, content homes and live model roots, through the real routes."""
import json

import pytest
import yaml
from fastapi.testclient import TestClient

from taos_test_csrf import bound_csrf_token
from tinyagentos.app import create_app


def _blk(name, fstype, mount, uuid, *, ro=False, disk_serial=None, parent="sdx"):
    return {
        "name": name, "path": f"/dev/{name}", "size": 1000 * 4096, "fstype": fstype,
        "label": name, "uuid": uuid, "model": None, "serial": None, "tran": None,
        "rota": False, "rm": False, "ro": ro,
        "mountpoints": [mount] if mount else [None], "type": "part",
    }


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A fake machine: a system disk plus an ext4, an ntfs3 and a read-only data drive."""
    mnt = tmp_path / "mnt"
    paths = {k: mnt / k for k in ("ext4a", "ext4b", "ntfs", "fat", "ro")}
    for p in paths.values():
        p.mkdir(parents=True)
    lsblk = {"blockdevices": [
        {"name": "sda", "path": "/dev/sda", "size": 10**12, "fstype": None, "label": None,
         "uuid": None, "model": "SysDisk", "serial": "SYS-1", "tran": "sata", "rota": False,
         "rm": False, "ro": False, "mountpoints": [None], "type": "disk",
         "children": [_blk("sda1", "ext4", "/", "aaaaaaaa-0000-4000-8000-000000000001")]},
        {"name": "sdb", "path": "/dev/sdb", "size": 10**12, "fstype": None, "label": None,
         "uuid": None, "model": "Data", "serial": "DATA-2", "tran": "sata", "rota": True,
         "rm": False, "ro": False, "mountpoints": [None], "type": "disk",
         "children": [
             _blk("sdb1", "ext4", str(paths["ext4a"]), "bbbbbbbb-0000-4000-8000-00000000000a"),
             _blk("sdb2", "ext4", str(paths["ext4b"]), "bbbbbbbb-0000-4000-8000-00000000000b"),
             _blk("sdb3", "ntfs", str(paths["ntfs"]), "NTFS000000000003"),
             _blk("sdb4", "vfat", str(paths["fat"]), "FA70-0004"),
             _blk("sdb5", "ext4", str(paths["ro"]), "bbbbbbbb-0000-4000-8000-00000000000e", ro=True),
         ]},
    ]}
    mi = [
        "24 1 8:1 / / rw,relatime - ext4 /dev/sda1 rw",
        f"31 24 8:17 / {paths['ext4a']} rw,relatime - ext4 /dev/sdb1 rw",
        f"32 24 8:18 / {paths['ext4b']} rw,relatime - ext4 /dev/sdb2 rw",
        f"33 24 8:19 / {paths['ntfs']} rw,relatime - ntfs3 /dev/sdb3 rw",
        f"34 24 8:20 / {paths['fat']} rw,relatime - vfat /dev/sdb4 rw",
        f"35 24 8:21 / {paths['ro']} ro,relatime - ext4 /dev/sdb5 ro",
    ]
    from tinyagentos.storage import inventory

    monkeypatch.setattr(inventory, "_run_lsblk", lambda argv: json.dumps(lsblk))
    monkeypatch.setattr(inventory, "_read_mountinfo", lambda: "\n".join(mi) + "\n")
    monkeypatch.setenv("TAOS_DATA_DIR", str(tmp_path))
    for var in ("TAOS_MODELS_ROOT", "TAOS_ARCHIVE_ROOT", "TAOS_STORAGE_HOMES_FILE"):
        monkeypatch.delenv(var, raising=False)
    return {
        "tmp": tmp_path, "paths": paths,
        "ids": {"sys": "aaaaaaaa-0000-4000-8000-000000000001",
                "a": "bbbbbbbb-0000-4000-8000-00000000000a",
                "b": "bbbbbbbb-0000-4000-8000-00000000000b",
                "ntfs": "NTFS000000000003", "fat": "FA70-0004",
                "ro": "bbbbbbbb-0000-4000-8000-00000000000e"},
    }


@pytest.fixture
def app(world):
    tmp = world["tmp"]
    (tmp / "config.yaml").write_text(yaml.dump({
        "server": {"host": "0.0.0.0", "port": 6969}, "backends": [],
        "qmd": {"url": "http://localhost:7832"}, "agents": [],
        "metrics": {"poll_interval": 30, "retention_days": 30},
    }))
    (tmp / ".setup_complete").touch()
    return create_app(data_dir=tmp)


def _headers(app, token):
    csrf = bound_csrf_token(app, token)
    return {"Cookie": f"taos_session={token}; csrf_token={csrf}", "X-CSRF-Token": csrf}


@pytest.fixture
def admin(app):
    mgr = app.state.auth
    if not mgr.is_configured():
        mgr.setup_user("admin", "Admin", "", "adminpass")
    token = mgr.create_session(user_id=mgr.find_user("admin")["id"], long_lived=True)
    return _headers(app, token)


@pytest.fixture
def member(app, admin):
    mgr = app.state.auth
    code = mgr.add_user_invite("member", "admin")
    mgr.complete_invite("member", code, "member", "", "testpass1")
    data = mgr._read_users()
    for u in data["users"]:
        if u.get("username") == "member":
            u["capabilities"] = ["chat"]
    mgr._write_users(data)
    token = mgr.create_session(user_id=mgr.find_user("member")["id"], long_lived=True)
    return _headers(app, token)


@pytest.fixture
def http(app):
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def _adopt(http, admin, area_id, content, name="Data"):
    return http.post(f"/api/storage/areas/{area_id}/adopt",
                     json={"name": name, "content": content}, headers=admin)


# (b) adopt refusals ----------------------------------------------------------

def test_adopt_refuses_the_system_disk(http, admin, world):
    r = _adopt(http, admin, world["ids"]["sys"], ["models"])
    assert r.status_code == 409, r.text
    assert "system" in r.text.lower()


def test_adopt_refuses_agents_on_ntfs3(http, admin, world):
    r = _adopt(http, admin, world["ids"]["ntfs"], ["agents"])
    assert r.status_code == 422, r.text
    assert "posix" in r.text.lower()


def test_adopt_refuses_models_on_fat32_and_read_only_drives(http, admin, world):
    assert _adopt(http, admin, world["ids"]["fat"], ["models"]).status_code == 422
    assert _adopt(http, admin, world["ids"]["ro"], ["models"]).status_code == 409


def test_adopt_refuses_kinds_outside_phase_one_even_on_ext4(http, admin, world):
    r = _adopt(http, admin, world["ids"]["a"], ["agents"])
    assert r.status_code == 422 and "phase" in r.text.lower()


def test_adopt_records_an_existing_filesystem_once(http, admin, world):
    r = _adopt(http, admin, world["ids"]["a"], ["models", "backups"], name="Big drive")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["name"] == "Big drive" and body["content"] == ["backups", "models"]
    assert body["mount_point"] == str(world["paths"]["ext4a"])
    assert _adopt(http, admin, world["ids"]["a"], ["models"]).status_code == 409
    listing = http.get("/api/storage/areas", headers=admin).json()["areas"]
    by = {a["id"]: a for a in listing}
    assert by[world["ids"]["a"]]["adopted"] is True
    assert by[world["ids"]["b"]]["adopted"] is False
    assert by[world["ids"]["sys"]]["is_system"] is True


# (c) old roots keep resolving, new downloads land in the new root --------------

def test_set_home_keeps_old_models_resolvable_and_new_ones_land_in_new_root(
        http, admin, world, monkeypatch):
    from tinyagentos.installers import model_paths as mp

    old = world["tmp"] / "old-models"
    monkeypatch.setattr(mp, "_default_models_root", lambda: old)
    existing = mp.backend_model_dir("llama-cpp", "example-9b")
    existing.mkdir(parents=True)
    (existing / "m.gguf").write_text("x")

    assert _adopt(http, admin, world["ids"]["a"], ["models"]).status_code == 201
    r = http.put("/api/storage/content/models", json={"area_id": world["ids"]["a"]}, headers=admin)
    assert r.status_code == 200, r.text

    new_home = world["paths"]["ext4a"] / "taos" / "models"
    assert mp.models_root() == new_home
    assert mp.backend_model_dir("llama-cpp", "example-9b") == new_home / "llama-cpp" / "example" / "example-9b"
    assert mp.resolve_backend_model_dir("llama-cpp", "example-9b") == existing
    assert mp.resolve_backend_model_dir("llama-cpp", "fresh-1b") == new_home / "llama-cpp" / "fresh" / "fresh-1b"
    assert mp.model_roots() == [new_home, old]


def test_real_callers_after_the_home_moves(http, admin, world, app, monkeypatch):
    """The Models listing, the installer and uninstall all see the OLD root copy."""
    import asyncio
    import types

    from tinyagentos.installers import download_installer as di
    from tinyagentos.installers import model_paths as mp
    from tinyagentos.routes import models as models_routes

    old = world["tmp"] / "old-models"
    monkeypatch.setattr(mp, "_default_models_root", lambda: old)
    held = mp.backend_model_dir("llama-cpp", "example-9b")
    held.mkdir(parents=True)
    (held / "example.gguf").write_text("x")
    (old / "loras").mkdir()
    assert _adopt(http, admin, world["ids"]["a"], ["models"]).status_code == 201
    assert http.put("/api/storage/content/models", json={"area_id": world["ids"]["a"]},
                    headers=admin).status_code == 200
    new_home = world["paths"]["ext4a"] / "taos" / "models"

    from tinyagentos.routes import lora_studio

    # New adapters go to the home's loras/ folder, not the old root that
    # already has one; the old root stays readable via _owning_root.
    assert lora_studio.loras_root() == new_home / "loras"
    assert lora_studio._owning_root(old / "loras" / "x.safetensors") == old / "loras"
    listed = models_routes._scan_all_roots(models_routes._scan_roots(types.SimpleNamespace(app=app)))
    assert str(held / "example.gguf") in {m["path"] for m in listed}

    fetched = []

    async def fake_download(url, dest, **kw):
        fetched.append(dest)
        dest.write_text("new")
        return dest

    monkeypatch.setattr(di, "download_file", fake_download)
    inst = di.DownloadInstaller()
    cfg = {"backend": "llama-cpp"}
    var = {"id": "q4", "format": "gguf", "download_url": "https://example.invalid/example.gguf"}
    again = asyncio.run(inst.install("example-9b", cfg, variant=var))
    assert again["cached"] is True and again["path"] == str(held / "example.gguf") and not fetched
    fresh = asyncio.run(inst.install("fresh-1b", cfg, variant=var))
    assert fresh["path"].startswith(str(new_home)) and fetched

    gone = asyncio.run(inst.uninstall("example-9b"))
    assert gone["deleted"] and not (held / "example.gguf").exists()


def test_set_home_refuses_while_an_env_override_would_ignore_it(http, admin, world, monkeypatch):
    _adopt(http, admin, world["ids"]["a"], ["models"])
    monkeypatch.setenv("TAOS_MODELS_ROOT", str(world["tmp"] / "pinned"))
    r = http.put("/api/storage/content/models", json={"area_id": world["ids"]["a"]}, headers=admin)
    assert r.status_code == 409 and "TAOS_MODELS_ROOT" in r.text


# (d) hot reload, no restart ----------------------------------------------------

def test_home_change_is_visible_without_restart(http, admin, world):
    from tinyagentos.cluster import model_archive
    from tinyagentos.installers import model_paths as mp

    before = mp.models_root()
    for key in ("a", "b"):
        assert _adopt(http, admin, world["ids"][key], ["models", "model-archive"], name=key).status_code == 201
    http.put("/api/storage/content/models", json={"area_id": world["ids"]["a"]}, headers=admin)
    assert mp.models_root() == world["paths"]["ext4a"] / "taos" / "models" != before
    http.put("/api/storage/content/models", json={"area_id": world["ids"]["b"]}, headers=admin)
    assert mp.models_root() == world["paths"]["ext4b"] / "taos" / "models"
    got = http.get("/api/storage/content", headers=admin).json()["content"]["models"]
    assert got["home"] == str(world["paths"]["ext4b"] / "taos" / "models")
    assert got["roots"][0] == got["home"] and len(got["roots"]) == 3
    http.put("/api/storage/content/model-archive", json={"area_id": world["ids"]["b"]}, headers=admin)
    assert model_archive._archive_root() == world["paths"]["ext4b"] / "taos" / "model-archive"


def test_set_home_refuses_area_not_adopted_for_that_kind(http, admin, world):
    r = http.put("/api/storage/content/models", json={"area_id": world["ids"]["a"]}, headers=admin)
    assert r.status_code == 409
    _adopt(http, admin, world["ids"]["a"], ["backups"])
    r = http.put("/api/storage/content/models", json={"area_id": world["ids"]["a"]}, headers=admin)
    assert r.status_code == 409 and "models" in r.text


# (f) a damaged storage-homes file: start anyway, refuse writes, say what is wrong

def test_a_damaged_homes_file_says_what_is_wrong_and_refuses_writes(
        http, admin, world, monkeypatch):
    from tinyagentos.storage import homes

    broken = world["tmp"] / "storage-homes.json"
    broken.write_text("{ not valid json")
    monkeypatch.setenv("TAOS_STORAGE_HOMES_FILE", str(broken))

    # The controller still answers reads, but says what is wrong instead of 500.
    r = http.get("/api/storage/content", headers=admin)
    assert r.status_code == 503, r.text
    assert "storage homes" in r.json()["detail"].lower() or "cannot read" in r.json()["detail"].lower()

    # set-home refuses to write over the damaged file rather than clobber it.
    _adopt(http, admin, world["ids"]["a"], ["models"])
    r = http.put("/api/storage/content/models", json={"area_id": world["ids"]["a"]}, headers=admin)
    assert r.status_code == 500, r.text

    # An entry without a home must not fall back silently to the system disk.
    broken.write_text('{"content": {"models": {"roots": ["/somewhere"]}}}')
    reason = homes.fault()
    assert reason is not None and "no home" in reason.lower()


# (e) admin only ----------------------------------------------------------------

def test_non_admin_gets_403_on_every_storage_route(http, member, world):
    aid = world["ids"]["a"]
    calls = [
        http.get("/api/storage/areas", headers=member),
        http.post(f"/api/storage/areas/{aid}/adopt", json={"name": "x", "content": ["models"]}, headers=member),
        http.put("/api/storage/content/models", json={"area_id": aid}, headers=member),
        http.get("/api/storage/content", headers=member),
    ]
    assert [c.status_code for c in calls] == [403, 403, 403, 403]
    assert all(c.json() == {"detail": "forbidden"} for c in calls)


# (g) the controller STARTS with a damaged homes file already on disk ---------

def test_the_real_app_starts_with_a_damaged_homes_file_already_present(world):
    """A damaged storage-homes.json must not stop the controller from starting.

    The damaged file is written BEFORE the app is created and booted, so the
    start-up path (``mkdir_if_connected`` -> ``require`` -> ``drive_for`` ->
    ``root_drives`` -> ``all_entries``) runs against it. The controller must
    still boot, reads must keep answering (degrading to the install default,
    never a bare 500), and writes must refuse rather than send data to the
    silent system-disk fallback.
    """
    tmp = world["tmp"]
    # The damaged file sits where homes_path() looks (TAOS_DATA_DIR=tmp).
    broken = tmp / "storage-homes.json"
    broken.write_text("{ this is not valid json")

    # Boot the REAL app with the damaged file already on disk.
    app = create_app(data_dir=tmp)
    with TestClient(app, raise_server_exceptions=False) as http:
        mgr = app.state.auth
        if not mgr.is_configured():
            mgr.setup_user("admin", "Admin", "", "adminpass")
        token = mgr.create_session(user_id=mgr.find_user("admin")["id"], long_lived=True)
        headers = _headers(app, token)

        # Reads answer: the storage API reports the fault instead of 500ing.
        r = http.get("/api/storage/content", headers=headers)
        assert r.status_code == 503, r.text
        assert "storage homes" in r.json()["detail"].lower()

        # The models listing keeps answering (it degrades to the install
        # default instead of raising through the damaged file).
        r = http.get("/api/models")
        assert r.status_code == 200, r.text

        # set-home refuses to write over the damaged file (it cannot see the
        # entries a write would clobber).
        aid = world["ids"]["a"]
        http.post(f"/api/storage/areas/{aid}/adopt", json={"name": "Data", "content": ["models"]}, headers=headers)
        r = http.put("/api/storage/content/models", json={"area_id": aid}, headers=headers)
        assert r.status_code == 500, r.text
