#!/usr/bin/python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""run.py SAVER PLAIN PROBE [PART...] [--shots DIR]. PART: arguments open live livelocked nogrant locked monitors (default: all).

SAVER is built with TAOS_SAVER_TEST_OPTIONS, PLAIN without, PROBE is kwin/tests/saver-lock's program."""
import getpass
import os
import sys

import test_live
import test_locked
import test_open


def main():
    args = sys.argv[1:]
    shots = None
    if "--shots" in args:
        at = args.index("--shots")
        shots = args[at + 1]
        del args[at:at + 2]
        os.makedirs(shots, exist_ok=True)
    saver, plain, probe = [os.path.realpath(a) for a in args[:3]]
    password = os.environ.get("TAOS_TEST_PASSWORD")
    if not password or getpass.getuser() != "tester":
        sys.exit("run as the throwaway account 'tester' with TAOS_TEST_PASSWORD set (see native/scene/README.md)")
    parts = {
        "arguments": lambda: test_open.arguments(saver, plain),
        "open": lambda: test_open.open_picture(saver, probe, shots),
        "live": lambda: test_live.live_picture(saver, probe, shots),
        "livelocked": lambda: test_live.live_locked(saver, probe, shots),
        "nogrant": lambda: test_locked.no_permission(saver, probe),
        "locked": lambda: test_locked.locked_picture(saver, probe, password, shots),
        "monitors": lambda: [test_locked.monitors(saver, probe, m, shots) for m in ("--open", "--locked")],
    }
    failed = []
    for name in args[3:] or parts:
        print("== " + name, flush=True)
        try:
            parts[name]()
        except Exception as e:
            failed.append(name)
            print("FAIL %s: %s: %s" % (name, type(e).__name__, e), flush=True)
    print("PASS" if not failed else "FAILED: " + " ".join(failed))
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
