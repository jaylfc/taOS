"""The program as it is run: nobody signed in, the real hooks with a made-up /proc; nothing is signalled."""
import os
import subprocess
from pathlib import Path

import pytest

from outfix import A, B, INSTALLED, desk, version  # noqa: F401
from taos_update import cli, prove, restart, status
from taos_update.config import UpdateError
from test_running import pretend


def test_one_shot_pieces_alone_are_signed_out(cfg):
    assert restart.signed_out(cfg) is True
    pretend(cfg, 1000, "taos-session", 30)
    assert restart.signed_out(cfg) is True
    pretend(cfg, 1000, "taos-bar", 11)
    assert restart.signed_out(cfg) is False


def test_install_over_ssh_as_root_with_nobody_signed_in(cfg, server, desk, monkeypatch, capsys):  # noqa: F811
    started = []
    real = subprocess.run

    def run(command, *args, **kw):
        if command[0] == "/usr/bin/systemctl":
            started.append(command[1:])
            return subprocess.CompletedProcess(command, 0)
        return real(command, *args, **kw)
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.delenv("PKEXEC_UID", raising=False)
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    monkeypatch.setattr(prove, "NOBODY", [])
    server.publish(B, 11, "second")
    cfg.proc_dir.mkdir(exist_ok=True)
    assert cli.main(["install", B], cfg) == 0
    assert version(cfg) == B[:7] and status.status(cfg)["progress"]["message"] == INSTALLED
    assert started == [["restart", "--no-block", "taos-update-trial.service"]]


def test_without_root_it_says_what_to_do(cfg, capsys, monkeypatch):
    monkeypatch.setattr(os, "geteuid", lambda: 1000)
    assert cli.main(["install", A], cfg) == 77
    assert f"sudo /usr/lib/taos/update/taos-desktop-update install {A}" in capsys.readouterr().err


def test_every_program_of_the_new_version_is_started_against_the_new_qt(cfg, tmp_path):
    tree = tmp_path / "new"
    for rel, data in (("shell/bin/taos-bar", b"\x7fELF"), ("apps/bin/taos-settings", b"\x7fELF"),
                      ("shell/bin/taos-bar.prev-x", b"\x7fELF"), ("apps/bin/script", b"#!/bin/sh\n")):
        (tree / rel).parent.mkdir(parents=True, exist_ok=True)
        (tree / rel).write_bytes(data)
    seen = []

    def run(command, **kw):
        seen.append((command[-2].rsplit("/", 1)[1], kw["env"]["LD_LIBRARY_PATH"], kw["env"]["QT_PLUGIN_PATH"]))
        return subprocess.CompletedProcess(command, 0, b"", b"")
    prove.programs(cfg, tree, as_nobody=[], run=run)
    assert sorted(s[0] for s in seen) == ["taos-bar", "taos-settings"]
    assert seen[0][1].startswith(f"{tree}/qt/lib") and seen[0][2] == f"{tree}/qt/plugins"


def test_the_package_ships_and_enables_the_sign_in_watch():
    native = Path(__file__).resolve().parents[2]
    package = native.parent / "distro/packages/taos-update"
    unit = (native / "update/systemd/taos-update-trial.service").read_text()
    assert "ExecStart=/usr/lib/taos/update/taos-desktop-update watch" in unit
    assert "ConditionPathExists=/var/lib/taos-update/unconfirmed.json" in unit
    assert "taos-update-trial.service" in (package / "stage.sh").read_text()
    for script in ("postinst", "prerm"):
        assert "taos-update-trial.service" in (package / "DEBIAN" / script).read_text()


@pytest.mark.parametrize("code,stderr,refused", [
    (127, b"taos-piece-host: cannot run --version: No such file or directory", False),     # it ran and said so
    (127, b"error while loading shared libraries: libQt6Core.so.6: cannot open shared object file", True),
    (1, b"symbol lookup error: undefined symbol: qt_thing", True)])
def test_only_the_loader_saying_so_refuses_a_shipped_program(cfg, tmp_path, code, stderr, refused):
    program = tmp_path / "new/shell/bin/taos-piece-host"
    program.parent.mkdir(parents=True)
    program.write_bytes(b"\x7fELF")

    def run(command, **kw):
        return subprocess.CompletedProcess(command, code, b"", stderr)
    if refused:
        with pytest.raises(UpdateError, match="taos-piece-host"):
            prove.programs(cfg, tmp_path / "new", as_nobody=[], run=run)
    else:
        prove.programs(cfg, tmp_path / "new", as_nobody=[], run=run)
