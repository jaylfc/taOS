# SPDX-License-Identifier: AGPL-3.0-or-later
"""The one transaction: files outside the version folders, then `current`, then health. Journalled, so a power
cut or a failed start goes back. Install and "Go back" are both this."""
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from . import files, layout, repair, session, status
from .config import Config, UpdateError


def _read_boot_id(cfg: Config) -> str | None:
    """The boot id of the start now running, or None when unreadable (point 3)."""
    try:
        return (cfg.proc_dir / "sys/kernel/random/boot_id").read_text().strip() or None
    except OSError:
        return None


def _journal_cursor(cfg: Config) -> str | None:
    """The journal cursor at arming, so the start in which the update was installed is judged from here on.
    None when the journal cannot be read: the start then counts (in doubt it counts)."""
    try:
        done = subprocess.run(["journalctl", "--no-pager", "-n", "1", "-o", "json", "--cursor=",
                               "_MACHINE_ID=this"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done.returncode != 0:
        return None
    try:
        return json.loads(done.stdout.splitlines()[0]).get("__CURSOR")
    except (ValueError, IndexError):
        return None


def at(step: str) -> None:
    """A named point. The kill tests replace this; it does nothing in the program."""


def journal_path(cfg: Config) -> Path:
    return cfg.state_dir / "journal.json"


def dpkg_owned(cfg: Config) -> set:
    """Every path any package lists. Those are never written here."""
    owned = set()
    for listing in (cfg.root / "var/lib/dpkg/info").glob("*.list"):
        owned.update(listing.read_text(errors="replace").splitlines())
    return owned


def _there(path: Path) -> bool:
    """A file or a link, a link that points nowhere included."""
    return os.path.lexists(path) and (path.is_symlink() or not path.is_dir())


def _same(source: Path, target: Path) -> bool:
    return target.is_file() and target.read_bytes() == source.read_bytes() \
        and target.stat().st_mode & 0o777 == source.stat().st_mode & 0o777


def desired_from(cfg: Config, tree: Path) -> dict:
    """{path: source file} for every file under `tree` that differs from what is installed."""
    owned, out = dpkg_owned(cfg), {}
    for folder, _, names in os.walk(tree):
        for name in names:
            source = Path(folder, name)
            rel = str(source.relative_to(tree))
            target = cfg.root / rel
            if f"/{rel}" in owned or source.is_symlink() or _same(source, target):
                continue
            out[rel] = source
    return out


def _put(cfg: Config, rel: str, source: Path | None) -> None:
    target = cfg.root / rel
    if source is None:
        if _there(target):
            target.unlink()              # only ever a file this update added
    elif source.is_symlink():            # what was a link before is a link again, wherever it points
        if not (target.is_symlink() and os.readlink(target) == os.readlink(source)):
            target.parent.mkdir(parents=True, exist_ok=True)
            files.symlink_atomic(os.readlink(source), target)
    elif target.is_symlink() or not _same(source, target):   # going back needs no room for what never changed
        files.write_atomic(target, source.read_bytes(), source.stat().st_mode & 0o777)


def switch(cfg: Config, target: str, desired: dict, installed_after: dict, result: str, hooks,
           session_step=None, undoing: str | None = None, unchecked: str | None = None) -> None:
    """Raises UpdateError after going back when the new pieces do not start. `undoing` names the change whose saved
    session files this one puts back; `unchecked` the change a Go back with nobody signed in goes back over."""
    txn = f"{time.time_ns()}"
    undo = cfg.state_dir / "undo" / txn
    saved = {}
    for rel in desired:
        old = cfg.root / rel
        saved[rel] = _there(old)
        if saved[rel]:
            (undo / "files" / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(old, undo / "files" / rel, follow_symlinks=False)
    if session_step:
        session_step.save(undo)
    files.write_json(undo / "outside.json", saved)   # what "Go back" puts back
    os.sync()
    before = status.read_installed(cfg)
    # what installed.json held BEFORE this change goes back with the pointer if the trial fails (tsk-xnavhn 15441 item 1)
    files.write_json(undo / "installed-before.json", before)
    installed_after = dict(installed_after)
    if installed_after.get("previous"):
        installed_after["previous"] = {**installed_after["previous"], "undo": txn}
    journal = {"stage": "switching", "txn": txn, "from": layout.current_id(cfg), "to": target, "outside": saved,
               "from_version": status.short(before.get("current")), "result": result, "who": hooks.who,
               "installed": installed_after, "session": bool(session_step), "disarm": undoing,
               "unchecked": unchecked}      # a Go back nobody is signed in to try: a cut finishes it
    files.write_json(journal_path(cfg), journal)
    at("journal")

    def health(c):
        status.progress(cfg, "working", "restart", 90)
        return hooks.health(c)

    _carry_out(cfg, journal, desired, session_step, hooks, health)


def _carry_out(cfg: Config, journal: dict, desired: dict, session_step, hooks, health) -> None:
    """From the written journal to the commit; goes back when a step or the check fails."""
    txn = journal["txn"]
    ok, why = False, "the update stopped"
    try:
        if session_step:
            session_step.apply(cfg.state_dir / "undo" / txn)
            at("session")
        for number, (rel, source) in enumerate(desired.items()):
            _put(cfg, rel, source)
            if number == 0:
                at("first-file")
        at("files")
        layout.point_current(cfg, journal["to"])
        at("current")
        ok, why = health(cfg)
        at("health")
        if ok and session_step:          # an update, and a Go back just the same
            if journal.get("unchecked"):
                # a Go back with nobody signed in: no one is there to confirm a trial, and arming one would put the
                # version being left back at the third start. Start no trial, and end any pending one.
                session.drop_trial(cfg)
            elif session.can_confirm(cfg):
                # armed before the commit: a cut from here on either finishes with it or goes back and ends it
                # point 3: the boot id and journal cursor at arming, so the start in which the update was
                # installed is judged from the cursor on (the sign-in from before the update is not an attempt)
                boot_id = _read_boot_id(cfg)
                session.installed_boot_guard(cfg, txn, hooks.desktop(cfg), current_from=journal.get("from"),
                                             boot=boot_id, after=_journal_cursor(cfg))
                at("armed")
            else:        # said in the journal and done with the commit: a cut before that keeps any earlier trial
                journal["no_trial"] = True
    except OSError as exc:
        ok, why = False, f"writing failed ({exc.strerror})"
    except UpdateError as exc:
        ok, why = False, str(exc)
    if not ok:
        try:
            rollback(cfg, journal, "went back after failure", hooks)
        except UpdateError as exc:
            raise UpdateError(f"The new version did not work ({why}). {exc}") from exc
        finally:
            hooks.health(cfg)   # start the old pieces again
        raise UpdateError(f"The new version did not work ({why}), so the desktop went back to what you had.")
    journal["stage"] = "commit"
    files.write_json(journal_path(cfg), journal)
    at("commit")
    finish(cfg, journal)


def earlier(cfg: Config, txn: str) -> tuple:
    """(files outside the version folders, session step) that put back what the change `txn` replaced."""
    saved = cfg.state_dir / "undo" / txn
    record = files.read_json(saved / "outside.json", {})
    desired = {rel: (saved / "files" / rel if existed else None) for rel, existed in record.items()}
    return desired, session.Restore(cfg, saved) if (saved / "session.json").is_file() else None


def _record(cfg: Config, journal: dict, result: str) -> None:
    if not any(h.get("txn") == journal["txn"] for h in status.history(cfg)):
        status.add_history(cfg, result, journal["from_version"],
                           status.short(journal["installed"].get("current")), {"txn": journal["txn"], **journal["who"]})


def finish(cfg: Config, journal: dict) -> None:
    status.write_installed(cfg, journal["installed"])
    at("installed")
    _record(cfg, journal, journal["result"])
    if journal.get("disarm"):     # part of the commit: going back over the only untried change ends its trial
        session.disarm(cfg, journal["disarm"])
    if journal.get("no_trial"):
        session.drop_trial(cfg)
        # idempotent on the txn like _record: a cut after this line and before the journal is removed re-runs
        # finish() at the next start, and the line must not be written twice (tsk-xnavhn point 4)
        if not any(h.get("txn") == journal["txn"] and "cannot report a sign-in" in h.get("result", "")
                   for h in status.history(cfg)):
            status.add_history(cfg, "the sign-in files now in place cannot report a sign-in, so nothing will be undone "
                               "automatically", None, None, {"txn": journal["txn"]})
    journal_path(cfg).unlink()
    prune_undo(cfg)
    files.fsync_dir(cfg.state_dir)


KEEP_UNDO = 3   # undo folders kept after a committed switch; the oldest beyond these is removed (tsk-xnavhn point 5)


def prune_undo(cfg: Config) -> None:
    """Keep the last KEEP_UNDO undo folders and remove the older ones (tsk-xnavhn point 5). Also keep every txn
    the boot guard still watches, the previous version's undo folder (a Go back reads it), and the journal's own
    txn, so a cut mid-finish still has what it needs."""
    undo = cfg.state_dir / "undo"
    if not undo.is_dir():
        return
    journal = files.read_json(journal_path(cfg))
    guard = files.read_json(cfg.state_dir / "unconfirmed.json") or {}
    installed = status.read_installed(cfg)
    keep = set()
    if journal and journal.get("txn"):
        keep.add(journal["txn"])
    for txn in guard.get("txns") or ([guard["txn"]] if guard.get("txn") else []):
        keep.add(txn)
    if installed.get("previous") and installed["previous"].get("undo"):
        keep.add(installed["previous"]["undo"])
    folders = sorted((p.name for p in undo.iterdir() if p.is_dir()), key=lambda t: int(t) if t.isdigit() else 0)
    for txn in folders[:-KEEP_UNDO] if len(folders) > KEEP_UNDO else []:
        if txn not in keep:
            shutil.rmtree(undo / txn, ignore_errors=True)


def rollback(cfg: Config, journal: dict, result: str, hooks) -> None:
    """Every step is tried, whatever the others did. The journal stays until all of them are done, so the next start
    or the next try does the rest."""
    undo = cfg.state_dir / "undo" / journal["txn"]
    failed, broken = [], []

    def step(what: str, action, *args) -> None:
        try:
            action(*args)
        except repair.PackageBroken as exc:   # trying again cannot help: finish, then say so
            broken.append(str(exc))
        except Exception as exc:        # a full disk, dpkg timing out: none of them may stop the others
            failed.append(f"{what}: {getattr(exc, 'strerror', None) or exc}")

    # first what needs no room and matters most: the running version
    step("the running version", layout.point_current, cfg, journal["from"])
    for rel, existed in journal["outside"].items():
        step(rel, _put, cfg, rel, undo / "files" / rel if existed else None)
    if journal["session"]:
        step("the package install", hooks.repair)   # dpkg --configure -a when the package step was cut off
        before = len(failed)
        step("the session files", session.restore_tree, cfg, undo)
        if len(failed) == before:
            step("the sign-in trial", session.disarm, cfg, journal["txn"])
    step("the folders", unadopt_first, cfg)
    if failed:
        raise UpdateError(f"Going back did not finish ({failed[0][:200]}). It is tried again at the next start or the "
                          "next try.")
    _record(cfg, journal, result)
    journal_path(cfg).unlink()
    files.fsync_dir(cfg.state_dir)
    if broken:
        status.add_history(cfg, broken[0], None, None)
        raise UpdateError(broken[0])


def unadopt_first(cfg: Config) -> None:
    """No version has ever been installed here, so the layout itself is part of what did not happen."""
    if (layout.current_id(cfg) or "").startswith(layout.ADOPTED) and not status.read_installed(cfg).get("current"):
        layout.unadopt(cfg)


def recover(cfg: Config, hooks) -> None:
    """Finish or undo whatever a power cut or a kill left behind. Restarts nothing while it works."""
    journal = files.read_json(journal_path(cfg))
    if journal is None:
        unadopt_first(cfg)              # cut off between adopting the folders and starting the switch
        return
    if journal["stage"] == "commit":
        finish(cfg, journal)
    elif journal.get("unchecked"):
        # nobody signed in was asked for a Go back, so a cut is no reason to return to the version being left
        desired, session_step = earlier(cfg, journal["unchecked"])
        _carry_out(cfg, journal, desired, session_step, hooks, lambda c: (True, ""))
    else:
        rollback(cfg, journal, "recovered after an interruption", hooks)
