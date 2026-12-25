#!/usr/bin/python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stands in for taos-saver-host. It writes what happens to it into the test's call log. The file `mode`
beside the log picks how it misbehaves: hang (stops saying it drew), silent (never does), die, ignore-term."""
import os
import signal
import sys
import time

LOG = "@LOG@"


def say(what):
    with open(LOG, "a") as f:
        f.write("picture %s %s\n" % (what, " ".join(sys.argv[1:])))


def main():
    try:
        with open(os.path.join(os.path.dirname(LOG), "mode")) as f:
            mode = f.read().strip()
    except OSError:
        mode = ""
    if mode == "ignore-term":
        signal.signal(signal.SIGTERM, lambda *a: say("term"))
    else:
        signal.signal(signal.SIGTERM, lambda *a: (say("term"), os._exit(0)))
    with open(os.path.join(os.path.dirname(LOG), "picture.pid"), "w") as f:
        f.write(str(os.getpid()))
    with open(os.path.join(os.path.dirname(LOG), "picture.env"), "w") as f:
        f.write("\n".join(sorted(os.environ)))
    say("start")
    if mode == "die":
        time.sleep(0.5)
        say("died")
        sys.exit(1)
    for frame in range(10000):
        if mode != "silent" and not (mode == "hang" and frame > 2):
            try:
                print("drew", flush=True)
            except OSError:
                if mode != "ignore-term":       # in this mode only kill -9 may end it, not a closed pipe
                    raise
        time.sleep(0.4)


if __name__ == "__main__":
    main()
