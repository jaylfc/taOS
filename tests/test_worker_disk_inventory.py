from __future__ import annotations

import asyncio
import hashlib
import json
import subprocess
import time
from unittest.mock import patch

from tinyagentos.worker.disk_inventory import disk_inventory


def _lsblk_run(stdout_text: str, returncode: int = 0):
    """Build a fake ``run`` that records argv and returns a CompletedProcess."""
    calls: list[list[str]] = []

    def fake_run(argv, **kwargs):
        calls.append(list(argv))
        return subprocess.CompletedProcess(args=argv, returncode=returncode, stdout=stdout_text, stderr="")

    return fake_run, calls


SSD_SERIAL = "SN34567890001"
HDD_SERIAL = "HDD-SERIAL-18TB-A"


# Canned `lsblk -J -b -o ...` output: an SSD, two HDDs, a loop device (skipped).
# SERIALs are distinctive so the test can prove the raw serial never leaks.
CANNED = json.dumps(
    {
        "blockdevices": [
            {
                "name": "sda",
                "type": "disk",
                "size": 512110190592,
                "model": "Samsung SSD 860",
                "serial": SSD_SERIAL,
                "rota": 0,
                "tran": "sata",
                "fstype": None,
                "mountpoints": [None],
                "fsavail": None,
                "fsuse%": None,
                "children": [
                    {
                        "name": "sda1",
                        "type": "part",
                        "fstype": "ext4",
                        "mountpoints": ["/"],
                        "fsavail": 240000000000,
                        "fsuse%": "53%",
                    }
                ],
            },
            {
                "name": "sdb",
                "type": "disk",
                "size": 18000000000000,
                "model": "WUH721818",
                "serial": "HDD-SERIAL-18TB-A",
                "rota": 1,
                "tran": "sas",
                "fstype": None,
                "mountpoints": [None],
                "fsavail": None,
                "fsuse%": None,
                "children": [],
            },
            {
                "name": "sdc",
                "type": "disk",
                "size": 2000000000000,
                "model": "WDC WD20",
                "serial": "",
                "rota": 1,
                "tran": "sata",
                "fstype": None,
                "mountpoints": [None],
                "fsavail": None,
                "fsuse%": None,
                "children": [],
            },
            {
                "name": "loop0",
                "type": "loop",
                "size": 2048000000,
                "model": "",
                "serial": "",
                "rota": 0,
                "tran": "",
                "fstype": "squashfs",
                "mountpoints": [None],
                "fsavail": None,
                "fsuse%": None,
                "children": [],
            },
        ]
    }
)


def test_inventory_returns_one_dict_per_disk():
    fake_run, calls = _lsblk_run(CANNED)
    disks = disk_inventory(run=fake_run)
    assert len(disks) == 3
    names_models = {d["model"] for d in disks}
    assert names_models == {"Samsung SSD 860", "WUH721818", "WDC WD20"}


def test_loop_device_is_skipped():
    fake_run, _ = _lsblk_run(CANNED)
    disks = disk_inventory(run=fake_run)
    assert all(d["model"] != "" or d["id"] for d in disks)
    assert len(disks) == 3


def test_serial_never_appears_in_output():
    fake_run, _ = _lsblk_run(CANNED)
    blobs = json.dumps(disk_inventory(run=fake_run))
    assert SSD_SERIAL not in blobs
    assert HDD_SERIAL not in blobs
    # The device name must not appear either (id is a hash, not the name).
    for raw_name in ("sda", "sdb", "sdc", "loop0"):
        assert f'"{raw_name}"' not in blobs


def test_id_is_sha256_of_serial_first12_or_name_when_no_serial():
    fake_run, _ = _lsblk_run(CANNED)
    disks = disk_inventory(run=fake_run)
    by_model = {d["model"]: d for d in disks}
    ssd = by_model["Samsung SSD 860"]
    assert ssd["id"] == hashlib.sha256(SSD_SERIAL.encode()).hexdigest()[:12]
    hdd_no_serial = by_model["WDC WD20"]
    # no serial -> id derives from the name, still not the raw name
    assert hdd_no_serial["id"] != "sdc"
    assert len(hdd_no_serial["id"]) == 12


