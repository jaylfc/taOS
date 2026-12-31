# SPDX-License-Identifier: AGPL-3.0-or-later
"""The shell component list belongs to the VERSION, not to the person's copy of kwin/shell.env.

A list equal to one we ever shipped is replaced by the new version's. A list of the person's own is kept, and
pieces new in this version are added. Names in /etc/taos/components-off (one per line) are never added back."""
import re

_LIST = re.compile(r'^TAOS_SHELL_COMPONENTS="?([^"\n]*)"?[ \t]*$', re.M)
_NAME = re.compile(r"^([A-Za-z_][A-Za-z_0-9]*)=", re.M)
_HEAD, _BR, _WD = "taos-kwin-bridge", "taos-kwin-wallpaper", "taos-window-session-hook"

# every value found in the history of native/kwin/**/shell.env, the released branches included
SHIPPED = frozenset(" ".join(v.split()) for v in (
    f"{_HEAD} taos-bar taos-launcher",
    f"{_HEAD} {_BR} taos-bar taos-launcher",
    f"{_HEAD} {_BR} taos-bar taos-dock taos-launcher {_WD}",
    f"{_HEAD} {_BR} taos-bar taos-dock taos-launcher taos-power {_WD}",
    f"{_HEAD} {_BR} taos-bar taos-dock taos-launcher taos-power taos-desktop-icons {_WD}",
    f"{_HEAD} {_BR} taos-bar taos-dock taos-launcher taos-power taos-desktop-icons taos-notifyd taos-toasts {_WD}",
    f"{_HEAD} {_BR} taos-bar taos-overview-desktop taos-dock taos-launcher taos-power {_WD}",
    f"{_HEAD} {_BR} taos-bar taos-overview-desktop taos-dock taos-launcher taos-power taos-desktop-icons {_WD}",
    f"{_HEAD} {_BR} taos-bar taos-overview-desktop taos-dock taos-launcher taos-power taos-desktop-icons "
    f"taos-notifyd taos-toasts {_WD}",
    f"{_HEAD} {_BR} taos-bar taos-overview-desktop taos-dock taos-launcher taos-power taos-desktop-icons "
    f"taos-notifyd taos-pilld taos-toasts {_WD}",
))


def listed(text: str) -> list:
    found = _LIST.findall(text)
    return found[-1].split() if found else []


def merge(old: str | None, new: str, previous: list | None, off: set) -> str:
    if old is None or not listed(new):
        return new
    mine, theirs = listed(old), listed(new)
    if " ".join(mine) in SHIPPED or mine == previous:
        result = theirs
    else:
        result = mine + [c for c in theirs if c not in mine and c not in (previous or mine)]
    line = f'TAOS_SHELL_COMPONENTS="{" ".join(c for c in result if c not in off)}"'
    out = _LIST.sub(lambda m: line, old) if mine else f"{old.rstrip()}\n{line}\n"
    have = set(_NAME.findall(out))
    extra = [ln for ln in new.splitlines() if (m := _NAME.match(ln)) and m.group(1) not in have]
    return "".join([out.rstrip("\n"), "\n", *[f"{ln}\n" for ln in extra]])
