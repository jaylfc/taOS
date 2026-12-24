"""tsk-xnavhn point 3: which starts count as a failed sign-in (RED-first).

Rule: EVERY START COUNTS unless the system log of that start PROVES nobody tried. A start does NOT count only
when all hold: (1) the log of that start is readable and holds greetd lines; (2) no greetd line is about the
trial's person; (3) one greetd-opened session stayed open >= 10 minutes in one piece; (4) fewer than 10 starts
in all. In doubt it counts. state["uid"] None: every start counts, as today.

The journal is passed in as a hook (journalfix.FakeJournal); the recorded real lines are the fixtures.
boot_check(cfg, journal=..., boot_id=...) where journal(cfg, boot_id, since_cursor) -> list[record].
"""
import json

import pytest
from conftest import hand_install
from taos_update import session, signins, status
from test_confirm import desktop, kwin, sign_in_as, update, HEALTHY  # noqa: F401
from journalfix import FakeJournal, forgery, record, standin_journalctl

ME = 1000
TEN_MIN = 10 * 60 * 1_000_000          # 10 minutes in microseconds (journal monotonic is us)
THREE_MIN = 3 * 60 * 1_000_000
TWO_HOURS = 2 * 60 * 60 * 1_000_000


def arm(cfg, uid=ME, boot="boot0"):
    """One update that changed the session files, guard armed on it, never confirmed. `boot` is the boot id
    recorded in the guard (the start in which the update was installed). Builds a real undo folder so the
    guard's restore can actually put the session files back."""
    hand_install(cfg.root)
    sign_in = cfg.root / session.SIGN_IN
    sign_in.parent.mkdir(parents=True, exist_ok=True)
    sign_in.write_bytes(session.SAYS_SO)
    # the update changed the session files: kwin/shell.env went from "hand edited list" to the new package's
    env = cfg.root / "opt/taos/kwin/shell.env"
    env.write_bytes(b"new package list")
    undo = cfg.state_dir / "undo" / "txn1"
    (undo / "session" / "opt/taos/kwin").mkdir(parents=True, exist_ok=True)
    (undo / "session" / "opt/taos/kwin/shell.env").write_bytes(b"hand edited list")
    (undo / "session.json").write_text(json.dumps({"opt/taos/kwin/shell.env": True}))
    session.installed_boot_guard(cfg, "txn1", uid=uid, current_from="adopted", boot=boot)


@pytest.fixture(autouse=True)
def _trial_person_has_a_name(monkeypatch):
    """The counting rule must not depend on this machine's passwd. The trial's uid (ME) resolves to a fixed
    name that no fixture line mentions, so a quiet start is not counted and an attempt by the person is.
    The design says a uid WITHOUT a name counts (point 9); probe test test_unknown_person_counts patches
    _uid_to_name to None to exercise exactly that."""
    monkeypatch.setattr(session, "_uid_to_name", lambda u: "me" if u == ME else None)


def guard(cfg):
    return json.loads((cfg.state_dir / "unconfirmed.json").read_text())


def set_guard(cfg, **fields):
    g = guard(cfg)
    g.update(fields)
    (cfg.state_dir / "unconfirmed.json").write_text(json.dumps(g))


def quiet_records(boot, base):
    """greetd's login screen opened and stayed open 10+ minutes, nobody tried."""
    return [
        record("greeter_session_opened", boot_id=boot, mono=base, seq=1),
        record("greeter_session_closed", boot_id=boot, mono=base + TEN_MIN, seq=2),
    ]


# ---- a. three quiet starts of 10 min or more: nothing put back, trial still on
def test_three_quiet_starts_do_not_count(cfg, server, desktop):
    arm(cfg)
    j = FakeJournal()
    for i in range(3):
        boot = f"quiet{i}"
        j.records = quiet_records(boot, i * 100 * TEN_MIN)
        assert session.boot_check(cfg, journal=j, boot_id=boot) is False, f"quiet start {i} must not count"
    # kwin stays "new package list" because no restore happened (boots < 3)
    assert kwin(cfg) == "new package list", "the session files must NOT go back"
    assert (cfg.state_dir / "unconfirmed.json").exists(), "the trial is still on"
    g = guard(cfg)
    assert g["boots"] == 0, f"no start counted, got boots={g['boots']}"
    assert g["seen"] == 3, f"three starts seen, got seen={g['seen']}"


