# SPDX-License-Identifier: AGPL-3.0-or-later
"""taos-power: waking a fast HDMI monitor repeats the off and on once.

A wide monitor on HDMI (3840x1200 at 120 Hz) can stay black after display sleep while KWin reports it
as on; one more full off and on brings the picture back. These tests drive the real Actions worker
against a stand-in kscreen-doctor on PATH that writes its calls to a file (see class Env in
test_taos_power.py), so nothing here can blank a real screen.

Run: python -m pytest tests/session/test_taos_power_wake_repeat.py -q
"""
import json
import os
import pathlib
import sys
import threading
import time

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from fake_wl_idle import wait_for  # noqa: E402
from test_taos_power import ROOT, Env, svc  # noqa: E402,F401

sys.path.insert(0, str(ROOT / "native" / "kwin" / "power"))
from taos_power import actions  # noqa: E402

ATTACHED = ROOT / "native" / "kwin" / "session" / "taos-display-attached"


def output(name, width, height, rate, connected=True, enabled=True):
    return {"name": name, "connected": connected, "enabled": enabled, "currentModeId": "2",
            "modes": [{"id": "1", "refreshRate": 60.0, "size": {"width": width, "height": height}},
                      {"id": "2", "refreshRate": rate, "size": {"width": width, "height": height}}]}


def doctor(calls, outputs, fail_off_number=0):
    """A kscreen-doctor stand-in: logs every call, answers -j with the given outputs."""
    answer = outputs if isinstance(outputs, str) else json.dumps({"outputs": outputs})
    count = str(calls) + ".off"
    return "\n".join([
        "#!/bin/sh",
        'echo "kscreen-doctor $*" >> "%s"' % calls,
        "case \"$1\" in",
        "  -j) cat <<'JSON'",
        answer,
        "JSON",
        "  ;;",
        "esac",
        'if [ "$*" = "--dpms off" ]; then',
        '  n=$(cat "%s" 2>/dev/null || echo 0); n=$((n + 1)); echo $n > "%s"' % (count, count),
        '  [ "$n" = "%d" ] && exit 1' % fail_off_number,
        "fi",
        "exit 0",
        ""])


class Wake:
    def __init__(self, root, outputs, fail_off_number=0):
        self.env = Env(root)
        self.set_doctor(outputs, fail_off_number)
        self.waits = []
        self.saved = {}

    def set_doctor(self, outputs, fail_off_number=0):
        p = self.env.stubs / "kscreen-doctor"
        p.write_text(doctor(self.env.calls, outputs, fail_off_number))
        p.chmod(0o755)

    def sleeper(self, seconds):
        self.waits.append(seconds)

    def __enter__(self):
        for k in ("PATH", "XDG_RUNTIME_DIR"):
            self.saved[k] = os.environ.get(k)
            os.environ[k] = self.env.env[k]
        self.actions = actions.Actions(sleeper=self.sleeper)
        return self

    def __exit__(self, *exc):
        self.actions.drain()
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def wake(self):
        self.actions.display_on()
        self.actions.drain()

    def off(self):
        self.actions.display_off()
        self.actions.drain()

    def dpms(self):
        return [c.split()[-1] for c in self.env.calls_list() if c.startswith("kscreen-doctor --dpms")]

    def hold_display(self):
        d = self.env.run / "taos"
        d.mkdir(exist_ok=True)
        (d / "display-attached").write_text(json.dumps({"pid": os.getpid(), "replaces": "HDMI-A-1"}))


@pytest.fixture
def wake(tmp_path):
    def make(outputs, **kw):
        return Wake(tmp_path, outputs, **kw)
    return make


HDMI_120 = [output("HDMI-A-1", 3840, 1200, 120.0)]


def test_the_actions_come_from_this_checkout():
    assert pathlib.Path(actions.__file__).resolve().is_relative_to(ROOT)


def test_hdmi_at_120_hz_repeats_the_off_and_on_once(wake):
    with wake(HDMI_120) as w:
        w.wake()
        assert w.dpms() == ["on", "off", "on"], w.env.calls_list()
        assert w.waits == [2.0, 1.5], w.waits


def test_hdmi_at_60_hz_turns_on_once(wake):
    with wake([output("HDMI-A-1", 3840, 1200, 60.0)]) as w:
        w.wake()
        assert w.dpms() == ["on"], w.env.calls_list()


def test_displayport_at_120_hz_turns_on_once(wake):
    with wake([output("DP-1", 3840, 1200, 120.0)]) as w:
        w.wake()
        assert w.dpms() == ["on"], w.env.calls_list()


def test_a_disabled_or_disconnected_hdmi_output_turns_on_once(wake):
    with wake([output("HDMI-A-1", 3840, 1200, 120.0, enabled=False),
               output("HDMI-A-2", 3840, 1200, 120.0, connected=False)]) as w:
        w.wake()
        assert w.dpms() == ["on"], w.env.calls_list()


def test_no_hdmi_output_writes_no_skip_line(wake, capsys):
    # A machine with no connected and enabled HDMI output at all (only DP here):
    # _fast_hdmi finds no HDMI to repeat on and must NOT write the skip line.
    with wake([output("DP-1", 3840, 1200, 120.0)]) as w:
        result = w.actions._fast_hdmi()
        err = capsys.readouterr().err
    assert result is None
    assert "no connected and enabled HDMI" not in err


