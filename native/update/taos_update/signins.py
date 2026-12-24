# SPDX-License-Identifier: AGPL-3.0-or-later
"""Which starts count as a failed sign-in (tsk-xnavhn point 3): reading greetd's own log lines and the
judgement on them. EVERY START COUNTS unless the log of that start PROVES nobody tried: a greetd session
stayed open >= 10 minutes in one piece (a session that never closed ends at the last line of that boot,
point 7), no line is about the trial's person, the log is readable and holds greetd lines, and fewer than
SEEN_LIMIT starts in all. In doubt it counts.

Moved out of session.py (tsk-xnavhn PR3 review point 15) and then reworked per the review: the judgement is
not just the read — any exception while judging counts (point 8), a uid without a name counts (point 9), and
the cap is applied while reading the pipe, not after everything is in memory (point 10).
"""
import json
import re
import subprocess
import threading

from .config import Config, UpdateError

MIN_SESSION_US = 10 * 60 * 1_000_000     # 10 minutes, microseconds (journal monotonic timestamps are us)
SEEN_LIMIT = 10                          # at the 10th start the old files come back in any case
JOURNAL_TIMEOUT = 10                    # seconds journalctl gets
JOURNAL_CAP = 5 * 1024 * 1024           # 5 MB cap on the journalctl output
JOURNAL_BIN = "journalctl"              # the program; tests put a stand-in first in PATH
GREETD_EXE = "/usr/sbin/greetd"         # the trusted field that says greetd wrote a line
OPENED = "session opened for user"
CLOSED = "session closed for user"
NAME_IN = re.compile(r"session (?:opened|closed) for user ([^\s(]+)")


def read_journal(cfg: Config, boot_id: str, since_cursor: str | None = None, directory: str | None = None,
                 command: str = JOURNAL_BIN) -> list:
    """The real journalctl reads, the lines of the boot that just ended. Matches `_BOOT_ID=<id> _UID=0
    _COMM=greetd` with NO unit filter, so the session-closed lines the session scopes write are included
    (point 5); `_UID=0` also rejects a forged line a person wrote with their own uid (point 6). 10 s and the
    5 MB cap are applied while reading the pipe: the program is killed at cap+1 bytes, not after everything is
    in memory (point 10). Any failure raises; the judgement counts the start when this raises."""
    bid = boot_id.replace("-", "")
    match = ["_BOOT_ID=" + bid, "_UID=0", "_COMM=greetd"]
    if directory:
        match.append(f"--directory={directory}")
    cmd = [command, "--no-pager", "-o", "json"]
    if since_cursor:
        cmd.append("--after-cursor=" + since_cursor)      # not --cursor=: that would include the line itself
    recs = _run(cmd + match, JOURNAL_TIMEOUT)
    # the second call (point 7): the last line of that boot, ANY unit, so a session that never closed ends
    # at the boot's last line, not at greetd's last line. Its __MONOTONIC_TIMESTAMP is `last_mono`.
    last_cmd = [command, "--no-pager", "-n", "1", "-o", "json", "_BOOT_ID=" + bid]
    if directory:
        last_cmd.append("--directory=" + directory)
    last = _run_last(last_cmd, JOURNAL_TIMEOUT)
    if last is not None:
        recs.append(last)
    # dedup: the last line may already be in the greetd read
    seen, out = set(), []
    for rec in recs:
        seq = rec.get("__SEQNUM")
        if seq is not None and seq in seen:
            continue
        seen.add(seq)
        out.append(rec)
    return out


def _run(cmd: list, timeout: int) -> list:
    """journalctl as one JSON record per line, read with the cap applied on the pipe. Raises UpdateError on
    any failure: missing program, nonzero exit, timeout, over the cap, a line that is not JSON."""
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except OSError as exc:
        raise UpdateError(f"journalctl failed: {exc}") from exc
    pipe = proc.stdout
    chunks, over = [], []

    def pump():
        """Read up to cap+1 bytes; when the cap is passed, kill the process and flag it (point 10)."""
        if pipe is None:
            return
        try:
            while True:
                chunk = pipe.read(65536)
                if not chunk:
                    break
                chunks.append(chunk)
                if sum(len(c) for c in chunks) > JOURNAL_CAP:
                    over.append(True)
                    proc.kill()
                    break
        except OSError:
            pass

    reader = threading.Thread(target=pump, daemon=True)
    reader.start()
    reader.join(timeout)
    if reader.is_alive():                       # hung: the cap was never reached but the clock ran out
        proc.kill()
        reader.join(1)
        try:
            proc.wait(timeout=1)                # reap, so a hung read leaves no zombie
        except subprocess.TimeoutExpired:
            pass
        raise UpdateError("journalctl timed out")
    if proc.poll() is None:                     # still running when the pump stopped: kill and reap
        proc.kill()
        try:
            proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            pass
    if over:
        raise UpdateError("journal output over the cap")
    if proc.returncode != 0:
        raise UpdateError(f"journalctl exited {proc.returncode}")
    out = []
    for line in b"".join(chunks).splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except (json.JSONDecodeError, ValueError) as exc:
            raise UpdateError("journal line is not JSON") from exc
    return out