# ---- b. three starts where another person signed in and stayed: not counted
def test_another_person_signing_in_does_not_count(cfg, server, desktop):
    arm(cfg, uid=ME)
    j = FakeJournal()
    for i in range(3):
        boot = f"other{i}"
        base = i * 100 * TEN_MIN
        j.records = [
            record("user_session_opened", boot_id=boot, mono=base, seq=1,
                   message="pam_unix(greetd:session): session opened for user other(uid=1001) by other(uid=0)"),
            record("user_session_closed", boot_id=boot, mono=base + TEN_MIN, seq=2,
                   unit="session-52.scope",
                   message="pam_unix(greetd:session): session closed for user other"),
        ]
        assert session.boot_check(cfg, journal=j, boot_id=boot) is False, f"start {i}: another person stayed"
    assert kwin(cfg) == "new package list"
    assert guard(cfg)["boots"] == 0


# ---- c. three starts, login screen dies every few seconds: put back at the third
def test_a_dying_login_screen_counts(cfg, server, desktop):
    arm(cfg)
    j = FakeJournal()
    results = []
    for i in range(3):
        boot = f"dying{i}"
        base = i * 100 * TEN_MIN
        j.records = [
            record("greeter_session_opened", boot_id=boot, mono=base, seq=1),
            record("greeter_session_closed", boot_id=boot, mono=base + 5 * 1_000_000, seq=2),
            record("greeter_exited", boot_id=boot, mono=base + 6 * 1_000_000, seq=3),
        ]
        results.append(session.boot_check(cfg, journal=j, boot_id=boot))
    assert results == [False, False, True], f"dying screen: expected restore on third, got {results}"
    assert kwin(cfg) == "hand edited list", "put back at the third"


# ---- d. three starts of 3 minutes, login screen up, nobody tried: put back at the third
def test_three_minute_starts_count(cfg, server, desktop):
    arm(cfg)
    j = FakeJournal()
    results = []
    for i in range(3):
        boot = f"three{i}"
        base = i * 100 * TEN_MIN
        j.records = [
            record("greeter_session_opened", boot_id=boot, mono=base, seq=1),
            record("greeter_session_closed", boot_id=boot, mono=base + THREE_MIN, seq=2),
        ]
        results.append(session.boot_check(cfg, journal=j, boot_id=boot))
    assert results == [False, False, True], f"3-min starts: expected restore on third, got {results}"
    assert kwin(cfg) == "hand edited list"


# ---- e. three starts of 30 minutes with a wrong password by the trial's person: put back at the third
def test_wrong_password_by_the_person_counts(cfg, server, desktop):
    arm(cfg, uid=ME)
    j = FakeJournal()
    results = []
    for i in range(3):
        boot = f"wrong{i}"
        base = i * 100 * TEN_MIN
        j.records = [
            record("greeter_session_opened", boot_id=boot, mono=base, seq=1),
            record("auth_failure", boot_id=boot, mono=base + 1_000_000, seq=2,
                   message="pam_unix(greetd:auth): authentication failure; logname= uid=0 euid=0 tty= ruser= rhost=  user=me"),
            record("auth_error", boot_id=boot, mono=base + 2_000_000, seq=3),
        ]
        results.append(session.boot_check(cfg, journal=j, boot_id=boot))
    assert results == [False, False, True], f"wrong-password: expected restore on third, got {results}"
    assert kwin(cfg) == "hand edited list"


# ---- f. the person's session opened, never confirmed, in the same start another person stayed 2 hours: counts
def test_person_session_opened_counts_even_with_other_person(cfg, server, desktop):
    arm(cfg, uid=ME)
    j = FakeJournal()
    j.records = [
        record("user_session_opened", boot_id="boot1", mono=0, seq=1,
               message="pam_unix(greetd:session): session opened for user me(uid=1000) by root(uid=0)"),
        record("user_session_opened", boot_id="boot1", mono=1_000_000, seq=2,
               message="pam_unix(greetd:session): session opened for user other(uid=1001) by other(uid=0)"),
        record("user_session_closed", boot_id="boot1", mono=TWO_HOURS, seq=3,
               unit="session-52.scope",
               message="pam_unix(greetd:session): session closed for user other"),
    ]
    # The person's own session opening means the start counts (boots increments)
    assert session.boot_check(cfg, journal=j, boot_id="boot1") is False, "person session: counted but not restored"
    g = guard(cfg)
    assert g["boots"] == 1, f"person session: expected boots=1, got {g['boots']}"


