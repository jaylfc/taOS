# SPDX-License-Identifier: AGPL-3.0-or-later
"""Finish a session package step that was cut off: the session package and what it was waiting for, nothing else.

Never `dpkg --configure -a`: somebody else's broken package would then block every update, Go back and boot
recovery. No question is ever asked: a changed config file is kept."""
import subprocess

from .config import PACKAGE, Config, UpdateError

DPKG_FLAGS: list = []      # the tests work on a private dpkg root
DONE = ("installed", "triggers-awaiting", "triggers-pending")
PENDING = ("unpacked", "half-configured", "triggers-awaiting", "triggers-pending")


class PackageBroken(UpdateError):
    """The session package itself cannot be configured. Trying again will not help; a new install replaces it."""


def show(cfg: Config, name: str) -> tuple:
    """(dpkg's state of the package, or "" when it does not know it; the names it depends on)."""
    done = subprocess.run(["dpkg-query", f"--admindir={cfg.root}/var/lib/dpkg", "-W",
                           "-f=${db:Status-Status}\n${Pre-Depends},${Depends}", name],
                          capture_output=True, text=True, timeout=30)
    if done.returncode != 0:
        return "", []
    state, _, depends = done.stdout.partition("\n")
    return state, [word.split()[0].split(":")[0] for part in depends.split(",") for word in part.split("|")
                   if word.strip()]


def configure(cfg: Config) -> None:
    state, depends = show(cfg, PACKAGE)
    if state in ("", "not-installed", "config-files"):
        return
    names, todo = [PACKAGE], list(depends)
    while todo:                      # what came in with the same apt run and was not set up either
        name = todo.pop()
        if name not in names:
            found, more = show(cfg, name)
            if found in PENDING:
                names.append(name)
                todo.extend(more)
    # run even when ours is already set up (dpkg then says so): it also completes dpkg's own interrupted bookkeeping
    done = subprocess.run(["dpkg", f"--root={cfg.root}", *DPKG_FLAGS, "--force-confold", "--force-confdef",
                           "--configure", *names], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                          timeout=600, env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C",
                                            "DEBIAN_FRONTEND": "noninteractive"})
    print(f"dpkg: {done.stdout}{done.stderr}", flush=True)     # in the journal of the unit
    if show(cfg, PACKAGE)[0] in DONE:
        return
    if done.returncode == 1:         # dpkg's "this package failed"; 2 is "could not run at all" (locked, disk)
        raise PackageBroken("The session package could not be set up again. Everything else is as it was; the next "
                            "update installs it anew.")
    raise UpdateError("dpkg could not run, so the session package is not set up yet.")
