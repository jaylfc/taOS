"""apt is told the same, careful things every time, and what it means to do is written down first."""
from pathlib import Path

from taos_update import session

FLAGS = ("--no-remove", "--no-install-recommends", "DPkg::Lock::Timeout=")
PLAN = "Inst taos-desktop-session [1] (2 local)\nInst something-new (1 Debian)\n"


def test_the_session_step_adds_no_recommends_waits_for_the_lock_and_shows_the_plan(cfg, monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(session, "_run", lambda command, what: (calls.append(command), PLAN)[1])
    step = session.Install(cfg, Path("x.deb"), None)
    assert "something-new" in capsys.readouterr().out
    step.apply(cfg.state_dir / "undo/1")
    assert len(calls) == 2 and "-s" in calls[0] and "-s" not in calls[1]
    for command in calls:
        for flag in FLAGS:
            assert any(word.startswith(flag) for word in command), (flag, command)
