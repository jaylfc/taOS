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
import sys
import time

import pytest
import sessiondeb
from conftest import hand_install, release_files, sha
from taos_update import apply, cli, layout, session, status, switch
import taos_update.fetch as fetch
from taos_update.config import PACKAGE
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
    assert not confirm.exists() or stat.S_IMODE(confirm.stat().st_mode) != 0o1777, "no world-writable confirm folder"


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
    # nothing was changed: the pointer and the record are the ones from before the refused install
    assert layout.current_id(cfg) == current, "the refusal left the version pointer where it was"
    assert json.loads((cfg.state_dir / "installed.json").read_text())["current"]["id"] == current, \
        "the refusal left installed.json as it was"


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
    only the last three are kept, plus every txn the boot guard still watches (tsk-xnavhn point 5, refined by the
    lead: the FIRST untried change's folder is the one boot_check restores, so it is kept too)."""
    commits = [(("c" * 40), 10), (("d" * 40), 11), (("e" * 40), 12), (("f" * 40), 13)]
    for commit, build in commits:
        update(cfg, server, commit, build, commit[:7])
    undo = cfg.state_dir / "undo"
    folders = sorted(p.name for p in undo.iterdir() if p.is_dir())
    guard = json.loads((cfg.state_dir / "unconfirmed.json").read_text())
    kept = {*(folders[-3:]), *guard["txns"]}
    assert set(folders) == kept, f"the last three plus every guarded txn are kept, got {folders}, want {sorted(kept)}"


def test_prune_keeps_only_the_first_untried_change_version(cfg, server, desktop):
    """Three updates with no sign-in between: the guard watches all three txns, but boot_check restores only the
    FIRST (the pointer goes back to what it was before THAT). layout.prune keeps the version folder of the first
    txn only; the middle one is nobody's current, previous or guarded folder any more (tsk-xnavhn 15441 item 5)."""
    update(cfg, server, A, 10, "first")
    update(cfg, server, B, 11, "second")
    update(cfg, server, "c" * 40, 12, "third")
    guard = json.loads((cfg.state_dir / "unconfirmed.json").read_text())
    first, second = guard["txns"][0], guard["txns"][1]
    first_from = json.loads((cfg.state_dir / "undo" / first / "current-from").read_text())["id"]
    second_from = json.loads((cfg.state_dir / "undo" / second / "current-from").read_text())["id"]
    versions = {p.name for p in (cfg.opt / "versions").iterdir() if p.is_dir()}
    assert first_from in versions, "the first txn's current-from version folder is kept"
    assert second_from not in versions, "the later txn's current-from version folder is not kept"


# ---- lead probe 1 (msg 15441): three faults, each shown by a failing test
def test_record_follows(cfg, server, desktop):
    update(cfg, server, A, 10, "first")
    update(cfg, server, B, 11, "second")
    boots(cfg, 3)
    inst = status.read_installed(cfg)
    print("LINK", layout.current_id(cfg), "RECORD", json.dumps(inst))
    assert inst["current"] is None or inst["current"]["id"] == layout.current_id(cfg)


def test_outside_follow(cfg, server, desktop):
    f = cfg.root / "usr/share/taos/themes/neural/theme.json"
    before = f.read_bytes() if f.exists() else None
    update(cfg, server, A, 10, "first")
    print("BEFORE", before, "AFTER", f.read_bytes())
    boots(cfg, 3)
    now = f.read_bytes() if f.exists() else None
    print("LINK", layout.current_id(cfg), "NOW", now)
    assert now == before


def test_same_session_package(r1_cfg, server, tmp_path, monkeypatch):
    cfg = r1_cfg
    publish_with_deb(server, tmp_path, A, 10, "first", "taos-bar taos-dock", release_files("first"))
    apply.install(cfg, A, r1_hooks(cfg))
    cur = status.read_installed(cfg)["current"]["id"]
    pretend(cfg, ME, "taos-dock", 12, exe=f"{cfg.opt}/versions/{cur}/shell/bin/taos-dock")
    publish_with_deb(server, tmp_path, B, 11, "second", "taos-bar taos-dock",
                     files_without("second", "taos-dock"))
    monkeypatch.setattr(session, "installed_version", lambda c: "11")
    with pytest.raises(apply.UpdateError, match="taos-dock"):
        apply.install(cfg, B, r1_hooks(cfg))


# ---- lead probe 2 (msg 15444): point 5 prune + point 9 early-cut
def test_the_first_untried_change_keeps_its_undo_folder(cfg, server, desktop):
    for n, c in enumerate("cdef"):
        update(cfg, server, c * 40, 10 + n, c)
    boots(cfg, 3)
    assert kwin(cfg) == "hand edited list"


@pytest.mark.parametrize("step", ["journal", "session", "files", "current", "health", "armed"])
def test_back_after_an_early_cut_really_goes_back(cfg, server, desktop, monkeypatch, step):
    update(cfg, server, A, 10, "first")
    update(cfg, server, B, 11, "second")
    hooks = apply.Hooks(**{**HEALTHY.__dict__, "desktop": lambda c: os.getuid()})
    real = apply.at

    def cut(name):
        if name == step:
            raise Cut()

    monkeypatch.setattr(apply, "at", cut)
    with pytest.raises(Cut):
        apply.back(cfg, hooks)
    monkeypatch.setattr(apply, "at", real)
    message = apply.back(cfg, hooks)
    print("SAID", step, message, "| RUNS", layout.current_id(cfg))
    assert layout.current_id(cfg).startswith("aaaaaaa")


# ---- point 8 (msg 15444): two desktops, back as root over ssh
def test_back_with_two_desktops_switches_and_says_so(cfg, server, desktop, monkeypatch):
    """Two desktops running, `back` as root over ssh: restart.desktop_user() returns None, so today it is
    refused with 'the desktop is not running'. Wanted: switch, restart nothing, start no trial, and say
    'More than one person is signed in, so it starts at the next sign-in.' (tsk-xnavhn point 8)."""
    update(cfg, server, A, 10, "first")
    update(cfg, server, B, 11, "second")
    # two pretend desktops: one owned by ME, one by another uid
    other = os.getuid() + 1
    pretend(cfg, ME, "taos-bar", 100)
    pretend(cfg, other, "taos-bar", 200, exe=f"{cfg.opt}/versions/{layout.current_id(cfg)}/shell/bin/taos-bar")
    hooks = apply.Hooks(**{**HEALTHY.__dict__, "desktop": lambda c: None,
                           "multiple": lambda c: True})
    message = apply.back(cfg, hooks)
    assert "More than one person is signed in" in message, f"the message must say so, got: {message}"
    assert layout.current_id(cfg).startswith("aaaaaaa"), "the Go back landed on the earlier version"


# ---- points 12+13 (PR3 review): dpkg and apt lock with fcntl record locks; flock is a different kind and the
# two do not see each other. The wait takes the lock the way dpkg does (fcntl.lockf). The test holds it in
# ANOTHER process with lockf, because record locks do not block their own process.
def test_waits_for_a_lock_taken_the_way_dpkg_takes_it(cfg, tmp_path):
    """(from taos/deliveries/test_lead_probe3_xnavhn.py, added unchanged)"""
    lock = cfg.root/"var/lib/dpkg/lock-frontend"; lock.parent.mkdir(parents=True, exist_ok=True); lock.touch()
    p = subprocess.Popen([sys.executable,"-c","import fcntl,sys,time;f=open(sys.argv[1],'w');fcntl.lockf(f,fcntl.LOCK_EX);print('held',flush=True);time.sleep(30)",str(lock)],stdout=subprocess.PIPE,text=True)
    try:
        p.stdout.readline()
        with pytest.raises(session.UpdateError): session._wait_for_lock(cfg, timeout=1)
    finally: p.kill(); p.wait()


def _another_process_takes_the_lock(lock) -> str:
    """Another process takes the lock the way dpkg and apt do (fcntl.lockf, non-blocking): 'free' when it could."""
    done = subprocess.run([sys.executable, "-c",
                           "import fcntl,sys;f=open(sys.argv[1],'w');fcntl.lockf(f,fcntl.LOCK_EX|fcntl.LOCK_NB);"
                           "print('free',flush=True)", str(lock)],
                          capture_output=True, text=True, timeout=10)
    return done.stdout.strip()


def test_the_dpkg_lock_is_waited_for_and_given_up_on(cfg, server, desktop, tmp_path, monkeypatch):
    """Before anything is switched the session step waits for the dpkg lock, taken the way dpkg takes it (another
    process, fcntl.lockf). With it held and a short limit, the update gives up and says so (tsk-xnavhn point 2,
    PR3 review point 12)."""
    lock = cfg.root / "var/lib/dpkg/lock-frontend"
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.touch()
    holder = subprocess.Popen([sys.executable, "-c",
                               "import fcntl,sys,time;f=open(sys.argv[1],'w');fcntl.lockf(f,fcntl.LOCK_EX);"
                               "print('held',flush=True);time.sleep(30)", str(lock)],
                              stdout=subprocess.PIPE, text=True)
    holder.stdout.readline()          # the other process holds the lock now
    try:
        with pytest.raises(apply.UpdateError, match="Waiting for another installation"):
            session.Install(cfg, tmp_path / "nonexistent.deb", None, lock_timeout=1)
    finally:
        holder.kill()
        holder.wait()


def test_the_lock_is_released_at_once_and_not_held_over_our_own_apt(cfg, tmp_path, monkeypatch):
    """Point 13: the wait goes on until the lock is free, then lets go at once and returns. It does NOT hold the
    lock over our own apt, which would wait for us and fail (apt's own DPkg::Lock::Timeout covers the short
    gap). After the wait, and after the session step is built, another process takes the lock right away."""
    lock = cfg.root / "var/lib/dpkg/lock-frontend"
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.touch()
    holder = subprocess.Popen([sys.executable, "-c",
                               "import fcntl,sys,time;f=open(sys.argv[1],'w');fcntl.lockf(f,fcntl.LOCK_EX);"
                               "time.sleep(1.5)", str(lock)])
    time.sleep(0.3)                              # the holder gets there first
    session._wait_for_lock(cfg, timeout=10)     # waits for it, takes the lock and releases it at once
    assert _another_process_takes_the_lock(lock) == "free", "the wait must let the lock go at once"
    # and the session step itself does not hold it over our own apt either
    monkeypatch.setattr(session, "_run", lambda command, what: f"Inst {PACKAGE} [1] (2 local)\n")
    session.Install(cfg, tmp_path / "x.deb", None)
    assert _another_process_takes_the_lock(lock) == "free", "the session step must not hold the dpkg lock"
    holder.wait(timeout=10)


# ---- 15441 item 2: a cut between each of the boot guard's steps repeats at the next boot
@pytest.mark.parametrize("step", ["guard-outside", "guard-pointer", "guard-record"])
def test_a_cut_inside_the_boot_guard_restore_repeats_at_the_next_boot(cfg, server, desktop, monkeypatch, step):
    """The boot guard puts the outside files, the pointer, the record and the session files back, and removes the
    guard last. A cut between any of these steps leaves the guard in place, so the next boot does the rest
    (tsk-xnavhn 15441 item 2)."""
    update(cfg, server, A, 10, "first")
    update(cfg, server, B, 11, "second")
    boots(cfg, 2)          # two starts counted, the third one restores

    def cut(name):
        if name == step:
            raise Cut()

    real = session.at
    monkeypatch.setattr(session, "at", cut)
    with pytest.raises(Cut):
        session.boot_check(cfg)
    monkeypatch.setattr(session, "at", real)
    # the guard is still there: the next boot finishes the restore
    assert (cfg.state_dir / "unconfirmed.json").exists(), "the guard must survive a cut inside the restore"
    assert session.boot_check(cfg) is True, "the next boot finishes the restore"
    assert kwin(cfg) == "hand edited list", "the session files are back"
    assert layout.current_id(cfg) == "adopted", "the pointer is back"
    assert not (cfg.state_dir / "unconfirmed.json").exists(), "the guard is removed once the restore is done"
