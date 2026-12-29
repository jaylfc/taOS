# SPDX-License-Identifier: AGPL-3.0-or-later
"""The trial of an update made with nobody signed in. It is judged at the sign-in itself, not after three starts:
`watch` follows greetd's own log lines and, when a person's session ends without the desktop having said it started,
or the login screen dies, puts the earlier version back at once. At boot, `judge` says the same of the start that
ended. Neither needs anything from the session files beyond the sign-in's own proof file."""
import contextlib
import fcntl
import json
import os
import re
import select
import subprocess

from . import signins, switch, trial
from .config import Config

# the PAM service of a person's sign-in; the login screen's own session is `greetd-greeter`
OPENED = re.compile(r"pam_unix\(greetd:session\): session opened for user ([^\s(]+)\(uid=(\d+)\)")
CLOSED = re.compile(r"pam_unix\(greetd:session\): session closed for user ([^\s(]+)")
GREETER_DIED = "greeter exited without creating a session"
FIRST_PERSON_UID = 1000
TICK = 5   # seconds between looks for the proof file while a person's session is open


def _message(rec) -> str:
    if not isinstance(rec, dict) or not signins.is_greetd_line(rec):
        return ""
    found = rec.get("MESSAGE")
    return found if isinstance(found, str) else ""


def person_opened(rec) -> str | None:
    found = OPENED.match(_message(rec))
    return found.group(1) if found and int(found.group(2)) >= FIRST_PERSON_UID else None


def person_closed(rec) -> str | None:
    found = CLOSED.match(_message(rec))
    return found.group(1) if found else None


def greeter_died(rec) -> bool:
    return GREETER_DIED in _message(rec)


def judge(cfg: Config, journal, boot_id: str, after: str | None) -> str:
    """The start that ended: "failed" (somebody signed in or the login screen died, and nothing was confirmed),
    "quiet" (the login screen stood there and nobody tried) or "unknown" (counts, as any start in doubt)."""
    try:
        recs = [r for r in journal(cfg, boot_id, after) if isinstance(r, dict)]
        if any(person_opened(r) or greeter_died(r) for r in recs):
            return "failed"
        greetd = [r for r in recs if signins.is_greetd_line(r)]
        if not all(isinstance(r.get("MESSAGE"), str) for r in greetd):
            return "unknown"
        lengths = signins.session_lengths(greetd, signins._mono_over(recs))
        return "quiet" if any(length >= signins.MIN_SESSION_US for length, _, _ in lengths) else "unknown"
    except Exception:
        return "unknown"


@contextlib.contextmanager
def _locked(cfg: Config):
    """The updater's own lock, waited for: an update or Go back that is running finishes first."""
    with open(cfg.state_dir / "lock", "w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        yield


def _still_waiting(cfg: Config) -> dict | None:
    """The trial still to be judged. Ending a confirmed one takes the lock: an update arming a new one must not lose
    it. Nothing is locked otherwise, so an update started meanwhile never finds the watch in its way."""
    if trial.confirmed(cfg):
        with _locked(cfg):
            return trial.waiting(cfg)
    return trial.waiting(cfg)


def _fail(cfg: Config) -> None:
    with _locked(cfg):
        state = trial.waiting(cfg)
        # a half done update is put right first, by the next try or the next start
        if state is None or not state.get("signed_out") or switch.journal_path(cfg).exists():
            return
        trial.restore(cfg, state, trial.WENT_BACK)


def watch(cfg: Config, records) -> None:
    """`records`: greetd's lines from the arming on, None now and then while there is nothing to read. Returns when
    the trial is over. A session that was open before the update is never counted: only one seen to open."""
    open_now = set()
    for rec in records:
        state = _still_waiting(cfg)         # None as soon as a sign-in has confirmed, and that is recorded
        if state is None or not state.get("signed_out"):
            return
        if rec is None:
            continue
        if greeter_died(rec):
            return _fail(cfg)
        if name := person_opened(rec):
            open_now.add(name)
        elif (name := person_closed(rec)) in open_now:
            open_now.discard(name)
            if not open_now:
                return _fail(cfg)


def follow_command(state: dict, boot_id: str | None) -> list:
    """journalctl following greetd from the arming on: from its cursor in that start, the whole start afterwards.
    With no cursor in the start of the install, only new lines: an earlier sign-in of that start must not count."""
    armed = state.get("armed") or {}
    if boot_id is not None and armed.get("boot") not in (None, boot_id):
        since = ["-b", "--no-tail"]
    elif armed.get("after"):
        since = ["--after-cursor=" + armed["after"], "--no-tail"]
    else:
        since = ["-b", "--lines=0"]
    return [signins.JOURNAL_BIN, "-f", "-o", "json", *since, "_UID=0", "_COMM=greetd"]


def follow(command: list, tick: float = TICK):
    """Records as they are written. Blocks until there is one; while a session is open the caller needs a look at the
    proof file, so None is given every `tick` seconds from the first sign-in on. Ends when the program ends."""
    proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    pipe, rest, waiting = proc.stdout.fileno(), b"", None
    try:
        while True:
            if not select.select([pipe], [], [], waiting)[0]:
                yield None
                continue
            chunk = os.read(pipe, 65536)
            if not chunk:
                return
            *lines, rest = (rest + chunk).split(b"\n")
            for line in lines:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if person_opened(rec):
                    waiting = tick
                elif person_closed(rec):
                    waiting = None
                yield rec
    finally:
        proc.kill()
        proc.wait()


def run(cfg: Config) -> int:
    """The `watch` verb: nothing to do unless a signed-out update is on trial."""
    state = trial.waiting(cfg)
    if state is None or not state.get("signed_out"):
        return 0
    watch(cfg, follow(follow_command(state, signins.read_boot_id(cfg))))
    after = trial.waiting(cfg)
    return 1 if after and after.get("signed_out") else 0      # the log ended: the unit starts it again
