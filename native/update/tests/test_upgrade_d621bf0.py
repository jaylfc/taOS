# SPDX-License-Identifier: AGPL-3.0-or-later
"""The updater that judges a new version is the one already installed. These tests let the code published in d621bf0
(fixtures/updater-d621bf0, byte for byte) judge the pieces of this tree, and the updater of this tree too, with real
supervisors and real scripts in a private root.

On 28 December 2026 every update from d621bf0 went back with "taos-kwin-wallpaper did not start": the wallpaper had
become a Python script, which that updater cannot see."""
import os
import subprocess

import pieces
import pytest
from test_running import process

from taos_update import layout, restart

OLD_WALLPAPER = pieces.FIXTURE / "taos-kwin-wallpaper"
NEW_WALLPAPER = pieces.script_pieces()[pieces.WALLPAPER]
NEW_LIST = pieces.listed(pieces.NATIVE / "kwin/profiles/desktop/shell.env")
OLD_LIST = [n for n in NEW_LIST if n != "taos-pilld"]
SCRIPTS = {"taos-kwin-bridge", pieces.HOOK}      # the d621bf0 updater has never seen these two
HOSTED = "/shell/bin/taos-piece-host"
UPDATERS = {"d621bf0": pieces.updater_d621bf0(), "this": restart}


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return pieces.build(tmp_path_factory.mktemp("built"))


@pytest.fixture
def desk(cfg, tmp_path, built):
    made = pieces.Desktop(cfg, tmp_path, built)
    yield made
    made.stop()


@pytest.fixture(params=UPDATERS)
def judge(request):
    return UPDATERS[request.param]


def version(desk, vid, names, wallpaper, host):
    """Install a version the way an update does: the version folder, the session files, then `current`."""
    if not (desk.cfg.opt / f"versions/{vid}").exists():
        desk.programs(desk.cfg.opt / f"versions/{vid}", names, host)
    desk.session_files(wallpaper)
    layout.point_current(desk.cfg, vid)
    for name in ("shell", "qt"):
        if not (desk.cfg.opt / name).is_symlink():
            os.symlink(f"current/{name}", desk.cfg.opt / name)


def signed_in(desk, names):
    desk.start(names)
    assert pieces.until(lambda: set(restart.running(desk.cfg, desk.uid)) >= {"taos-bar", "taos-power"})
    assert pieces.until(lambda: all(desk.pid(n) for n in names))
    assert pieces.until(lambda: "python" in desk.exe(pieces.WALLPAPER) or "/taos-" in desk.exe(pieces.WALLPAPER), 15)
    return {n: desk.pid(n) for n in names}


def judged(desk, judge):
    return judge.restart(desk.cfg, desk.uid, settle=20, stay=3)


def test_the_fixture_is_the_published_code():
    """Ends no process, so it runs wherever the history is there."""
    found = subprocess.run(["git", "-C", str(pieces.NATIVE), "cat-file", "-e", "d621bf0"], capture_output=True)
    if found.returncode:
        pytest.skip("a shallow checkout has no d621bf0")
    for name, path in (("restart.py", "update/taos_update/"), ("config.py", "update/taos_update/"),
                       ("taos-kwin-wallpaper", "kwin/wallpaper/")):
        published = subprocess.run(["git", "-C", str(pieces.NATIVE), "show", f"d621bf0:native/{path}{name}"],
                                   capture_output=True, check=True).stdout
        assert (pieces.FIXTURE / name).read_bytes() == published


@process
def test_what_went_wrong_is_seen_here_too(desk):
    """The same update without the program that stands in for the script: the message of 28 December."""
    version(desk, "one", OLD_LIST, OLD_WALLPAPER, host=False)
    signed_in(desk, OLD_LIST)
    version(desk, "two", NEW_LIST, NEW_WALLPAPER, host=False)
    assert judged(desk, UPDATERS["d621bf0"]) == (False, "taos-kwin-wallpaper did not start")
    assert "python" in desk.exe(pieces.WALLPAPER), "and it was running all the time"


@process
def test_from_d621bf0_forward_back_and_forward_again(desk, judge):
    version(desk, "one", OLD_LIST, OLD_WALLPAPER, host=False)
    first = signed_in(desk, OLD_LIST)
    assert pieces.until(lambda: desk.exe(pieces.WALLPAPER) == "/opt/taos/kwin/bin/taos-kwin-swaybg")
    seen = set(OLD_LIST) if judge is restart else set(OLD_LIST) - SCRIPTS
    assert set(judge.checkable(desk.cfg, desk.uid)) == seen

    version(desk, "two", NEW_LIST, NEW_WALLPAPER, host=True)
    assert judged(desk, judge) == (True, "")
    second = {n: desk.pid(n) for n in OLD_LIST}
    assert {n for n in OLD_LIST if second[n] != first[n]} == seen
    assert desk.exe(pieces.WALLPAPER) == f"/opt/taos/versions/two{HOSTED}"
    assert desk.exe("taos-bar") == "/opt/taos/versions/two/shell/bin/taos-bar"

    # Go back: that version has no taos-piece-host, so the wallpaper is left as it is until the next sign-in
    version(desk, "one", OLD_LIST, OLD_WALLPAPER, host=False)
    assert judged(desk, judge) == (True, "")
    third = {n: desk.pid(n) for n in OLD_LIST}
    assert {n for n in OLD_LIST if third[n] != second[n]} == seen - {pieces.WALLPAPER}
    assert desk.exe("taos-bar") == "/opt/taos/versions/one/shell/bin/taos-bar"

    version(desk, "two", NEW_LIST, NEW_WALLPAPER, host=True)
    assert judged(desk, judge) == (True, "")
    assert desk.pid(pieces.WALLPAPER) != third[pieces.WALLPAPER]
    assert desk.exe(pieces.WALLPAPER) == f"/opt/taos/versions/two{HOSTED}"


@process
def test_from_a_version_whose_wallpaper_is_a_plain_script(desk, judge):
    """ffcf68c, and a d621bf0 computer after the update that went back: the wallpaper runs as Python."""
    version(desk, "one", NEW_LIST, NEW_WALLPAPER, host=False)
    signed_in(desk, NEW_LIST)
    assert pieces.until(lambda: "python" in desk.exe(pieces.WALLPAPER))
    version(desk, "two", NEW_LIST, NEW_WALLPAPER, host=True)
    assert judged(desk, judge) == (True, "")
    if judge is restart:
        assert desk.exe(pieces.WALLPAPER) == f"/opt/taos/versions/two{HOSTED}"


@process
def test_a_fresh_install_takes_its_next_update(desk, judge, monkeypatch):
    """Plain folders and no version yet, as the installer leaves them; then the first update from there."""
    desk.programs(desk.cfg.opt, NEW_LIST, host=True)
    desk.session_files(NEW_WALLPAPER)
    before = signed_in(desk, NEW_LIST)
    assert pieces.until(lambda: desk.exe(pieces.WALLPAPER) == f"/opt/taos{HOSTED}")
    desk.programs(desk.cfg.opt / "versions/next", NEW_LIST, host=True)
    monkeypatch.setattr(os, "sync", lambda: None)      # the whole machine's disks, minutes on a busy one
    layout.adopt(desk.cfg)
    desk.session_files(NEW_WALLPAPER)
    layout.point_current(desk.cfg, "next")
    assert judged(desk, judge) == (True, "")
    assert desk.pid(pieces.WALLPAPER) != before[pieces.WALLPAPER]
    assert desk.exe(pieces.WALLPAPER) == f"/opt/taos/versions/next{HOSTED}"
