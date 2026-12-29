"""The owner's computer on 29 December: the package database names a newer session package than the files on disk
(a restore puts files back, not dpkg's number), and the last run is marked failed. The next install must work."""
import subprocess

import pytest

import sessiondeb
from conftest import hand_install
from outfix import INSTALLED, Calls, hooks
from taos_update import apply, fetch, session, signins, status

A, B = "a" * 40, "b" * 40
LISTED = "taos-bar taos-dock"


@pytest.fixture
def restored(cfg, server, tmp_path, monkeypatch):
    """Returns what builds that state; `says` is whether the files that were put back can report a sign-in."""
    def make(says: bool, offered: int):
        hand_install(cfg.root)
        said = cfg.root / session.SIGN_IN
        said.parent.mkdir(parents=True, exist_ok=True)
        said.write_bytes(session.SAYS_SO if says else b"#!/bin/sh\n# r724\n")
        server.publish(A, 724, "first")
        apply.install(cfg, A, hooks(cfg, Calls(), out=False))
        cfg.state_dir.joinpath("session-files-restored").touch()
        status.progress(cfg, "failed", message="The new version did not work, so the desktop went back.")
        sessiondeb.publish(server, tmp_path, B, offered, "second", LISTED)
        monkeypatch.setattr(session, "installed_version", lambda c: "765")
        monkeypatch.setattr(signins, "read_boot_id", lambda c: "boot-1")
        monkeypatch.setattr(signins, "journal_cursor", lambda c: "cursor-1")
        real_run, real_large = session._run, fetch.large

        def run(command, what):
            if command[0] == "dpkg-deb":
                return real_run(command, what)
            if "-s" not in command:          # apt: unpack the package into the fake root
                subprocess.run(["dpkg-deb", "-x", command[-1], str(cfg.root)], check=True)
            return ""
        monkeypatch.setattr(session, "_run", run)
        monkeypatch.setattr(fetch, "large", real_large)
    return make


@pytest.mark.parametrize("out", [True, False])
@pytest.mark.parametrize("says", [True, False])
@pytest.mark.parametrize("offered", [765, 780])      # the very package dpkg names, and a newer one
def test_the_next_install_brings_the_session_files_back(cfg, restored, out, says, offered):
    restored(says, offered)
    calls = Calls()
    given = hooks(cfg, calls, out=out)
    given.session = lambda c, m, d: session.step(c, m, d, lambda n: None, None)
    apply.install(cfg, B, given)
    assert status.status(cfg)["installed"] == B[:7]
    assert session.SAYS_SO in (cfg.root / session.SIGN_IN).read_bytes()
    assert not (cfg.state_dir / "session-files-restored").exists()
    progress = status.status(cfg)["progress"]
    assert progress["phase"] == "done" and progress["message"] == (INSTALLED if out else "Update installed.")