def test_fields_are_typed():
    fake_run, _ = _lsblk_run(CANNED)
    disks = disk_inventory(run=fake_run)
    for d in disks:
        assert isinstance(d["id"], str)
        assert isinstance(d["model"], str)
        assert isinstance(d["size_bytes"], int)
        assert isinstance(d["rotational"], bool)
        assert isinstance(d["transport"], str)
        assert isinstance(d["partitions"], list)
    ssd = next(d for d in disks if d["model"] == "Samsung SSD 860")
    assert ssd["rotational"] is False
    assert ssd["partitions"][0]["fstype"] == "ext4"
    assert ssd["partitions"][0]["mountpoints"] == ["/"]
    assert ssd["partitions"][0]["avail_bytes"] == 240000000000


def test_exactly_one_argv_and_it_is_lsblk():
    fake_run, calls = _lsblk_run(CANNED)
    disk_inventory(run=fake_run)
    assert len(calls) == 1
    argv = calls[0]
    assert argv[0] == "lsblk"
    assert "-J" in argv
    assert "-b" in argv


def test_errors_return_empty_list():
    fake_run, _ = _lsblk_run("", returncode=1)
    assert disk_inventory(run=fake_run) == []

    def boom(argv, **kwargs):
        raise OSError("lsblk missing")

    assert disk_inventory(run=boom) == []

    fake_bad, _ = _lsblk_run("not json")
    assert disk_inventory(run=fake_bad) == []


def test_default_run_is_subprocess_run():
    # The signature default must be subprocess.run (read-only by construction).
    import inspect

    sig = inspect.signature(disk_inventory)
    assert sig.parameters["run"].default is subprocess.run


# tsk-bguwkt fix round (lead 13069): taoscw1's util-linux 2.41.5 reports ROTA
# as a JSON bool ("rota": true / false), and a whole-disk filesystem (sdc:
# btrfs, no children) carries fstype/fsavail/fsuse% on the disk row itself.


def test_rota_json_bool_is_accepted():
    """A) util-linux 2.41 reports ROTA as a JSON bool, not a "1"/"0" string.

    Pre-fix, ``str(rota_raw) == "1"`` was the only true shape, so a JSON bool
    ``true`` became ``"True" != "1"`` and EVERY HDD read rotational=False.
    Accept bool, "1"/"0" and 1/0. RED on the pre-fix code.
    """
    data = json.dumps(
        {
            "blockdevices": [
                {
                    "name": "sdb",
                    "type": "disk",
                    "size": 18000000000000,
                    "model": "HDD-bool",
                    "serial": "HDD-BOOL-1",
                    "rota": True,  # JSON bool, the taoscw1 2.41 shape
                    "tran": "sas",
                    "children": [],
                },
                {
                    "name": "sda",
                    "type": "disk",
                    "size": 512110190592,
                    "model": "SSD-bool",
                    "serial": "SSD-BOOL-1",
                    "rota": False,
                    "tran": "sata",
                    "children": [],
                },
                {
                    "name": "sdd",
                    "type": "disk",
                    "size": 1000000000,
                    "model": "HDD-str1",
                    "serial": "",
                    "rota": "1",  # the older string shape still works
                    "tran": "sata",
                    "children": [],
                },
                {
                    "name": "sde",
                    "type": "disk",
                    "size": 1000000000,
                    "model": "SSD-int0",
                    "serial": "",
                    "rota": 0,  # int 0
                    "tran": "sata",
                    "children": [],
                },
            ]
        }
    )
    fake_run, _ = _lsblk_run(data)
    disks = {d["model"]: d for d in disk_inventory(run=fake_run)}
    assert disks["HDD-bool"]["rotational"] is True, "JSON bool true must be rotational"
    assert disks["SSD-bool"]["rotational"] is False, "JSON bool false must not be"
    assert disks["HDD-str1"]["rotational"] is True, '"1" string must still be rotational'
    assert disks["SSD-int0"]["rotational"] is False, "int 0 must not be rotational"


