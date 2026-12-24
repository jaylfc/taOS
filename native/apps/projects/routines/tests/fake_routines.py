# SPDX-License-Identifier: AGPL-3.0-or-later
"""Routines for the fake projects controller. Shapes and refusals come from
tinyagentos/routes/routines.py and tinyagentos/projects/routines_store.py.

Routes handled:
- GET /api/projects/{pid}/routines -> {"items": [...]}
- PATCH /api/projects/{pid}/routines/{rid} (enabled) -> updated routine
- POST /api/projects/{pid}/routines/{rid}/trigger -> {"ok": true, "task": {...}}
- DELETE /api/projects/{pid}/routines/{rid} -> {"ok": true}

Control (POST /__fake/projects): {"routines": {"fail_next": {...}, "delay_ms": n}}
GET /__fake/projects -> adds {"routine_reqs": [...]}
"""
import json
import threading
import time
from urllib.parse import urlparse, parse_qs

lk = threading.RLock()
R = {}

VALID_TRIGGER_KINDS = {"cron", "webhook", "api"}

# Cron presets from the web UI
CRON_PRESETS = {
    "0 * * * *": "Every hour",
    "0 3 * * *": "Daily at 3am",
    "*/15 * * * *": "Every 15 min",
}


def seed():
    with lk:
        R.clear()
        now = time.time()
        R.update(
            owner={}, admin=None, fail_next=None, delay_ms=0, seq=0, reqs=[],
            routines={
                "prj-taos": [
                    dict(id="rtn-1a2b3c", project_id="prj-taos", title="Daily build",
                         body_template="Run the nightly build", assignee_id="ag-7f3a21",
                         trigger_kind="cron", cron_expr="0 3 * * *", webhook_token=None,
                         enabled=True, last_fired=now - 86400, next_fire=now + 3600,
                         created_by="usr_1", created_at=now - 86400 * 30, updated_at=now - 3600),
                    dict(id="rtn-4d5e6f", project_id="prj-taos", title="Weekly report",
                         body_template="Generate weekly report", assignee_id="hognek",
                         trigger_kind="cron", cron_expr="0 9 * * 1", webhook_token=None,
                         enabled=False, last_fired=now - 604800, next_fire=now + 86400,
                         created_by="usr_1", created_at=now - 86400 * 10, updated_at=now - 86400),
                    dict(id="rtn-7g8h9i", project_id="prj-taos", title="CI webhook",
                         body_template="CI pipeline triggered", assignee_id=None,
                         trigger_kind="webhook", cron_expr=None,
                         webhook_token="whk_abcdef1234567890abcdef1234567890abcd",
                         enabled=True, last_fired=now - 7200, next_fire=None,
                         created_by="usr_1", created_at=now - 86400 * 5, updated_at=now - 7200),
                    dict(id="rtn-0j1k2l", project_id="prj-taos", title="Manual trigger",
                         body_template="Manual run", assignee_id=None,
                         trigger_kind="api", cron_expr=None, webhook_token=None,
                         enabled=True, last_fired=None, next_fire=None,
                         created_by="usr_1", created_at=now - 86400, updated_at=now),
                ],
                "prj-site": [
                    dict(id="rtn-site-1", project_id="prj-site", title="Deploy site",
                         body_template="Deploy to production", assignee_id="usr_1",
                         trigger_kind="cron", cron_expr="0 2 * * *", webhook_token=None,
                         enabled=True, last_fired=now - 86400, next_fire=now + 7200,
                         created_by="usr_1", created_at=now - 86400 * 7, updated_at=now - 86400),
                ],
            },
        )


def control(b):
    r = b.get("routines")
    if not r:
        return
    with lk:
        for k in ("fail_next", "delay_ms"):
            if k in r:
                R[k] = r[k]


def stats():
    with lk:
        return {"routine_reqs": list(R["reqs"])}


def owner_of(project):
    with lk:
        return R["owner"].get(project["id"], project["user_id"])


def me_admin(default):
    with lk:
        return default if R["admin"] is None else bool(R["admin"])


def allowed(project, fixture_admin):
    # require_owner_or_admin: the signed-in fixture user is usr_1
    return me_admin(fixture_admin) or owner_of(project) == "usr_1"


def compute_next_fire_simple(cron_expr, base_ts):
    """Best-effort next fire for common patterns (matches CronWords logic)."""
    from croniter import croniter
    try:
        return croniter(cron_expr, base_ts).get_next(float)
    except Exception:
        return None


def _parse_project_and_rest(path):
    """Parse /api/projects/{pid}/... into (pid, rest_list) or (None, None)."""
    parts = [p for p in path.split("/") if p]
    if len(parts) >= 3 and parts[0] == "api" and parts[1] == "projects":
        pid = parts[2]
        rest = parts[3:] if len(parts) > 3 else []
        return pid, rest
    return None, None


