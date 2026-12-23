#!/usr/bin/env python3
"""The foundation's fake controller plus the Projects Activity routes it lacks.

Imports native/testing/fake_controller.py (left unchanged) and wraps its handler:
  * GET /api/projects/{project_id}/activity?limit=   -> activity rows for that project
  * handle() returns False for every other path: the fake asks every tab's plugin
    and the first answer wins, so a greedy fake breaks other tabs.

Run: fake_activity.py <path to fake_controller.py>; prints `LISTENING <port>`.
"""
import importlib.util
import json
import os
import queue
import random
import select
import sys
import threading
import time

base = sys.argv[1] if len(sys.argv) > 1 else os.environ["FAKE_BASE_PY"]
spec = importlib.util.spec_from_file_location("fake_controller", base)
fc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fc)
H = fc.H
# Keep the real projects handler so /api/projects (and other tab routes) still answer:
# this fake only answers /api/projects/{id}/activity and declines everything else.
orig_r_GET = fc.H.r_GET
lock = threading.Lock()

A = {}
open_streams = {"n": 0}


def reset_act():
    A.clear()
    A.update(
        admin=True, gpus=1, workers="fixture", restart_body=None, restart_status=200,
        fail_activity=False, history_delay_ms=0, tick=0, restarts=0, history_calls=0, stream_open=0, stream_total=0,
        activity_calls=0, tasks_limits=[], drop_epoch=0, queues=[], bearer_rejected=0,
        last_history_query={}, last_stream_query={}, seq=3,
    )


reset_act()


def r_get(self, path, q):
    if path == "/auth/me" and not self.headers.get("Authorization", "").startswith("Bearer "):
        d = json.loads(fc.fx("auth_me.json"))
        d["user"]["is_admin"] = bool(A["admin"])
        return self.send_json(d)
    if path == "/api/projects":
        # delegate to the real projects fake
        return orig_r_GET(self, path, q)
    # Only handle /api/projects/{project_id}/activity?limit=100 or more
    # For every other path, return False so other tab plugins get a chance.
    if path.startswith("/api/projects/") and "/activity" in path:
        # Extract project id: /api/projects/{id}/activity
        parts = [p for p in path.split("/") if p]
        # parts: ['', 'api', 'projects', prj_id, 'activity'] or similar
        if len(parts) >= 5 and parts[1] == "api" and parts[2] == "projects" and parts[4] == "activity":
            # Check for ?limit= query parameter
            limit = q.get("limit", "")
            try:
                limit_val = int(limit) if limit else 0
            except ValueError:
                limit_val = 0
            if limit_val >= 100:
                # Return activity rows for this project
                pid = parts[3]
                with lock:
                    project = next((p for p in fc.P["projects"] if p["id"] == pid), None)
                if project:
                    activity = project.get("activity", [])
                    # Filter to the last `limit_val` entries, newest first
                    rows = activity[-limit_val:] if limit_val > 0 and limit_val <= len(activity) else activity
                    # Reverse so newest is first (the API returns oldest-first by default from DB,
                    # but we want newest-first for the UI)
                    rows = list(reversed(rows))
                    with lock:
                        A["activity_calls"] += 1
                    return self.send_json({"items": rows})
                # project not found: return empty items, not 404, so other tabs aren't blocked
                return self.send_json({"items": []})
    # For everything else, do NOT handle – let other tab plugins answer
    return False


H.r_GET = r_get
fc.main.__globals__  # noqa: the base module's main() builds the server around H
sys.argv = [base] + [a for a in sys.argv[2:]]
fc.main()
