"""A desktop whose running version a sign-in has confirmed, and updates to it with nobody signed in. Hooks stand in for
everything that would touch a running system."""
import os

import pytest

from conftest import hand_install
from journalfix import record
from taos_update import apply, session, signins, status

A, B, C = "a" * 40, "b" * 40, "c" * 40
INSTALLED = "Installed. It starts at the next sign-in."
STARTED = "It started at the sign-in."
WENT_BACK = "It did not start at the sign-in, so the desktop went back to what you had."


class Step:
    """A session step like the real one: it changes a file of the session package and keeps a sign-in file."""
    def __init__(self, cfg, tag):
        self.cfg, self.tag = cfg, tag

    def save(self, undo):
        session.save_tree(self.cfg, undo)

    def apply(self, undo):
        (self.cfg.opt / "kwin/shell.env").write_text(self.tag)


class Calls(list):
    def hook(self, name, result=None):
        def called(*args):
            self.append((name, *args[1:]))
            return result
        return called


def hooks(cfg, calls, tag=None, out=True, **over):
    given = dict(health=calls.hook("health", (True, "")), prove=lambda c, f: None, greeter=calls.hook("greeter"),
                 session=(lambda c, m, d: Step(cfg, tag)) if tag else None, pace=lambda n: None, who={},
                 out=lambda c: out, programs=calls.hook("programs"), watch=calls.hook("watch"),
                 desktop=lambda c: None if out else os.getuid())
    return apply.Hooks(**{**given, **over})


def update(cfg, server, commit, build, tag, out=True, kwin=True, **over):
    calls = Calls()
    server.publish(commit, build, tag)
    apply.install(cfg, commit, hooks(cfg, calls, tag if kwin else None, out, **over))
    return calls


def sign_in(cfg, uid=None):
    (cfg.state_dir / "confirm" / str(os.getuid() if uid is None else uid)).write_text("")


@pytest.fixture
def desk(cfg, server, monkeypatch):
    """Version A, installed while signed in and confirmed by a sign-in: the last one a person is known to have got."""
    hand_install(cfg.root)
    said = cfg.root / session.SIGN_IN
    said.parent.mkdir(parents=True, exist_ok=True)
    said.write_bytes(session.SAYS_SO)
    monkeypatch.setattr(session, "_uid_to_name", lambda uid: "testuser")
    monkeypatch.setattr(signins, "read_boot_id", lambda c: "boot-1")          # the start the updates happen in
    monkeypatch.setattr(signins, "journal_cursor", lambda c: "cursor-1")
    update(cfg, server, A, 10, "first", out=False)
    sign_in(cfg)
    assert session.boot_check(cfg) is False


def version(cfg):
    return status.status(cfg)["installed"]


def kwin(cfg):
    return (cfg.opt / "kwin/shell.env").read_text()


def results(cfg):
    return [line["result"] for line in status.history(cfg)]


def opened(mono=1000, **kw):
    return record("user_session_opened", mono=mono, seq=mono, **kw)


def closed(mono=2000, **kw):
    return record("user_session_closed", mono=mono, seq=mono, **kw)


def greeter_up(minutes):
    return [record("greeter_session_opened", mono=0, seq=1),
            record("greeter_session_closed", mono=minutes * 60_000_000, seq=2)]


def journal(*records):
    return lambda cfg, boot_id, after=None: list(records)


def restarts(cfg, *boots):
    """Each start after the update: the log of the start before it, then what recover does at boot."""
    return [session.boot_check(cfg, journal=journal(*lines), boot_id=f"boot-{n}") for n, lines in enumerate(boots, 2)]
