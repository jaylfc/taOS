# SPDX-License-Identifier: AGPL-3.0-or-later
"""Where things are. The shipped program builds Config() with no arguments: nothing a caller passes, and no
environment variable, changes the origin, the root or the tools. Tests build their own Config."""
from dataclasses import dataclass
from pathlib import Path

DOWNLOADS = "https://github.com/jaylfc/taOS/releases/download"
ROLLING = f"{DOWNLOADS}/native-latest"
VERSIONED = ("shell", "apps", "qt")   # /opt/taos/<name>, switched together
PACKAGE = "taos-desktop-session"      # the one part that is dpkg's


class UpdateError(Exception):
    """A plain sentence for the person. Nothing was left half done when it is raised by a public call."""


@dataclass
class Config:
    root: Path = Path("/")
    base_url: str = ROLLING
    cosign: str = "/usr/bin/cosign"
    trusted_root: Path = Path("/usr/lib/taos/update/trusted_root.json")
    sys_dir: Path = Path("/sys")
    proc_dir: Path = Path("/proc")
    owner: int = 0      # whose files may be shared into a version folder (root)

    @property
    def opt(self) -> Path:
        return self.root / "opt/taos"

    @property
    def state_dir(self) -> Path:
        return self.root / "var/lib/taos-update"

    def release_url(self, release: str, name: str) -> str:
        """A file of one dated release, next to the rolling one."""
        return f"{self.base_url.rsplit('/', 1)[0]}/{release}/{name}"
