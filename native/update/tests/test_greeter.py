"""The login screen runs on /opt/taos/qt, which an update switches: it is tried against the new Qt first."""
import os

import pytest

from conftest import hand_install, view
from taos_update import apply, prove, status
from taos_update.config import UpdateError

A = "a" * 40
HOOKS = apply.Hooks(health=lambda c: (True, ""), prove=lambda c, f: None, session=None, pace=lambda n: None, who={})


@pytest.fixture
def login(cfg, server, tmp_path, monkeypatch):
    """A hand installed desktop with a stand-in greeter; returns what sets its behaviour."""
    monkeypatch.setattr(prove, "NOBODY", [], raising=False)          # the tests are not root
    monkeypatch.setattr(prove, "GREETER_SECONDS", 1, raising=False)
    hand_install(cfg.root)
    server.publish(A, 10, "new")
    greeter = cfg.opt / "greeter/bin/taos-greeter"
    greeter.parent.mkdir(parents=True)

    def behaves(body):
        greeter.write_text(f"#!/bin/sh\nenv >{tmp_path}/env; echo \"$@\" >{tmp_path}/args\n"
                           f"cat \"$LD_LIBRARY_PATH/libQt6Core.so.6\" >{tmp_path}/qt\n{body}\n")
        greeter.chmod(0o755)

    return behaves


@pytest.mark.parametrize("body", ["exit 1", "exit 0", "echo 'main.qml:3 module \"QtQuick.Shapes\" is not installed' >&2; exec sleep 30",
                                  "echo 'QQmlApplicationEngine failed to load component' >&2; exec sleep 30"])
def test_a_greeter_that_the_new_qt_breaks_stops_the_update(cfg, login, body):
    login(body)
    before = view(cfg.root)
    with pytest.raises(UpdateError, match="login screen"):
        apply.install(cfg, A, HOOKS)
    assert view(cfg.root) == before and not (cfg.opt / "current").is_symlink()
    assert not (cfg.opt / "shell").is_symlink() and status.read_installed(cfg)["current"] is None


def test_a_greeter_that_keeps_running_is_tried_with_the_new_qt(cfg, login, tmp_path):
    login("exec sleep 30")
    apply.install(cfg, A, HOOKS)
    assert (tmp_path / "qt").read_bytes() == b"qt new"
    assert (tmp_path / "args").read_text().split() == ["--demo"]
    env = dict(line.split("=", 1) for line in (tmp_path / "env").read_text().splitlines())
    new = env["LD_LIBRARY_PATH"].removesuffix("/lib")
    assert env["QT_PLUGIN_PATH"] == f"{new}/plugins" and env["QML_IMPORT_PATH"] == f"{new}/qml"
    assert env["QT_QPA_PLATFORM"] == "offscreen" and "/versions/" in new
    assert env["HOME"] != os.environ.get("HOME")


def test_a_desktop_without_the_native_greeter_still_updates(cfg, server):
    hand_install(cfg.root)
    server.publish(A, 10, "new")
    apply.install(cfg, A, HOOKS)
    assert status.status(cfg)["installed"] == A[:7]
