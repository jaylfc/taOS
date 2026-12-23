# SPDX-License-Identifier: AGPL-3.0-or-later
"""The one transaction: files outside the version folders, then `current`, then health. Journalled, so a power
cut or a failed start goes back. Install and "Go back" are both this."""
import os
import shutil
import time
from pathlib import Path

from . import files, layout, session, status
from .config import Config, UpdateError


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


def desired_from(cfg: Config, tree: Path) -> dict:
    """{path: source file} for every file under `tree` that differs from what is installed."""
    owned, out = dpkg_owned(cfg), {}
    for folder, _, names in os.walk(tree):
        for name in names:
            source = Path(folder, name)
            rel = str(source.relative_to(tree))
            target = cfg.root / rel
            if f"/{rel}" in owned or source.is_symlink():
                continue
            if target.is_file() and target.read_bytes() == source.read_bytes() \
                    and target.stat().st_mode & 0o777 == source.stat().st_mode & 0o777:
                continue
            out[rel] = source
    return out


def _put(cfg: Config, rel: str, source: Path | None) -> None:
    target = cfg.root / rel
    if source is None:
        target.unlink(missing_ok=True)   # only ever a file this update added
    else:
        files.write_atomic(target, source.read_bytes(), source.stat().st_mode & 0o777)


def switch(cfg: Config, target: str, desired: dict, installed_after: dict, result: str, hooks,
           session_step=None) -> None:
    """Raises UpdateError after going back when the new pieces do not start."""
    txn = f"{time.time_ns()}"
    undo = cfg.state_dir / "undo" / txn
    saved = {}
    for rel in desired:
        old = cfg.root / rel
        saved[rel] = old.is_file()
        if saved[rel]:
            (undo / "files" / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(old, undo / "files" / rel)
    if session_step:
        session_step.save(undo)
    files.write_json(undo / "outside.json", saved)   # what "Go back" puts back
    os.sync()
    before = status.read_installed(cfg)
    installed_after = dict(installed_after)
    if installed_after.get("previous"):
        installed_after["previous"] = {**installed_after["previous"], "undo": txn}
    journal = {"stage": "switching", "txn": txn, "from": layout.current_id(cfg), "to": target, "outside": saved,
               "from_version": status.short(before.get("current")), "result": result, "who": hooks.who,
               "installed": installed_after, "session": bool(session_step)}
    files.write_json(journal_path(cfg), journal)
    at("journal")
    ok, why = False, "the update stopped"
    try:
        if session_step:
            session_step.apply(undo)
            at("session")
        for number, (rel, source) in enumerate(desired.items()):
            _put(cfg, rel, source)
            if number == 0:
                at("first-file")
        at("files")
        layout.point_current(cfg, target)
        at("current")
        status.progress(cfg, "working", "restart", 90)
        ok, why = hooks.health(cfg)
        at("health")
    except OSError as exc:
        why = f"writing failed ({exc.strerror})"
    except UpdateError as exc:
        why = str(exc)
    if not ok:
        rollback(cfg, journal, "went back after failure", hooks)
        hooks.health(cfg)   # start the old pieces again
        raise UpdateError(f"The new version did not work ({why}), so the desktop went back to what you had.")
    journal["stage"] = "commit"
    files.write_json(journal_path(cfg), journal)
    at("commit")
    finish(cfg, journal)
    if session_step and result == "installed":
        session.installed_boot_guard(cfg, txn)


def _record(cfg: Config, journal: dict, result: str) -> None:
    if not any(h.get("txn") == journal["txn"] for h in status.history(cfg)):
        status.add_history(cfg, result, journal["from_version"],
                           status.short(journal["installed"].get("current")), {"txn": journal["txn"], **journal["who"]})


def finish(cfg: Config, journal: dict) -> None:
    status.write_installed(cfg, journal["installed"])
    at("installed")
    _record(cfg, journal, journal["result"])
    journal_path(cfg).unlink()
    files.fsync_dir(cfg.state_dir)


def rollback(cfg: Config, journal: dict, result: str, hooks) -> None:
    undo = cfg.state_dir / "undo" / journal["txn"]
    for rel, existed in journal["outside"].items():
        _put(cfg, rel, undo / "files" / rel if existed else None)
    if journal["session"]:
        hooks.repair()                  # dpkg --configure -a when the package step was cut off
        session.restore_tree(cfg, undo)
    layout.point_current(cfg, journal["from"])
    unadopt_first(cfg)
    _record(cfg, journal, result)
    journal_path(cfg).unlink()
    files.fsync_dir(cfg.state_dir)


def unadopt_first(cfg: Config) -> None:
    """No version has ever been installed here, so the layout itself is part of what did not happen."""
    if layout.current_id(cfg) == layout.ADOPTED and not status.read_installed(cfg).get("current"):
        layout.unadopt(cfg)


def recover(cfg: Config, hooks) -> None:
    """Finish or undo whatever a power cut or a kill left behind. Restarts nothing."""
    journal = files.read_json(journal_path(cfg))
    if journal is None:
        unadopt_first(cfg)              # cut off between adopting the folders and starting the switch
        return
    if journal["stage"] == "commit":
        finish(cfg, journal)
    else:
        rollback(cfg, journal, "recovered after an interruption", hooks)
