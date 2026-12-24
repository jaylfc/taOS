"""Going back when something is wrong with the machine: every step is tried, `current` first, and the journal stays
until all of them are done."""
import errno
import os
import subprocess

import pytest

from conftest import hand_install, view
from taos_update import apply, files, status, switch
from taos_update.config import UpdateError

A, B = "a" * 40, "b" * 40
HEALTHY = apply.Hooks(health=lambda c: (True, ""), prove=lambda c, f: None, session=None, pace=lambda n: None, who={})


def hooks(**kw):
    return apply.Hooks(**{**HEALTHY.__dict__, **kw})


@pytest.fixture
def disk(cfg, monkeypatch):
    """disk["left"] = N: N more files outside the version folders can be written, then the disk is full."""
    state = {"left": None}
    real = files.write_atomic

    def write(path, data, mode=0o644):
        if state["left"] is not None and path.is_relative_to(cfg.root / "usr"):
            if state["left"] == 0:
                raise OSError(errno.ENOSPC, "No space left on device")
            state["left"] -= 1
        real(path, data, mode)

    monkeypatch.setattr(files, "write_atomic", write)
    return state


def test_a_disk_that_fills_during_the_switch_needs_nothing_written_to_go_back(cfg, server, disk):
    hand_install(cfg.root)
    before = view(cfg.root)
    server.publish(A, 10, "new")
    apply.install(cfg, A, HEALTHY)
    first = view(cfg.root)
    server.publish(B, 11, "newer")
    disk["left"] = 0                                # nothing outside can be written: nothing was changed there
    with pytest.raises(UpdateError, match="writing failed"):
        apply.install(cfg, B, HEALTHY)
    assert view(cfg.root) == first != before
    assert not switch.journal_path(cfg).exists()


@pytest.fixture
def second(cfg, server):
    hand_install(cfg.root)
    server.publish(A, 10, "new")
    apply.install(cfg, A, HEALTHY)
    server.publish(B, 11, "newer")
    return view(cfg.root), os.readlink(cfg.opt / "current")


def test_current_goes_back_although_the_files_cannot_be_written(cfg, second, disk):
    first, current = second

    def health(c):
        disk["left"] = 0                            # full from the moment the new version is tried
        return False, "taos-bar did not start"

    with pytest.raises(UpdateError, match="did not finish"):
        apply.install(cfg, B, hooks(health=health))
    assert os.readlink(cfg.opt / "current") == current
    assert view(cfg.root)["opt/taos/shell/bin/taos-bar"] == first["opt/taos/shell/bin/taos-bar"]
    assert switch.journal_path(cfg).exists(), "what could not be put back is not forgotten"
    assert [h["result"] for h in status.history(cfg)] == ["installed"]
    disk["left"] = None
    apply.recover(cfg, HEALTHY)                     # the next start
    assert view(cfg.root) == first and not switch.journal_path(cfg).exists()
    assert status.history(cfg)[0]["result"] == "recovered after an interruption"


def test_a_package_repair_that_times_out_does_not_stop_the_rest(cfg, second):
    first, current = second

    class Step:
        def save(self, undo):
            files.write_json(undo / "session.json", {})

        def apply(self, undo):
            raise UpdateError("Installing the session package failed.")

    def repair():
        raise subprocess.TimeoutExpired("dpkg", 600)

    with pytest.raises(UpdateError, match="did not finish"):
        apply.install(cfg, B, hooks(session=lambda c, m, d: Step(), repair=repair))
    assert view(cfg.root) == first and os.readlink(cfg.opt / "current") == current
    assert switch.journal_path(cfg).exists()
    apply.recover(cfg, HEALTHY)
    assert not switch.journal_path(cfg).exists()
