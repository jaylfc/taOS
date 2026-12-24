# SPDX-License-Identifier: AGPL-3.0-or-later
"""The root verbs: install the offered verified version, go back, recover."""
import contextlib
import fcntl
import os
import shutil
from dataclasses import dataclass, field, replace

from . import check, components, fetch, files, layout, prove, restart, session, status, switch, unpack
from .config import Config, UpdateError
from .switch import at as _at

SPACE_NEEDED = 2 << 30
at = _at


@dataclass
class Hooks:
    """What touches the running system, so the tests can stand in for it."""
    health: object          # (cfg) -> (ok, why): restart the pieces and see that they stay up
    prove: object           # (cfg, [carried files]) raises UpdateError when a local piece cannot start
    session: object         # (cfg, manifest, folder) -> a session step, or None
    pace: object            # (bytes) -> None
    who: dict = field(default_factory=dict)
    repair: object = lambda: None      # finish a cut-off package install
    lost: object = lambda cfg, step: []   # running pieces the new version would not start (first install)
    desktop: object = lambda cfg: None    # the uid whose desktop was restarted: only its sign-in confirms
    greeter: object = prove.greeter       # (cfg, new qt folder) raises UpdateError: the login screen must run on it
    idle: object = lambda cfg, version: False      # no running piece that going back to `version` could try
    multiple: object = lambda cfg: False   # more than one desktop is running: a Go back switches, restarts nothing


@contextlib.contextmanager
def _locked(cfg: Config):
    cfg.state_dir.mkdir(parents=True, exist_ok=True)
    with open(cfg.state_dir / "lock", "w") as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise UpdateError("An update is already running.") from exc
        yield


@contextlib.contextmanager
def _reported(cfg: Config):
    """One run at a time; the interrupted one is put right first; the outcome is written where the page reads it."""
    switch.at = at
    with _locked(cfg):
        try:
            yield
        except UpdateError as exc:
            status.progress(cfg, "failed", message=str(exc))
            raise
        except Exception:
            status.progress(cfg, "failed", message="The update stopped unexpectedly. Nothing is half installed "
                                                   "after the next start or the next try.")
            raise


def recover(cfg: Config, hooks: Hooks) -> None:
    switch.at = at
    with _locked(cfg):
        switch.recover(cfg, hooks)


def install(cfg: Config, commit: str, hooks: Hooks) -> None:
    with _reported(cfg):
        status.progress(cfg, "working", "check", 2)
        switch.recover(cfg, hooks)
        m = check.newest(cfg)                       # verified; these bytes are the only ones used below
        if m["commit"] != commit:
            raise UpdateError("A newer version appeared since you looked. Check again.")
        current = status.read_installed(cfg).get("current")
        if current and m["build"] <= current["build"]:
            raise UpdateError("That version is not newer than the one installed.")
        if shutil.disk_usage(cfg.opt if cfg.opt.exists() else cfg.root).free < SPACE_NEEDED:
            raise UpdateError("There is not enough free disk space (2 GB needed). Nothing was changed.")
        hooks.pace(0) if hooks.pace else None
        downloads = cfg.state_dir / "download"
        shutil.rmtree(downloads, ignore_errors=True)
        downloads.mkdir(mode=0o700)
        try:
            _install(cfg, m, downloads, hooks, current)
        except BaseException:
            switch.recover(cfg, hooks)      # also undoes a first adoption the switch never got to
            raise
        finally:
            shutil.rmtree(downloads, ignore_errors=True)
        status.progress(cfg, "done", percent=100, message="Update installed.")