def _run_last(cmd: list, timeout: int):
    """The last line of the boot, any unit, as a record (point 7); None when there is none. Any failure
    raises: the judgement then counts the start."""
    recs = _run(cmd, timeout)
    return recs[-1] if recs else None


def read_boot_id(cfg: Config) -> str | None:
    """The boot id of the start now running, or None when unreadable (point 3)."""
    try:
        return (cfg.proc_dir / "sys/kernel/random/boot_id").read_text().strip() or None
    except OSError:
        return None


def journal_cursor(cfg: Config, command: str = JOURNAL_BIN, directory: str | None = None) -> str | None:
    """The journal cursor now, for the guard's `after` (point 4), so the start in which the update was
    installed is judged from here on and the sign-in from before it is not an attempt. None when the journal
    cannot be read: the start then counts (in doubt it counts). The old `--cursor= _MACHINE_ID=this` failed
    with "Failed to seek to cursor" on a real machine (point 2): the last line's own __CURSOR is used.
    `directory` is a test seam (an empty journal dir proves the command is accepted, exit 0)."""
    cmd = [command, "--no-pager", "-n", "1", "-o", "json"]
    if directory:
        cmd.append("--directory=" + directory)
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=JOURNAL_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done.returncode != 0:
        return None
    try:
        return json.loads(done.stdout.splitlines()[0]).get("__CURSOR")
    except (ValueError, IndexError):
        return None


def is_greetd_line(rec: dict) -> bool:
    """greetd's own lines only, by trusted fields: written by uid 0 AND _COMM=greetd (or _EXE=/usr/sbin/
    greetd). Any person can name a process greetd or run /usr/sbin/greetd, and a line written by their own
    uid is not greetd's (point 6); the MESSAGE text is never trusted."""
    if rec.get("_UID") != "0":
        return False
    return rec.get("_COMM") == "greetd" or rec.get("_EXE") == GREETD_EXE


def person_uids(rec: dict) -> set:
    """The uid(s) a greetd line is about, from the trusted fields and the message. greetd runs as root so
    _UID is 0 on every line and does NOT identify the person; the person comes from _AUDIT_LOGINUID and the
    "uid=N" / "user=NAME" in the message."""
    uids = set()
    audit = rec.get("_AUDIT_LOGINUID", "")
    if audit and audit != "0":
        try:
            uids.add(int(audit))
        except ValueError:
            pass
    msg = rec.get("MESSAGE")
    if isinstance(msg, str):
        for m in re.finditer(r"uid=(\d+)", msg):
            uids.add(int(m.group(1)))
    return uids


def person_name_of(rec: dict) -> str | None:
    """The person a greetd open/close line names ("session opened/closed for user NAME"), from trusted
    records only. None when the line names nobody or the name is not text (a typed name is not valid text:
    MESSAGE is then a list of numbers, point 8)."""
    if not is_greetd_line(rec):
        return None
    msg = rec.get("MESSAGE")
    if not isinstance(msg, str):
        return None
    found = NAME_IN.search(msg)
    return found.group(1) if found else None


def _person_uid(rec: dict) -> "int | None":
    """The uid of the person a greetd line is about, from trusted fields and the message (None when the line
    names nobody). _AUDIT_LOGINUID first, then the uid= in the message."""
    audit = rec.get("_AUDIT_LOGINUID", "")
    if audit and audit != "0":
        try:
            return int(audit)
        except ValueError:
            pass
    msg = rec.get("MESSAGE")
    if isinstance(msg, str):
        found = re.search(r"uid=(\d+)", msg)
        if found:
            return int(found.group(1))
    return None


