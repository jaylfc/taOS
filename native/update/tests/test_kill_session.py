"""A power cut with a session package step in the update: the real step (it saves, installs, merges the list, is
put back), with apt stood in for by a script that unpacks the real package and can die half way through it."""
import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path

import pytest

import sessiondeb
from conftest import hand_install, view
from taos_update import apply, session, status

A = "a" * 40
LIST = "taos-bar taos-overview-desktop"
HEALTHY = apply.Hooks(health=lambda c: (True, ""), prove=lambda c, f: None, session=None, pace=lambda n: None, who={})

APT = """#!/bin/sh
# unpacks the package's sign-in script, can be cut off there, then unpacks the rest
for a in "$@"; do deb=$a; done
dpkg-deb --fsys-tarfile "$deb" | tar -x -C {root} ./opt/taos/kwin/bin/taos-kwin-session
[ -e {cut} ] && {{ rm {cut}; kill -9 $PPID; exit 1; }}
dpkg-deb -x "$deb" {root}
"""

DRIVER = """
import os, signal, sys
sys.path[:0] = [{tests!r}, {pkg!r}]
from pathlib import Path
from taos_update import apply, session
from taos_update.config import Config
cfg = Config(root=Path({root!r}), base_url={url!r}, cosign={cosign!r}, trusted_root=Path({tr!r}),
             sys_dir=Path({root!r}) / "sys", proc_dir=Path({root!r}) / "proc", owner=os.geteuid())
real = session._run
session._run = lambda command, what: "" if "-s" in command else real(command, what)
session.installed_version = lambda c: "0"
seen = []
def at(step):
    seen.append(step)
    if len(seen) == {kill_at}:
        os.kill(os.getpid(), signal.SIGKILL)
apply.at = at
def step(c, m, folder):
    made = session.step(c, m, folder, lambda n: None)
    made.apt = {apt!r}
    return made
hooks = apply.Hooks(health=lambda c: (True, ""), prove=lambda c, f: None, session=step, pace=lambda n: None, who={{}},
                    desktop=lambda c: os.getuid())
{action}
print(len(seen), *seen)
"""


class Rig:
    def __init__(self, cfg, server, tmp_path, verb):
        self.cfg, self.tmp, self.verb = cfg, tmp_path, verb
        sessiondeb.publish(server, tmp_path, A, 10, "new", LIST)
        self.cut = tmp_path / "cut"
        self.apt = tmp_path / "apt"
        self.apt.write_text(APT.format(root=cfg.root, cut=self.cut))
        self.apt.chmod(0o755)

    def drive(self, kill_at=0, action=None):
        action = action or (f"apply.install(cfg, {A!r}, hooks)" if self.verb == "install" else "apply.back(cfg, hooks)")
        here = Path(__file__).parent
        code = DRIVER.format(tests=str(here), pkg=str(here.parent), root=str(self.cfg.root), url=self.cfg.base_url,
                             cosign=self.cfg.cosign, tr=str(self.cfg.trusted_root), apt=str(self.apt),
                             kill_at=kill_at, action=action)
        return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)

    def prepare(self):
        shutil.rmtree(self.cfg.root)
        self.cfg.root.mkdir()
        hand_install(self.cfg.root)
        if self.verb == "back":
            done = self.drive(action=f"apply.install(cfg, {A!r}, hooks)")
            assert done.returncode == 0, done.stderr

    def live(self):
        return {k: v for k, v in view(self.cfg.root).items() if ".bak" not in k and ".prev" not in k}


def versions_views(rig):
    """(the desktop before the install, after it), and the named steps the verb passes."""
    rig.cfg.root.mkdir(exist_ok=True)
    verb, rig.verb = rig.verb, "install"
    rig.prepare()
    old = rig.live()
    done = rig.drive()
    assert done.returncode == 0, done.stderr
    new, rig.verb = rig.live(), verb
    rig.prepare()
    done = rig.drive()
    assert done.returncode == 0, done.stderr
    return old, new, done.stdout.split()[-int(done.stdout.split("\n")[-2].split()[0]):]


def test_the_rig_really_changes_the_session_package(cfg, server, tmp_path):
    old, new, steps = versions_views(Rig(cfg, server, tmp_path, "install"))
    script = "opt/taos/kwin/bin/taos-kwin-session"
    assert script not in old and new[script] == sessiondeb.KWIN.read_bytes()
    assert {"journal", "session", "armed", "commit"} <= set(steps), steps


@pytest.mark.skipif(os.environ.get("TAOS_UPDATE_PROCESS_TESTS") != "1", reason="ends processes: container or CI only")
@pytest.mark.parametrize("verb", ["install", "back"])
def test_killed_anywhere_the_session_package_is_whole_and_on_trial_or_gone(cfg, server, tmp_path, verb):
    rig = Rig(cfg, server, tmp_path, verb)
    old, new, steps = versions_views(rig)
    cuts = list(range(1, len(steps) + 1)) + (["inside apt"] if verb == "install" else [])
    for cut in cuts:
        rig.prepare()
        if cut == "inside apt":
            rig.cut.write_text("")
            killed = rig.drive()
            assert not rig.cut.exists(), "apt was not reached"
            assert (cfg.opt / "kwin/bin/taos-kwin-session").exists(), "not half way"
        else:
            killed = rig.drive(cut)
        name = cut if cut == "inside apt" else steps[cut - 1]
        assert killed.returncode == -signal.SIGKILL, (name, killed.stderr)
        apply.recover(cfg, HEALTHY)
        now = rig.live()
        assert now in (old, new), name
        at_new = now == new
        assert (status.status(cfg)["installed"] == A[:7]) == at_new, name
        guard = (cfg.state_dir / "unconfirmed.json").exists()
        if at_new:
            assert guard, f"{name}: the new package is on no trial"
        elif verb == "install":
            assert not guard, f"{name}: a trial is left for a package that is not there"
        # a trial left after going back only puts the same files back again
        elif guard:
            session.boot_check(cfg), session.boot_check(cfg), session.boot_check(cfg)
            assert rig.live() == old, name
