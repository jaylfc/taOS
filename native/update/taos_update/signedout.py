# SPDX-License-Identifier: AGPL-3.0-or-later
"""An install with nobody signed in: what refuses it (before anything is downloaded), and what stands in for the
restart of a desktop that is not running."""
import subprocess

from . import layout, session, trial
from .config import Config, UpdateError

PROGRAM = "/usr/lib/taos/update/taos-desktop-update"
# the login screen's wrapper and the sign-in's script, both the session package's
SCRIPTS = ("usr/lib/taos/desktop-session/greeter-native", session.SIGN_IN)


def refuse(cfg: Config, manifest: dict, hooks, current, out: bool) -> None:
    if not out:
        if hooks.unknown(cfg):
            raise UpdateError("More than one person is signed in and it cannot be told whose desktop to restart, so "
                              "nothing was changed. Sign the others out and try again.")
        return
    if hooks.by_app:
        raise UpdateError("Nobody is signed in, so this account cannot update the computer. Sign in and use Settings, "
                          f"or run: sudo {PROGRAM} install {manifest['commit']}")
    if not current and layout.current_id(cfg) is None:
        raise UpdateError("The first update needs you signed in, to see what your desktop runs. Sign in and run it "
                          "again. Nothing was changed.")
    if not session.will_install(cfg, manifest) and not trial.can_confirm(cfg):
        raise UpdateError("The sign-in files on this computer cannot say whether a sign-in worked, so nothing was "
                          "changed. Sign in and update from Settings.")


def _parses(cfg: Config) -> None:
    for rel in SCRIPTS:
        path = cfg.root / rel
        if not path.is_file() or not path.read_bytes().startswith(b"#!/bin/sh"):
            continue
        if subprocess.run(["/bin/sh", "-n", str(path)], capture_output=True, timeout=30).returncode != 0:
            raise UpdateError(f"{path.name} cannot be read by the shell.")


def health(hooks):
    """(cfg) -> (ok, why) for a switch nobody is signed in to see: the login screen has to run on what is now in
    place. Somebody who signed in meanwhile gets the ordinary restart."""
    def check(cfg: Config):
        if not hooks.out(cfg):
            return hooks.health(cfg)
        try:
            hooks.greeter(cfg, cfg.opt / "qt")
            _parses(cfg)
        except (UpdateError, OSError, subprocess.SubprocessError) as exc:
            return False, str(exc)
        return True, ""
    return check
