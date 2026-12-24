# SPDX-License-Identifier: AGPL-3.0-or-later
"""What is installed, what is happening, what happened. Written by root, readable by everyone."""
import json
import os
import time

from . import files
from .config import Config

IDLE = {"phase": "idle", "step": "", "percent": 0, "message": ""}


def read_installed(cfg: Config) -> dict:
    return files.read_json(cfg.state_dir / "installed.json", {"current": None, "previous": None})


def write_installed(cfg: Config, value: dict) -> None:
    files.write_json(cfg.state_dir / "installed.json", value)


def progress(cfg: Config, phase: str, step: str = "", percent: int = 0, message: str = "") -> None:
    files.write_json(cfg.state_dir / "state.json",
                     {"phase": phase, "step": step, "percent": percent, "message": message, "pid": os.getpid(),
                      "time": time.time()})


def read_progress(cfg: Config) -> dict:
    got = files.read_json(cfg.state_dir / "state.json", IDLE)
    pid = got.pop("pid", None)
    if got["phase"] == "working" and pid and not (cfg.proc_dir / str(pid)).exists():
        return {**got, "phase": "failed", "message": "The update was interrupted. It is put right at the next "
                                                     "start or the next try."}
    return got


def add_history(cfg: Config, result: str, source, target, who: dict | None = None) -> None:
    line = {"time": int(time.time()), "from": source, "to": target, "result": result, **(who or {})}
    cfg.state_dir.mkdir(parents=True, exist_ok=True)
    with open(cfg.state_dir / "history.jsonl", "a") as fh:
        fh.write(json.dumps(line) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def history(cfg: Config, limit: int = 30) -> list:
    try:
        lines = (cfg.state_dir / "history.jsonl").read_text().splitlines()
    except FileNotFoundError:
        return []
    out = []
    for line in lines[-limit:]:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue   # a line cut by a power cut
    return out[::-1]


def short(version) -> str | None:
    return version["commit"][:7] if version and version.get("commit") else None


def status(cfg: Config) -> dict:
    installed = read_installed(cfg)
    current, previous = installed.get("current"), installed.get("previous")
    return {"installed": short(current), "build": current.get("build") if current else None,
            "previous": (short(previous) or "installed by hand") if previous else None,
            "can_go_back": bool(previous), "note": installed.get("note", ""),
            "progress": read_progress(cfg), "history": history(cfg)}
