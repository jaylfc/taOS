"""The new session package stays on trial until a real sign-in says it started: who writes that, and which builds
can be trusted to."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import hand_install
from taos_update import apply, fetch, session, status
from taos_update.config import UpdateError

NATIVE = Path(__file__).resolve().parents[2]
SHELL_SESSION = NATIVE / "shell/taos-shell-session"
KWIN_SESSION = NATIVE / "kwin/session/taos-kwin-session"


def script(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/bin/sh\n{body}\n")
    path.chmod(0o755)


def test_restarting_the_pieces_is_not_a_sign_in(tmp_path):
    """native/restart-desktop-pieces.sh runs `taos-shell-session start` in a session that was already there."""
    confirm = tmp_path / "confirm"
    confirm.mkdir()
    env = {"PATH": "/usr/bin:/bin", "XDG_RUNTIME_DIR": str(tmp_path), "TAOS_SHELL_ENV_FILE": str(tmp_path / "none"),
           "TAOS_SHELL_COMPONENTS": " ", "TAOS_SHELL_NO_SSO": "1", "TAOS_SHELL_NO_PLUGINS": "1",
           "TAOS_SHELL_NO_AGENT": "1", "TAOS_SHELL_NO_FIRST_RUN": "1", "TAOS_UPDATE_CONFIRM_DIR": str(confirm)}
    subprocess.run(["sh", str(SHELL_SESSION), "start"], env=env, check=True, timeout=30)
    assert list(confirm.iterdir()) == []


def sign_in(tmp_path, confirm, shell_session="exit 0"):
    """taos-kwin-session inner, as KWin starts it. The stand-in `sleep` logs the session out again."""
    stubs = tmp_path / "stubs"
    script(stubs / "taos-shell-session", shell_session)
    script(stubs / "sleep", "kill -TERM $PPID")
    script(tmp_path / "prefix/bin/taos-kwin-display", "exit 0")
    env = {"PATH": f"{stubs}:/usr/bin:/bin", "XDG_RUNTIME_DIR": str(tmp_path), "TAOS_KWIN_TEST": "1",
           "TAOS_KWIN_PREFIX": str(tmp_path / "prefix"), "TAOS_UPDATE_CONFIRM_DIR": str(confirm)}
    subprocess.run(["sh", str(KWIN_SESSION), "inner"], env=env, timeout=30, check=False)


def test_a_sign_in_that_starts_the_shell_confirms(tmp_path):
    confirm = tmp_path / "confirm"
    confirm.mkdir()
    sign_in(tmp_path, confirm)
    assert [p.name for p in confirm.iterdir()] == [str(os.getuid())]


def test_a_sign_in_whose_shell_does_not_start_does_not_confirm(tmp_path):
    confirm = tmp_path / "confirm"
    confirm.mkdir()
    sign_in(tmp_path, confirm, shell_session="exit 1")
    assert list(confirm.iterdir()) == []


def session_deb(tmp_path, kwin_session: bytes) -> Path:
    tree = tmp_path / "pkg"
    (tree / "DEBIAN").mkdir(parents=True)
    (tree / "DEBIAN/control").write_text("Package: taos-desktop-session\nVersion: 2\nArchitecture: all\n"
                                         "Maintainer: x\nDescription: x\n")
    (tree / "opt/taos/kwin/bin").mkdir(parents=True)
    (tree / "opt/taos/kwin/bin/taos-kwin-session").write_bytes(kwin_session)
    subprocess.run(["dpkg-deb", "--root-owner-group", "-b", str(tree), str(tmp_path / "s.deb")], check=True,
                   capture_output=True)
    return tmp_path / "s.deb"


def offered(cfg, monkeypatch, deb):
    real = session._run
    monkeypatch.setattr(session, "installed_version", lambda c: "1")
    monkeypatch.setattr(fetch, "large", lambda url, path, sha, pace: shutil.copy(deb, path))
    monkeypatch.setattr(session, "_run", lambda command, what: real(command, what) if command[0] == "dpkg-deb" else "")
    manifest = {"release": "native-x", "session_deb": {"name": "s.deb", "sha256": "0", "version": "2"}}
    return session.step(cfg, manifest, cfg.root, None)


def test_a_session_package_that_cannot_confirm_is_refused(cfg, tmp_path, monkeypatch):
    """Build 422: installed, never confirmed, and put back at the third boot despite successful sign-ins."""
    deb = session_deb(tmp_path, b"#!/bin/sh\ntaos-shell-session start\n")
    with pytest.raises(UpdateError, match="cannot confirm"):
        offered(cfg, monkeypatch, deb)


def test_the_session_this_tree_builds_can_confirm(cfg, tmp_path, monkeypatch):
    assert isinstance(offered(cfg, monkeypatch, session_deb(tmp_path, KWIN_SESSION.read_bytes())), session.Install)


# ---- the boot guard over whole installs
A, B = "a" * 40, "b" * 40
HEALTHY = apply.Hooks(health=lambda c: (True, ""), prove=lambda c, f: None, session=None, pace=lambda n: None, who={})


class Step:
    """A session step that changes one file of the session package, like the real one."""

    def __init__(self, cfg, tag):
        self.cfg, self.tag = cfg, tag

    def save(self, undo):
        session.save_tree(self.cfg, undo)

    def apply(self, undo):
        (self.cfg.opt / "kwin/shell.env").write_text(self.tag)


def update(cfg, server, commit, build, tag, uid=None):
    server.publish(commit, build, tag)
    apply.install(cfg, commit, apply.Hooks(**{**HEALTHY.__dict__, "session": lambda c, m, d: Step(cfg, tag),
                                              "desktop": lambda c: os.getuid() if uid is None else uid}))


def kwin(cfg):
    return (cfg.opt / "kwin/shell.env").read_text()


def sign_in_as(cfg, name=None):
    (cfg.state_dir / "confirm" / str(os.getuid() if name is None else name)).write_text("")


def boots(cfg, count=3):
    return [session.boot_check(cfg) for _ in range(count)]


@pytest.fixture
def desktop(cfg):
    hand_install(cfg.root)
    sign_in = cfg.root / session.SIGN_IN
    sign_in.parent.mkdir(parents=True, exist_ok=True)
    sign_in.write_bytes(session.SAYS_SO)


def test_a_second_update_before_any_sign_in_keeps_the_good_copy(cfg, server, desktop):
    update(cfg, server, A, 10, "first")
    update(cfg, server, B, 11, "second")
    assert True in boots(cfg) and kwin(cfg) == "hand edited list"


def test_a_sign_in_between_makes_the_first_the_good_copy(cfg, server, desktop):
    update(cfg, server, A, 10, "first")
    sign_in_as(cfg)
    update(cfg, server, B, 11, "second")
    assert True in boots(cfg) and kwin(cfg) == "first"


class Cut(BaseException):
    pass


def cut_at(monkeypatch, step):
    def at(name):
        if name == step:
            raise Cut()
    monkeypatch.setattr(apply, "at", at)


def test_a_cut_after_commit_still_leaves_the_package_on_trial(cfg, server, desktop, monkeypatch):
    cut_at(monkeypatch, "commit")
    with pytest.raises(Cut):
        update(cfg, server, A, 10, "first")
    assert status.status(cfg)["installed"] == A[:7]
    assert True in boots(cfg) and kwin(cfg) == "hand edited list"


def test_a_cut_between_arming_and_commit_goes_back_and_disarms(cfg, server, desktop, monkeypatch):
    cut_at(monkeypatch, "armed")
    with pytest.raises(Cut):
        update(cfg, server, A, 10, "first")
    assert status.status(cfg)["installed"] is None and kwin(cfg) == "hand edited list"
    assert not (cfg.state_dir / "unconfirmed.json").exists()


def test_going_back_over_the_only_untried_package_ends_its_trial(cfg, server, desktop):
    update(cfg, server, A, 10, "first")
    apply.back(cfg, HEALTHY)
    assert kwin(cfg) == "hand edited list" and not (cfg.state_dir / "unconfirmed.json").exists()


@pytest.mark.parametrize("forge", ["someone else's name", "not the owner", "a link"])
def test_only_the_desktop_users_own_file_counts(cfg, server, desktop, forge):
    other = os.getuid() + 1
    update(cfg, server, A, 10, "first", uid=other if forge == "not the owner" else None)
    if forge == "someone else's name":
        sign_in_as(cfg, other)
    elif forge == "not the owner":
        sign_in_as(cfg, other)                  # named for the desktop user, made by somebody else
    else:
        os.symlink("/proc/self/stat", cfg.state_dir / "confirm" / str(os.getuid()))
    assert True in boots(cfg) and kwin(cfg) == "hand edited list"
