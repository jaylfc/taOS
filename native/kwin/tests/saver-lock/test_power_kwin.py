#!/usr/bin/python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The real `taos-power daemon` on a nested real KWin. The kept lock: input clears it, it survives kill -9, KWin's
own lock state confirms it, and KWin locks before sleep because the service turned that on.

    test_power_kwin.py <taos-saver-proof>       (as the throwaway account 'tester', see README.md)

One "minute" is one second. The screensaver starts after 10 s without input, the lock comes 8 s later.
"""
import getpass
import json
import os
import signal
import sys
import time

from harness import HEIGHT, KWIN_DIR, WIDTH, Desktop, until

POWER = os.path.join(KWIN_DIR, "power", "taos-power")


HERE = os.path.dirname(os.path.abspath(__file__))


def settings(d, **values):
    folder = os.path.join(d.env["XDG_CONFIG_HOME"], "taos")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "power.json"), "w") as f:
        json.dump(values, f)


def case(binary, name):
    d = Desktop(binary, grant=False, login=os.path.join(HERE, "fake_login.py") if name == "sleep" else None)
    d.env.update(TAOS_POWER_SECONDS_PER_MINUTE="1", PYTHONDONTWRITEBYTECODE="1")
    kept = os.path.join(d.env["XDG_RUNTIME_DIR"], "taos-power", "lock-due.json")
    try:
        settings(d, saver_start=10, require_password=8)
        d.input.move(100, 100, WIDTH, HEIGHT)
        daemon = d.spawn([POWER, "daemon"], "power.log")
        if name == "sleep":         # long before any timer: only PrepareForSleep can lock it here
            rc = os.path.join(d.env["XDG_CONFIG_HOME"], "kscreenlockerrc")
            until(lambda: "LockOnResume=true" in open(rc).read(), "LockOnResume written", 10)
            time.sleep(2)
            assert not d.locked()
            started = time.monotonic()
            d.logind.stdin.write("sleep\n")
            d.logind.stdin.flush()
            until(d.locked, "KWin locking on PrepareForSleep", 5)
            print("ok    PrepareForSleep: KWin locked after %.1f s" % (time.monotonic() - started))
            return
        until(lambda: os.path.exists(kept), "the kept lock once the screensaver start has passed", 20)
        passed = time.monotonic()
        assert not d.locked()
        time.sleep(3)
        if name == "input":
            d.input.key(30)
            until(lambda: not os.path.exists(kept), "the key taking the kept lock back", 3)
            time.sleep(7)
            assert not d.locked(), "locked although a key was pressed during the show"
            print("ok    a key during the show: the kept lock is gone and no lock came")
            return
        if name == "restart":
            daemon.send_signal(signal.SIGKILL)
            daemon.wait(5)
            daemon = d.spawn([POWER, "daemon"], "power2.log")
        until(d.locked, "the lock", 15)
        after = time.monotonic() - passed
        assert 6.5 < after < 11, "locked %.1f s after the screensaver start, want 8" % after
        until(lambda: not os.path.exists(kept), "the lock being seen", 5)
        print("ok    %s: locked %.1f s after the screensaver start (want 8)" % (name, after))
    except BaseException:
        for log in ("power.log", "power2.log"):
            print("----", log, "\n" + d.read(log)[-1500:])
        raise
    finally:
        d.close()


def main():
    if getpass.getuser() != "tester":
        sys.exit("run as the throwaway account 'tester' (see README.md)")
    for name in sys.argv[2:] or ["left alone", "input", "restart", "sleep"]:
        case(os.path.realpath(sys.argv[1]), name)
    print("PASS")


if __name__ == "__main__":
    main()