# ---- g. journalctl missing, exit 1, hanging, half a line, 6 MB, not JSON: counts, each on its own.
# The review: these run the REAL reader against a stand-in journalctl PROGRAM in a temporary PATH (the
# program records its arguments and prints fixture lines, half a line, 6 MB, exit 1, or sleeps) — not
# exceptions thrown by a hook. "huge" and "truncated" pass on the cap and the broken JSON themselves.
@pytest.mark.parametrize("broken", ["missing", "fail", "sleep", "half", "huge", "notjson"])
def test_a_broken_journal_counts(cfg, server, desktop, monkeypatch, tmp_path, broken):
    arm(cfg)
    if broken == "missing":
        empty = tmp_path / "empty-bin"
        empty.mkdir()
        monkeypatch.setenv("PATH", str(empty))
    else:
        # the records are a COMPLETE quiet 10-minute session: read whole, they would prove nobody tried and
        # the start would NOT count. These cases pass only because the reader is genuinely broken (the cap
        # kills the 6 MB run, the half line is not JSON), not because the records are weak (the review).
        standin_journalctl(tmp_path, monkeypatch, broken, records=quiet_records("boot0", 0))
    # A broken journal means the start counts (boots increments), but boot_check returns False (not restored yet)
    # unless it's the third count or seen limit
    result = session.boot_check(cfg, journal=signins.read_journal, boot_id="boot1")
    assert result is False, f"broken journal {broken}: counted but not restored"
    g = guard(cfg)
    assert g["boots"] == 1, f"broken journal {broken}: expected boots=1, got {g['boots']}"


def test_the_reader_asks_journalctl_the_way_the_review_says(cfg, server, desktop, monkeypatch, tmp_path):
    """The real reader's command, checked at the program's own recorded arguments: no --OUTPUT-FULL (not a
    journalctl option, point 1), the cursor goes as --after-cursor= (not --cursor=, which would include the
    line itself, point 4), and the match is _BOOT_ID + _UID=0 + _COMM=greetd with no unit filter (points 5,
    6), so the session-closed lines are read and forged lines are not."""
    arm(cfg)
    set_guard(cfg, after="cur123")
    args = standin_journalctl(tmp_path, monkeypatch, "quiet", records=quiet_records("boot0", 0))
    session.boot_check(cfg, journal=signins.read_journal, boot_id="new")
    asked = args.read_text().splitlines()
    assert asked, "the stand-in program must have been called"
    assert not any("--OUTPUT-FULL" in a for a in asked), "point 1: --OUTPUT-FULL is not a journalctl option"
    assert any("--after-cursor=cur123" in a for a in asked), "point 4: the cursor goes as --after-cursor="
    assert not any("--cursor=" in a and "--after-cursor=" not in a for a in asked), \
        "point 4: --cursor= would include the line itself"
    assert any("_UID=0" in a and "_COMM=greetd" in a and "_BOOT_ID=boot0" in a for a in asked), \
        "points 5/6: match on _BOOT_ID, _UID=0 and _COMM=greetd"
    assert not any("_SYSTEMD_UNIT=greetd.service" in a for a in asked), "point 5: no unit filter"