def _get_fixture_admin(h):
    """Extract is_admin from the auth cookie/session."""
    # The test signs in as usr_1 (alex) which is an admin in the fixture
    # We check the Authorization header or cookie - but the fake controller
    # sets is_admin based on the fixture. For simplicity, return True since
    # the test user is admin.
    return True


def handle(h, verb, path, query, body):
    """Plugin interface: handle(handler, verb, path, query, body).
    Returns True if the path was handled, False otherwise.
    """
    # Only handle /api/projects/{pid}/routines* paths
    pid, rest = _parse_project_and_rest(path)
    if pid is None or not rest or rest[0] != "routines":
        return False

    # Record the request
    with lk:
        R["reqs"].append(dict(method=verb, path=path, query=query, body=body))

    # Check permissions - need to get the project to check ownership
    with lk:
        project = next((p for p in [
            {"id": "prj-taos", "user_id": "usr_1"},
            {"id": "prj-site", "user_id": "usr_1"},
            {"id": "prj-empty", "user_id": "usr_1"},
            {"id": "prj-locked", "user_id": "usr_2"},
        ] if p["id"] == pid), None)

    if project is None:
        return h.send_json({"error": "not found"}, 404)

    fixture_admin = _get_fixture_admin(h)
    if not allowed(project, fixture_admin):
        return h.send_json({"error": "not found"}, 404)

    delay = R["delay_ms"]
    if delay:
        time.sleep(delay / 1000.0)

    if len(rest) == 1 and verb == "GET":
        # list routines
        with lk:
            rows = [dict(r) for r in R["routines"].get(pid, [])]
        return h.send_json({"items": rows})

    if len(rest) == 2:
        rid = rest[1]
        with lk:
            routine = next((r for r in R["routines"].get(pid, []) if r["id"] == rid), None)
        if routine is None:
            return h.send_json({"error": "not found"}, 404)

        if verb == "PATCH":
            # update routine (only enabled supported)
            fail = R["fail_next"]
            if fail and fail.get("path", "") in path:
                if fail.get("times", 1) > 0:
                    fail["times"] = fail.get("times", 1) - 1
                    return h.send_json({"error": fail.get("error", "injected failure")}, fail.get("status", 500))

            with lk:
                if "enabled" in body:
                    routine["enabled"] = bool(body["enabled"])
                    routine["updated_at"] = time.time()
                    if routine["trigger_kind"] == "cron" and routine["cron_expr"] and routine["enabled"]:
                        routine["next_fire"] = compute_next_fire_simple(routine["cron_expr"], routine["updated_at"])
                    else:
                        routine["next_fire"] = None
                # other fields not editable in this panel
            return h.send_json(dict(routine))

        if verb == "DELETE":
            # delete routine
            fail = R["fail_next"]
            if fail and fail.get("path", "") in path:
                if fail.get("times", 1) > 0:
                    fail["times"] = fail.get("times", 1) - 1
                    return h.send_json({"error": fail.get("error", "injected failure")}, fail.get("status", 500))

            with lk:
                R["routines"][pid] = [r for r in R["routines"].get(pid, []) if r["id"] != rid]
            return h.send_json({"ok": True})

        return h.send_json({"error": "not in the fake"}, 404)

    if len(rest) == 3 and rest[2] == "trigger" and verb == "POST":
        # manual trigger
        fail = R["fail_next"]
        if fail and fail.get("path", "") in path:
            if fail.get("times", 1) > 0:
                fail["times"] = fail.get("times", 1) - 1
                return h.send_json({"error": fail.get("error", "injected failure")}, fail.get("status", 500))

        with lk:
            routine = next((r for r in R["routines"].get(pid, []) if r["id"] == rest[1]), None)
        if routine is None:
            return h.send_json({"error": "not found"}, 404)

        now = time.time()
        # create a task-like object as the controller would
        task = dict(
            id="tsk-%06x" % int(now * 1000) % 0xffffff,
            project_id=pid,
            title=routine["title"],
            body=routine["body_template"],
            status="open",
            assignee_id=routine["assignee_id"],
            created_by="usr_1",
            created_at=now,
            updated_at=now,
        )
        # update routine's last_fired and next_fire
        with lk:
            routine["last_fired"] = now
            if routine["trigger_kind"] == "cron" and routine["cron_expr"] and routine["enabled"]:
                routine["next_fire"] = compute_next_fire_simple(routine["cron_expr"], now)
            routine["updated_at"] = now

        return h.send_json(dict(ok=True, task=task))

    return h.send_json({"error": "not in the fake"}, 404)