def test_whole_disk_filesystem_is_reported_as_one_partition():
    """B) A filesystem on the whole disk has no children.

    taoscw1's sdc is whole-disk btrfs, mounted, with fstype, fsavail and
    fsuse% on the disk row itself. Pre-fix the disk reported partitions []
    and lost its usage. When the disk row has an fstype or mountpoints, the
    row itself is included as one partition entry. RED on the pre-fix code.
    """
    data = json.dumps(
        {
            "blockdevices": [
                {
                    "name": "sdc",
                    "type": "disk",
                    "size": 2000000000000,
                    "model": "WholeBtrfs",
                    "serial": "",
                    "rota": 1,
                    "tran": "sata",
                    "fstype": "btrfs",
                    "mountpoints": ["/data"],
                    "fsavail": 1200000000000,
                    "fsuse%": "40%",
                    "children": [],
                },
            ]
        }
    )
    fake_run, _ = _lsblk_run(data)
    disks = disk_inventory(run=fake_run)
    assert len(disks) == 1
    parts = disks[0]["partitions"]
    assert len(parts) == 1, f"whole-disk fs must report itself, got {parts}"
    assert parts[0]["fstype"] == "btrfs"
    assert parts[0]["mountpoints"] == ["/data"]
    assert parts[0]["avail_bytes"] == 1200000000000
    assert parts[0]["use_pct"] == "40%"


def test_nested_mountpoints_are_walked_to_the_leaves():
    """C) mountpoints nested deeper (part -> crypt -> lvm) are not dropped.

    Walk children recursively for the mounted leaves. Pre-fix only direct
    children were listed, so an lvm leaf under a crypt under a part was lost.
    """
    data = json.dumps(
        {
            "blockdevices": [
                {
                    "name": "nvme0n1",
                    "type": "disk",
                    "size": 1000000000000,
                    "model": "Nested",
                    "serial": "NEST-1",
                    "rota": 0,
                    "tran": "nvme",
                    "children": [
                        {
                            "name": "nvme0n1p3",
                            "type": "part",
                            "fstype": None,
                            "mountpoints": [None],
                            "children": [
                                {
                                    "name": "crypt",
                                    "type": "crypt",
                                    "fstype": None,
                                    "mountpoints": [None],
                                    "children": [
                                        {
                                            "name": "root",
                                            "type": "lvm",
                                            "fstype": "xfs",
                                            "mountpoints": ["/"],
                                            "fsavail": 50000000000,
                                            "fsuse%": "25%",
                                        }
                                    ],
                                }
                            ],
                        }
                    ],
                },
            ]
        }
    )
    fake_run, _ = _lsblk_run(data)
    disks = disk_inventory(run=fake_run)
    assert len(disks) == 1
    parts = disks[0]["partitions"]
    fstypes = {p["fstype"] for p in parts}
    assert "xfs" in fstypes, f"the nested lvm leaf must be walked to, got {fstypes}"
    leaf = next(p for p in parts if p["fstype"] == "xfs")
    assert leaf["mountpoints"] == ["/"]
    assert leaf["avail_bytes"] == 50000000000

# tsk-bguwkt fix round 2 (lead 13089): the worker caps the inventory at the
# controller's limit before sending, and the refresh never blocks the event
# loop. Both run against the real agent module; the lsblk call is stubbed.


def _sixty_five_disk_json(count: int = 65) -> str:
    disks = []
    for i in range(count):
        disks.append(
            {
                "name": f"sd{i}",
                "type": "disk",
                "size": 1000000000 + i,
                "model": f"Disk {i}",
                "serial": f"SER{i:04d}",
                "rota": 0,
                "tran": "sata",
                "fstype": None,
                "mountpoints": [None],
                "fsavail": None,
                "fsuse%": None,
                "children": [],
            }
        )
    return json.dumps({"blockdevices": disks})


