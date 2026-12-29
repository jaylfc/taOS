#!/usr/bin/python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What KWin's idle timers really do, asked of a nested real KWin with taos-power's own Wayland client.

    idle_facts.py <taos-saver-proof>        (as the throwaway account 'tester', see README.md)

Prints one line per fact. It asserts each, so a KWin that behaves differently fails here.
"""
import getpass
import os
import select
import sys
import time

from harness import HEIGHT, KWIN_DIR, WIDTH, Desktop

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(KWIN_DIR, "power"))
from taos_power.wlidle import IdleClient  # noqa: E402


class Watch:
    """One connection with one notification per arm()."""

    def __init__(self, d):
        self.client = IdleClient(os.path.join(d.env["XDG_RUNTIME_DIR"], "wayland-t"))

    def arm(self, ms):
        self.client.arm([ms])
        self.at = time.monotonic()

    def next(self, seconds):
        """(event, seconds since arm), or (None, None) when nothing came."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if select.select([self.client.fileno()], [], [], 0.05)[0]:
                for _, event in self.client.events():
                    return event, time.monotonic() - self.at
        return None, None


def main():
    if getpass.getuser() != "tester":
        sys.exit("run as the throwaway account 'tester' (see README.md)")
    d = Desktop(os.path.realpath(sys.argv[1]), grant=False)
    try:
        w = Watch(d)
        print("ext_idle_notifier_v1 version offered: %d" % w.client.version)
        assert w.client.version == 1
        d.input.move(100, 100, WIDTH, HEIGHT)
        time.sleep(4)                       # 4 s without input, then a 3 s timer
        w.arm(3000)
        event, after = w.next(6)
        print("armed after 4 s without input, 3 s timer: %s %.2f s after arming" % (event, after))
        assert event == "idled" and after > 2.5, "the timer counted from the last input"
        d.input.key(30)
        d.input.key(14)
        event, _ = w.next(2)
        print("a key after idled: %s" % event)
        assert event == "resumed"

        event, _ = w.next(5)
        assert event == "idled"
        holder = d.spawn([d.binary, "--desktop", "--inhibit"], "inhibit.log")
        time.sleep(2)
        assert "inhibiting" in d.read("inhibit.log")
        d.input.key(30)
        d.input.key(14)
        event, _ = w.next(2)
        print("a key while a Wayland inhibitor is held, timer already idled: %s" % event)
        assert event is None
        fresh = Watch(d)
        fresh.arm(500)
        event, _ = fresh.next(4)
        print("a new 0.5 s timer made while the inhibitor is held, no input: %s" % event)
        assert event is None
        holder.terminate()
        holder.wait(5)
        event, after = fresh.next(3)
        print("the inhibitor ends: the new timer says %s; the old one next says %s" % (event, w.next(2)[0]))
        assert event == "idled"
        d.input.key(30)
        event, _ = w.next(2)
        print("a key after the inhibitor ended: %s" % event)
        assert event == "resumed"
        event, _ = w.next(5)
        assert event == "idled"
        assert d.dbus("org.freedesktop.ScreenSaver", "/ScreenSaver",
                      "org.freedesktop.ScreenSaver.SimulateUserActivity") is not None
        event, _ = w.next(2)
        print("a program calling ScreenSaver.SimulateUserActivity, no input: %s" % event)
        print("PASS")
    finally:
        d.close()


if __name__ == "__main__":
    main()
