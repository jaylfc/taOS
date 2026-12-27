# SPDX-License-Identifier: AGPL-3.0-or-later
"""The command line: the same settings the Settings page writes, without the page.

  taos-power get [key]            print the settings (JSON) or one value
  taos-power set <key> <value>    change one setting; the running service picks it up at once
  taos-power plan [--json] [--power ac|battery]   the timers these settings produce
  taos-power status [--json]      the service, the inhibits and the power source
  taos-power lock                 lock the screen now
  taos-power picture <file.png>   save what the screensaver shows now, also while locked (never the desktop)
  taos-power daemon               the idle service (the session starts it)
Values: minutes, 1h, never; require_password also takes immediately; keep_on_media and dim_before_off take on or off.
beam_cpu (one, cores, off) and beam_gpu, beam_ram, beam_disk, beam_net, beam_core (on, off): the orbs the screensaver shows.
saver_start is when the screensaver starts (never: no screensaver). require_password counts from that or from the
display turning off, whichever is first.
"""
import json
import sys

from . import actions, saver, schedule, settings, state, still, supply

USAGE = __doc__


def _scale():
    from .daemon import scale
    return scale()


def cmd_get(args):
    values, err = settings.load()
    if err:
        print("taos-power: " + err, file=sys.stderr)
    if args:
        if args[0] not in values:
            print("taos-power: unknown setting %r" % args[0], file=sys.stderr)
            return 2
        print(json.dumps(values[args[0]]))
    else:
        print(json.dumps(values, indent=2, sort_keys=True))
    return 0


def cmd_set(args):
    if len(args) != 2:
        print("usage: taos-power set <key> <value>", file=sys.stderr)
        return 2
    try:
        value = settings.parse(args[0], args[1])
    except ValueError as e:
        print("taos-power: %s" % e, file=sys.stderr)
        return 2
    try:
        settings.store(args[0], value)
    except OSError as e:
        print("taos-power: could not save: %s" % e, file=sys.stderr)
        return 1
    return 0


def cmd_plan(args):
    values, err = settings.load()
    as_json = "--json" in args
    source = args[args.index("--power") + 1] if "--power" in args and args.index("--power") + 1 < len(args) else None
    if source not in (None, "ac", "battery"):
        print("usage: taos-power plan [--json] [--power ac|battery]", file=sys.stderr)
        return 2
    battery = supply.on_battery() if source is None else source == "battery"
    # No screensaver lock is promised unless the running service counts it.
    lock = state.screensaver_lock(state.read()) if values["saver_start"] else "counted"
    if lock != "counted":
        values, _ = settings.load(saver=False)
    plan = schedule.build(values, battery, _scale())
    if as_json:
        why = {"sign in": {"needs_sign_in": True}, "not connected": {"not_connected": True}}.get(lock, {})
        print(json.dumps(dict(plan.to_json(), **why)))
        return 0
    if lock != "counted":
        print(_no_promise_note(lock, values))
    if not plan.stages:
        print("no timers: the display stays on and nothing locks or sleeps by itself")
    for s in plan.to_json()["stages"]:
        print("after %ss idle: %s" % (s["at"], ", ".join(s["actions"])))
    return 0


def _no_promise_note(lock, old):
    """Why no screensaver lock is promised (`lock` from state.screensaver_lock). `old` is the settings as read
    without the screensaver."""
    never = "The display stays on, so the screen never locks by itself. " if not old["display_off"] else ""
    if lock == "not connected":
        return never + ("The screen timer is not connected, so the screensaver start does not count towards the "
                        "lock yet.")
    return never + ("Sign out and in once: the running screen timer does not count the screensaver start yet "
                    "(or none is running).")


def _idle_picture(values):
    """One line: when the screensaver starts and what follows it. (Not called "screensaver": that is the D-Bus name.)"""
    show, delay, off = values["saver_start"], values["require_password"], values["display_off"]
    if not show:
        return "idle picture: off"
    password = "no password" if delay < 0 else "password at once" if delay == 0 else "password %d min later" % delay
    display = "display off after %d min" % off if off else "display stays on"
    return "idle picture: after %d min, %s, %s" % (show, password, display)


def cmd_status(args):
    values, err = settings.load()
    running = state.read()
    info = {"has_battery": supply.has_battery(), "on_battery": supply.on_battery(), "settings": values,
            "settings_error": err, "service": running}
    if "--json" in args:
        print(json.dumps(info, indent=2, sort_keys=True))
        return 0
    print("power source: %s" % ("battery" if info["on_battery"] else "mains" if info["has_battery"] else "mains (no battery)"))
    if err:
        print("settings file: %s" % err)
    lock = state.screensaver_lock(running) if values["saver_start"] else "counted"
    if lock != "counted":
        print("idle picture: after %d min is set, but it does not lock the screen yet" % values["saver_start"])
        print(_no_promise_note(lock, settings.load(saver=False)[0]))
    else:
        print(_idle_picture(values))
    if values["saver_start"] and saver.program() is None:
        print("no picture program installed")
    if not running:
        print("service: not running")
        return 0
    print("service: running (pid %d), %s" % (running["pid"], running["engine"]))
    lock = running.get("lock") or {}
    if lock.get("unconfirmed", 0) > 1:
        print("lock: asked for, but the screen is not locked (asked %d times, again every 5 s)" % lock["unconfirmed"])
    elif lock.get("due_in") is not None:
        print("lock due in %d s (the screensaver start has passed)" % lock["due_in"])
    print("timers armed: %s" % (", ".join("%gs" % (ms / 1000) for ms in running["armed_ms"]) or "none"))
    print("paused by inhibit: %s (%d held)" % ("yes" if running["paused"] else "no", len(running["inhibitors"])))
    for name, what in sorted(running["names"].items()):
        print("screensaver service %s: %s" % (name, what))
    # List each held request with video/other status
    for held in running.get("inhibitors", []):
        tag = "video" if held.get("video") else "other"
        reason = held.get("reason") or ""
        print("  inhibit: %s (%s: %s)" % (held["application"], tag, reason[:40]))
    return 0


def main(argv):
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(USAGE)
        return 0 if argv else 2
    verb, rest = argv[0], argv[1:]
    if verb == "get":
        return cmd_get(rest)
    if verb == "set":
        return cmd_set(rest)
    if verb == "plan":
        return cmd_plan(rest)
    if verb == "status":
        return cmd_status(rest)
    if verb == "lock":
        return 0 if actions.run(["loginctl", "lock-session"]) is not None else 1
    if verb == "picture":
        return still.command(rest)
    if verb == "daemon":
        from .daemon import main as daemon_main
        return daemon_main()
    print(USAGE, file=sys.stderr)
    return 2