def test_the_real_journalctl_accepts_the_commands(cfg, tmp_path):
    """The review: the REAL reader and cursor run against the machine's own journalctl and the command is
    accepted (exit 0). Two proofs, both against the machine's own journalctl binary:
    (1) on the machine's OWN journal (no --directory) the new command is accepted when the journal is
        readable by this user — and never fails with a COMMAND error (--OUTPUT-FULL / seek) whichever it is;
    (2) against an empty --directory the new command exits 0 while the two broken forms the review replaced
        exit 1 with exactly the errors the review reports, so the check is not vacuous even where the system
        journal is not readable by this user."""
    import subprocess as sp
    empty = tmp_path / "empty-journal"
    empty.mkdir()
    # (1) the machine's own journal: command accepted, never a command-syntax failure
    probe = sp.run(["journalctl", "--no-pager", "-n", "1", "-o", "json"], capture_output=True, text=True)
    assert "unrecognized option" not in probe.stderr and "Failed to seek to cursor" not in probe.stderr, \
        "the real journalctl must accept the command form"
    if probe.returncode == 0:                       # journal readable by this user: the real reader runs
        assert signins.read_journal(cfg, "0" * 32) == []   # accepted, no lines for a boot id that does not exist
        if probe.stdout.strip():
            assert signins.journal_cursor(cfg)              # the last line's own cursor
    # (2) empty directory: new command accepted, old forms rejected with the review's exact errors
    assert signins.read_journal(cfg, "0" * 32, directory=str(empty)) == []   # no raise: accepted, no lines
    assert signins.journal_cursor(cfg, directory=str(empty)) is None         # accepted, no line to take a cursor from
    bad = sp.run(["journalctl", "--no-pager", "-o", "json", "--OUTPUT-FULL", f"--directory={empty}"],
                 capture_output=True, text=True)
    assert bad.returncode != 0 and "unrecognized option" in bad.stderr
    old = sp.run(["journalctl", "--no-pager", "-n", "1", "-o", "json", "--cursor=", "_MACHINE_ID=this",
                  f"--directory={empty}"], capture_output=True, text=True)
    assert old.returncode != 0 and "Failed to seek to cursor" in old.stderr


# ---- h. a line that says greetd but has _UID=1000: ignored (no real greetd lines -> counts)
def test_a_forged_greetd_line_is_ignored(cfg, server, desktop):
    arm(cfg)
    j = FakeJournal()
    # a COMPLETE fake proof: lines that SAY greetd and span 10 minutes, but written by someone else
    # (_COMM=bash, _EXE=/usr/bin/bash, no person uid). The trusted-field check must ignore them all,
    # so the start has no real greetd lines and counts.
    msg_open = "pam_unix(greetd:session): session opened for user root(uid=0) by root(uid=0)"
    msg_close = "pam_unix(greetd:session): session closed for user root"
    j.records = [
        forgery(message=msg_open, uid="1000", comm="bash", exe="/usr/bin/bash", mono=0, seq=1),
        forgery(message=msg_close, uid="1000", comm="bash", exe="/usr/bin/bash", mono=TEN_MIN, seq=2),
    ]
    assert session.boot_check(cfg, journal=j, boot_id="boot1") is False, "forged lines: counted but not restored"
    g = guard(cfg)
    assert g["boots"] == 1, f"forged lines: expected boots=1, got {g['boots']}"


# ---- i. a guard without "boot": counts. Twice in the same start: once.
def test_a_guard_without_boot_counts(cfg, server, desktop):
    arm(cfg)
    g = guard(cfg)
    g.pop("boot", None)                 # old format, written by the installed version
    (cfg.state_dir / "unconfirmed.json").write_text(json.dumps(g))
    j = FakeJournal(records=[record("greeter_session_opened")])
    # A guard without boot counts every start (as today), but boot_check returns False (not restored yet)
    assert session.boot_check(cfg, journal=j, boot_id="boot1") is False, "old guard: counted but not restored"
    g = guard(cfg)
    assert g["boots"] == 1, f"old guard: expected boots=1, got {g['boots']}"


def test_boot_check_twice_in_one_start_counts_once(cfg, server, desktop):
    arm(cfg, boot="boot1")
    j = FakeJournal()
    j.records = quiet_records("boot1", 0)
    # first check: the start that just ended (boot0) is judged; guard boot is boot1 (current start)
    session.boot_check(cfg, journal=j, boot_id="boot1")
    # second check in the SAME start: the guard now records boot1; a second call must not count again
    before = guard(cfg)
    session.boot_check(cfg, journal=j, boot_id="boot1")
    after = guard(cfg)
    assert after["seen"] == before["seen"], "a second boot_check in the same start must not count again"


# ---- j. ten quiet starts: put back at the tenth
def test_ten_quiet_starts_put_back_at_the_tenth(cfg, server, desktop):
    arm(cfg)
    j = FakeJournal()
    for i in range(9):
        boot = f"ten{i}"
        j.records = quiet_records(boot, i * 100 * TEN_MIN)
        assert session.boot_check(cfg, journal=j, boot_id=boot) is False, f"quiet start {i} must not count"
    # kwin stays "new package list" because no restore happened (boots < 3, seen < 10)
    assert kwin(cfg) == "new package list", "still not put back after nine"
    j.records = quiet_records("ten9", 9 * 100 * TEN_MIN)
    # The tenth quiet start: seen reaches 10, so it puts back regardless
    assert session.boot_check(cfg, journal=j, boot_id="ten9") is True, "the tenth quiet start puts back regardless"
    assert kwin(cfg) == "hand edited list", "put back at the tenth"
    assert not (cfg.state_dir / "unconfirmed.json").exists(), "the guard is consumed"
    # point 11: the tenth start says the put-back wording, and the not-counted line was said at the FIRST
    # not-counted start (one per trial), not at the tenth
    said = [h["result"] for h in status.history(cfg)]
    assert "put back after ten starts without a sign-in" in said
    assert said.count("a start without anyone trying to sign in was not counted") == 1