def _install(cfg, m, downloads, hooks, current):
    status.progress(cfg, "working", "download", 10)
    bundle = downloads / "bundle.tar.zst"
    fetch.large(cfg.release_url(m["release"], m["bundle"]["name"]), bundle, m["bundle"]["sha256"], hooks.pace)
    session_step = hooks.session(cfg, m, downloads) if hooks.session else None
    if not current and (lost := hooks.lost(cfg, session_step)):
        raise UpdateError(f"The new version would no longer start {', '.join(lost)}, which runs on this computer "
                          "now, so nothing was changed.")
    at("downloaded")
    status.progress(cfg, "working", "unpack", 40)
    old_id = layout.current_id(cfg)
    # before adoption the running trees ARE the old version: nothing is moved until the new one is complete
    old = layout.version_dir(cfg, old_id) if old_id else cfg.opt
    name = f"{m['commit'][:7]}-{m['build']}"
    part = layout.version_dir(cfg, f"{name}.part")
    shutil.rmtree(part, ignore_errors=True)
    layout.version_dir(cfg, "").mkdir(parents=True, exist_ok=True)
    shipped = unpack.unpack(bundle, part, old, hooks.pace, cfg.owner)
    at("unpacked")
    carried = layout.carry(cfg, old, part, files.read_json(old / "shipped.json"), hooks.pace)
    files.write_json(part / "shipped.json", shipped)
    status.progress(cfg, "working", "check", 70)
    hooks.prove(cfg, [part / c for c in carried])
    hooks.greeter(cfg, part / "qt")
    # an update that lacks a piece the new list still names would leave it running on a version that cannot restart
    # it (tsk-xnavhn point 7): refuse before anything is switched, so the desktop keeps running what it has. The
    # list in force after the update: the new package's list when there is one, else the one installed now (a
    # session step can be None when the package is unchanged). A piece the person took out of their list is not
    # refused: it is gone from the list, so the update dropped it on purpose.
    listed = components.listed(session_step.new_shell_env()) if isinstance(session_step, session.Install) \
        else (current.get("components") if current and "components" in current else None)
    if listed:
        stranded = restart.stranded(cfg, hooks.desktop(cfg), part, listed)
        if stranded:
            raise UpdateError(f"The new version would no longer start {', '.join(stranded)}, which the list of "
                              f"parts still names and which runs on this computer now, so nothing was changed.")
    os.sync()
    installed = status.read_installed(cfg)
    vid = layout.free_id(cfg, name, {v["id"] for v in (installed.get("current"), installed.get("previous")) if v})
    final = layout.version_dir(cfg, vid)
    shutil.rmtree(final, ignore_errors=True)     # an earlier try that never became current
    os.replace(part, final)
    at("prepared")
    status.progress(cfg, "working", "switch", 80)
    layout.adopt(cfg, at, hooks.pace)
    old_id = layout.current_id(cfg)
    previous = dict(current or {"commit": None, "build": 0}, id=old_id) if old_id else None
    new = {"id": vid, "commit": m["commit"], "build": m["build"], "changes": [c["id"] for c in m["changes"]]}
    # the list this version ships: at the next update a piece the person took out of theirs is not added again
    if isinstance(session_step, session.Install):
        new["components"] = components.listed(session_step.new_shell_env())
    elif current and "components" in current:
        new["components"] = current["components"]
    switch.switch(cfg, vid, switch.desired_from(cfg, final / "files"), {"current": new, "previous": previous},
                  "installed", hooks, session_step)
    layout.prune(cfg, {vid, old_id})


def back(cfg: Config, hooks: Hooks) -> str:
    with _reported(cfg):
        pending = files.read_json(switch.journal_path(cfg))   # what a cut left behind, if anything
        switch.recover(cfg, hooks)
        if pending and pending.get("result") == "went back":
            # A cut inside `back` left a journal. `result == "went back"` is also true when the cut came BEFORE
            # the commit: then recover() rolled back to the version being left, and saying "back on the version
            # you had before" would be the right state with the wrong message (tsk-xnavhn point 9). Report it as
            # done only when the Go back really landed: the journal reached the commit, or it was an `unchecked`
            # one that recover() finished, and the version pointer is on the journal's `to` now.
            landed = (pending.get("stage") == "commit" or pending.get("unchecked")) and \
                layout.current_id(cfg) == pending.get("to")
            if landed:
                message = "Back on the version you had before."
                status.progress(cfg, "done", percent=100, message=message)
                return message
            # otherwise carry on: recover() put the version being left back, so do the Go back for real
        installed = status.read_installed(cfg)
        previous = installed.get("previous")
        if previous and layout.version_dir(cfg, previous["id"]).is_dir():
            target, undo = previous["id"], previous["undo"]
        elif (cfg.state_dir / "installed.json").exists() and not installed.get("current"):
            # a boot restore put the record back: the system is already in the pre-update state, so there is
            # nothing to switch and no trial to end; saying so is the right state with the right message
            message = "Back on the version you had before."
            status.progress(cfg, "done", percent=100, message=message)
            return message
        else:
            raise UpdateError("There is no earlier version to go back to.")
        status.progress(cfg, "working", "switch", 50)
        desired, session_step = switch.earlier(cfg, undo)
        # Go back is what gets a desktop that does not come up: with nobody signed in there is nothing to restart
        # and nothing to check, and refusing would leave the person on the version they are trying to leave
        signed_out = hooks.idle(cfg, layout.version_dir(cfg, target))
        multiple = hooks.multiple(cfg)
        if signed_out or multiple:
            hooks = replace(hooks, health=lambda c: (True, ""))
        switch.switch(cfg, target, desired, {"current": previous, "previous": None}, "went back", hooks,
                      session_step, undoing=undo if session_step else None,
                      unchecked=undo if signed_out or multiple else None)
        message = "Back on the version you had before."
        if signed_out:
            message += " Nobody was signed in, so it starts at the next sign-in."
        elif multiple:
            message += " More than one person is signed in, so it starts at the next sign-in."
        status.progress(cfg, "done", percent=100, message=message)
        return message
