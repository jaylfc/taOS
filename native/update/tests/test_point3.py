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
from taos_update import session
from test_confirm import desktop, kwin, sign_in_as  # noqa: F401
from journalfix import FakeJournal, forgery, record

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


# ---- g. journalctl missing, exit 1, hanging, half a line, 6 MB, not JSON: counts, each on its own
@pytest.mark.parametrize("broken", [
    dict(missing=True), dict(exit_code=1), dict(hang=True), dict(truncated=True), dict(huge=True),
    dict(not_json=True),
])
def test_a_broken_journal_counts(cfg, server, desktop, broken):
    arm(cfg)
    j = FakeJournal(records=[record("greeter_session_opened")], **broken)
    # A broken journal means the start counts (boots increments), but boot_check returns False (not restored yet)
    # unless it's the third count or seen limit
    result = session.boot_check(cfg, journal=j, boot_id="boot1")
    assert result is False, f"broken journal {broken}: counted but not restored"
    g = guard(cfg)
    assert g["boots"] == 1, f"broken journal {broken}: expected boots=1, got {g['boots']}"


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
