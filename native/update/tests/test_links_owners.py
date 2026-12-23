"""Links outside the version folders stay links, and nothing another user can write ends up in a version."""
import os
from pathlib import Path

import pytest

from conftest import hand_install, view
from taos_update import apply

A, B = "a" * 40, "b" * 40
HEALTHY = apply.Hooks(health=lambda c: (True, ""), prove=lambda c, f: None, session=None, pace=lambda n: None, who={})


def hooks(**kw):
    return apply.Hooks(**{**HEALTHY.__dict__, **kw})


def links(cfg):
    """A wrapper that is a link to a script of one's own, and one that points nowhere (yet)."""
    (cfg.root / "srv").mkdir()
    (cfg.root / "srv/mine").write_bytes(b"#!/bin/sh\n# my own\n")
    folder = cfg.root / "usr/local/bin"
    for name, target in (("taos-settings", "../../../srv/mine"), ("taos-later", "../../../srv/not-there")):
        (folder / name).unlink(missing_ok=True)
        os.symlink(target, folder / name)
    return {name: os.readlink(folder / name) for name in ("taos-settings", "taos-later")}


def read_links(cfg):
    folder = cfg.root / "usr/local/bin"
    return {n: os.readlink(folder / n) if (folder / n).is_symlink() else "not a link"
            for n in ("taos-settings", "taos-later")}


def with_both():
    from conftest import release_files
    return {**release_files("new"), "usr/local/bin/taos-later": (b"#!/bin/sh\n# shipped now\n", 0o755)}


@pytest.mark.parametrize("how", ["failed install", "go back"])
def test_links_outside_the_version_folders_come_back_as_links(cfg, server, how):
    hand_install(cfg.root)
    before = links(cfg)
    server.publish(A, 10, "new", files=with_both())
    if how == "go back":
        apply.install(cfg, A, HEALTHY)
        assert read_links(cfg) == {"taos-settings": "not a link", "taos-later": "not a link"}
        apply.back(cfg, HEALTHY)
    else:
        with pytest.raises(apply.UpdateError):
            apply.install(cfg, A, hooks(health=lambda c: (False, "no")))
    assert read_links(cfg) == before
    assert (cfg.root / "srv/mine").read_bytes() == b"#!/bin/sh\n# my own\n"


# ---- owners and modes
SHARED = ("shell/bin/taos-dock",                  # unchanged by the release: would be linked by unpack
          "shell/bin/taos-overview-desktop",      # a local piece: carried
          "qt/lib/libQt6Core.so.6")               # adopted, then replaced


def untrusted(path: Path) -> bool:
    found = os.stat(path)
    return found.st_uid != os.geteuid() or bool(found.st_mode & 0o022)


def assert_versions_are_clean(cfg):
    bad = [str(p) for p in (cfg.opt / "versions").rglob("*") if not p.is_symlink() and p.is_file() and untrusted(p)]
    assert bad == []


def check_copied(cfg, before, spoiled):
    apply.install(cfg, A, HEALTHY)
    assert_versions_are_clean(cfg)
    for rel, inode in spoiled.items():
        assert os.stat(cfg.opt / rel).st_ino != inode, rel
    assert view(cfg.root)["opt/taos/shell/bin/taos-overview-desktop"] == before["opt/taos/shell/bin/taos-overview-desktop"]
    assert os.stat(cfg.opt / "shell/bin/taos-dock").st_mode & 0o777 == 0o755


def test_files_others_can_write_are_copied_not_linked(cfg, server):
    hand_install(cfg.root)
    spoiled = {}
    for rel in SHARED:
        os.chmod(cfg.opt / rel, 0o775 if "bin" in rel else 0o666)
        spoiled[rel] = os.stat(cfg.opt / rel).st_ino
    before = view(cfg.root)
    server.publish(A, 10, "new")
    check_copied(cfg, before, {r: i for r, i in spoiled.items() if "Qt6" not in r})


@pytest.mark.skipif(os.geteuid() != 0, reason="needs root to give files away; runs in the container")
def test_files_another_user_owns_are_copied_not_linked(cfg, server):
    hand_install(cfg.root)
    spoiled = {}
    for rel in SHARED:
        os.chown(cfg.opt / rel, 1000, 1000)
        spoiled[rel] = os.stat(cfg.opt / rel).st_ino
    before = view(cfg.root)
    server.publish(A, 10, "new")
    check_copied(cfg, before, {r: i for r, i in spoiled.items() if "Qt6" not in r})


def test_copies_of_what_cannot_be_linked_are_paced(cfg, server):
    hand_install(cfg.root)
    piece = cfg.opt / "shell/bin/taos-overview-desktop"
    piece.write_bytes(b"x" * 100_000)
    piece.chmod(0o777)
    server.publish(A, 10, "new")
    written = []
    apply.install(cfg, A, hooks(pace=written.append))
    assert written.count(100_000) == 2, "copied once when adopted and once when carried over"


# ---- the folder may be a user's: what was checked may not be what gets linked
def racing(monkeypatch, name, change):
    """`change(source)` runs just before the first link of a file called `name`: after the check, before the link."""
    real, done = os.link, []

    def link(source, dest, **kwargs):
        if Path(source).name == name and not done:
            done.append(source)
            change(Path(source))
        real(source, dest, **kwargs)

    monkeypatch.setattr(os, "link", link)
    return done


def loosened(path):
    path.chmod(0o666)


def swapped(path):
    other = path.with_name("swap")
    other.write_bytes(b"not what was checked")
    other.chmod(0o666)
    os.replace(other, path)


def linked_elsewhere(path):
    path.unlink()
    os.symlink("/etc/hostname", path)


@pytest.mark.parametrize("name,change", [("taos-overview-desktop", loosened),      # carried, then adopted
                                         ("taos-dock", loosened),                 # unchanged in the release
                                         ("taos-dock", swapped)])
def test_a_file_changed_between_the_check_and_the_link_is_not_shared(cfg, server, monkeypatch, name, change):
    hand_install(cfg.root)
    server.publish(A, 10, "new")
    done = racing(monkeypatch, name, change)
    apply.install(cfg, A, HEALTHY)
    assert done, "the race was not reached"
    assert_versions_are_clean(cfg)
    if name == "taos-dock":
        assert view(cfg.root)["opt/taos/shell/bin/taos-dock"] == b"dock unchanged"
