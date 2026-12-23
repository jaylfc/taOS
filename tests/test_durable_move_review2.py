"""durable_move: a leftover .moving folder is removed only when it carries our own
marker (it may hold someone else's data), and every newly created parent folder of
the target is fsync'd, not only the direct one -- or a crash can leave a renamed tree
pointing at a folder that never reached the drive.

Written red first; not run on this host (CI runs them). See work/orduod-plan.md.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from tinyagentos.storage import durable_move


def test_a_leftover_moving_folder_that_is_not_ours_is_left_alone(tmp_path, monkeypatch):
    """A .moving folder without our marker is not deleted (it may hold other data)."""
    source = tmp_path / "src"
    source.mkdir()
    (source / "f.bin").write_text("data")
    target = tmp_path / "dst"
    # A foreign leftover with our marker REMOVED: it is not ours to delete.
    staging = tmp_path / ".dst.moving"
    staging.mkdir()
    (staging / "foreign.txt").write_text("someone else's data")

    # Force the cross-device path (rename fails with EXDEV) so the staging branch runs.
    real_rename = os.rename

    def exdev_rename(a, b):
        raise OSError(18, "Invalid cross-device link")  # errno.EXDEV

    monkeypatch.setattr(durable_move.os, "rename", exdev_rename)
    # The copy still has to succeed for the move to complete; let copytree run for real
    # by only failing the FIRST rename (source->target). Track calls.
    calls = {"n": 0}

    def rename_once(a, b):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError(18, "Invalid cross-device link")
        return real_rename(a, b)

    monkeypatch.setattr(durable_move.os, "rename", rename_once)

    durable_move.move_tree(source, target)

    # The foreign leftover was NOT deleted (no marker -> not ours).
    assert staging.exists(), "a .moving folder without our marker must be left alone"
    assert (staging / "foreign.txt").exists()
    # And the move completed.
    assert target.is_dir()
    assert (target / "f.bin").read_text() == "data"


def test_a_leftover_moving_folder_that_is_ours_is_replaced(tmp_path, monkeypatch):
    """A .moving folder carrying our marker is a cut-off leftover and IS replaced."""
    source = tmp_path / "src"
    source.mkdir()
    (source / "f.bin").write_text("data")
    target = tmp_path / "dst"
    staging = tmp_path / ".dst.moving"
    staging.mkdir()
    (staging / "stale.txt").write_text("cut off earlier")
    # Our marker (whatever the fix uses) is present.
    for marker in (".taos-moving", "taos-moving.marker"):
        try:
            (staging / marker).write_text("")
        except OSError:
            pass

    real_rename = os.rename
    calls = {"n": 0}

    def rename_once(a, b):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError(18, "Invalid cross-device link")
        return real_rename(a, b)

    monkeypatch.setattr(durable_move.os, "rename", rename_once)

    durable_move.move_tree(source, target)
    assert target.is_dir()
    assert (target / "f.bin").read_text() == "data"


def test_every_newly_created_parent_folder_is_synced(tmp_path, monkeypatch):
    """move_tree syncs every newly created parent of the target, not only the direct one.

    Pinned by recording the folders _sync_dir is asked to flush: when the target sits
    several new folders deep, each of those folders must be synced.
    """
    source = tmp_path / "src"
    source.mkdir()
    (source / "f.bin").write_text("data")
    # Target is three folders deep; the parents do not exist yet.
    target = tmp_path / "a" / "b" / "c" / "dst"

    synced: list[str] = []
    real_sync = durable_move._sync_dir

    def spy_sync(path):
        synced.append(str(path))
        return real_sync(path)

    monkeypatch.setattr(durable_move, "_sync_dir", spy_sync)
    real_rename = os.rename
    calls = {"n": 0}

    def rename_once(a, b):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError(18, "Invalid cross-device link")
        return real_rename(a, b)

    monkeypatch.setattr(durable_move.os, "rename", rename_once)

    durable_move.move_tree(source, target)
    assert target.is_dir()
    # The direct parent and each newly created ancestor must all be synced.
    for folder in (target.parent, target.parent.parent, target.parent.parent.parent):
        assert str(folder) in synced, f"parent folder {folder} was not synced"
