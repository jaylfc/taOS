# SPDX-License-Identifier: AGPL-3.0-or-later
"""Every piece a session profile starts must be one the updater can see running: a piece it cannot see is never
restarted by an update, and one it saw before a restart and not after fails the update for everybody.

Real processes, started and ended by pid here. A script is started through its own first line, with a body that only
waits; a compiled piece is a small program in its place."""
import os
import re
import subprocess
from pathlib import Path

import pieces
import pytest

from taos_update import components, restart

PROFILES = sorted((pieces.NATIVE / "kwin/profiles").glob("*/shell.env"))
LISTED = [pytest.param(p, n, id=f"{p.parent.name}-{n}") for p in PROFILES for n in pieces.listed(p)]


def built_by_cmake(name: str) -> bool:
    wanted = re.compile(rf"add_executable\(\s*{re.escape(name)}\b")
    return any(wanted.search(f.read_text()) for f in (pieces.NATIVE / "shell").rglob("CMakeLists.txt"))


def test_there_are_profiles_with_pieces():
    assert {p.parent.name for p in PROFILES} >= {"desktop", "mobile"} and len(LISTED) > 10


@pytest.mark.parametrize("profile, name", LISTED)
def test_the_updater_sees_the_piece(cfg, tmp_path, profile, name):
    cfg.proc_dir = Path("/proc")
    source = pieces.script_pieces().get(name)
    if source:
        program = pieces.script(cfg.opt / "kwin/bin" / name, pieces.waiting(source))
    else:
        assert built_by_cmake(name), f"{name} is neither a script of the session nor a program of native/shell"
        program = pieces.compiled(pieces.IDLE_C, cfg.opt / "shell/bin" / name)
    uid = os.getuid()
    state = cfg.root / f"run/user/{uid}/taos-shell"
    state.mkdir(parents=True)
    process = subprocess.Popen([str(program), "daemon"], env={"PATH": "/usr/bin:/bin"})
    try:
        (state / f"{name}.pid").write_text(f"{process.pid}\n")
        assert pieces.until(lambda: restart.running(cfg, uid) == {name: process.pid}, 5), \
            f"the updater does not see {name} ({os.readlink(f'/proc/{process.pid}/exe')})"
        assert restart.checkable(cfg, uid) == {name: process.pid}
    finally:
        process.kill()
        process.wait()


@pytest.mark.parametrize("profile", PROFILES, ids=lambda p: p.parent.name)
def test_the_list_of_a_profile_is_known_as_shipped(profile):
    """A list the updater does not know as ours is taken for the person's own: they would never lose a piece a later
    version drops. A fresh install has no record of its list, so SHIPPED is all it has."""
    assert " ".join(pieces.listed(profile)) in components.SHIPPED
