"""Storage areas phase 1a: the read-only local inventory (tsk-orduod)."""
import json
import pathlib

import pytest

FIX = pathlib.Path(__file__).parent / "fixtures"
LSBLK = json.loads((FIX / "lsblk_storage.json").read_text())
MOUNTINFO = (FIX / "mountinfo_storage.txt").read_text()


@pytest.fixture
def areas():
    from tinyagentos.storage import inventory

    seen_argv = []

    def fake_run(argv):
        seen_argv.append(argv)
        return json.dumps(LSBLK)

    class _Stat:
        f_frsize = 4096
        f_blocks = 1000
        f_bavail = 250
        f_bfree = 300

    out = inventory.collect(
        run_lsblk=fake_run,
        read_mountinfo=lambda: MOUNTINFO,
        statvfs=lambda mp: _Stat(),
    )
    return {a["name"]: a for a in out}, seen_argv


def test_lsblk_called_with_an_argument_list_not_a_shell(areas):
    _, argv = areas
    assert argv and isinstance(argv[0], list)
    assert argv[0][:3] == ["lsblk", "--json", "-b"]
    assert "MOUNTPOINTS" in argv[0][-1]


def test_system_disk_and_everything_on_it_is_marked(areas):
    by, _ = areas
    assert by["nvme0n1p2"]["is_system"] is True
    assert by["nvme0n1p1"]["is_system"] is True  # /boot/efi
    assert by["nvme0n1p3"]["is_system"] is True  # swap
    # an unmounted spare partition on the same physical disk is still the system disk
    assert by["nvme0n1p4"]["is_system"] is True
    assert by["sdb1"]["is_system"] is False


def test_dm_crypt_mapper_reports_inner_fs_and_encrypted(areas):
    by, _ = areas
    shared = by["shared"]
    assert shared["encrypted"] is True
    assert shared["fstype"] == "ntfs3"  # the mounted driver, not the luks container
    assert shared["mount_point"] == "/mnt/shared"
    assert shared["model"] == "Example HDD 4TB"  # inherited from the physical disk
    assert shared["serial"] == "HDD-SER-2"
    assert shared["transport"] == "sata"
    assert "sda1" not in by  # the crypto_LUKS container is not a filesystem area


def test_ids_usage_and_flags(areas):
    by, _ = areas
    assert by["sdb1"]["id"] == "6666-7777"
    assert by["sdb1"]["removable"] is True
    assert by["sdb1"]["transport"] == "usb"
    assert by["sdb1"]["size_bytes"] == 512108093440
    assert by["sdb1"]["free_bytes"] == 4096 * 250
    assert by["sdb1"]["used_bytes"] == 4096 * 1000 - 4096 * 300
    assert by["sdd1"]["read_only"] is True
    assert by["nvme0n1p4"]["mount_point"] is None
    assert by["nvme0n1p4"]["free_bytes"] is None  # unmounted: unknown, never zero
    assert "loop0" not in by


def test_statvfs_failure_reports_unknown_not_zero():
    from tinyagentos.storage import inventory

    def boom(mp):
        raise OSError("stale handle")

    out = inventory.collect(
        run_lsblk=lambda argv: json.dumps(LSBLK),
        read_mountinfo=lambda: MOUNTINFO,
        statvfs=boom,
    )
    sdb1 = next(a for a in out if a["name"] == "sdb1")
    assert sdb1["free_bytes"] is None and sdb1["used_bytes"] is None
    assert "stale handle" in sdb1["usage_error"]
