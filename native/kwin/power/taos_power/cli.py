# SPDX-License-Identifier: AGPL-3.0-or-later
"""The command line: the same settings the Settings page writes, without the page.

  taos-power get [key]            print the settings (JSON) or one value
  taos-power set <key> <value>    change one setting; the running service picks it up at once
  taos-power plan [--json] [--power ac|battery]   the timers these settings produce
  taos-power status [--json]      the service, the inhibits and the power source
  taos-power lock                 lock the screen now
  taos-power daemon               the idle service (the session starts it)
Values: minutes, 1h, never; require_password also takes immediately; keep_on_media and dim_before_off take on or off.
"""
import json
import sys

from . import actions, schedule, settings, state, supply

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
    plan = schedule.build(values, battery, _scale())
    if as_json:
        print(json.dumps(plan.to_json()))
        return 0
    if not plan.stages:
        print("no timers: the display stays on and nothing locks or sleeps by itself")
    for s in plan.to_json()["stages"]:
        print("after %ss idle: %s" % (s["at"], ", ".join(s["actions"])))
    return 0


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
    if not running:
        print("service: not running")
        return 0
    print("service: running (pid %d), %s" % (running["pid"], running["engine"]))
    print("timers armed: %s" % (", ".join("%gs" % (ms / 1000) for ms in running["armed_ms"]) or "none"))
    print("paused by inhibit: %s (%d held)" % ("yes" if running["paused"] else "no", len(running["inhibitors"])))
    for name, what in sorted(running["names"].items()):
        print("screensaver service %s: %s" % (name, what))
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
    if verb == "daemon":
        from .daemon import main as daemon_main
        return daemon_main()
    print(USAGE, file=sys.stderr)
    return 2
