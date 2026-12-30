"""A stateful fake of the ``incus`` CLI, to sit behind ``tinyagentos.containers._run``.

It keeps containers (project, status, instance config, snapshots), answers the
commands Remove, Restore and Purge send, and can be told to fail at a named
command. It is deliberately strict: a command without ``--project`` only sees
the client's default project, unsetting a key that is not set is an error, and
``incus project set`` is refused (and recorded), as for the ``taos`` user.
"""
from __future__ import annotations

import asyncio
import json

DEFAULT_PROJECT = "user-988"


class FakeIncus:
    def __init__(self, snapshots_allowed: bool = True) -> None:
        self.snapshots_allowed = snapshots_allowed
        self.containers: dict[str, dict] = {}
        self.calls: list[list[str]] = []
        self._rules: list[dict] = []
        # Names that get a stopped container the first time they are listed.
        self.appear = lambda: []

    # -- setup -------------------------------------------------------------
    def add(self, name: str, status: str = "Running", autostart: str | None = "true",
            project: str = DEFAULT_PROJECT) -> dict:
        config = {} if autostart is None else {"boot.autostart": autostart}
        box = {"project": project, "status": status, "config": config, "snapshots": set()}
        self.containers[name] = box
        return box

    def fail(self, command: str, mode: str = "error", contains: str | None = None,
             times: int | None = None, output: str = "Error: injected failure") -> None:
        """Fail *command* (e.g. ``"snapshot create"``). Modes: ``error``,
        ``timeout``, ``missing`` (no incus binary), ``noop`` (exit 0, nothing
        happens), ``garbage`` (exit 0, not the expected JSON)."""
        self._rules.append({"command": command, "mode": mode, "contains": contains,
                            "times": times, "output": output})

    def heal(self) -> None:
        self._rules = []

    def ran(self, *words: str) -> list[list[str]]:
        """Every recorded call whose arguments after ``incus`` start with *words*."""
        return [c for c in self.calls if c[1:1 + len(words)] == list(words)]

    # -- the command runner ------------------------------------------------
    async def run(self, cmd: list[str], timeout: int = 120) -> tuple[int, str]:
        cmd = list(cmd)
        self.calls.append(cmd)
        args = cmd[1:]
        project = DEFAULT_PROJECT
        if "--project" in args:
            at = args.index("--project")
            project = args[at + 1]
            del args[at:at + 2]
        joined = " ".join(args)
        for rule in self._rules:
            if not (joined == rule["command"] or joined.startswith(rule["command"] + " ")):
                continue
            if rule["contains"] and rule["contains"] not in joined:
                continue
            if rule["times"] is not None:
                if rule["times"] <= 0:
                    continue
                rule["times"] -= 1
            if rule["mode"] == "timeout":
                raise asyncio.TimeoutError()
            if rule["mode"] == "missing":
                raise FileNotFoundError("incus")
            if rule["mode"] == "noop":
                return 0, ""
            if rule["mode"] == "garbage":
                return 0, '{"not": "a list"}'
            return 1, rule["output"]
        return self._dispatch(args, project)

    def _box(self, name: str, project: str) -> dict | None:
        box = self.containers.get(name)
        return box if box and box["project"] == project else None

    def _dispatch(self, args: list[str], project: str) -> tuple[int, str]:
        verb = args[0]
        if verb == "list":
            for name in self.appear():
                if name not in self.containers:
                    self.add(name, status="Stopped")
            return 0, json.dumps([
                {"name": n, "project": b["project"], "status": b["status"],
                 "config": dict(b["config"])}
                for n, b in self.containers.items()
            ])
        if verb == "project":
            return 1, "Error: not authorized"
        if verb == "config":
            box = self._box(args[2], project)
            if box is None:
                return 1, "Error: Instance not found"
            if args[1] == "set":
                key, sep, value = args[3].partition("=")
                box["config"][key] = value if sep else args[4]
                return 0, ""
            if args[1] == "unset":
                if args[3] not in box["config"]:
                    return 1, f"Error: Can't unset key '{args[3]}', it's not currently set"
                del box["config"][args[3]]
                return 0, ""
            return 0, box["config"].get(args[3], "")
        if verb == "snapshot":
            box = self._box(args[2], project)
            if box is None:
                return 1, "Error: Instance not found"
            if args[1] == "create":
                if not self.snapshots_allowed:
                    return 1, f'Error: Project "{project}" doesn\'t allow for snapshot creation'
                box["snapshots"].add(args[3])
                return 0, ""
            if args[1] == "restore":
                if args[3] not in box["snapshots"]:
                    return 1, "Error: Snapshot not found"
                return 0, ""
            return 0, ""
        if verb in ("stop", "start", "delete", "rename", "exec", "export"):
            if verb == "export":
                return 0, ""
            name = args[1]
            box = self._box(name, project)
            if box is None:
                return 1, "Error: Instance not found"
            if verb == "stop":
                if box["status"] == "Stopped":
                    return 1, "Error: The instance is already stopped"
                box["status"] = "Stopped"
            elif verb == "start":
                if box["status"] == "Running":
                    return 1, "Error: The instance is already running"
                box["status"] = "Running"
            elif verb == "delete":
                del self.containers[name]
            elif verb == "rename":
                if args[2] in self.containers:
                    return 1, "Error: Name already in use"
                self.containers[args[2]] = self.containers.pop(name)
            return 0, ""
        return 1, f"Error: fake incus does not know {' '.join(args)}"