def session_lengths(recs: list, last_mono: "int | None" = None) -> list:
    """Length of each greetd-opened session in this boot, in microseconds, by __MONOTONIC_TIMESTAMP of
    opened to closed (tsk-xnavhn PR3 review point 17): a close is paired with the open of the SAME PERSON
    (the name in the message, the uid when the close names nobody). An open with no close of its own ends at
    the EARLIEST later close of anybody; with no close at all, at the last line of that boot (point 7) — a
    login screen up for hours before a power cut. `last_mono` is the __MONOTONIC_TIMESTAMP of the boot's
    last line, ANY unit. Never the wall clock. Never pick the longer reading: an open pairs with the earliest
    close that can be its own."""
    opens, closes = [], []
    for rec in recs:
        if not is_greetd_line(rec):
            continue
        mono = _mono_of(rec)
        name = person_name_of(rec)
        uid = _person_uid(rec)
        msg = rec.get("MESSAGE")
        if not isinstance(msg, str):
            continue
        if CLOSED in msg:
            closes.append((mono, name, uid))
        elif OPENED in msg:
            opens.append((mono, name, uid))
    closes.sort(key=lambda item: item[0])                 # sort the closes by time (point 7)
    lengths = []
    for open_mono, name, uid in opens:
        pair, end = None, last_mono
        for close_mono, close_name, close_uid in closes:
            if close_mono < open_mono:
                continue
            if name and close_name == name:              # the same person closed
                pair = (close_mono, close_name, close_uid)
                break
            if close_name is None and uid is not None and close_uid == uid:
                pair = (close_mono, close_name, close_uid)
                break
        if pair is None:                                 # no close of its own: the earliest later close of anybody
            for close_mono, close_name, close_uid in closes:
                if close_mono > open_mono:
                    end = close_mono
                    break
        if end is None:
            continue                                     # never closed and the boot's last line unreadable:
                                                         # the judgement counts (in doubt it counts)
        lengths.append((end - open_mono, name, uid))
    return lengths


def _mono_of(rec: dict) -> int:
    try:
        return int(rec.get("__MONOTONIC_TIMESTAMP", "0"))
    except (TypeError, ValueError):
        return 0


def _mono_over(recs: list) -> int:
    """The largest monotonic timestamp over ALL records, any unit (point 7): a boot that never closed ends
    at its last line, not at greetd's last line."""
    return max((_mono_of(rec) for rec in recs), default=0)


def start_counts(cfg: Config, state: dict, journal, boot_id: str, name_of, after: "str | None" = None) -> bool:
    """Whether the start that just ended counts as a failed sign-in. True (counts) unless the log PROVES
    nobody tried: see MIN_SESSION_US / SEEN_LIMIT. In doubt it counts. `name_of` resolves the trial's uid to
    its name (session._uid_to_name, kept there so a test can patch it); unknown = None = counts (point 9).
    `journal` reads the log of `boot_id` from `after` on (point 4: the cursor of the install's own start,
    passed for the first judged start only); any exception while judging — the read or the judgement itself —
    counts (point 8)."""
    uid = state.get("uid")
    if uid is None:
        return True   # nobody to give it to: every start counts, as today
    if state.get("seen", 0) >= SEEN_LIMIT:
        return True   # at the 10th start the old files come back in any case
    try:
        # the WHOLE judgement is inside the try (point 8): MESSAGE is a list of numbers when a typed name
        # is not valid text, and any exception while judging — the read, the name lookup, or the judgement
        # itself — counts
        person_name = name_of(uid)
        if person_name is None:
            return True   # a uid without a name counts (point 9): the lines cannot be checked against it
        recs = journal(cfg, boot_id, after)
        greetd_recs = [r for r in recs if isinstance(r, dict) and is_greetd_line(r)]
        if not greetd_recs:
            return True   # the log holds no greetd lines: nothing proves nobody tried
        for rec in greetd_recs:
            if uid in person_uids(rec):
                return True   # a line of the trial's person: an attempt, counted whatever else is in the log
            if person_name and isinstance(rec.get("MESSAGE"), str) and person_name in rec["MESSAGE"]:
                return True
        last_mono = _mono_over(recs)
        lengths = session_lengths(greetd_recs, last_mono)
        if not any(length >= MIN_SESSION_US for length, _, _ in lengths):
            return True
        return False   # all conditions hold: this start does NOT count
    except Exception:
        return True   # missing, error, timeout, cut off, not JSON, not judgeable: counts