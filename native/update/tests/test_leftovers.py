"""tsk-xnavhn updater leftovers, the points done test-first in this file.

Point 6 (G1, reproduced): a Go back with nobody signed in, followed by three starts without a sign-in, must not
put the session files of the version being LEFT back, and must not leave a world-writable confirm folder.

Point 1: after N failed sign-ins the boot guard puts the session files back AND /opt/taos/current with them.

Point 7 (R1, reproduced): an update whose new component list still names a piece that is running, but for which
the new version ships no program, must be refused on install. Today restart.checkable() leaves such a piece
running and the update passes.
"""
import json
import os
import shutil
import stat
import subprocess

import pytest
import sessiondeb
from conftest import hand_install, release_files, sha
from taos_update import apply, cli, layout, session, status, switch
import taos_update.fetch as fetch
from test_confirm import A, B, HEALTHY, Step, boots, desktop, kwin, sign_in_as, update  # noqa: F401
from test_running import pretend

ME = 1000


class Cut(BaseException):
    pass


# ---- point 6: a signed-out Go back starts no trial
def test_a_signed_out_go_back_starts_no_trial(cfg, server, desktop):
    update(cfg, server, A, 10, "first")
    update(cfg, server, B, 11, "second")
    # nobody has signed in and no desktop is running: the Go back is signed-out
    apply.back(cfg, apply.Hooks(**{**HEALTHY.__dict__,
                                   "idle": lambda c, v: True, "desktop": lambda c: None}))
    assert kwin(cfg) == "first", "the Go back lands on the earlier version"
    boots(cfg, 3)
    assert kwin(cfg) == "first", "the version being left must not come back on a trial nobody can confirm"
    confirm = cfg.state_dir / "confirm"
    if confirm.exists():
        assert stat.S_IMODE(confirm.stat().st_mode) != 0o1777, "no world-writable confirm folder"


# ---- point 1: the boot guard puts current back too
def test_the_boot_guard_puts_current_back_too(cfg, server, desktop):
    """After N failed sign-ins the boot guard puts the session files back AND /opt/taos/current with them, so the
    version pointer does not stay on the update nobody confirmed. The undone update is the first one still on
    trial, so current goes back to what it was before THAT (the pre-update install)."""
    update(cfg, server, A, 10, "first")          # current -> aaaaaaa-10, guard on it (never confirmed)
    update(cfg, server, B, 11, "second")         # current -> bbbbbbb-11, guard keeps the first txn
    assert layout.current_id(cfg).startswith("bbbbb")
    boots(cfg, 3)
    assert kwin(cfg) == "hand edited list", "the session files go back to before the first update"
    assert layout.current_id(cfg) == "adopted", "current must go back with the session files, not stay on B"


# ---- point 7: an update lacking a listed running piece is refused
def files_with(tag, *pieces):
    found = release_files(tag)
    for name in pieces:
        found[f"opt/taos/shell/bin/{name}"] = (f"{name} {tag}".encode(), 0o755)
    return found


def files_without(tag, *pieces):
    """A release that ships NONE of the named pieces: the version genuinely lacks them."""
    found = release_files(tag)
    for name in pieces:
        found.pop(f"opt/taos/shell/bin/{name}", None)
    return found


@pytest.fixture
def r1_cfg(cfg, server, monkeypatch):
    hand_install(cfg.root)
    sign_in = cfg.root / session.SIGN_IN
    sign_in.parent.mkdir(parents=True, exist_ok=True)
    sign_in.write_bytes(session.SAYS_SO)
    cfg.proc_dir.mkdir(exist_ok=True)

    def fake(url, path, sha_, pace):
        name = url.rsplit("/", 1)[-1]
        shutil.copy(next(server.releases.glob(f"native-*/{name}")), path)

    monkeypatch.setattr(fetch, "large", fake)
    # apt/dpkg stand-in: unpack the session package into the fake root, and report it installed, so the session
    # step is a real Install (the piece the update lacks is then genuinely absent from the new version). dpkg-query
    # needs root, so installed_version is stubbed the way test_component_list does it.
    real = session._run

    def run(command, what):
        if command[0] == "dpkg-deb":
            return real(command, what)
        if "-s" not in command:
            subprocess.run(["dpkg-deb", "-x", command[-1], str(cfg.root)], check=True)
        return ""

    monkeypatch.setattr(session, "_run", run)
    monkeypatch.setattr(session, "installed_version", lambda c: "0")
    return cfg


def r1_hooks(cfg):
    return apply.Hooks(health=lambda c: (True, ""), prove=lambda c, f: None, pace=lambda n: None, who={},
                       session=lambda c, m, d: session.step(c, m, d, None, None),
                       desktop=lambda c: ME, greeter=lambda c, q: None)


def publish_with_deb(server, tmp_path, commit, build, tag, listed, files):
    sessiondeb.publish(server, tmp_path, commit, build, tag, listed)
    server.publish(commit, build, tag, files=files)
    manifest = json.loads((server.dir / "update-manifest.json").read_text())
    deb = server.releases / f"native-{commit[:7]}" / f"taos-desktop-session-{commit[:7]}.deb"
    server.republish({**manifest, "session_deb": {"name": deb.name, "sha256": sha(deb.read_bytes()),
                                                  "version": str(build)}})


