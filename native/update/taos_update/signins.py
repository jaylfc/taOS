# SPDX-License-Identifier: AGPL-3.0-or-later
"""Which starts count as a failed sign-in (tsk-xnavhn point 3): reading greetd's own log lines and the
judgement on them. EVERY START COUNTS unless the system log of that start PROVES nobody tried: a greetd
session stayed open >= 10 minutes in one piece, no line is about the trial's person, the log is readable and
holds greetd lines, and fewer than SEEN_LIMIT starts in all. In doubt it counts.

Moved out of session.py unchanged (tsk-xnavhn PR3 review point 15): session.py had grown past what one
reader should carry, and the judgement belongs with its own limits.
"""
import json
import re
import subprocess

from .config import Config, UpdateError

MIN_SESSION_US = 10 * 60 * 1_000_000     # 10 minutes, microseconds (journal monotonic timestamps are us)
SEEN_LIMIT = 10                          # at the 10th start the old files come back in any case
JOURNAL_TIMEOUT = 10                    # seconds journalctl gets
JOURNAL_CAP = 5 * 1024 * 1024           # 5 MB cap on the journalctl output
GREETD_EXE = "/usr/sbin/greetd"         # the trusted field that says greetd wrote a line


def read_journal(cfg: Config, boot_id: str, since_cursor: str | None = None) -> list:
    """The real journalctl read: the lines of one boot, greetd's own plus the session scopes its children write
    in (the session-CLOSED lines live there, not in greetd.service). 10 s, 5 MB cap. Any failure raises; the
    caller counts the start when this raises (in doubt it counts)."""
    cmd = ["journalctl", "--no-pager", "-o", "json", "_BOOT_ID=" + boot_id.replace("-", ""),
           "_SYSTEMD_UNIT=greetd.service", "--OUTPUT-FULL"]
    if since_cursor:
        cmd.insert(1, "--cursor=" + since_cursor)
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=JOURNAL_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise UpdateError(f"journalctl failed: {exc}") from exc
    if done.returncode != 0:
        raise UpdateError(f"journalctl exited {done.returncode}")
    if len(done.stdout.encode()) > JOURNAL_CAP:
        raise UpdateError("journal output over the cap")
    out = []
    for line in done.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except (json.JSONDecodeError, ValueError):
            raise UpdateError("journal line is not JSON")
    return out


def read_boot_id(cfg: Config) -> str | None:
    """The boot id of the start now running, or None when unreadable (point 3)."""
    try:
        return (cfg.proc_dir / "sys/kernel/random/boot_id").read_text().strip() or None
    except OSError:
        return None


def is_greetd_line(rec: dict) -> bool:
    """Trusted fields only: _COMM=greetd or _EXE=/usr/sbin/greetd. Never the MESSAGE text, which anyone can
    write (tsk-xnavhn point 3: a line that says greetd but has _UID=1000 is ignored)."""
    return rec.get("_COMM") == "greetd" or rec.get("_EXE") == GREETD_EXE


def person_uids(rec: dict) -> set:
    """The uid(s) a greetd line is about, from the trusted fields and the message. greetd runs as root so
    _UID is 0 on every line and does NOT identify the person; the person comes from _AUDIT_LOGINUID and the
    "uid=N" / "user=NAME" in the message."""
    uids = set()
    audit = rec.get("_AUDIT_LOGINUID", "")
    if audit and audit != "0":
        uids.add(int(audit))
    msg = rec.get("MESSAGE", "")
    for m in re.finditer(r"uid=(\d+)", msg):
        uids.add(int(m.group(1)))
    return uids


def session_lengths(recs: list) -> list:
    """Length of each greetd-opened session in this boot, in microseconds, by __MONOTONIC_TIMESTAMP of opened
    to closed (or to the last line of that boot when it never closed). Never the wall clock."""
    opens = []   # (mono, uid_set)
    closes = []  # (mono, uid_set)
    last_mono = 0
    for rec in recs:
        if not is_greetd_line(rec):
            continue
        mono = int(rec.get("__MONOTONIC_TIMESTAMP", "0"))
        last_mono = max(last_mono, mono)
        msg = rec.get("MESSAGE", "")
        uids = person_uids(rec)
        if "session opened for user" in msg:
            opens.append((mono, uids))
        elif "session closed for user" in msg:
            closes.append((mono, uids))
    lengths = []
    for open_mono, uids in opens:
        # find the earliest close at or after open_mono
        close_mono = last_mono
        for c_mono, _ in closes:
            if c_mono >= open_mono:
                close_mono = c_mono
                break
        lengths.append((close_mono - open_mono, uids))
    return lengths


def start_counts(cfg: Config, state: dict, journal, boot_id: str, name_of) -> bool:
    """Whether the start that just ended counts as a failed sign-in. True (counts) unless the log PROVES
    nobody tried: see MIN_SESSION_US / SEEN_LIMIT. In doubt it counts. `name_of` resolves the trial's uid to
    its name (session._uid_to_name, kept there so a test can patch it); unknown = None = counts."""
    uid = state.get("uid")
    if uid is None:
        return True   # nobody to give it to: every start counts, as today
    # condition 4: at the 10th start the old files come back in any case
    if state.get("seen", 0) >= SEEN_LIMIT:
        return True
    # read the log of the start that just ended
    try:
        recs = journal(cfg, boot_id, state.get("after"))
        # condition 1: the log holds greetd lines (trusted fields only)
        greetd_recs = [r for r in recs if isinstance(r, dict) and is_greetd_line(r)]
    except Exception:
        return True   # missing, error, timeout, cut off, not JSON: counts
    if not greetd_recs:
        return True
    # condition 2: no greetd line is about the trial's person
    person_name = name_of(uid)
    for rec in greetd_recs:
        uids = person_uids(rec)
        if uid in uids:
            return True
        if person_name and person_name in rec.get("MESSAGE", ""):
            return True
    # condition 3: one greetd-opened session stayed open >= 10 minutes in one piece
    lengths = session_lengths(greetd_recs)
    if not any(length >= MIN_SESSION_US for length, _ in lengths):
        return True
    return False   # all four conditions hold: this start does NOT count