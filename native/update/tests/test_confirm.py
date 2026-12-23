"""The new session package stays on trial until a real sign-in says it started: who writes that, and which builds
can be trusted to."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from taos_update import fetch, session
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
