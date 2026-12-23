# SPDX-License-Identifier: AGPL-3.0-or-later
"""Can the local pieces carried into the new version still start there? Tried as `nobody`, before any switch."""
import re
import subprocess
import tempfile
from pathlib import Path

from .config import Config, UpdateError

BROKEN = re.compile(r"error while loading shared libraries|symbol lookup error|undefined symbol"
                    r"|version .* not found|cannot open shared object|not found \(required by")
NOBODY = ["setpriv", "--reuid=65534", "--regid=65534", "--clear-groups"]


def prove(cfg: Config, carried: list, as_nobody=NOBODY, seconds=5) -> None:
    for path in carried:
        if path.parent.name != "bin" or path.is_symlink() or path.read_bytes()[:4] != b"\x7fELF":
            continue
        stem = path.name.split(".")[0]
        if stem != path.name and (path.parent / stem).is_file():
            continue      # a saved copy beside a program (taos-bar.before-pairing): kept, never run
        with tempfile.TemporaryDirectory(prefix="taos-prove-") as tmp:
            Path(tmp).chmod(0o777)
            env = {"QT_QPA_PLATFORM": "offscreen", "HOME": tmp, "XDG_RUNTIME_DIR": tmp, "PATH": "/usr/bin:/bin"}
            try:
                done = subprocess.run([*as_nobody, str(path), "--version"], capture_output=True, timeout=seconds,
                                      env=env)
                errors, code = done.stderr, done.returncode
            except subprocess.TimeoutExpired as exc:
                errors, code = exc.stderr or b"", 0   # still running: it started
        if code == 127 or BROKEN.search(errors.decode(errors="replace")):
            raise UpdateError(f"{path.name}, which is only on this computer, cannot run with the new version, "
                              "so nothing was changed.")
