# SPDX-License-Identifier: AGPL-3.0-or-later
"""taos-desktop-update: status, check (anyone); install <commit>, back (root, through pkexec); recover (boot).

Nothing here takes a path, a URL or a command, and no environment variable changes where updates come from."""
import json
import os
import subprocess
import sys

from . import apply, caller, check, manifest, prove, repair, restart, session, status, switch, temperature
from .config import Config, UpdateError

VERBS = ("status", "check", "install", "back", "recover")
UNIT = "taos-update-apply"
PROGRAM = "/usr/lib/taos/update/taos-desktop-update"


def _caller_uid() -> int | None:
    value = os.environ.get("PKEXEC_UID", "")
    return int(value) if value.isdigit() else None


def _detach(args: list, uid: int) -> int:
    """pkexec made us a child of the app that asked: run in a system unit of our own, so that closing the app or
    losing the session cannot stop an update half way."""
    with open("/proc/self/cgroup") as fh:
        if f"{UNIT}.service" in fh.read():
            return -1
    done = subprocess.run(["/usr/bin/systemd-run", f"--unit={UNIT}", "--collect", "--quiet",
                           f"--setenv=PKEXEC_UID={uid}", f"--setenv=TAOS_ASKED_BY={os.getppid()}", PROGRAM, *args])
    if done.returncode != 0:
        print("An update is already running.", file=sys.stderr)
    return done.returncode


def hooks(cfg: Config) -> apply.Hooks:
    uid = _caller_uid()
    pid = os.environ.get("TAOS_ASKED_BY", "")
    who = caller.who(uid, int(pid) if pid.isdigit() else os.getppid())
    target = [None]

    def health(c):
        if target[0] is None:
            target[0] = restart.desktop_user(c, uid, caller.seat_owner)
        return restart.restart(c, target[0])

    def session_step(c, m, folder):
        previous = (status.read_installed(c).get("current") or {}).get("components")
        return session.step(c, m, folder, pacer, previous)

    def lost(c, step):
        return session.lost_components(c, step, restart.desktop_user(c, uid, caller.seat_owner))

    pacer = temperature.Pacer(cfg)
    return apply.Hooks(health=health, prove=prove.prove, session=session_step, pace=pacer, who=who, lost=lost,
                       desktop=lambda c: target[0], idle=restart.nobody, multiple=restart.multiple_desktops,
                       repair=lambda: repair.configure(cfg))


def _read_boot_id(cfg: Config) -> str | None:
    """The boot id of the start now running (/proc/sys/kernel/random/boot_id), or None when unreadable."""
    try:
        return (cfg.proc_dir / "sys/kernel/random/boot_id").read_text().strip() or None
    except OSError:
        return None


def main(argv: list | None = None, cfg: Config | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    cfg = cfg or Config()
    verb = args[0] if args else ""
    want = 2 if verb == "install" else 1
    if verb not in VERBS or len(args) != want or (verb == "install" and not manifest.COMMIT.fullmatch(args[1])):
        print(f"usage: taos-desktop-update {'|'.join(VERBS)} (install takes the 40 character commit that "
              "check offered)", file=sys.stderr)
        return 2
    if verb in ("status", "check"):
        print(json.dumps(status.status(cfg) if verb == "status" else check.check(cfg)))
        return 0
    if os.geteuid() != 0:
        print("This needs to run as the system administrator.", file=sys.stderr)
        return 77
    os.umask(0o022)
    if (uid := _caller_uid()) is not None and (code := _detach(args, uid)) >= 0:
        return code
    try:
        if verb == "install":
            apply.install(cfg, args[1], hooks(cfg))
        elif verb == "back":
            print(apply.back(cfg, hooks(cfg)))
        else:
            try:
                apply.recover(cfg, hooks(cfg))
            finally:      # not while a half done update is still to be finished: that writes session files too
                boot_id = _read_boot_id(cfg)
                if not switch.journal_path(cfg).exists() and session.boot_check(cfg, journal=session._read_journal, boot_id=boot_id):
                    status.add_history(cfg, "session package put back: no sign-in since it was installed", None, None)
    except UpdateError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0
