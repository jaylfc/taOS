# SPDX-License-Identifier: AGPL-3.0-or-later
"""The session package (/opt/taos/kwin) is dpkg's: a new one is installed with apt, never file by file.

Nothing is restarted: its maintainer scripts only move old sway config and reload systemd units, so greetd,
KWin and the login stay as they are and the new files apply at the next sign-in. The whole kwin folder is saved
first, so going back and recovery do not depend on having the old package."""
import fcntl
import os
import shutil
import stat
import subprocess
import time
from pathlib import Path

from . import components, files, layout, repair, signins, status
from .config import PACKAGE, Config, UpdateError

# never remove, never pull in what is only recommended, wait for another apt instead of failing at once
APT_FLAGS = ["-y", "--no-remove", "--no-install-recommends", "-o", "DPkg::Lock::Timeout=120"]
SIGN_IN = "opt/taos/kwin/bin/taos-kwin-session"   # says "a sign-in started the desktop" (the boot guard waits for it)
SAYS_SO = b"TAOS_UPDATE_CONFIRM_DIR"


def _run(command: list, what: str) -> str:
    env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "DEBIAN_FRONTEND": "noninteractive", "LC_ALL": "C"}
    try:
        done = subprocess.run(command, capture_output=True, text=True, env=env, timeout=600)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise UpdateError(f"{what} did not finish.") from exc
    if done.returncode != 0:
        failed = UpdateError(f"{what} failed: {(done.stderr.strip().splitlines() or ['no message'])[-1][:200]}")
        failed.output = done.stdout
        raise failed
    return done.stdout


def installed_version(cfg: Config) -> str | None:
    try:
        done = subprocess.run(["dpkg-query", f"--admindir={cfg.root}/var/lib/dpkg", "-W", "-f=${Version}", PACKAGE],
                              capture_output=True, text=True, timeout=30)
    except OSError:
        return None
    return done.stdout.strip() if done.returncode == 0 and done.stdout.strip() else None


def _packaged(cfg: Config, deb: Path | None) -> set:
    """Every file the installed session package lists, plus every file the new one brings: not all of it is
    under /opt/taos/kwin (the session entry, the greeter wrapper, /etc/taos/greetd)."""
    names = set()
    listing = cfg.root / f"var/lib/dpkg/info/{PACKAGE}.list"
    if listing.is_file():
        names.update(line.lstrip("/") for line in listing.read_text().splitlines())
    if deb and deb.is_file():
        tar = subprocess.run(["dpkg-deb", "--fsys-tarfile", str(deb)], capture_output=True, check=True).stdout
        listed = subprocess.run(["tar", "-t"], input=tar, capture_output=True, check=True).stdout.decode()
        names.update(line.removeprefix("./") for line in listed.splitlines() if not line.endswith("/"))
    for folder, dirs, found in os.walk(cfg.opt / "kwin"):
        for name in found + [d for d in dirs if os.path.islink(os.path.join(folder, d))]:
            names.add(str(Path(folder, name).relative_to(cfg.root)))
    parts = {n for n in names if n not in ("", ".") and ".." not in Path(n).parts}
    return {n for n in parts if not ((cfg.root / n).is_dir() and not (cfg.root / n).is_symlink())}


def save_tree(cfg: Config, undo: Path, deb: Path | None = None, also: set | None = None) -> None:
    record = {}
    for rel in sorted(_packaged(cfg, deb) | (also or set())):
        source, kept = cfg.root / rel, undo / "session" / rel
        record[rel] = os.path.lexists(source)
        if record[rel]:
            kept.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, kept, follow_symlinks=False)
    files.write_json(undo / "session.json", record)


def _stale(cfg: Config) -> Path:
    """There while dpkg's version number is newer than the files: a restore puts files back, not the number."""
    return cfg.state_dir / "session-files-restored"


def restore_tree(cfg: Config, undo: Path) -> None:
    """Every file is tried; raises at the end for the ones that could not be put back."""
    failed = []
    for rel, existed in files.read_json(undo / "session.json", {}).items():
        try:
            _restore(undo / "session" / rel, cfg.root / rel, existed)
        except OSError as exc:
            failed.append(f"{rel}: {exc.strerror}")
    if (undo / "session.json").is_file():
        cfg.state_dir.mkdir(parents=True, exist_ok=True)
        _stale(cfg).touch()
    if failed:
        raise UpdateError(f"Not every file of the session package could be put back ({failed[0][:150]}).")


