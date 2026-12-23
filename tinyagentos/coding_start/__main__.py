"""``taos-session-start`` serves this place; ``taos-session-start launch ID`` is what
tuiui runs for one session."""
from __future__ import annotations

import logging
import os
import sys

from tinyagentos.coding_start import launch
from tinyagentos.coding_start.controller import ADDRESS, CREDENTIAL, Line, post, read_address, signed_by_hub
from tinyagentos.coding_start.loop import Loop
from tinyagentos.coding_start.orders import Limits
from tinyagentos.coding_start.service import Service

PYTHON = "/usr/bin/python3"
_TUIUI = ("~/.local/bin/tuiui", "/usr/local/bin/tuiui", "/usr/bin/tuiui")


def _tuiui() -> str:
    return next((p for p in map(os.path.expanduser, _TUIUI) if os.access(p, os.X_OK)), "/usr/local/bin/tuiui")


def serve() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    os.environ.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    place = launch.Place.read()
    state = launch.PENDING.expanduser().parent
    launcher = [PYTHON, "-I", os.path.abspath(sys.argv[0]), "launch"]
    credential, address = CREDENTIAL.expanduser(), ADDRESS.expanduser()
    Loop(state,
         service_for=lambda place_id, owner: Service(place, state, Limits(), place_id=place_id, owner=owner,
                                                     verify=signed_by_hub, tuiui=_tuiui(), launcher=launcher),
         read_line=lambda: Line.read(credential),
         post=lambda line, path, body, timeout: post(line, read_address(address, line.port), path, body, timeout)).run()


def main(args: list[str]) -> None:
    try:
        if not args:
            serve()
        elif len(args) == 2 and args[0] == "launch":
            launch.main(args[1])
        else:
            raise SystemExit("usage: taos-session-start [launch ID]")
    except launch.NotStarted as exc:
        raise SystemExit(f"taOS could not start this: {exc}") from exc


if __name__ == "__main__":
    main(sys.argv[1:])
