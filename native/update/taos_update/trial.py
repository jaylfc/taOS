# SPDX-License-Identifier: AGPL-3.0-or-later
"""The sign-in trial: after the session files change, a real sign-in has to say the desktop started. Armed by the
switch, judged at boot; what was there before comes back when nobody could sign in."""
import os
import shutil
import stat
from pathlib import Path

from . import files, layout, session, signins, status
from .config import Config

INSTALLED = "Installed. It starts at the next sign-in."
STARTED = "It started at the sign-in."
WENT_BACK = "It did not start at the sign-in, so the desktop went back to what you had."
NO_START = "No sign-in worked since the update, so the desktop went back to what you had."


CONFIRM_BOOTS = 3   # the second boot after it was installed, with nobody signed in since
def _guard(cfg: Config) -> Path:
    return cfg.state_dir / "unconfirmed.json"


def _confirmed(cfg: Config, state: dict) -> bool:
    """A sign-in of the desktop's own user said so: a plain file named by that uid AND owned by it."""
    folder = cfg.state_dir / "confirm"
    users = [state["uid"]] if state.get("uid") is not None else [p.name for p in folder.glob("*") if p.name.isdigit()]
    for user in users:
        try:
            found = os.lstat(folder / str(user))
        except OSError:
            continue
        if stat.S_ISREG(found.st_mode) and found.st_uid == int(user):
            return True
    return False


def can_confirm(cfg: Config) -> bool:
    """Whether the sign-in file now installed can report a sign-in. One from before the updater cannot, and neither
    can one that is missing or cannot be read: a trial of those ends in an undo however well every sign-in goes."""
    try:
        return session.SAYS_SO in (cfg.root / session.SIGN_IN).read_bytes()
    except OSError:
        return False


def drop_trial(cfg: Config) -> None:
    _guard(cfg).unlink(missing_ok=True)


def confirmed(cfg: Config) -> bool:
    state = files.read_json(_guard(cfg))
    return state is not None and _confirmed(cfg, state)


def waiting(cfg: Config) -> dict | None:
    """The trial still to be judged. One that a sign-in has confirmed is ended here."""
    state = files.read_json(_guard(cfg))
    if state is None or not _confirmed(cfg, state):
        return state
    if state.get("signed_out"):      # said before the guard goes: a cut repeats the line, never loses it
        status.add_history(cfg, STARTED, None, None)
        status.progress(cfg, "done", percent=100, message=STARTED)
    _guard(cfg).unlink()             # before its proof is removed: a cut here must not undo a confirmed package
    return None


def installed_boot_guard(cfg: Config, txn: str, uid: int | None = None, current_from: str | None = None,
                         boot: str | None = None, after: str | None = None, signed_out: bool = False) -> None:
    """The session files changed (an update or a Go back) and they apply at the next sign-in, so the restart check
    cannot see them. Watch for one.

    While an earlier change is still untried the copy from before THAT one stays the one to go back to.
    `current_from` is the version pointer to put back with the session files if the trial fails (point 1).
    `boot` is the boot id at arming and `after` the journal cursor, both for point 3 (which starts count as a
    failed sign-in): the start in which the update was installed is judged from the cursor on. A guard whose
    `boot` is null, the boot id could not be read while arming (tsk-xnavhn PR3 review point 16), counts the
    start of the install, as a guard written by the installed version does; the caller says so in the log."""
    state = waiting(cfg)
    confirm = cfg.state_dir / "confirm"
    shutil.rmtree(confirm, ignore_errors=True)
    confirm.mkdir(parents=True)
    if uid is None:            # nobody to give it to (the running desktop is always known to the program)
        confirm.chmod(0o1777)
    else:                      # theirs alone: nobody else can get in first with a file of their name
        confirm.chmod(0o755)
        if os.geteuid() == 0:
            os.chown(confirm, uid, -1)
    txns = (state.get("txns") or [state["txn"]]) if state else []
    # the version pointer to put back with the session files: the one from before this change, so a trial that
    # fails ends on the version the person had, not the one nobody confirmed (tsk-xnavhn point 1)
    from_dir = cfg.state_dir / "undo" / txn / "current-from"
    from_dir.unlink(missing_ok=True)
    if current_from is not None:
        files.write_json(from_dir, {"id": current_from})
    guard = {"txn": state["txn"] if state else txn, "txns": [*txns, txn], "boots": 0, "uid": uid,
             "seen": state.get("seen", 0) if state else 0, "boot": boot}   # boot null when unreadable (point 16)
    if after is not None:
        guard["after"] = after
    if signed_out or (state or {}).get("signed_out"):      # still nobody has had a desktop from this chain
        guard.update(signed_out=True, armed={"boot": boot, "after": after})
    files.write_json(_guard(cfg), guard)


def disarm(cfg: Config, txn: str) -> None:
    """The files are back to what they were before `txn`: if that is what the guard would restore, it is done."""
    if (files.read_json(_guard(cfg)) or {}).get("txn") == txn:
        _guard(cfg).unlink()


