"""The list a version shipped is remembered, so a piece the person took out stays out at the next update."""
import subprocess

import sessiondeb
from conftest import hand_install
from taos_update import apply, cli, components, session, status

A, B = "a" * 40, "b" * 40
ALL = "taos-bar taos-dock taos-mine"


def apt(cfg):
    """Stands in for apt and dpkg: unpacks the package into the fake root."""
    real = session._run

    def run(command, what):
        if command[0] == "dpkg-deb":
            return real(command, what)
        if "-s" not in command:
            subprocess.run(["dpkg-deb", "-x", command[-1], str(cfg.root)], check=True)
        return ""
    return run


def hooks(cfg):
    """The program's own hooks; only what would touch this machine is replaced."""
    made = cli.hooks(cfg)
    made.health, made.lost = (lambda c: (True, "")), (lambda c, step: [])
    made.out = lambda c: False          # the stand-in health is a running desktop
    return made


def listed(cfg):
    return components.listed((cfg.opt / "kwin/shell.env").read_text())


def test_a_piece_the_person_removed_stays_removed(cfg, server, tmp_path, monkeypatch):
    monkeypatch.setattr(session, "_run", apt(cfg))
    monkeypatch.setattr(session, "installed_version", lambda c: "0")
    hand_install(cfg.root)
    sessiondeb.publish(server, tmp_path, A, 10, "first", ALL)
    apply.install(cfg, A, hooks(cfg))
    assert status.read_installed(cfg)["current"]["components"] == ALL.split()
    env = cfg.opt / "kwin/shell.env"
    env.write_text('TAOS_SHELL_COMPONENTS="taos-bar taos-mine"\n')        # no dock for this person
    sessiondeb.publish(server, tmp_path, B, 11, "second", ALL)
    apply.install(cfg, B, hooks(cfg))
    assert listed(cfg) == ["taos-bar", "taos-mine"]


def test_an_update_without_a_session_package_remembers_the_list(cfg, server, tmp_path, monkeypatch):
    monkeypatch.setattr(session, "_run", apt(cfg))
    monkeypatch.setattr(session, "installed_version", lambda c: "0")
    hand_install(cfg.root)
    sessiondeb.publish(server, tmp_path, A, 10, "first", ALL)
    apply.install(cfg, A, hooks(cfg))
    server.publish(B, 11, "second")                                       # no session package in this one
    apply.install(cfg, B, hooks(cfg))
    assert status.read_installed(cfg)["current"]["components"] == ALL.split()