# ---- m. point 17: a close pairs with the open of the SAME person; an open with no match of its own ends
# at the EARLIEST later close of anybody, never at a longer reading
def test_a_close_is_paired_with_its_own_open(cfg, server, desktop):
    """Two people, overlapping sessions. The trial's person's session opens at 0 and never closes; another
    person's opens at 1 min and closes at 2 min. The person's open must end at the EARLIEST later close
    (2 min), so its length is 1 min — counting — not at the boot's last line."""
    arm(cfg, uid=ME)
    j = FakeJournal()
    j.records = [
        record("user_session_opened", boot_id="boot1", mono=0, seq=1,
               message="pam_unix(greetd:session): session opened for user me(uid=1000) by root(uid=0)"),
        record("user_session_opened", boot_id="boot1", mono=60_000_000, seq=2,
               message="pam_unix(greetd:session): session opened for user other(uid=1001) by other(uid=0)"),
        record("user_session_closed", boot_id="boot1", mono=120_000_000, seq=3, unit="session-52.scope",
               message="pam_unix(greetd:session): session closed for user other"),
        record("greeter_exited", boot_id="boot1", mono=3 * 3600 * 1_000_000, seq=4, comm="systemd", exe="",
               message="Started Session c1 of User test."),
    ]
    # person's open ends at the earliest later close (120 s) -> 2 min < 10 min -> counts
    assert session.boot_check(cfg, journal=j, boot_id="new") is False
    assert guard(cfg)["boots"] == 1


def test_the_earliest_later_close_is_taken(cfg, server, desktop):
    """The trial's person never closed; two closes of others follow. The person's session ends at the
    FIRST later close (the earliest), not the last: a 1-minute length even though a close is 2 hours later."""
    arm(cfg, uid=ME)
    j = FakeJournal()
    j.records = [
        record("user_session_opened", boot_id="boot1", mono=0, seq=1,
               message="pam_unix(greetd:session): session opened for user me(uid=1000) by root(uid=0)"),
        record("user_session_closed", boot_id="boot1", mono=60_000_000, seq=2, unit="session-52.scope",
               message="pam_unix(greetd:session): session closed for user other"),
        record("user_session_closed", boot_id="boot1", mono=TWO_HOURS, seq=3, unit="session-53.scope",
               message="pam_unix(greetd:session): session closed for user someone"),
    ]
    # 60 s < 10 min -> counts (if the longer reading were taken, it would not count)
    assert session.boot_check(cfg, journal=j, boot_id="new") is False
    assert guard(cfg)["boots"] == 1


def _login_screen(mono, what, seq):
    text = "opened for user _greetd(uid=990) by (uid=0)" if what == "opened" else "closed for user _greetd"
    return record(f"user_session_{what}", boot_id="boot1", mono=mono, seq=seq,
                  message=f"pam_unix(greetd:session): session {text}")


def _boot_ends(mono):
    return record("greeter_exited", boot_id="boot1", mono=mono, seq=99, comm="systemd", exe="", message="x")


def test_a_login_screen_that_dies_after_a_minute_counts(cfg, server, desktop):
    """Nobody is named here, so only the length decides: one minute, although the PC stayed on for two hours."""
    arm(cfg)
    j = FakeJournal()
    j.records = [_login_screen(0, "opened", 1), _login_screen(60_000_000, "closed", 2), _boot_ends(TWO_HOURS)]
    session.boot_check(cfg, journal=j, boot_id="new")
    assert guard(cfg)["boots"] == 1