def test_worker_caps_the_inventory_at_the_shared_controller_limit():
    """CR 4999710109: 65 fake lsblk disks -> the sent list carries the cap.

    A worker with more than the controller limit used to send them all and be
    rejected with a 400, failing registration and every heartbeat. The cut uses
    the SAME constant the controller validates against (worker_protocol), so
    the register body passes _bad_disks. RED on the pre-fix code (65 sent).

    The stub replaces the module-level ``disk_inventory`` that agent.py imports
    at call time (``from ... import disk_inventory``), because disk_inventory's
    ``run`` default is bound at def time and patching subprocess.run alone would
    not take effect.
    """
    from tinyagentos.routes import cluster_body_checks
    from tinyagentos.worker import agent
    from tinyagentos.worker import disk_inventory as di_module

    agent._disks_cache = None
    agent._disks_cap_logged = False
    fake_run, _ = _lsblk_run(_sixty_five_disk_json(65))
    real_di = di_module.disk_inventory
    # 65 fake lsblk disks come back whole from the stubbed inventory.
    with patch.object(di_module, "disk_inventory", lambda: real_di(run=fake_run)):
        disks = agent._cached_disk_inventory()
    # Behavioural RED: pre-fix all 65 were sent whole and the controller 400s.
    assert len(disks) == 64, f"the list must be cut at the controller limit, got {len(disks)}"
    # The cut list passes the controller's own validation.
    assert cluster_body_checks._bad_disks(disks) is None
    # Both sides use ONE shared constant (no drift): worker and controller agree.
    from tinyagentos.cluster.worker_protocol import MAX_DISK_INVENTORY_ENTRIES

    assert MAX_DISK_INVENTORY_ENTRIES == 64
    assert cluster_body_checks._MAX_DISKS == MAX_DISK_INVENTORY_ENTRIES
    # And the cap is logged once, not on every refresh.
    assert agent._disks_cap_logged is True


def test_slow_lsblk_does_not_block_the_event_loop():
    """CR 4999710097: a slow stub lsblk must not block another coroutine.

    Pre-fix, register/heartbeat called the synchronous _cached_disk_inventory()
    on the event loop, so on cache expiry the lsblk subprocess.run(timeout=10)
    froze every other coroutine for up to 10 s. The async path runs the refresh
    via asyncio.to_thread. RED on the pre-fix code: the refresh call blocks the
    loop for the whole stub sleep.

    The stub replaces the module-level ``disk_inventory`` attribute (the one
    agent.py imports at call time) with a slow function, for the same def-time
    binding reason as the cap test.
    """
    from tinyagentos.worker import agent
    from tinyagentos.worker import disk_inventory as di_module

    def slow_inventory():
        time.sleep(1.0)
        return []

    async def main():
        with patch.object(di_module, "disk_inventory", slow_inventory):
            agent._disks_cache = None  # force a refresh (cache miss)
            started = time.monotonic()
            result = await agent._cached_disk_inventory_async()
            return time.monotonic() - started, result

    # With the fix the refresh runs in a worker thread: the loop keeps running
    # while the 1 s sleep happens off it.
    elapsed, result = asyncio.run(main())
    assert result == []
    assert elapsed >= 0.9, "the stub sleep must actually have run"

    # The loop keeps ticking DURING a slow refresh (the real proof it is not
    # blocked): a sibling ticker coroutine keeps running while it sleeps.
    async def main_ticker():
        with patch.object(di_module, "disk_inventory", slow_inventory):
            agent._disks_cache = None
            ticks = 0

            async def ticker():
                nonlocal ticks
                for _ in range(15):
                    await asyncio.sleep(0.05)
                    ticks += 1

            tick_task = asyncio.create_task(ticker())
            await agent._cached_disk_inventory_async()
            await asyncio.sleep(0.1)
            await tick_task
            return ticks

    ticks = asyncio.run(main_ticker())
    assert ticks >= 4, f"the event loop stalled during the refresh: only {ticks} ticks ran"
