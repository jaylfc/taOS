"""Go back with nobody signed in, and pieces that only one of the two versions has. The real hooks of the program,
a made-up /proc: nothing is signalled."""
import os

import pytest

from conftest import hand_install, release_files
from taos_update import apply, cli, layout, restart, session, status
from taos_update.config import UpdateError
from test_running import pretend

A, B = "a" * 40, "b" * 40
ME = os.getuid()         # the pretend desktop user: the sign-in trial gives its proof folder to them
SAID = "Back on the version you had before. Nobody was signed in, so it starts at the next sign-in."
HEALTHY = apply.Hooks(health=lambda c: (True, ""), prove=lambda c, f: None, session=None, pace=lambda n: None, who={})


class Cut(BaseException):
    pass


class Step:
    """A session step like the real one: it changes a file of the session package."""

    def __init__(self, cfg):
        self.cfg = cfg

    def save(self, undo):
        session.save_tree(self.cfg, undo)

    def apply(self, undo):
        (self.cfg.opt / "kwin/shell.env").write_text("new list")


def with_piece(tag, *names):
    files = release_files(tag)
    for name in names:
        files[f"opt/taos/shell/bin/{name}"] = (f"{name} {tag}".encode(), 0o755)
    return files


def updated(cfg, server, commit=A, build=10, tag="first", *pieces):
    server.publish(commit, build, tag, files=with_piece(tag, "taos-dock", *pieces))
    apply.install(cfg, commit, apply.Hooks(**{**HEALTHY.__dict__, "session": lambda c, m, d: Step(cfg)}))


@pytest.fixture
def desktop(cfg, monkeypatch):
    hand_install(cfg.root)
    sign_in = cfg.root / session.SIGN_IN
    sign_in.parent.mkdir(parents=True, exist_ok=True)
    sign_in.write_bytes(session.SAYS_SO)
    cfg.proc_dir.mkdir(exist_ok=True)
    monkeypatch.setattr(restart.restart, "__defaults__", (1, 0.05))
    monkeypatch.setattr(restart, "STEP", 0.01)
    monkeypatch.delenv("PKEXEC_UID", raising=False)


def as_root(monkeypatch):
    monkeypatch.setattr(os, "geteuid", lambda: 0)     # only for cli.main, which refuses anyone else


def is_back(cfg):
    assert layout.current_id(cfg) == "adopted"
    assert (cfg.root / "usr/local/bin/taos-settings").read_bytes() == release_files("old")["usr/local/bin/taos-settings"][0]
    assert (cfg.opt / "kwin/shell.env").read_text() == "hand edited list"
    assert status.read_installed(cfg)["current"]["commit"] is None


# ---- B1: nobody signed in
def test_go_back_over_ssh_with_nothing_running(cfg, server, desktop, monkeypatch, capsys):
    updated(cfg, server)
    as_root(monkeypatch)
    assert cli.main(["back"], cfg) == 0
    is_back(cfg)
    assert capsys.readouterr().out.strip().endswith(SAID)
    assert status.status(cfg)["progress"]["message"] == SAID


@pytest.mark.parametrize("uid", [None, str(ME)])
def test_go_back_with_only_one_shot_pieces_running(cfg, server, desktop, monkeypatch, uid):
    """Asked by the person (pkexec) or by root over ssh: a sign-in service alone is nothing to try the version with."""
    updated(cfg, server)
    pretend(cfg, ME, "taos-session", 30)
    if uid:
        monkeypatch.setenv("PKEXEC_UID", uid)
    apply.back(cfg, cli.hooks(cfg))
    is_back(cfg)


@pytest.mark.parametrize("step", ["journal", "session", "first-file", "files", "current", "health", "commit",
                                  "installed"])