def test_a_login_screen_that_keeps_dying_counts(cfg, server, desktop):
    """Opened and closed again every minute for two hours: many short sessions are not one long one."""
    arm(cfg)
    j = FakeJournal()
    j.records = [_login_screen(i * 60_000_000 + (0 if what == "opened" else 50_000_000), what, i * 2 + (what != "opened"))
                 for i in range(120) for what in ("opened", "closed")] + [_boot_ends(TWO_HOURS)]
    session.boot_check(cfg, journal=j, boot_id="new")
    assert guard(cfg)["boots"] == 1


def test_a_line_that_cannot_be_read_counts_next_to_a_quiet_session(cfg, server, desktop):
    arm(cfg)
    j = FakeJournal()
    j.records = quiet_records("boot1", 0) + [record("auth_failure", boot_id="boot1", message=[112, 255])]
    session.boot_check(cfg, journal=j, boot_id="new")
    assert guard(cfg)["boots"] == 1


# ---- n. point 16: a guard whose boot id could not be read at arming (stored null) counts every start,
# and boot_check twice in one start still counts once
def test_a_null_boot_guard_counts_every_start(cfg, server, desktop):
    arm(cfg, boot=None)                    # installed_boot_guard stores "boot": null
    assert guard(cfg)["boot"] is None
    j = FakeJournal()
    j.records = quiet_records("boot1", 0)   # a perfectly quiet log
    assert session.boot_check(cfg, journal=j, boot_id="boot1") is False, "counted but not restored"
    assert guard(cfg)["boots"] == 1, "a null-boot guard counts every start"
    # twice in the same start: the running id is stored after the first check, so the second counts once
    before = guard(cfg)["seen"]
    session.boot_check(cfg, journal=j, boot_id="boot1")
    assert guard(cfg)["seen"] == before


def test_a_null_boot_guard_says_so_in_the_history(cfg, server, desktop, monkeypatch):
    """Point 16: when the boot id cannot be read while arming, switch stores "boot": null in the guard and
    says so in the log, so the every-start-counts behaviour is explained."""
    monkeypatch.setattr(signins, "read_boot_id", lambda c: None)
    monkeypatch.setattr(signins, "journal_cursor", lambda c, **kw: None)
    update(cfg, server, "c" * 40, 12, "nullboot")
    assert guard(cfg)["boot"] is None
    said = [h["result"] for h in status.history(cfg)]
    assert any("could not read the boot id" in r for r in said), f"arming must say so in the log, got {said}"


# ---- k. the install's own start: the sign-in before the cursor is not an attempt, one after it is
def test_the_install_own_start_uses_the_cursor(cfg, server, desktop):
    arm(cfg)
    set_guard(cfg, after="cursor123")
    j = FakeJournal()
    # the journal hook must receive the cursor so records before it are not attempts
    seen_cursor = {}

    def spy(cfg_, boot_id, since_cursor=None):
        seen_cursor["cursor"] = since_cursor
        return quiet_records(boot_id, 0)

    session.boot_check(cfg, journal=spy, boot_id="boot1")
    assert seen_cursor.get("cursor") == "cursor123", "boot_check must pass the guard's cursor to the journal hook"
    # point 4: the cursor belongs to the start of the install ONLY — removed from the guard in the same
    # write that stores the running boot id, so a later start does not re-read from it
    assert "after" not in guard(cfg), "the cursor must be removed from the guard once used"


# ---- l. wall clock set back a year in the middle: same answer (monotonic only)
def test_wall_clock_set_back_does_not_change_the_answer(cfg, server, desktop):
    arm(cfg)
    j = FakeJournal()
    j.records = [
        record("greeter_session_opened", boot_id="boot1", mono=0, realtime=1_000_000, seq=1),
        record("greeter_session_closed", boot_id="boot1", mono=TEN_MIN, realtime=500, seq=2),  # realtime went BACK
    ]
    assert session.boot_check(cfg, journal=j, boot_id="boot1") is False, "wall clock set back must not change the answer"

# ---- state["uid"] None: every start counts, as today (the design's fallback)
def test_a_guard_without_uid_counts_every_start(cfg, server, desktop):
    arm(cfg, uid=None)
    j = FakeJournal()
    j.records = quiet_records("boot1", 0)
    # even a perfectly quiet start counts when there is no person to give it to
    assert session.boot_check(cfg, journal=j, boot_id="boot1") is False
    g = guard(cfg)
    assert g["boots"] == 1, f"uid=None: expected boots=1, got {g['boots']}"
    assert g["seen"] == 1
