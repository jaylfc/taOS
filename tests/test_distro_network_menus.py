"""No screen says who manages a connection: the source strings and the package."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
NATIVE = REPO / "native"
FACES = [
    NATIVE / "shell/bar/qml/NetMenuBody.qml",
    *sorted((NATIVE / "shell/quicksettings/qml").glob("*.qml")),
    NATIVE / "apps/settings/qml/NetworkPage.qml",
    *sorted((NATIVE / "shell/bar/src").glob("nm*")),
    *sorted((NATIVE / "shell/bar/src").glob("network*")),
    *sorted((NATIVE / "shell/bar/src").glob("external*")),
]
# names on the system bus, not words anybody reads
BUS_NAME = re.compile(r"org\.freedesktop\.|^/org/freedesktop/|^(GetManagedObjects|ObjectManager)$|ObjectManager$")


def strings(path: Path):
    code = re.sub(r"(?m)^\s*//.*$|\s//[^\"']*$", "", path.read_text(encoding="utf-8"))
    return re.findall(r'"((?:[^"\\\n]|\\.)*)"', code)


@pytest.mark.parametrize("path", FACES, ids=lambda p: p.name)
def test_noStringSpeaksOfManaging(path):
    bad = [s for s in strings(path)
           if re.search(r"manag|another program|asking for permission", s, re.I) and not BUS_NAME.search(s)]
    assert not bad


def test_packageShipsNoPermissionToTakeOverACable():
    package = REPO / "distro/packages/taos-desktop-session"
    assert not list(package.rglob("my.taos.network.policy"))


def test_rootKeepsTakeCableAndUndoCable():
    text = (REPO / "distro/packages/taos-desktop-session/usr/sbin/taos-network").read_text(encoding="utf-8")
    assert "take-cable)" in text and "undo-cable)" in text
