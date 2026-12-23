"""Review fixes on storage areas phase 1a. Drives are simulated (storage_fakes)."""
import asyncio
import errno
import json

import pytest

from storage_fakes import A_ID, B_ID, FakeMachine, files_under, write_archive
from tinyagentos.cluster import model_archive
from tinyagentos.storage import inventory, service
from tinyagentos.storage.store import AlreadyAdopted, StorageAreaStore

VARIANT_B = {"id": "q8", "format": "gguf", "download_url": "https://example.invalid/b.gguf"}


@pytest.fixture
def machine(tmp_path, monkeypatch):
    return FakeMachine(tmp_path, monkeypatch)


def test_duplicate_adopt_leaves_no_open_transaction(tmp_path):
    async def run():
        store = StorageAreaStore(tmp_path / "areas.db")
        await store.init()
        kw = dict(area_id="x", name="n", mount_point="/m", fstype="ext4",
                  encrypted=False, content=["models"])
        try:
            await store.adopt(**kw)
            with pytest.raises(AlreadyAdopted):
                await store.adopt(**kw)
            return store._db.in_transaction
        finally:
            await store.close()

    assert asyncio.run(run()) is False


def test_two_concurrent_adopts_do_not_lose_one(tmp_path):
    """Two adopts of DIFFERENT areas at the same moment must both land: the
    write lock serialises them instead of one silently dropping a row."""
    async def run():
        store = StorageAreaStore(tmp_path / "areas.db")
        await store.init()
        try:
            results = await asyncio.gather(
                store.adopt(area_id="x", name="n", mount_point="/m", fstype="ext4",
                            encrypted=False, content=["models"]),
                store.adopt(area_id="y", name="n", mount_point="/m", fstype="ext4",
                            encrypted=False, content=["models"]),
                return_exceptions=True,
            )
            rows = await store.list()
            return [type(r).__name__ for r in results], sorted(r["id"] for r in rows)
        finally:
            await store.close()

    names, ids = asyncio.run(run())
    assert "AlreadyAdopted" not in names, f"a concurrent adopt was refused: {names}"
    assert ids == ["x", "y"], f"one of the two adopts was lost: {ids}"


def test_two_concurrent_adopts_of_the_same_area_keep_exactly_one(tmp_path):
    """Two adopts of the SAME area at the same moment: one wins, the loser gets
    a clean AlreadyAdopted, and exactly one row lands.

    The round-2 hollow test adopted two DIFFERENT areas (x and y), so both
    landed and it passed even without the write-lock fix. This one races the
    SAME area_id: without the lock both could pass a pre-check and one row is
    silently dropped; with it the loser is refused cleanly.
    """
    async def run():
        store = StorageAreaStore(tmp_path / "areas.db")
        await store.init()
        kw = dict(area_id="same", name="n", mount_point="/m", fstype="ext4",
                  encrypted=False, content=["models"])
        try:
            results = await asyncio.gather(
                store.adopt(**kw), store.adopt(**kw), return_exceptions=True,
            )
            rows = await store.list()
            return [type(r).__name__ for r in results], [r["id"] for r in rows]
        finally:
            await store.close()

    names, ids = asyncio.run(run())
    # Exactly one adopted, exactly one refused with a clean AlreadyAdopted.
    assert names.count("dict") == 1, f"expected one adopt to win: {names}"
    assert names.count("AlreadyAdopted") == 1, f"the loser must be refused cleanly: {names}"
    assert ids == ["same"], f"exactly one row must land: {ids}"


def _two_roots(machine, backend="rk-llama.cpp"):
    """Variant A installed under the default root, then the home moves to drive A."""
    old = machine.default_models / backend / "fresh" / "fresh-1b"
    old.mkdir(parents=True)
    (old / "a.gguf").write_text("a")
    home = machine.set_home("models", A_ID, machine.mount_a, seed=machine.default_models)
    return old, home / backend / "fresh" / "fresh-1b"


def test_rkllamacpp_new_variant_lands_in_the_home(machine, monkeypatch):
    from test_storage_disconnected import _rkllama

    old, new = _two_roots(machine)
    inst, fetched = _rkllama(machine, monkeypatch)
    got = asyncio.run(inst.install("fresh-1b", {}, variant=VARIANT_B))
    assert got["success"], got
    assert fetched == [new / "b.gguf"]
    assert files_under(old) == ["a.gguf"]


def test_older_variant_is_reused_when_the_home_holds_another(machine, monkeypatch):
    from tinyagentos.installers import download_installer as di

    old, new = _two_roots(machine, "llama-cpp")
    new.mkdir(parents=True)
    (new / "b.gguf").write_text("b")

    async def no_fetch(*a, **k):
        raise AssertionError("downloaded a file that is already on this machine")

    monkeypatch.setattr(di, "download_file", no_fetch)
    got = asyncio.run(di.DownloadInstaller().install(
        "fresh-1b", {"backend": "llama-cpp"},
        variant={"id": "a", "download_url": "https://example.invalid/a.gguf"}))
    assert got["cached"] and got["path"] == str(old / "a.gguf")


def test_rkllamacpp_uninstall_covers_every_root(machine, monkeypatch):
    from test_storage_disconnected import _rkllama

    old, new = _two_roots(machine)
    new.mkdir(parents=True)
    inst, _ = _rkllama(machine, monkeypatch)
    (inst.install_dir / "active.gguf").symlink_to(old / "a.gguf")
    got = asyncio.run(inst.uninstall("fresh-1b"))
    assert got["was_active"] and got["deleted"] == ["a.gguf"], got
    assert not (inst.install_dir / "active.gguf").is_symlink()


