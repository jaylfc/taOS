"""CLI for taOS idle engine: `taos-idle status|inhibit|preview|set`."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from tinyagentos.idle import IdleEngine


def _data_dir() -> Path:
    env = os.environ.get("TAOS_DATA_DIR")
    if env:
        return Path(env)
    return Path("data")


def _engine() -> IdleEngine:
    return IdleEngine(data_dir=_data_dir())


def _print(obj) -> None:
    if isinstance(obj, (dict, list)):
        print(json.dumps(obj, indent=2, default=str))
    else:
        print(obj)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="taos-idle", description="taOS idle/screensaver control")
    sub = parser.add_subparsers(dest="command", required=True)

    p_status = sub.add_parser("status", help="Show idle status")
    p_status.set_defaults(func=lambda args: _status(args))

    p_inhibit = sub.add_parser("inhibit", help="Inhibit idle for N minutes")
    p_inhibit.add_argument("reason", help="Reason")
    p_inhibit.add_argument("minutes", type=int, help="Minutes")
    p_inhibit.set_defaults(func=lambda args: _inhibit(args))

    p_preview = sub.add_parser("preview", help="Preview a saver")
    p_preview.add_argument("saver", help="Saver name")
    p_preview.set_defaults(func=lambda args: _preview(args))

    p_set = sub.add_parser("set", help="Set a key")
    p_set.add_argument("key", help="Setting key")
    p_set.add_argument("value", help="Value")
    p_set.set_defaults(func=lambda args: _set(args))

    args = parser.parse_args(argv)
    try:
        rc = args.func(args)
        return 0 if rc is None else int(rc)
    except Exception as e:
        print(f"taos-idle: {e}", file=sys.stderr)
        return 1


def _status(args):
    eng = _engine()
    _print(eng.status())
    return 0


def _inhibit(args):
    eng = _engine()
    eng.inhibit(args.reason, args.minutes)
    _print({"ok": True})
    return 0


def _preview(args):
    eng = _engine()
    eng.preview(args.saver)
    _print({"saver": eng.saver})
    return 0


def _set(args):
    eng = _engine()
    # coerce
    val = args.value
    try:
        if "." in val:
            val = float(val)
        else:
            val = int(val)
    except ValueError:
        if val.lower() in ("true", "false", "on", "off", "yes", "no"):
            val = val.lower() in ("true", "on", "yes")
    eng.set(args.key, val)
    _print({"ok": True})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
