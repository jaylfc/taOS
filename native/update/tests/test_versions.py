"""Version folders are named by commit and build, and one that anything may still use is never removed."""
import os

import pytest

from conftest import hand_install, view
from taos_update import apply, layout, status
from taos_update.config import UpdateError

A, B = "a" * 40, "b" * 40
HEALTHY = apply.Hooks(health=lambda c: (True, ""), prove=lambda c, f: None, session=None, pace=lambda n: None, who={})


def hooks(**kw):
    return apply.Hooks(**{**HEALTHY.__dict__, **kw})


@pytest.fixture
def installed(cfg, server):
    hand_install(cfg.root)
    server.publish(A, 10, "new")
    apply.install(cfg, A, HEALTHY)
    return os.readlink(cfg.opt / "current")


def running_from(cfg, folder, pid=77):
    maps = cfg.proc_dir / str(pid) / "maps"
    maps.parent.mkdir(parents=True, exist_ok=True)
    maps.write_text(f"7f00 r-xp 0 0 0 {folder}/apps/bin/taos-settings\n")


def test_the_same_commit_built_again_leaves_the_live_folder_alone(cfg, server, installed):
    assert installed == f"versions/{A[:7]}-10"
    live = cfg.opt / installed
    inode = os.stat(live / "shell/bin/taos-bar").st_ino
    first = view(cfg.root)
    server.publish(A, 11, "rebuilt")
    with pytest.raises(UpdateError):
        apply.install(cfg, A, hooks(health=lambda c: (False, "no")))     # "goes back" must mean the old files
    assert os.readlink(cfg.opt / "current") == installed and view(cfg.root) == first
    assert os.stat(live / "shell/bin/taos-bar").st_ino == inode


def test_going_back_and_updating_again_keeps_the_folder_open_apps_use(cfg, server, installed):
    server.publish(B, 11, "newer")
    apply.install(cfg, B, HEALTHY)
    newer = cfg.opt / os.readlink(cfg.opt / "current")
    running_from(cfg, newer)                                              # an app opened on the newer version
    apply.back(cfg, HEALTHY)
    held = os.stat(newer / "apps/bin/taos-settings").st_ino
    apply.install(cfg, B, HEALTHY)
    assert os.stat(newer / "apps/bin/taos-settings").st_ino == held, "removed under a running app"
    now = os.readlink(cfg.opt / "current")
    assert now != f"versions/{newer.name}" and view(cfg.root)["opt/taos/shell/bin/taos-bar"] == b"bar newer"
    assert status.read_installed(cfg)["current"]["id"] == now.removeprefix("versions/")


def test_folders_with_the_old_names_still_work(cfg, server, installed):
    """An install made by the updater before this change: folder and record named by the commit alone."""
    os.rename(cfg.opt / installed, cfg.opt / "versions" / A[:7])
    layout.point_current(cfg, A[:7])
    record = status.read_installed(cfg)
    record["current"]["id"] = A[:7]
    status.write_installed(cfg, record)
    first = view(cfg.root)
    server.publish(B, 11, "newer")
    apply.install(cfg, B, HEALTHY)
    assert (cfg.opt / "versions" / A[:7]).is_dir()
    apply.back(cfg, HEALTHY)
    assert os.readlink(cfg.opt / "current") == f"versions/{A[:7]}" and view(cfg.root) == first
