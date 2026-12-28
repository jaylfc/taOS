# SPDX-License-Identifier: AGPL-3.0-or-later
"""A picture program that cannot be killed (stuck in the kernel), and the order when one fails. No real process.

    nice -n 19 python3 -m pytest -q tests/session/test_taos_power_show_unit.py
"""
import pathlib
import subprocess
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "native" / "kwin" / "power"))
from taos_power import saver  # noqa: E402


class Stuck:
    """Ignores SIGTERM and does not die on SIGKILL."""
    pid = 1

    def __init__(self, calls):
        self.calls = calls
        self.stdout = self

    def poll(self):
        return None

    def terminate(self):
        self.calls.append("term")

    def kill(self):
        self.calls.append("kill")

    def wait(self, timeout=None):
        assert timeout is not None and timeout < 1, "waited for it without a limit"
        raise subprocess.TimeoutExpired("picture", timeout)

    def close(self):
        pass


def picture(view, calls):
    p = saver.Picture(None, lambda v, code=None: calls.append("failed " + v))
    p.process, p.view = Stuck(calls), view
    return p


def test_ending_a_picture_that_will_not_die_returns():
    calls = []
    p = picture(saver.OPEN, calls)
    p.end()
    assert calls == ["term", "kill"] and p.process is None and len(p.dying) == 1


def test_an_open_picture_that_stalls_is_reported_before_it_is_killed():
    calls = []
    p = picture(saver.OPEN, calls)
    p.heard = -100
    p.check()
    assert calls == ["failed open", "kill"] and p.process is None


def test_a_locked_picture_that_stalls_is_killed_before_another_can_start():
    calls = []
    p = picture(saver.LOCKED, calls)
    p.heard = -100
    p.check()
    assert calls == ["kill", "failed locked"]


def test_a_compositor_gone_as_the_pulse_is_dropped_is_a_lost_compositor():
    """An OSError out of events() would end the socket watch without a reconnect: no timers, no lock."""
    import struct

    from taos_power import wlidle

    class Gone:
        def recv(self, size):
            return struct.pack("<II", 9, 8 << 16 | 1)        # `resumed` on object 9, then the socket is dead

        def sendall(self, data):
            raise BrokenPipeError("gone")

    client = wlidle.IdleClient.__new__(wlidle.IdleClient)
    client.sock, client.buf, client.notifications = Gone(), b"", {}
    client.watching = client.probing = client.waiting = None
    client.pulsing = 9
    with pytest.raises(wlidle.IdleError):
        client.events()
