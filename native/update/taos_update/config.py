# SPDX-License-Identifier: AGPL-3.0-or-later
"""Where things are. The shipped program builds Config() with no arguments: nothing a caller passes, and no
environment variable, changes the origin, the root or the tools. Tests build their own Config."""
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Origin:
    repository: str
    ref: str
    workflow: str
    trigger: str
    downloads: str
    tag_prefix: str

    @property
    def identity(self) -> str:
        return f"https://github.com/{self.repository}/.github/workflows/{self.workflow}@{self.ref}"

    @property
    def rolling(self) -> str:
        return f"{self.downloads}/{self.tag_prefix}latest"


DESKTOP = Origin(
    repository="jaylfc/taOS",
    ref="refs/heads/native",
    workflow="native.yml",
    trigger="push",
    downloads="https://github.com/jaylfc/taOS/releases/download",
    tag_prefix="native-",
)

VERSIONED = ("shell", "apps", "qt")   # /opt/taos/<name>, switched together
PACKAGE = "taos-desktop-session"      # the one part that is dpkg's


class UpdateError(Exception):
    """A plain sentence for the person. Nothing was left half done when it is raised by a public call."""


@dataclass
class Config:
    root: Path = Path("/")
    base_url: str = ""
    cosign: str = "/usr/bin/cosign"
    trusted_root: Path = Path("/usr/lib/taos/update/trusted_root.json")
    sys_dir: Path = Path("/sys")
    proc_dir: Path = Path("/proc")
    owner: int = 0      # whose files may be shared into a version folder (root)
    origin: Origin = DESKTOP

    def __post_init__(self):
        if not self.base_url:
            self.base_url = self.origin.rolling

    @property
    def opt(self) -> Path:
        return self.root / "opt/taos"

    @property
    def state_dir(self) -> Path:
        return self.root / "var/lib/taos-update"

    def release_url(self, release: str, name: str) -> str:
        """A file of one dated release, next to the rolling one."""
        return f"{self.base_url.rsplit('/', 1)[0]}/{release}/{name}"
