#!/usr/bin/env python3
"""The foundation's fake controller, extended for the Routines app.

The routes and answers are copied from tinyagentos/routes/tasks.py and
scheduler/task_scheduler.py, their faults included: every route is admin only,
PUT answers "updated" for an id that does not exist, a schedule is not checked,
and next_run is only written when a routine has come due. It adds:
  GET /__fake/calls   -> "VERB /path" of every task call, in order
  GET /__fake/rows    -> the stored routines

Controls (POST /__fake/config), beside the base ones (fail, delay_ms, delay_path):
  {"seed": "design"}   the rows of the pictures
  {"seed": "empty"}    no routine
  {"member": true}     the signed-in person is not an administrator
  {"agents": [...]}    replace the agent list
"""
import copy
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "testing"))
import fake_controller as fc  # noqa: E402

NOW = int(time.time())


def _row(i, name, schedule, command, agent=None, description="", enabled=True, last=None, nxt=None):
    return dict(id=i, name=name, agent_name=agent, schedule=schedule, command=command,
                description=description, enabled=enabled, last_run=last, next_run=nxt)


DESIGN = [
    _row(1, "Nightly backup", "0 2 * * *", "create_backup",
         description="Copy the controller's data every night and keep the last seven.",
         last=NOW - 9 * 3600, nxt=NOW + 15 * 3600),
    _row(2, "Morning brief", "0 8 * * 1-5", "summarize --last 24h", agent="mira",
         description="Read yesterday's messages and write ten lines.", last=NOW - 3 * 3600),
    _row(3, "Weekly report", "0 10 * * 1", "report --type weekly", agent="scout",
         description="What was done this week, for the Monday meeting."),
    _row(4, "Health check", "*/15 * * * *", "health-check", agent="pip", description="Ask every service."),
    _row(5, "Old clean up", "0 3 * * 0", "cleanup --older-than 30d", agent="pip",
         description="Clean up old data every week.", enabled=False, last=NOW - 40 * 86400),
]
PRESETS = [
    dict(id=1, name="Daily Memory Maintenance", description="Embed new transcripts and clean up old memories daily",
         tasks=[dict(name="Daily Embed", schedule="0 2 * * *", command="qmd embed", description="Embed new content at 2am"),
                dict(name="Memory Cleanup", schedule="0 3 * * *", command="qmd maintenance --cleanup",
                     description="Clean orphaned vectors at 3am")]),
    dict(id=2, name="Health Checks", description="Regular health monitoring tasks",
         tasks=[dict(name="Backend Ping", schedule="*/5 * * * *", command="curl -sf http://localhost:7833/health",
                     description="Check rkllama every 5 min")]),
]
AGENTS = [dict(name="mira", display_name="Mira"), dict(name="scout", display_name="Scout"),
          dict(name="pip", display_name="Pip")]


def seed(which):
    fc.state["routines"] = copy.deepcopy(DESIGN) if which == "design" else []
    fc.state["presets"] = copy.deepcopy(PRESETS)
    fc.state["agents"] = copy.deepcopy(AGENTS)
    fc.state["task_calls"] = []


class H(fc.H):
    def do_PUT(self):
        self.route("PUT")

    def send_json(self, obj, status=200, headers=()):
        if status == 200 and self.path == "/auth/login" and fc.state.get("member"):
            answer = json.loads(obj)
            obj = dict(answer, user=dict(answer.get("user", {}), is_admin=False))
        super().send_json(obj, status, headers)

    def control(self, verb, path):
        if path in ("/__fake/calls", "/__fake/rows"):
            with fc.lock:
                return self.send_json(list(fc.state["task_calls" if path.endswith("calls") else "routines"]))
        b = self.body()
        if b.get("seed"):
            with fc.lock:
                seed(b["seed"])
        for k in ("agents", "member", "presets", "routines"):
            if k in b:
                with fc.lock:
                    fc.state[k] = b[k]
        return super().control(verb, path)

    def tasks(self, verb, path):
        with fc.lock:
            fc.state.setdefault("task_calls", []).append(verb + " " + path)
        if fc.state.get("member"):
            return self.send_json({"detail": "admin privileges required"}, 403)
        b = self.body() if verb in ("POST", "PUT") else {}
        with fc.lock:
            rows, presets = fc.state["routines"], fc.state["presets"]
            if path == "/api/tasks" and verb == "GET":
                return self.send_json(sorted(rows, key=lambda r: r["name"]))
            if path == "/api/tasks" and verb == "POST":
                if not b.get("name") or not b.get("schedule") or not b.get("command"):
                    return self.send_json({"error": "name, schedule, and command are required"}, 400)
                new = max([r["id"] for r in rows] + [0]) + 1
                rows.append(_row(new, b["name"], b["schedule"], b["command"], b.get("agent_name"),
                                 b.get("description", "")))
                return self.send_json({"status": "created", "id": new})
            if path == "/api/tasks/presets" and verb == "GET":
                return self.send_json(sorted(presets, key=lambda p: p["name"]))
            apply = re.fullmatch(r"/api/tasks/presets/(\d+)/apply", path)
            if apply and verb == "POST":
                preset = next((p for p in presets if p["id"] == int(apply[1])), None)
                if not preset or not preset["tasks"]:
                    return self.send_json({"error": "Preset not found or has no tasks"}, 404)
                for t in preset["tasks"]:
                    new = max([r["id"] for r in rows] + [0]) + 1
                    rows.append(_row(new, t["name"], t["schedule"], t["command"], b.get("agent_name"),
                                     t.get("description", "")))
                return self.send_json({"status": "applied", "tasks_created": len(preset["tasks"])})
            one = re.fullmatch(r"/api/tasks/(\d+)", path)
            if one:
                i = int(one[1])
                row = next((r for r in rows if r["id"] == i), None)
                if verb == "PUT":
                    fields = {k: v for k, v in b.items()
                              if k in ("name", "schedule", "command", "description", "enabled") and v is not None}
                    if not fields:
                        return self.send_json({"error": "No fields to update"}, 400)
                    if row:
                        row.update(fields)
                    return self.send_json({"status": "updated", "id": i})
                if verb == "DELETE":
                    if not row:
                        return self.send_json({"error": "Task not found"}, 404)
                    rows.remove(row)
                    return self.send_json({"status": "deleted", "id": i})
        return self.send_json({"detail": "Not Found"}, 404)

    def r_GET(self, path, q):
        if path.startswith("/api/tasks"):
            return self.tasks("GET", path)
        if path == "/auth/me":
            user = json.loads(fc.fx("auth_me.json"))["user"]
            return self.send_json({"user": dict(user, is_admin=not fc.state.get("member"))})
        if path == "/api/agents":
            with fc.lock:
                return self.send_json(fc.state.get("agents", []))
        return super().r_GET(path, q)

    def r_POST(self, path, q):
        if path.startswith("/api/tasks"):
            return self.tasks("POST", path)
        return super().r_POST(path, q)

    def r_PUT(self, path, q):
        if path.startswith("/api/tasks"):
            return self.tasks("PUT", path)
        return self.send_json({"detail": "Not Found"}, 404)

    def r_DELETE(self, path, q):
        if path.startswith("/api/tasks"):
            return self.tasks("DELETE", path)
        return super().r_DELETE(path, q)


if __name__ == "__main__":
    fc.H = H
    seed("design")
    reset = fc.reset

    def reset_and_seed():
        reset()
        seed("design")

    fc.reset = reset_and_seed
    fc.main()
