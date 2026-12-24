# SPDX-License-Identifier: AGPL-3.0-or-later
"""Can the local pieces carried into the new version, and the login screen, still start there? Tried as `nobody`,
before any switch."""
import contextlib
import os
import re
import subprocess
import tempfile
from pathlib import Path

from .config import Config, UpdateError

BROKEN = re.compile(r"error while loading shared libraries|symbol lookup error|undefined symbol"
                    r"|version .* not found|cannot open shared object|not found \(required by")
NOBODY = ["setpriv", "--reuid=65534", "--regid=65534", "--clear-groups"]
# what native/install-desktop.sh's greeter_smoke looks for
QML_BROKEN = re.compile(r"is not installed|qml.*error|module .* not|cannot (assign|load)|failed to load"
                        r"|could not (load|find) the Qt platform plugin|ReferenceError|TypeError|plugin .* cannot", re.I)
GREETER_SECONDS = 5
LOG_MOST = 4 << 20


@contextlib.contextmanager
def _folder(prefix: str, as_nobody: list):
    """A home and runtime folder for the program being tried, writable by the user it runs as and nobody else
    (mkdtemp makes it 0700). Root never creates or opens a file in it: a link planted there would be followed."""
    with tempfile.TemporaryDirectory(prefix=prefix) as tmp:
        if as_nobody and os.geteuid() == 0:
            os.chown(tmp, 65534, 65534)
        yield tmp


def prove(cfg: Config, carried: list, as_nobody=NOBODY, seconds=5) -> None:
    for path in carried:
        if path.parent.name != "bin" or path.is_symlink() or path.read_bytes()[:4] != b"\x7fELF":
            continue
        stem = path.name.split(".")[0]
        if stem != path.name and (path.parent / stem).is_file():
            continue      # a saved copy beside a program (taos-bar.before-pairing): kept, never run
        with _folder("taos-prove-", as_nobody) as tmp:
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


def greeter(cfg: Config, qt: Path) -> None:
    """The login screen is not part of a version but loads /opt/taos/qt, so a Qt it cannot run on would leave nobody
    able to sign in. Its built-in demo is run offscreen against the new Qt: it has to stay up and log no Qt error.
    A desktop without the native greeter has nothing to try (greetd starts the package's own login there)."""
    binary = cfg.opt / "greeter/bin/taos-greeter"
    if not os.access(binary, os.X_OK):
        return
    # the log is a file with no name, opened by us and handed over: there is no path anyone could put a link at
    with _folder("taos-greeter-", NOBODY) as tmp, tempfile.TemporaryFile() as log:
        env = {"QT_QPA_PLATFORM": "offscreen", "QT_FORCE_STDERR_LOGGING": "1", "HOME": tmp, "XDG_RUNTIME_DIR": tmp,
               "PATH": "/usr/bin:/bin", "LD_LIBRARY_PATH": str(qt / "lib"),     # before the RUNPATH, which is
               "QT_PLUGIN_PATH": str(qt / "plugins"), "QML_IMPORT_PATH": str(qt / "qml")}   # the running Qt
        stayed = False
        try:
            subprocess.run([*NOBODY, str(binary), "--demo"], stdout=log, stderr=log, env=env,
                           timeout=GREETER_SECONDS)
        except subprocess.TimeoutExpired:
            stayed = True
        log.seek(0)
        if not stayed or QML_BROKEN.search(log.read(LOG_MOST).decode(errors="replace")):
            raise UpdateError("The login screen does not run with the new version, so nothing was changed.")
