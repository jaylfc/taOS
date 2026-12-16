#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Helper of fakeincus.sh for the display tests (FAKE_TRACK_DEVICES, FAKE_APP_HOLD). Two jobs:
#   device add|remove: proxy devices behave like incus ones. An added device shows up in the next `list` and gets a
#     stand-in forkproxy: $FAKE_PROC/<n>/cmdline, NUL separated, with the listen and connect addresses where incus puts
#     them. A removed device loses both. Deleting $FAKE_PROC/<n> is what the compositor's kill of that proxy does.
#   app: the app an `incus exec ... -- <argv>` starts. It refuses to start when its display proxy is gone (the
#     ECONNREFUSED of the real failure), then runs until it is killed inside the group ($FAKE_DIR/apps/<launch>.killed,
#     written by the fake taos-launch-kill), told to quit ($FAKE_DIR/apps/<name>.quit), or 25 s pass.
import json
import os
import sys
import time

FAKE_DIR = os.environ["FAKE_DIR"]
PROC = os.environ.get("FAKE_PROC", os.path.join(FAKE_DIR, "proc"))
LIST = os.path.join(FAKE_DIR, "list.json")


def proxies():
    out = {}
    if not os.path.isdir(PROC):
        return out
    for n in os.listdir(PROC):
        try:
            with open(os.path.join(PROC, n, "cmdline"), "rb") as f:
                out[n] = f.read().split(b"\0")
        except OSError:
            pass
    return out


def proxy_for(device_basename):
    for n, argv in proxies().items():
        for a in argv:
            if a.startswith(b"unix:") and a.endswith(b"/" + device_basename.encode()):
                return n
    return None


def device(args):
    # args: config device add <ct> <name> proxy k=v ...   |   config device remove <ct> <name>
    op, ct, name = args[2], args[3], args[4]
    with open(LIST) as f:
        cts = json.load(f)
    for c in cts:
        if c["name"] != ct:
            continue
        devs = c.setdefault("devices", {})
        if op == "add" and len(args) > 5 and args[5] == "proxy":
            kv = dict(a.split("=", 1) for a in args[6:] if "=" in a)
            devs[name] = {"type": "proxy", "listen": kv.get("listen", ""), "connect": kv.get("connect", "")}
            os.makedirs(PROC, exist_ok=True)
            n = str(100000 + len(os.listdir(PROC)) + int(time.time() * 1000) % 100000)
            while os.path.exists(os.path.join(PROC, n)):
                n = str(int(n) + 1)
            os.makedirs(os.path.join(PROC, n))
            argv = ["/usr/libexec/incus/incusd", "forkproxy", "--", "4156", "3", kv.get("listen", ""), "3333", "4",
                    kv.get("connect", ""), "1000", "1000", "0700", "1000", "1000"]
            with open(os.path.join(PROC, n, "cmdline"), "wb") as f:
                f.write(b"\0".join(a.encode() for a in argv) + b"\0")
        elif op == "remove" and name in devs:
            del devs[name]
            p = proxy_for(name)
            if p:
                for fn in os.listdir(os.path.join(PROC, p)):
                    os.remove(os.path.join(PROC, p, fn))
                os.rmdir(os.path.join(PROC, p))
    with open(LIST + ".tmp", "w") as f:
        json.dump(cts, f)
    os.replace(LIST + ".tmp", LIST)


def app(args):
    env, argv = {}, []
    i = 0
    while i < len(args):
        if args[i] == "--env" and i + 1 < len(args):
            k, _, v = args[i + 1].partition("=")
            env[k] = v
            i += 2
            continue
        if args[i] == "--":
            argv = args[i + 1:]
            break
        i += 1
    name = os.path.basename(argv[0]) if argv else "app"
    dev = os.path.basename(env.get("WAYLAND_DISPLAY", ""))
    launch = env.get("TAOS_APPGROUPS_LAUNCH", "")
    apps = os.path.join(FAKE_DIR, "apps")
    os.makedirs(apps, exist_ok=True)
    if not proxy_for(dev):
        print("Failed to connect to Wayland display: Connection refused", file=sys.stderr)
        with open(os.path.join(apps, name + ".refused"), "a") as f:
            f.write(dev + "\n")
        return 1
    with open(os.path.join(apps, name + ".json"), "w") as f:
        json.dump({"device": dev, "launch": launch, "pid": os.getpid()}, f)
    quit_file = os.path.join(apps, name + ".quit")
    killed = os.path.join(apps, launch + ".killed") if launch else None
    try:
        for _ in range(500):
            if killed and os.path.exists(killed):
                return 137
            if os.path.exists(quit_file):
                os.remove(quit_file)
                return 0
            time.sleep(0.05)
        return 99
    finally:
        os.remove(os.path.join(apps, name + ".json"))


if __name__ == "__main__":
    if sys.argv[1] == "app":
        sys.exit(app(sys.argv[2:]))
    device(sys.argv[1:])
