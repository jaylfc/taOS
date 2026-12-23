"""durable_move round 3: one lock per target, a unique staging name per run,
leftover staging removed only when its run is dead, and the drive re-checked
right before the final rename.

The round-2 staging race: two concurrent movers both picked the canonical
``.<name>.moving`` folder, and the second one's cleanup removed the first one's
in-flight copy (the lead measured three of eight timing runs losing files and
still reporting the model promoted). The fix: a per-target lock (O_CREAT|O_EXCL,
with the holder's pid so a crashed run's lock is stolen instead of wedging the
target), a ``tempfile.mkdtemp`` staging name nobody else can have picked, and a
sweep that removes leftover staging only after the lock is claimed (so no live
mover is staging). Written red first; not run on this host (CI runs them).
See work/orduod-plan.md.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from tinyagentos.storage import durable_move


def _source(tmp_path: Path, name: str = "f.bin") -> Path:
    src = tmp_path / f"src-{name}"
    src.mkdir()
    (src / name).write_text("data")
    return src


def _exdev_first_rename(monkeypatch):
    """Force the cross-device branch: the first os.rename raises EXDEV, later ones work."""
    real_rename = os.rename
    calls = {"n": 0}

    def rename_once(a, b):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError(18, "Invalid cross-device link")  # errno.EXDEV
        return real_rename(a, b)

    monkeypatch.setattr(durable_move.os, "rename", rename_once)


def test_a_live_lock_mover_refuses_to_stage_into_the_same_target(tmp_path, monkeypatch):
    """A mover that cannot claim the lock refuses; it never removes the other's staging."""
    src = _source(tmp_path)
    target = tmp_path / "dst"
    target.parent.mkdir(parents=True, exist_ok=True)
    # Another mover holds the lock (a live pid: this process).
    lock = tmp_path / ".dst.moving.lock"
    lock.write_text(str(os.getpid()))
    _exdev_first_rename(monkeypatch)

    with pytest.raises(RuntimeError, match="another move is already in progress"):
        durable_move.move_tree(src, target)
    # The source is untouched (the move was refused before staging).
    assert (src / "f.bin").exists()
    # The lock is still the other mover's.
    assert lock.exists()


def test_a_stale_lock_of_a_dead_run_is_stolen_not_wedging(tmp_path, monkeypatch):
    """A lock whose holder pid is gone is a crashed run's; the next mover steals it."""
    src = _source(tmp_path)
    target = tmp_path / "dst"
    target.parent.mkdir(parents=True, exist_ok=True)
    # A lock file naming a pid that cannot exist (a very large unused pid).
    lock = tmp_path / ".dst.moving.lock"
    lock.write_text("999999")
    _exdev_first_rename(monkeypatch)

    durable_move.move_tree(src, target)
    assert target.is_dir()
    assert (target / "f.bin").read_text() == "data"
    # The stolen lock was released by the mover that finished.
    assert not lock.exists()


def test_leftover_staging_of_a_dead_run_is_removed(tmp_path, monkeypatch):
    """A marker-carrying staging folder from a cut-off run is swept by the next mover."""
    src = _source(tmp_path)
    target = tmp_path / "dst"
    target.parent.mkdir(parents=True, exist_ok=True)
    # A cut-off leftover: our marker, a stale file inside, no lock (the run died).
    leftover = tmp_path / ".dst.moving-dead123"
    leftover.mkdir()
    (leftover / durable_move._MARKER).write_text("")
    (leftover / "stale.txt").write_text("cut off earlier")
    _exdev_first_rename(monkeypatch)

    durable_move.move_tree(src, target)
    assert target.is_dir()
    assert (target / "f.bin").read_text() == "data"
    assert not leftover.exists(), "the dead run's staging folder must be swept"


def test_a_foreign_leftover_without_our_marker_is_left_alone(tmp_path, monkeypatch):
    """A staging folder without our marker is not ours to remove, even when swept."""
    src = _source(tmp_path)
    target = tmp_path / "dst"
    target.parent.mkdir(parents=True, exist_ok=True)
    foreign = tmp_path / ".dst.moving-foreign9"
    foreign.mkdir()
    (foreign / "someone.txt").write_text("not ours")
    _exdev_first_rename(monkeypatch)

    durable_move.move_tree(src, target)
    assert target.is_dir()
    assert foreign.exists(), "a marker-less folder must not be removed"
    assert (foreign / "someone.txt").exists()


def test_copy_into_refuses_when_the_lock_is_held(tmp_path, monkeypatch):
    """copy_into honours the same per-target lock as move_tree."""
    src = _source(tmp_path)
    target = tmp_path / "dst"
    target.parent.mkdir(parents=True, exist_ok=True)
    lock = tmp_path / ".dst.moving.lock"
    lock.write_text(str(os.getpid()))

    with pytest.raises(RuntimeError, match="another move is already in progress"):
        durable_move.copy_into(src, target)
    assert not target.exists()
    assert lock.exists()


def test_the_drive_is_rechecked_right_before_the_final_rename(tmp_path, monkeypatch):
    """If the drive goes away after staging, the move is refused before the rename.

    The first require passes; the second (right before the rename) raises. The
    move must not land on the system disk and report success.
    """
    from tinyagentos.storage import connected

    src = _source(tmp_path)
    target = tmp_path / "dst"
    target.parent.mkdir(parents=True, exist_ok=True)
    _exdev_first_rename(monkeypatch)

    checks = {"n": 0}
    real_require = connected.require

    def require_then_fail(*paths):
        checks["n"] += 1
        if checks["n"] >= 2:  # the re-check before the rename
            raise connected.DriveNotConnected("drive went away")
        return real_require(*paths)

    monkeypatch.setattr(durable_move.connected, "require", require_then_fail)

    with pytest.raises(connected.DriveNotConnected):
        durable_move.move_tree(src, target)
    # The rename never happened: the target does not exist.
    assert not target.exists()
    # The staging folder was cleaned up, not left half-written.
    leftovers = list(tmp_path.glob(".dst.moving*"))
    assert not leftovers, f"staging left behind: {leftovers}"