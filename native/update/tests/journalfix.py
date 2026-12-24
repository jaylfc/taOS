"""Helpers for the point-3 (failed-sign-in counting) tests: build synthetic journal records
from the REAL lines recorded on a Debian 13 machine (tests/fixtures/greetd-events.json)."""
import copy
import json
import os
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures" / "greetd-events.json"


def _load():
    return json.loads(FIXTURES.read_text())


def record(event: str, *, boot_id: str = "boot1", mono: int = 0, realtime: int = 0, seq: int = 1,
           uid: str = "0", comm: str = "greetd", exe: str = "/usr/sbin/greetd",
           unit: "str | None" = None, message: "str | None" = None, **extra):
    """One journal record shaped like `journalctl -o json` output, built from a recorded event.
    `event` keys into the fixture file; message/unit can override the recorded values."""
    fx = _load()[event]
    rec = {
        "MESSAGE": message if message is not None else fx["MESSAGE"],
        "_BOOT_ID": boot_id,
        "__MONOTONIC_TIMESTAMP": str(mono),
        "__REALTIME_TIMESTAMP": str(realtime),
        "__SEQNUM": str(seq),
        "_UID": uid,
        "_COMM": comm,
        "_EXE": exe,
        "_SYSTEMD_UNIT": unit if unit is not None else fx["_SYSTEMD_UNIT"],
        "_SYSTEMD_CGROUP": "/system.slice/greetd.service" if (unit or fx["_SYSTEMD_UNIT"]) == "greetd.service"
                        else "/user.slice/user-1000.slice/session-52.scope",
        "_AUDIT_LOGINUID": fx.get("_AUDIT_LOGINUID", ""),
        "_AUDIT_SESSION": fx.get("_AUDIT_SESSION", ""),
        "_MACHINE_ID": "machine1",
        "_HOSTNAME": "taos-test",
        "PRIORITY": "6",
        "_TRANSPORT": "syslog",
        "SYSLOG_IDENTIFIER": "greetd",
    }
    rec.update(extra)
    return rec


def forgery(message: str = "pam_unix(greetd:session): session opened for user evil(uid=0) by evil(uid=0)",
            *, boot_id: str = "boot1", mono: int = 0, **extra):
    """A line that SAYS greetd but was written by someone else: _UID=1000, _COMM=bash. The reader must
    ignore it (trusted fields only)."""
    return record("greeter_session_opened", boot_id=boot_id, mono=mono, message=message,
                  uid="1000", comm="bash", exe="/usr/bin/bash", **{k: v for k, v in extra.items() if k not in ("uid", "comm", "exe")})


class FakeJournal:
    """Stands in for the journalctl read. Returns the records given, or raises/fails as told."""

    def __init__(self, records=None, *, missing=False, exit_code=0, hang=False, truncated=False,
                 not_json=False, huge=False):
        self.records = records or []
        self.missing = missing
        self.exit_code = exit_code
        self.hang = hang
        self.truncated = truncated
        self.not_json = not_json
        self.huge = huge

    def __call__(self, cfg, boot_id, since_cursor=None):
        if self.missing:
            raise FileNotFoundError("journalctl not found")
        if self.hang:
            raise TimeoutError("journalctl timed out")
        if self.exit_code != 0:
            raise RuntimeError(f"journalctl exited {self.exit_code}")
        if self.not_json:
            return [object()]          # not JSON-parseable
        if self.huge:
            return self.records * 100000   # over the 5 MB cap
        recs = list(self.records)
        if self.truncated and recs:
            recs = recs[:-1]            # cut off mid-stream
        return recs


# ---- the stand-in journalctl PROGRAM (tsk-xnavhn PR3 review, "Tests that must exist"): a small program in
# a temporary PATH that records its arguments and behaves as the mode says. The broken cases run through the
# real reader and this program, not through exceptions thrown by a hook.
STANDIN_BODY = """#!/bin/sh
printf '%s\\n' "$*" >> "$STANDIN_ARGS"
case "$STANDIN_MODE" in
    quiet) cat "$STANDIN_RECORDS" ;;
    half) cat "$STANDIN_RECORDS"; printf '{"MESSAGE": "trunc' ;;
    huge) awk -v n=20000 -v f="$STANDIN_RECORDS" 'BEGIN{for(i=0;i<n;i++){while((getline line < f)>0)print line; close(f)}}' </dev/null ;;
    fail) exit 1 ;;
    sleep) exec sleep 60 ;;
    notjson) printf 'not json at all\\n' ;;
esac
"""


def standin_journalctl(tmp_path, monkeypatch, mode: str, records: "list | None" = None):
    """Puts a stand-in `journalctl` first in PATH and returns the file its arguments are recorded in.
    `mode`: quiet (prints `records`, one JSON per line), half (the records then a line cut off mid-JSON),
    huge (the records repeated past the 5 MB cap), fail (exit 1), sleep (hangs), notjson (garbage). For the
    missing program, do not call this: point PATH at an empty directory instead."""
    bindir = tmp_path / "standin-bin"
    bindir.mkdir(exist_ok=True)
    prog = bindir / "journalctl"
    prog.write_text(STANDIN_BODY)
    prog.chmod(0o755)
    args = tmp_path / "standin-args"
    monkeypatch.setenv("PATH", f"{bindir}:{os.environ['PATH']}")
    monkeypatch.setenv("STANDIN_MODE", mode)
    monkeypatch.setenv("STANDIN_ARGS", str(args))
    if records is not None:
        rec_file = tmp_path / "standin-records"
        rec_file.write_text("".join(json.dumps(r) + "\n" for r in records))
        monkeypatch.setenv("STANDIN_RECORDS", str(rec_file))
    return args