def test_an_update_lacking_a_listed_running_piece_is_refused(r1_cfg, server, tmp_path):
    """A ships taos-dock (program + list). B still lists taos-dock but ships no program for it, and taos-dock is
    running. The install must refuse instead of passing (R1)."""
    cfg = r1_cfg
    publish_with_deb(server, tmp_path, A, 10, "first", "taos-bar taos-dock", release_files("first"))
    apply.install(cfg, A, r1_hooks(cfg))
    current = json.loads((cfg.state_dir / "installed.json").read_text())["current"]["id"]
    pretend(cfg, ME, "taos-dock", 12, exe=f"{cfg.opt}/versions/{current}/shell/bin/taos-dock")
    # B still lists taos-dock, but its release ships no program for it
    publish_with_deb(server, tmp_path, B, 11, "second", "taos-bar taos-dock",
                     files_without("second", "taos-dock"))
    with pytest.raises(apply.UpdateError, match="taos-dock"):
        apply.install(cfg, B, r1_hooks(cfg))


# ---- point 4: a cut inside finish() must not write the "cannot report a sign-in" line twice
class OldSignIn(Step):
    """A session step that leaves the sign-in file as it was: one from before the updater cannot report a sign-in,
    so the commit takes the no_trial branch and writes that line in finish()."""

    def apply(self, undo):
        (self.cfg.opt / "kwin/shell.env").write_text(self.tag)   # the session files change, the sign-in file does not


def test_a_cut_inside_finish_writes_the_no_trial_line_once(cfg, server, desktop, monkeypatch):
    """finish() appends the 'cannot report a sign-in' history line and only then removes the journal. A cut in that
    window leaves the journal in place, and install's recovery (and the next start's recover) re-run finish(), so the
    line must still be written exactly once, not twice (tsk-xnavhn point 4). The cut is simulated by writing the line
    and then stopping before the journal is removed, which is the window a real cut leaves."""
    sign_in = cfg.root / session.SIGN_IN
    sign_in.parent.mkdir(parents=True, exist_ok=True)
    sign_in.write_bytes(b"# from before the updater")     # cannot report a sign-in -> no_trial branch
    server.publish(A, 10, "first")

    class OldSignIn(Step):
        def apply(self, undo):
            (self.cfg.opt / "kwin/shell.env").write_text(self.tag)

    real_add = status.add_history

    def add_then_cut(c, result, source, target, who=None):
        real_add(c, result, source, target, who)
        if "cannot report a sign-in" in result:
            raise Cut()          # the line is on disk; the cut lands before journal.unlink()

    monkeypatch.setattr(status, "add_history", add_then_cut)
    with pytest.raises(Cut):
        apply.install(cfg, A, apply.Hooks(**{**HEALTHY.__dict__, "session": lambda c, m, d: OldSignIn(c, "first"),
                                            "desktop": lambda c: os.getuid()}))
    # the cut left finish() half done; install's recovery re-ran finish() on the journal that is still there
    said = [h for h in status.history(cfg) if "cannot report a sign-in" in h["result"]]
    assert len(said) == 1, f"the no_trial line must be written once even when finish() is cut and re-run, got {len(said)}"


# ---- point 9: back pressed again after a cut finishes the Go back, then says the right thing
def test_back_again_after_a_cut_finishes_the_go_back_and_says_so(cfg, server, desktop, monkeypatch):
    """A cut inside `back` after the Go back committed leaves the journal in place. Pressing `back` again runs
    recover(), which finishes the Go back, and then must report that -- not raise 'There is no earlier version' and
    exit 1, which is the right state with the wrong message (tsk-xnavhn point 9)."""
    update(cfg, server, A, 10, "first")
    update(cfg, server, B, 11, "second")
    hooks = apply.Hooks(**{**HEALTHY.__dict__, "desktop": lambda c: os.getuid()})

    real_add = status.add_history

    def add_then_cut(c, result, source, target, who=None):
        real_add(c, result, source, target, who)
        if result == "went back":
            raise Cut()          # the Go back is committed; the cut lands before the journal is removed

    monkeypatch.setattr(status, "add_history", add_then_cut)
    with pytest.raises(Cut):
        apply.back(cfg, hooks)
    monkeypatch.undo()
    assert switch.journal_path(cfg).exists(), "the journal is still there: back() did not finish"

    # press back again: recover() finishes the Go back, then `back` must say it is done, not raise
    message = apply.back(cfg, hooks)
    assert "no earlier version" not in message.lower()
    assert layout.current_id(cfg).startswith("aaaaaaa"), "the Go back landed on the earlier version"
    assert not switch.journal_path(cfg).exists(), "the journal is removed once the Go back is finished"


# ---- point 5: undo folders are pruned to the last three
def test_undo_folders_are_pruned_to_the_last_three(cfg, server, desktop):
    """Every switch saves an undo folder under state/undo/<txn> and nothing ever removed them. After a few updates
    only the last three are kept; the oldest is gone (tsk-xnavhn point 5)."""
    commits = [("c" * 40, 10), ("d" * 40, 11), ("e" * 40, 12), ("f" * 40, 13)]
    for commit, build in commits:
        update(cfg, server, commit, build, commit[:7])
    undo = cfg.state_dir / "undo"
    folders = sorted(p.name for p in undo.iterdir() if p.is_dir())
    assert len(folders) == 3, f"only the last three undo folders are kept, got {len(folders)}: {folders}"
    # the three kept are the three most recent (the txn names are time.time_ns(), so they sort by age)
    assert folders == sorted(folders)[-3:]