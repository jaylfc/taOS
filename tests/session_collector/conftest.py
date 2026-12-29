"""A stand-in for ``tuiui ps --watch --json``: a real executable that prints
the lines a test appends to its feed, and exits when told to."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

_FAKE = '''#!{python}
import json, os, pathlib, sys, time
parent = os.getppid()
root = pathlib.Path({root!r})
name = "default"
args = sys.argv[1:]
if args[:1] == ["--instance"]:
    name, args = pathlib.Path(args[1]).name, args[2:]
assert args == ["ps", "--watch", "--json"], args
starts = root / (name + ".starts")
n = int(starts.read_text()) + 1 if starts.exists() else 1
starts.write_text(str(n))
feed = root / f"{{name}}-{{n}}.jsonl"
done = 0
flood = None
while os.getppid() == parent:
    lines = feed.read_text().split("\\n")[:-1] if feed.exists() else []
    for line in lines[done:]:
        try:
            msg = json.loads(line)
        except (ValueError, RecursionError):
            msg = None
        if isinstance(msg, dict) and "exit" in msg:
            sys.exit(msg["exit"])
        if isinstance(msg, dict) and "flood" in msg:
            flood = msg["flood"]
            continue
        print(line, flush=True)
    done = len(lines)
    if flood is not None:
        print(flood, flush=True)
    time.sleep(0.02)
'''


class FakeTuiui:
    def __init__(self, root: Path):
        self.root = root
        self.path = root / "tuiui"
        self.path.write_text(_FAKE.format(python=sys.executable, root=str(root)))
        self.path.chmod(0o700)

    def say(self, *lines: dict, run: int = 1, instance: str = "default") -> None:
        with (self.root / f"{instance}-{run}.jsonl").open("a") as f:
            f.write("".join(json.dumps(line) + "\n" for line in lines))

    def raw(self, line: str, run: int = 1, instance: str = "default") -> None:
        with (self.root / f"{instance}-{run}.jsonl").open("a") as f:
            f.write(line + "\n")

    def starts(self, instance: str = "default") -> int:
        marker = self.root / f"{instance}.starts"
        return int(marker.read_text() or 0) if marker.exists() else 0


def hello(pid=410, started=88123, instance="/run/user/1000/tuiui-sentinel-user"):
    return {"event": "hello", "proto": 12, "mode": "poll", "instance": instance,
            "server": {"pid": pid, "started": started}}


def app_line(app_id=1, **over):
    row = {
        "id": app_id, "pid": 4100, "cmd": "bash", "args": ["--sentinel-arg"], "alive": True,
        "age_secs": 5, "cols": 80, "rows": 24, "group": "bash", "launch_name": "bash",
        "label": "sentinel label", "app_title": "sentinel title", "user_renamed": False,
        "on_desktop": True, "minimized": False,
        "claude": {"session_id": "sentinel-session", "name": "sentinel name"},
        "name": "sentinel", "cwd": "/srv/sentinel-user/started-here", "state": "working",
        "state_since": 1_798_000_000_123, "waiting_for": "sentinel question",
        "answers_unmatched": [], "started": 812345, "tool": "claude", "tool_pid": 4101,
        "tool_started": 812399, "tool_cwd": "/srv/sentinel-user/website",
    }
    row.update(over)
    return {"event": "app", "app": row}


READY = {"event": "ready"}


@pytest.fixture
def fake_tuiui(tmp_path):
    root = tmp_path / "fake-tuiui"
    root.mkdir()
    return FakeTuiui(root)


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A temporary HOME, for tests of what is written into a home."""
    from tinyagentos.session_collector import limits_setup

    root = tmp_path / "home"
    root.mkdir()
    monkeypatch.setenv("HOME", str(root))
    monkeypatch.delenv("TAOS_LIMITS_LINE", raising=False)
    monkeypatch.setattr(limits_setup, "_said", set())  # "said once" is per test
    return root