def _restore(source: Path, target: Path, existed: bool) -> None:
    if not existed:
        if os.path.lexists(target):
            target.unlink()
    elif source.is_symlink():
        target.parent.mkdir(parents=True, exist_ok=True)
        files.symlink_atomic(os.readlink(source), target)
    elif not (target.is_file() and not target.is_symlink() and target.read_bytes() == source.read_bytes()):
        files.write_atomic(target, source.read_bytes(), source.stat().st_mode & 0o777)


CONFIRM_BOOTS = 3   # the second boot after it was installed, with nobody signed in since
LOCK_TIMEOUT = 600  # seconds to wait for the dpkg lock before giving up (tsk-xnavhn point 2)


def at(step: str) -> None:
    """A named point. The kill tests replace this; it does nothing in the program."""


def _wait_for_lock(cfg: Config, timeout: int = LOCK_TIMEOUT, on_wait=None):
    """Wait for the dpkg lock-frontend lock and RELEASE it again at once. Shows 'Waiting for another installation
    to finish' while waiting; gives up after `timeout` seconds with an UpdateError (tsk-xnavhn point 2).

    dpkg and apt lock with fcntl record locks (fcntl.lockf); flock is a different kind and the two do not see
    each other (tsk-xnavhn point 12), so this waits with lockf and lets go immediately: holding the lock over
    our own apt would make apt wait for us and fail (point 13). apt's own DPkg::Lock::Timeout covers the short
    gap until our own apt run takes the lock again."""
    lock_path = cfg.root / "var/lib/dpkg/lock-frontend"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + timeout
    with open(lock_path, "a") as fh:
        while True:
            try:
                fcntl.lockf(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise UpdateError("Waiting for another installation to finish. It did not finish in time, so "
                                      "nothing was changed.")
                if on_wait:
                    on_wait(cfg)
                time.sleep(0.5)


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
        return SAYS_SO in (cfg.root / SIGN_IN).read_bytes()
    except OSError:
        return False


def drop_trial(cfg: Config) -> None:
    _guard(cfg).unlink(missing_ok=True)


def installed_boot_guard(cfg: Config, txn: str, uid: int | None = None, current_from: str | None = None,
                         boot: str | None = None, after: str | None = None) -> None:
    """The session files changed (an update or a Go back) and they apply at the next sign-in, so the restart check
    cannot see them. Watch for one.

    While an earlier change is still untried the copy from before THAT one stays the one to go back to.
    `current_from` is the version pointer to put back with the session files if the trial fails (point 1).
    `boot` is the boot id at arming and `after` the journal cursor, both for point 3 (which starts count as a
    failed sign-in): the start in which the update was installed is judged from the cursor on. A guard whose
    `boot` is null, the boot id could not be read while arming (tsk-xnavhn PR3 review point 16), counts the
    start of the install, as a guard written by the installed version does; the caller says so in the log."""
    state = files.read_json(_guard(cfg))
    if state is not None and _confirmed(cfg, state):
        _guard(cfg).unlink()      # before its proof is removed: a cut here must not undo a confirmed package
        state = None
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
    files.write_json(_guard(cfg), guard)


def disarm(cfg: Config, txn: str) -> None:
    """The files are back to what they were before `txn`: if that is what the guard would restore, it is done."""
    if (files.read_json(_guard(cfg)) or {}).get("txn") == txn:
        _guard(cfg).unlink()


def _uid_to_name(uid: int) -> str | None:
    """Resolve a uid to its name; unknown = None (which counts). Stays here, not in signins.py: the judgement
    is handed this, so the point-3 probe test can patch it (tsk-xnavhn PR3 review point 15 moves only the
    reader and the judgement, not this)."""
    import pwd
    try:
        return pwd.getpwuid(uid).pw_name
    except KeyError:
        return None


def boot_check(cfg: Config, journal=None, boot_id: str | None = None) -> bool:
    """At boot: True when an unconfirmed session package was put back to what was there before."""
    state = files.read_json(_guard(cfg))
    if state is None:
        return False
    if _confirmed(cfg, state):
        _guard(cfg).unlink()
        return False
    # point 3: judge the start that JUST ENDED, the boot id the guard holds (the start in which the update
    # was installed), not the one running now. A guard whose "boot" is null (the boot id could not be read
    # while arming, point 16) or missing (written by the installed version) counts at its first
    # check, which then stores the running id: later starts are judged.
    # boot_check twice in one start (same boot id as in the guard): no second count.
    guard_boot = state.get("boot")
    if boot_id is not None and guard_boot == boot_id:
        return False   # already judged this start: no second count
    elif guard_boot is None:
        counts = True   # unreadable or old-format guard: this start counts
    elif journal is not None and boot_id is not None:
        # point 4: the cursor belongs to the start of the install only. It is passed for the first judged
        # start and popped from the guard here, so the same write that stores the running id removes it.
        after = state.pop("after", None)
        counts = signins.start_counts(cfg, state, journal, guard_boot, _uid_to_name, after)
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
        at("guard-outside")
        # 2. the version pointer goes back with the session files (tsk-xnavhn point 1)
        layout.point_current(cfg, recorded["id"])
        at("guard-pointer")
        # 3. the record: what installed.json held BEFORE the change goes back with the pointer (tsk-xnavhn 15441 item 1)
        before = files.read_json(undo / "installed-before.json")
        if before is not None:
            status.write_installed(cfg, before)
        at("guard-record")
        status.add_history(cfg, "the version went back by itself after an update nobody confirmed", None, None)
    # 4. session files
    restore_tree(cfg, undo)
    # what the LATER changes saved is a copy of the package nobody could sign in with: Go back never offers it
    for later in state.get("txns", [])[1:]:
        saved = cfg.state_dir / "undo" / later / "session.json"
        if saved.is_file():
            os.replace(saved, saved.with_name("session.json.untried"))
    # 5. the guard is removed last, so a cut between any step above and here repeats at the next boot
    _guard(cfg).unlink()
    return True


def _member(deb: Path, path: str) -> bytes | None:
    """One file out of a package, read without installing anything."""
    tar = subprocess.run(["dpkg-deb", "--fsys-tarfile", str(deb)], capture_output=True, check=True).stdout
    out = subprocess.run(["tar", "-xO", f"./{path}"], input=tar, capture_output=True)
    return out.stdout if out.returncode == 0 else None


class Restore:
    """"Go back": put the kwin folder as it was before the update being undone."""

    def __init__(self, cfg: Config, source: Path):
        self.cfg, self.source = cfg, source

    def save(self, undo: Path) -> None:
        save_tree(self.cfg, undo, also=set(files.read_json(self.source / "session.json", {})))

    def apply(self, undo: Path) -> None:
        restore_tree(self.cfg, self.source)


class Install:
    def __init__(self, cfg: Config, deb: Path, previous_components: list | None, apt="apt-get",
                 lock_timeout: int = LOCK_TIMEOUT):
        self.cfg, self.deb, self.previous, self.apt = cfg, deb, previous_components, apt
        self.lock_timeout = lock_timeout
        # wait for the dpkg lock before anything is switched (tsk-xnavhn point 2): the progress line says so.
        # The wait lets the lock go again at once (point 13): holding it would make our own apt wait and fail.
        _wait_for_lock(cfg, lock_timeout,
                       on_wait=lambda c: status.progress(c, "working", "switch", 75,
                                                         "Waiting for another installation to finish"))
        plan = _run([apt, "-s", "install", *APT_FLAGS, str(deb)], "Checking the session package")
        print(f"apt plans:\n{plan}", flush=True)      # in the journal of the update's own unit
        for line in plan.splitlines():
            words = line.split()
            upgrade = words[:1] == ["Inst"] and len(words) > 2 and words[2].startswith("[")
            if words[:1] == ["Remv"] or (upgrade and words[1] != PACKAGE):
                raise UpdateError(f"The session package would change {words[1]}, so nothing was installed.")

    def new_shell_env(self) -> str:
        """The component list the package brings, read from the package before anything is installed."""
        data = _member(self.deb, "opt/taos/kwin/shell.env")
        if data is None or not components.listed(data.decode(errors="replace")):
            raise UpdateError("The new version's list of desktop parts cannot be read, so nothing was changed.")
        return data.decode()

    def save(self, undo: Path) -> None:
        save_tree(self.cfg, undo, self.deb, {"opt/taos/kwin/shell.env.shipped"})

    def _was_set_up(self, output: str) -> bool:
        """apt also fails when some OTHER package on the machine will not configure. Ours counts as installed only
        when this very run set it up and dpkg says so."""
        version = _run(["dpkg-deb", "-f", str(self.deb), "Version"], "Reading the session package").strip()
        return f"Setting up {PACKAGE} ({version})" in output and repair.show(self.cfg, PACKAGE)[0] == "installed"

    def _set_up_again(self) -> None:
        """apt cannot reinstall over a half set up copy of the same version ("No file name for"): dpkg can."""
        if repair.show(self.cfg, PACKAGE)[0] not in ("half-configured", "half-installed", "unpacked"):
            return
        version = _run(["dpkg-deb", "-f", str(self.deb), "Version"], "Reading the session package").strip()
        if installed_version(self.cfg) == version:
            _run(["dpkg", f"--root={self.cfg.root}", *repair.DPKG_FLAGS, "--force-confold", "--force-confdef",
                  "-i", str(self.deb)], "Installing the session package")

    def apply(self, undo: Path) -> None:
        self._set_up_again()
        try:
            _run([self.apt, "install", *APT_FLAGS, "--reinstall", "-o", "Dpkg::Options::=--force-confold",
                  "-o", "Dpkg::Options::=--force-confdef", str(self.deb)], "Installing the session package")
        except UpdateError as exc:
            if not self._was_set_up(getattr(exc, "output", "")):
                raise
            print(f"apt failed over something else, the session package is set up: {exc}", flush=True)
        shell_env = self.cfg.opt / "kwin/shell.env"
        kept = undo / "session/opt/taos/kwin/shell.env"
        if shell_env.is_file():
            new = shell_env.read_text()
            off_file = self.cfg.root / "etc/taos/components-off"
            off = set(off_file.read_text().split()) if off_file.is_file() else set()
            merged = components.merge(kept.read_text() if kept.is_file() else None, new, self.previous, off)
            files.write_atomic(shell_env.with_name("shell.env.shipped"), new.encode())
            files.write_atomic(shell_env, merged.encode())
        _stale(self.cfg).unlink(missing_ok=True)


# added by taos-shell-session itself when installed, whatever the list says
AUTOMATIC = {"taos-session", "taos-plugins", "taos-setup", "taos-polkit-agent"}


def lost_components(cfg: Config, step_, uid: int | None) -> list:
    """Pieces supervised on this desktop now that the new version's list would not start."""
    if uid is None:
        raise UpdateError("The running desktop cannot be found, so nothing was changed. Sign in and try again.")
    state = cfg.root / f"run/user/{uid}/taos-shell"
    now = {p.name.removeprefix("supervisor-").removesuffix(".pid") for p in state.glob("supervisor-*.pid")}
    env = cfg.opt / "kwin/shell.env"
    old = env.read_text() if env.is_file() else None
    new = step_.new_shell_env() if isinstance(step_, Install) else old
    if new is None:
        return []
    off_file = cfg.root / "etc/taos/components-off"
    off = set(off_file.read_text().split()) if off_file.is_file() else set()
    after = set(components.listed(components.merge(old, new, None, off)))
    return sorted(now - after - AUTOMATIC - off)


def step(cfg: Config, manifest: dict, downloads: Path, pace, previous_components=None):
    """The session step this update needs, or None. The package is downloaded and checked before anything changes."""
    from . import fetch
    deb = manifest.get("session_deb")
    have = installed_version(cfg) if deb else None
    if have is None or (have == deb["version"] and not _stale(cfg).exists()):
        return None
    path = downloads / "session.deb"
    fetch.large(cfg.release_url(manifest["release"], deb["name"]), path, deb["sha256"], pace)
    fields = _run(["dpkg-deb", "-f", str(path), "Package", "Version"], "Reading the session package")
    if f"Package: {PACKAGE}\n" not in fields or f"Version: {deb['version']}\n" not in fields:
        raise UpdateError("The session package is not the one the update names.")
    if SAYS_SO not in (_member(path, SIGN_IN) or b""):
        raise UpdateError("The new version cannot confirm that a sign-in worked, so it would be undone again. Nothing "
                          "was changed.")
    return Install(cfg, path, previous_components)