def test_a_go_back_cut_half_way_is_finished_not_undone(cfg, server, desktop, monkeypatch, step):
    """A signed-out Go back is never put on trial (tsk-xnavhn point 6), so it has no `armed` checkpoint; the
    update that DOES arm a trial is cut at `armed` in test_confirm.py."""
    updated(cfg, server)

    def cut(name):
        if name == step:
            raise Cut()

    with monkeypatch.context() as patch:
        patch.setattr(apply, "at", cut)
        with pytest.raises(Cut):
            apply.back(cfg, cli.hooks(cfg))
    apply.at = apply._at
    as_root(monkeypatch)
    assert cli.main(["recover"], cfg) == 0
    is_back(cfg)


# ---- B2: a piece only one of the two versions has
def supervisors(cfg, monkeypatch, dead=()):
    """SIGTERM to a piece: its supervisor starts the program of the linked version, unless that one is `dead`."""
    ended = []

    def term(c, pid, uid):
        name = next(p.stem for p in (c.root / f"run/user/{uid}/taos-shell").glob("*.pid")
                    if p.read_text().split()[0] == str(pid))
        ended.append(name)
        if name in dead or not (c.opt / "shell/bin" / name).exists():
            (c.proc_dir / str(pid) / "status").unlink()
        else:
            pretend(c, uid, name, pid + 100, exe=f"{c.opt}/versions/{layout.current_id(c)}/shell/bin/{name}")

    monkeypatch.setattr(restart, "_term", term)
    return ended


def run(cfg, *names):
    for number, name in enumerate(names, 11):
        pretend(cfg, ME, name, number, exe=f"{cfg.opt}/versions/{layout.current_id(cfg)}/shell/bin/{name}")


def test_go_back_does_not_wait_for_a_piece_the_earlier_version_lacks(cfg, server, desktop, monkeypatch):
    updated(cfg, server, A, 10, "first", "taos-new")
    run(cfg, "taos-bar", "taos-new")
    ended = supervisors(cfg, monkeypatch)
    apply.back(cfg, cli.hooks(cfg))
    is_back(cfg)
    assert ended == ["taos-bar"], "a piece with no program to start again is left running"


def test_go_back_still_fails_for_a_piece_that_is_really_broken(cfg, server, desktop, monkeypatch):
    updated(cfg, server, A, 10, "first", "taos-new")
    run(cfg, "taos-bar", "taos-dock", "taos-new")
    (cfg.root / "opt/taos/versions/adopted/shell/bin/taos-dock").write_bytes(b"broken")
    (cfg.root / "opt/taos/versions/adopted/shell/bin/taos-dock").chmod(0o755)
    supervisors(cfg, monkeypatch, dead=["taos-dock"])
    with pytest.raises(UpdateError, match=r"\(taos-dock did not start\)"):
        apply.back(cfg, cli.hooks(cfg))
    assert layout.current_id(cfg).startswith("aaaaaaa")


def test_an_update_that_removes_a_piece_passes(cfg, server, desktop, monkeypatch):
    updated(cfg, server, A, 10, "first", "taos-gone")
    run(cfg, "taos-bar", "taos-gone")
    ended = supervisors(cfg, monkeypatch)
    server.publish(B, 11, "second", files=with_piece("second", "taos-dock"))
    apply.install(cfg, B, apply.Hooks(**{**cli.hooks(cfg).__dict__, "prove": lambda c, f: None,
                                         "session": None, "greeter": lambda c, q: None}))
    assert layout.current_id(cfg).startswith("bbbbbbb") and ended == ["taos-bar"]


def test_an_update_with_nothing_left_to_try_is_not_a_pass(cfg, server, desktop, monkeypatch):
    updated(cfg, server, A, 10, "first", "taos-gone")
    run(cfg, "taos-gone")
    ended = supervisors(cfg, monkeypatch)
    server.publish(B, 11, "second", files=with_piece("second", "taos-dock"))
    with pytest.raises(UpdateError, match="could not be tried"):
        apply.install(cfg, B, apply.Hooks(**{**cli.hooks(cfg).__dict__, "prove": lambda c, f: None,
                                             "session": None, "greeter": lambda c, q: None}))
    assert layout.current_id(cfg).startswith("aaaaaaa")
    assert ended == ["taos-gone"], "once, by the restart after going back, where its program is there again"