def boot_check(cfg: Config, journal=None, boot_id: str | None = None) -> bool:
    """At boot: True when an unconfirmed session package was put back to what was there before."""
    state = waiting(cfg)
    if state is None:
        return False
    # point 3: judge the start that JUST ENDED, the boot id the guard holds (the start in which the update
    # was installed), not the one running now. A guard whose "boot" is null (the boot id could not be read
    # while arming, point 16) or missing (written by the installed version) counts at its first
    # check, which then stores the running id: later starts are judged.
    # boot_check twice in one start (same boot id as in the guard): no second count.
    guard_boot = state.get("boot")
    if boot_id is not None and guard_boot == boot_id:
        return False   # already judged this start: no second count
    elif state.get("signed_out") and journal is not None and boot_id is not None and guard_boot is not None:
        from . import unattended
        verdict = unattended.judge(cfg, journal, guard_boot, state.pop("after", None))
        if verdict == "failed":          # no waiting for more starts: the next try must get a desktop
            return restore(cfg, state, WENT_BACK)
        counts = verdict == "unknown"
    elif guard_boot is None:
        counts = True   # unreadable or old-format guard: this start counts
    elif journal is not None and boot_id is not None:
        # point 4: the cursor belongs to the start of the install only. It is passed for the first judged
        # start and popped from the guard here, so the same write that stores the running id removes it.
        after = state.pop("after", None)
        counts = signins.start_counts(cfg, state, journal, guard_boot, session._uid_to_name, after)
    else:
        counts = True   # no journal hook or no boot id: count as today
    state["seen"] = state.get("seen", 0) + 1
    if counts:
        state["boots"] += 1
    elif not state.get("said_not_counted"):
        # point 11: the FIRST time a start is not counted, once per trial (the flag dies with the guard)
        status.add_history(cfg, "a start without anyone trying to sign in was not counted", None, None)
        state["said_not_counted"] = True
    # record the boot id we just judged, so a second boot_check in the same start does not count again
    if boot_id is not None:
        state["boot"] = boot_id
    # write the guard state (boots and seen both updated in one write)
    files.write_json(_guard(cfg), state)
    # check if we should restore: boots >= CONFIRM_BOOTS (3) OR seen >= SEEN_LIMIT (10)
    if state["boots"] < CONFIRM_BOOTS and state["seen"] < signins.SEEN_LIMIT:
        return False
    # the 10th start: put back in any case (a login screen drawn but taking no input must not hold the PC)
    if state["seen"] >= signins.SEEN_LIMIT:
        status.add_history(cfg, "put back after ten starts without a sign-in", None, None)
    return restore(cfg, state, NO_START if state.get("signed_out") else None)


def restore(cfg: Config, state: dict, said: str | None) -> bool:
    """Put back what was there before the first change nobody signed in to. `said` is the history line for a
    signed-out update; None keeps the ordinary one."""
    undo = cfg.state_dir / "undo" / state["txn"]
    if not undo.is_dir():
        # the folder is gone: say so in the history, not success (tsk-xnavhn point 5)
        status.add_history(cfg, "the boot guard could not go back: the undo folder is gone", None, None)
        _guard(cfg).unlink()
        return False
    # the earlier version folder the pointer should go back to: if it is gone, leave pointer, record and outside
    # files alone (tsk-xnavhn 15441 item 2). The session files still go back.
    recorded = files.read_json(undo / "current-from") or {}
    pointer_gone = not (recorded and recorded.get("id") and layout.version_dir(cfg, recorded["id"]).is_dir())
    if not pointer_gone:
        # 1. outside files: every txn in the guard, newest first (tsk-xnavhn 15441 item 2)
        for txn in reversed(state.get("txns", [state["txn"]])):
            saved = cfg.state_dir / "undo" / txn
            if not saved.is_dir():
                continue
            record = files.read_json(saved / "outside.json", {}) or {}
            for rel, existed in record.items():
                source, target = saved / "files" / rel, cfg.root / rel
                if existed and source.exists():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, target, follow_symlinks=False)
                elif not existed and os.path.lexists(target):
                    target.unlink()
        session.at("guard-outside")
        # 2. the version pointer goes back with the session files (tsk-xnavhn point 1)
        layout.point_current(cfg, recorded["id"])
        session.at("guard-pointer")
        # 3. the record: what installed.json held BEFORE the change goes back with the pointer (tsk-xnavhn 15441 item 1)
        before = files.read_json(undo / "installed-before.json")
        if before is not None:
            status.write_installed(cfg, before)
        session.at("guard-record")
        if said is None:
            status.add_history(cfg, "the version went back by itself after an update nobody confirmed", None, None)
    # 4. session files: newest change first, so the oldest copy wins where two changes touched the same file, and a
    # first change without a session package does not leave a later one's in place
    for txn in reversed(state.get("txns") or [state["txn"]]):
        session.restore_tree(cfg, cfg.state_dir / "undo" / txn)
    # what the LATER changes saved is a copy of the package nobody could sign in with: Go back never offers it
    for later in state.get("txns", [])[1:]:
        saved = cfg.state_dir / "undo" / later / "session.json"
        if saved.is_file():
            os.replace(saved, saved.with_name("session.json.untried"))
    # 5. the guard is removed last, so a cut between any step above and here repeats at the next boot
    if said is not None:
        status.add_history(cfg, said, None, None)
        status.progress(cfg, "done", percent=100, message=said)
    _guard(cfg).unlink()
    return True
