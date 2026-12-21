from __future__ import annotations

import hashlib
import json
import subprocess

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