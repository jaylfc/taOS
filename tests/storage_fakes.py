"""A simulated machine for storage tests: fake lsblk and mount table, temp folders.

Nothing here looks at, mounts or writes to a real drive. A "plugged in" drive is
a line in the fake mount table; an unplugged one leaves its mount point behind as
an ordinary empty folder, which is what a real machine does.
"""
from __future__ import annotations

import json
from pathlib import Path

A_ID = "bbbbbbbb-0000-4000-8000-00000000000a"
B_ID = "bbbbbbbb-0000-4000-8000-00000000000b"


class FakeMachine:
    def __init__(self, tmp_path: Path, monkeypatch):
        from tinyagentos.storage import inventory

        self.tmp = tmp_path
        self.mount_a = tmp_path / "mnt" / "a"
        self.mount_b = tmp_path / "mnt" / "b"
        self.mount_a.mkdir(parents=True)
        self.mount_b.mkdir(parents=True)
        self._drives: dict[str, tuple[str, Path]] = {}
        self.plug(A_ID, "sdb1", self.mount_a)
        self.plug(B_ID, "sdc1", self.mount_b)
        monkeypatch.setattr(inventory, "_run_lsblk", lambda argv: self.lsblk())
        monkeypatch.setattr(inventory, "_read_mountinfo", self.mountinfo)
        monkeypatch.setenv("HOME", str(tmp_path / "home"))
        monkeypatch.setenv("TAOS_DATA_DIR", str(tmp_path / "data"))
        monkeypatch.setenv("TAOS_STORAGE_HOMES_FILE", str(tmp_path / "data" / "storage-homes.json"))
        for var in ("TAOS_MODELS_ROOT", "TAOS_ARCHIVE_ROOT"):
            monkeypatch.delenv(var, raising=False)
        from tinyagentos.installers import model_paths

        self.default_models = tmp_path / "default-models"
        monkeypatch.setattr(model_paths, "_default_models_root", lambda: self.default_models)

    def plug(self, area_id: str, dev: str, mount: Path) -> None:
        self._drives[area_id] = (dev, mount)

    def unplug(self, area_id: str) -> None:
        del self._drives[area_id]

    def lsblk(self) -> str:
        parts = [{
            "name": dev, "path": f"/dev/{dev}", "size": 4096000, "fstype": "ext4", "label": dev,
            "uuid": area_id, "model": None, "serial": None, "tran": "usb", "rota": False,
            "rm": True, "ro": False, "mountpoints": [str(mount)], "type": "disk",
        } for area_id, (dev, mount) in self._drives.items()]
        return json.dumps({"blockdevices": parts})

    def mountinfo(self) -> str:
        lines = ["24 1 8:1 / / rw - ext4 /dev/sda1 rw"]
        for n, (dev, mount) in enumerate(self._drives.values()):
            lines.append(f"{40 + n} 24 8:{17 + n} / {mount} rw - ext4 /dev/{dev} rw")
        return "\n".join(lines) + "\n"

    def set_home(self, kind: str, area_id: str, mount: Path, seed: Path | None = None) -> Path:
        """Store a home the way the set-home route does; returns the home folder."""
        from tinyagentos.storage import homes

        home = mount / "taos" / kind
        home.mkdir(parents=True, exist_ok=True)
        homes.set_home(kind, home, area_id=area_id, mount_point=str(mount),
                       seed_roots=[seed] if seed else None)
        return home


def files_under(path: Path) -> list[str]:
    return sorted(str(p.relative_to(path)) for p in path.rglob("*") if not p.is_dir())


def write_archive(root: Path, model_id: str = "example-4b", data: str = "only-copy") -> Path:
    files = root / model_id
    files.mkdir(parents=True)
    (files / "m.gguf").write_text(data)
    (root / f"{model_id}.json").write_text(json.dumps(
        {"model_id": model_id, "backend": "llama-cpp", "family": "example", "requirements": {}}))
    return files
