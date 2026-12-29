"""The scratch folder of a program root tries as `nobody`: nothing planted in it can make root write elsewhere."""
import contextlib
import os
import tempfile

import pytest

from conftest import hand_install
from taos_update import apply, prove

A = "a" * 40
HOOKS = apply.Hooks(health=lambda c: (True, ""), prove=lambda c, f: None, session=None, pace=lambda n: None, who={})


def plant(monkeypatch, victim):
    """What a local user watching /tmp can do the moment the folder appears."""
    real = tempfile.TemporaryDirectory

    @contextlib.contextmanager
    def watched(*args, **kwargs):
        with real(*args, **kwargs) as tmp:
            os.symlink(victim, os.path.join(tmp, "log"))
            yield tmp

    monkeypatch.setattr(prove.tempfile, "TemporaryDirectory", watched)


def greeter(cfg, monkeypatch, tmp_path, body):
    monkeypatch.setattr(prove, "NOBODY", [])
    monkeypatch.setattr(prove, "GREETER_SECONDS", 1)
    binary = cfg.opt / "greeter/bin/taos-greeter"
    binary.parent.mkdir(parents=True, exist_ok=True)
    binary.write_text(f"#!/bin/sh\n{body}\n")
    binary.chmod(0o755)


def test_a_link_planted_in_the_greeters_folder_is_not_written_through(cfg, server, tmp_path, monkeypatch):
    victim = tmp_path / "victim"
    victim.write_text("precious")
    hand_install(cfg.root)
    server.publish(A, 10, "new")
    greeter(cfg, monkeypatch, tmp_path, "echo noise; exec sleep 30")
    plant(monkeypatch, victim)
    apply.install(cfg, A, HOOKS)
    assert victim.read_text() == "precious"


@pytest.mark.parametrize("which", ["greeter", "local piece"])
def test_only_the_one_user_can_write_the_folder(cfg, tmp_path, monkeypatch, which):
    seen = tmp_path / "mode"
    record = f'stat -c %a "$HOME" >{seen}'
    if which == "greeter":
        greeter(cfg, monkeypatch, tmp_path, f"{record}; exec sleep 30")
        prove.greeter(cfg, cfg.opt / "qt")
    else:
        piece = cfg.root / "v/bin/taos-mine"
        piece.parent.mkdir(parents=True)
        piece.write_bytes(b"\x7fELF")
        prove.prove(cfg, [piece], as_nobody=["sh", "-c", record, "--"])
    assert seen.read_text().strip() == "700"