def test_archive_list_covers_every_root(machine):
    write_archive(machine.tmp / "home" / "taos" / "archive" / "models", "old-model")
    machine.set_home("model-archive", A_ID, machine.mount_a,
                     seed=machine.tmp / "home" / "taos" / "archive" / "models")
    assert [m["model_id"] for m in model_archive.list_archived_models()] == ["old-model"]


def test_available_means_the_same_drive(machine):
    machine.set_home("models", A_ID, machine.mount_a)
    assert service.describe_content()["content"]["models"]["available"] is True
    machine.unplug(A_ID)
    machine.unplug(B_ID)
    machine.plug(B_ID, "sdc1", machine.mount_a)
    assert service.describe_content()["content"]["models"]["available"] is False


@pytest.mark.parametrize("kind,active", [("models", True), ("model-archive", True),
                                         ("backups", False), ("media", False)])
def test_homes_nothing_uses_yet_say_so(machine, tmp_path, kind, active):
    async def run():
        store = StorageAreaStore(tmp_path / "areas.db")
        await store.init()
        try:
            adopted = await service.adopt(store, A_ID, "Big", [kind])
            placed = await service.set_home(store, kind, A_ID)
            listed = await service.list_areas(store)
        finally:
            await store.close()
        return adopted, placed, listed

    adopted, placed, listed = asyncio.run(run())
    content = service.describe_content()["content"][kind]
    for got in (placed, content):
        assert got["active"] is active
        assert ("not active yet" in (got.get("note") or "")) is (not active)
    for got in (adopted, next(a for a in listed if a["id"] == A_ID)):
        assert got["not_active_yet"] == ([] if active else [kind])


def test_cli_help_says_backups_and_media_are_not_active(capsys):
    from tinyagentos.cli.taosctl.__main__ import build_parser

    with pytest.raises(SystemExit):
        build_parser().parse_args(["storage", "set-home", "--help"])
    assert "not active yet" in capsys.readouterr().out


def test_read_only_flag_comes_from_the_selected_mount():
    lsblk = json.dumps({"blockdevices": [{"name": "sdb1", "path": "/dev/sdb1", "fstype": "ext4",
                                          "uuid": "u", "type": "disk", "ro": False,
                                          "mountpoints": ["/srv/all"]}]})
    mi = ("1 0 8:1 /sub /srv/bind ro - ext4 /dev/sdb1 rw\n"
          "2 0 8:1 / /srv/all rw - ext4 /dev/sdb1 rw\n")
    area = inventory.collect(lambda argv: lsblk, lambda: mi, lambda p: (_ for _ in ()).throw(OSError()))[0]
    assert (area["mount_point"], area["read_only"]) == ("/srv/all", False)


def test_a_failed_copy_keeps_the_archive_and_leaves_no_half_model(machine, monkeypatch):
    # Promotion copies into the home; if the copy fails part-way (the drive is
    # pulled), nothing is promoted, the archive copy stays, and no half model is
    # left in the home.
    archive = machine.tmp / "archive"
    write_archive(archive)
    monkeypatch.setenv("TAOS_ARCHIVE_ROOT", str(archive))
    home = machine.set_home("models", A_ID, machine.mount_a)

    def unplugged_mid_copy(src, dst, *a, **k):
        with open(dst, "w") as fh:
            fh.write("half")
        raise OSError(errno.EIO, "drive went away")

    import shutil

    monkeypatch.setattr(shutil, "copy2", unplugged_mid_copy)
    monkeypatch.setattr(shutil, "copyfile", unplugged_mid_copy)
    assert asyncio.run(model_archive.promote_compatible_models({}, "box")) == []
    assert files_under(archive) == ["example-4b.json", "example-4b/m.gguf"]
    assert files_under(home) == []


def test_moving_the_home_keeps_an_older_homes_file_checked(machine):
    """A file without ``drives`` (the first shape) still guards its old home."""
    from tinyagentos.storage import connected, homes

    first = machine.mount_a / "taos" / "models"
    path = homes.homes_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"content": {"models": {
        "home": str(first), "roots": [str(first)], "area_id": A_ID,
        "mount_point": str(machine.mount_a)}}}))
    machine.set_home("models", B_ID, machine.mount_b)
    machine.unplug(A_ID)
    with pytest.raises(connected.DriveNotConnected):
        connected.require(first)


def test_a_link_inside_the_home_pointing_at_another_disk_is_refused(machine):
    """A symlink inside a home that points at another disk is not that disk's
    write: the link is resolved before the drive check, so it cannot carry data
    onto a drive nobody asked to write to."""
    from tinyagentos.storage import connected

    home = machine.set_home("models", A_ID, machine.mount_a)
    (home / "link").symlink_to(machine.mount_b)
    with pytest.raises(connected.DriveNotConnected):
        connected.require(home / "link")


def test_a_missing_drive_is_notified_once_until_it_returns(machine, monkeypatch):
    archive = machine.tmp / "archive"
    write_archive(archive)
    monkeypatch.setenv("TAOS_ARCHIVE_ROOT", str(archive))
    machine.set_home("models", A_ID, machine.mount_a)
    machine.unplug(A_ID)
    events = []

    class Notes:
        async def emit_event(self, *args, **kwargs):
            events.append(args[0])

    for _ in range(3):
        asyncio.run(model_archive.promote_compatible_models({}, "box", notifications=Notes()))
    assert events == ["model.promotion_refused"]
