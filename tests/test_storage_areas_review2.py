"""Storage areas: a serial number but no filesystem UUID must not yield a kernel-name
id, and the partition's own UUID (PARTUUID) is the stable identity to adopt by. Drives
are simulated; nothing here looks at, mounts or writes to a real drive.

No tests are RUN on this host (the review box); they are written to fail first and
are exercised in CI. See work/orduod-plan.md.
"""
from __future__ import annotations

import asyncio
import json

import pytest

# ---------------------------------------------------------------------------
# A serial number but no filesystem UUID must not yield a kernel-name id
# ---------------------------------------------------------------------------

# A disk with a serial but a partition that has neither a UUID nor a PARTUUID.
# The old code built ``serial:<serial>:<sdXn>`` -- a kernel name inside an id that
# is marked stable, so the drive could be adopted and the id changed after a reboot.
_LSBLK_SERIAL_NO_UUID = {"blockdevices": [
    {"name": "sdb", "path": "/dev/sdb", "size": 512110190592, "fstype": None, "label": None,
     "uuid": None, "model": "Example USB SSD", "serial": "USB-SER-3", "tran": "usb",
     "rota": False, "rm": True, "ro": False, "mountpoints": [None], "type": "disk",
     "children": [
         {"name": "sdb1", "path": "/dev/sdb1", "size": 512108093440, "fstype": "ext4",
          "label": None, "uuid": None, "ptuuid": None, "model": None, "serial": None,
          "tran": None, "rota": False, "rm": True, "ro": False,
          "mountpoints": ["/run/media/user/Travel"], "type": "part"},
     ]},
]}

# The same partition WITH a PARTUUID (the stable identity the fix should use).
_LSBLK_SERIAL_WITH_PTUUID = {"blockdevices": [
    {"name": "sdb", "path": "/dev/sdb", "size": 512110190592, "fstype": None, "label": None,
     "uuid": None, "model": "Example USB SSD", "serial": "USB-SER-3", "tran": "usb",
     "rota": False, "rm": True, "ro": False, "mountpoints": [None], "type": "disk",
     "children": [
         {"name": "sdb1", "path": "/dev/sdb1", "size": 512108093440, "fstype": "ext4",
          "label": None, "uuid": None, "ptuuid": "a1b2c3d4-0000-4000-8000-0123456789ab",
          "model": None, "serial": None, "tran": None, "rota": False, "rm": True, "ro": False,
          "mountpoints": ["/run/media/user/Travel"], "type": "part"},
     ]},
]}


def _collect(lsblk: dict):
    from tinyagentos.storage import inventory

    class _Stat:
        f_frsize = 4096
        f_blocks = 1000
        f_bavail = 250
        f_bfree = 300

    return inventory.collect(
        run_lsblk=lambda argv: json.dumps(lsblk),
        read_mountinfo=lambda: "24 1 8:1 / / rw - ext4 /dev/sda1 rw\n"
                               "25 2 8:17 /run/media/user/Travel /run/media/user/Travel rw - ext4 /dev/sdb1 rw\n",
        statvfs=lambda mp: _Stat(),
    )


def test_a_kernel_name_is_never_part_of_a_storage_area_id():
    """No id (stable or not) may contain a kernel device name like sdb1."""
    by = {a["name"]: a for a in _collect(_LSBLK_SERIAL_NO_UUID)}
    area = by["sdb1"]
    # The old id was serial:USB-SER-3:sdb1 -- a kernel name inside a "stable" id.
    assert "sdb1" not in area["id"], f"kernel name leaked into id {area['id']!r}"
    assert area["id"] != "serial:USB-SER-3:sdb1"
    # With no UUID and no PARTUUID there is no stable identity to adopt by.
    assert area["stable_id"] is False, "a kernel-name id must not be marked stable"


def test_a_partuuid_is_used_when_there_is_no_filesystem_uuid():
    """The partition's own UUID (PARTUUID) is the stable id when there is no fs UUID."""
    by = {a["name"]: a for a in _collect(_LSBLK_SERIAL_WITH_PTUUID)}
    area = by["sdb1"]
    assert area["id"] == "a1b2c3d4-0000-4000-8000-0123456789ab"
    assert area["stable_id"] is True
    assert "sdb1" not in area["id"]


def test_a_filesystem_uuid_still_wins_over_partuuid():
    """A real filesystem UUID is still preferred; PARTUUID is the fallback."""
    tree = json.loads(json.dumps(_LSBLK_SERIAL_WITH_PTUUID))
    tree["blockdevices"][0]["children"][0]["uuid"] = "ffff-eeee"
    by = {a["name"]: a for a in _collect(tree)}
    assert by["sdb1"]["id"] == "ffff-eeee"
    assert by["sdb1"]["stable_id"] is True