def test_hdmi_without_a_current_mode_keeps_the_skip_line(wake, capsys):
    # A connected, enabled HDMI output whose current mode is missing: the skip
    # line is kept, the machine HAS HDMI, it just cannot be repeated on yet.
    no_mode = {"name": "HDMI-A-1", "connected": True, "enabled": True,
               "currentModeId": "9", "modes": []}
    with wake([no_mode]) as w:
        result = w.actions._fast_hdmi()
        err = capsys.readouterr().err
    assert result is None
    assert "no connected and enabled HDMI output with a current mode" in err


def test_a_remote_attach_holding_the_display_turns_on_once(wake):
    assert ATTACHED.exists()
    with wake(HDMI_120) as w:
        w.hold_display()
        w.wake()
        assert w.dpms() == ["on"], w.env.calls_list()


def test_two_wakes_within_30_seconds_repeat_once(wake, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(actions.time, "monotonic", lambda: clock[0])
    with wake(HDMI_120) as w:
        w.wake()
        clock[0] += 10
        w.wake()
        assert w.dpms() == ["on", "off", "on", "on"], w.env.calls_list()
        clock[0] += 30
        w.wake()
        assert w.dpms() == ["on", "off", "on", "on", "on", "off", "on"], w.env.calls_list()


@pytest.mark.parametrize("answer", ["not json", "{}", '{"outputs": [{"name": "HDMI-A-1", "connected": true,'
                                    ' "enabled": true, "currentModeId": "9", "modes": []}]}'])
def test_an_unreadable_answer_turns_on_once(wake, answer, capsys):
    with wake(answer) as w:
        w.wake()
        assert w.dpms() == ["on"], w.env.calls_list()


def test_a_failed_second_off_is_still_followed_by_the_on(wake):
    with wake(HDMI_120, fail_off_number=2) as w:
        w.off()                                   # the display going to sleep: the first off
        w.wake()                                  # the repeat sends the second off, which fails
        calls = w.dpms()
        assert calls == ["off", "on", "off", "on"], w.env.calls_list()


def test_stopping_the_service_during_the_repeat_still_ends_with_the_on(wake):
    with wake(HDMI_120) as w:
        started, release = threading.Event(), threading.Event()

        def slow(seconds):
            w.waits.append(seconds)
            started.set()
            release.wait(10)
        w.actions.sleeper = slow
        w.actions.display_on()
        assert started.wait(10)
        drained = []
        t = threading.Thread(target=lambda: drained.append(w.actions.drain()))
        t.start()
        release.set()
        t.join(15)
        assert not t.is_alive() and drained == [None], drained      # drain returned
        assert w.dpms() == ["on", "off", "on"], w.env.calls_list()


def test_a_display_off_queued_during_the_first_wait_skips_the_repeat(wake):
    with wake(HDMI_120) as w:
        started, release = threading.Event(), threading.Event()

        def slow(seconds):
            w.waits.append(seconds)
            started.set()
            release.wait(10)
        w.actions.sleeper = slow
        w.actions.display_on()
        assert started.wait(10)
        w.actions.display_off()                # the display goes off again before the repeat's off
        release.set()
        w.actions.drain()
        assert w.dpms() == ["on", "off"], w.env.calls_list()
        w.actions.sleeper = w.sleeper
        w.wake()                               # the skipped repeat does not count for the 30 s gap
        assert w.dpms() == ["on", "off", "on", "off", "on"], w.env.calls_list()


def test_a_display_off_queued_during_the_repeat_runs_after_the_final_on(wake):
    with wake(HDMI_120) as w:
        started, release = threading.Event(), threading.Event()

        def slow(seconds):
            w.waits.append(seconds)
            if len(w.waits) == 2:              # between the repeat's off and its on
                started.set()
                release.wait(10)
        w.actions.sleeper = slow
        w.actions.display_on()
        assert started.wait(10)
        w.actions.display_off()
        release.set()
        w.actions.drain()
        assert w.dpms() == ["on", "off", "on", "off"], w.env.calls_list()


def wake_through_the_service(svc, outputs):
    """The real daemon: display off by idle, then input turns it on."""
    (svc.env.stubs / "kscreen-doctor").write_text(doctor(svc.env.calls, outputs))
    svc.start()
    svc.comp.fire(10000, "idled")
    wait_for(lambda: "kscreen-doctor --dpms off" in svc.env.calls_list(), what="display off")
    svc.comp.fire(10000, "resumed")
    wait_for(lambda: "kscreen-doctor --dpms on" in svc.env.calls_list(), what="display on")
    time.sleep(4.0)                            # longer than the repeat's 2 s + 1.5 s
    return [c.split()[-1] for c in svc.env.calls_list() if c.startswith("kscreen-doctor --dpms")]


def test_the_service_repeats_the_off_and_on_for_hdmi_at_120_hz(svc):
    assert wake_through_the_service(svc, HDMI_120) == ["off", "on", "off", "on"], svc.env.calls_list()


def test_the_service_turns_hdmi_at_60_hz_on_once(svc):
    got = wake_through_the_service(svc, [output("HDMI-A-1", 3840, 1200, 60.0)])
    assert got == ["off", "on"], svc.env.calls_list()
