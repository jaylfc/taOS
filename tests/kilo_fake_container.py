"""A fake container filesystem for the Kilo credential tests.

push() copies into a directory standing in for the container root (default
umask modes, like a real push); run() records every argv and really applies
install -d / chmod so the resulting modes can be asserted.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path


class FakeContainer:
    def __init__(self, root: Path):
        self.root = root
        self.argv: list[list[str]] = []
        self.pushed: list[tuple[str, str]] = []
        self.push_rc = 0
        self.push_out = ""
        self.fail_argv0: str | None = None  # make this command exit 1

    def real(self, remote: str) -> Path:
        return self.root / remote.lstrip("/")

    async def push(self, container: str, local: str, remote: str):
        self.pushed.append((local, remote))
        if self.push_rc:
            return self.push_rc, self.push_out
        dest = self.real(remote)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(local, dest)
        os.chmod(dest, 0o644)  # what a plain push leaves behind
        return 0, ""

    async def run(self, container: str, argv: list[str], **kw):
        self.argv.append(list(argv))
        if self.fail_argv0 and argv[0] == self.fail_argv0:
            return 1, "boom"
        if argv[:3] == ["install", "-d", "-m"]:
            self.real(argv[4]).mkdir(parents=True, exist_ok=True)
            os.chmod(self.real(argv[4]), int(argv[3], 8))
        elif argv[0] == "chmod":
            os.chmod(self.real(argv[2]), int(argv[1], 8))
        elif argv[:2] == ["mv", "-f"]:
            os.replace(self.real(argv[2]), self.real(argv[3]))
        elif argv[:2] == ["rm", "-f"]:
            self.real(argv[2]).unlink(missing_ok=True)
        return 0, ""

    def mode(self, remote: str) -> int:
        return self.real(remote).stat().st_mode & 0o777
