# SPDX-License-Identifier: AGPL-3.0-or-later
"""Routines for the fake projects controller. Shapes and refusals come from
tinyagentos/routes/routines.py and tinyagentos/projects/routines_store.py.

Routes handled:
- GET /api/projects/{pid}/routines -> {"items": [...]}
- POST /api/projects/{pid}/routines -> the new routine
- PATCH /api/projects/{pid}/routines/{rid} (changed fields only) -> the routine
- POST /api/projects/{pid}/routines/{rid}/trigger -> {"ok": true, "task": {...}}
- DELETE /api/projects/{pid}/routines/{rid} -> {"ok": true}

The trigger kind of an existing routine cannot be changed: the route ignores it.

Control (POST /__fake/projects): {"routines": {"fail_next": {...}, "delay_ms": n}}
GET /__fake/projects -> adds {"routine_reqs": [...]}
"""
import json
import secrets
import threading
import time

lk = threading.RLock()
R = {}

VALID_TRIGGER_KINDS = {"cron", "webhook", "api"}

# Five cron fields: minute, hour, day-of-month, month, day-of-week.
_CRON_RANGES = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 6))


def valid_cron(expr):
    """True for a simple five-field expression where every field is `*`, a number in
    range, or `*/n`. Everything else is a bad pattern the controller refuses."""
    f = (expr or "").split()
    if len(f) != 5:
        return False
    for field, (lo, hi) in zip(f, _CRON_RANGES):
        if field == u"*":
            continue
        if field.startswith(u"*/"):
            n = field[2:]
            if not n.isdigit():
                return False
            n = int(n)
        else:
            if not field.isdigit():
                return False
            n = int(field)
        if not lo <= n <= hi:
            return False
    return True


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
    # The test signs in as usr_1 (alex) which is an admin in the fixture.
    return True


def answer(h, obj, status=200):
    """Send, then say it was answered: the shared fake answers again when handle() does not return True."""
    h.send_json(obj, status)
    return True


def failed(path):
    """The injected failure for this path, once."""
    fail = R["fail_next"]
    if fail and fail.get("path", "") in path and fail.get("times", 1) > 0:
        fail["times"] = fail.get("times", 1) - 1
        return fail
    return None


def handle(h, verb, path, query, body):
    """Plugin interface: handle(handler, verb, path, query, body).
    Returns True if the path was handled, False otherwise.
    Answers only /api/projects/{pid}/routines, .../routines/{rid} and .../routines/{rid}/trigger,
    with no query.
    """
    pid, rest = _parse_project_and_rest(path)
    if pid is None or not rest or rest[0] != "routines" or query:
        return False
    owned = (len(rest) == 1 and verb in ("GET", "POST")) \
        or (len(rest) == 2 and verb in ("PATCH", "DELETE")) \
        or (len(rest) == 3 and rest[2] == "trigger" and verb == "POST")
    if not owned:
        return False

    with lk:
        R["reqs"].append(dict(method=verb, path=path, query=query, body=body))
        project = next((p for p in [
            {"id": "prj-taos", "user_id": "usr_1"},
            {"id": "prj-site", "user_id": "usr_1"},
            {"id": "prj-empty", "user_id": "usr_1"},
            {"id": "prj-locked", "user_id": "usr_2"},
        ] if p["id"] == pid), None)

    if project is None or not allowed(project, _get_fixture_admin(h)):
        return answer(h, {"error": "not found"}, 404)

    delay = R["delay_ms"]
    if delay:
        time.sleep(delay / 1000.0)

    if len(rest) == 1:
        # GET /api/projects/{pid}/routines -> list
        # POST /api/projects/{pid}/routines -> create
        if verb == "GET":
            with lk:
                rows = [dict(r) for r in R["routines"].get(pid, [])]
            return answer(h, {"items": rows})
        if verb == "POST":
            return create_routine(h, pid, body or {})

    with lk:
        routine = next((r for r in R["routines"].get(pid, []) if r["id"] == rest[1]), None)
    if routine is None:
        return answer(h, {"error": "not found"}, 404)

    if len(rest) == 2 and verb == "PATCH":
        fail = failed(path)
        if fail:
            return answer(h, {"error": fail.get("error", "injected failure")}, fail.get("status", 500))
        return update_routine(h, routine, body or {})

    if len(rest) == 2 and verb == "DELETE":
        fail = failed(path)
        if fail:
            return answer(h, {"error": fail.get("error", "injected failure")}, fail.get("status", 500))
        with lk:
            R["routines"][pid] = [r for r in R["routines"].get(pid, []) if r["id"] != rest[1]]
        return answer(h, {"ok": True})

    # POST .../trigger: run now
    fail = failed(path)
    if fail:
        return answer(h, {"error": fail.get("error", "injected failure")}, fail.get("status", 500))
    now = time.time()
    task = dict(
        id="tsk-%06x" % (int(now * 1000) % 0xffffff),
        project_id=pid,
        title=routine["title"],
        body=routine["body_template"],
        status="open",
        assignee_id=routine["assignee_id"],
        created_by="usr_1",
        created_at=now,
        updated_at=now,
    )
    with lk:
        routine["last_fired"] = now
        routine["updated_at"] = now
    return answer(h, dict(ok=True, task=task))


def create_routine(h, pid, body):
    title = body.get("title", "")
    body_template = body.get("body_template", "")
    assignee_id = body.get("assignee_id", None)
    trigger_kind = body.get("trigger_kind", "cron")
    cron_expr = body.get("cron_expr", None)
    enabled = body.get("enabled", True)

    if trigger_kind not in ("cron", "webhook", "api"):
        return answer(h, {"kind": "bad_request", "message": "invalid trigger kind"}, 400)
    if trigger_kind == "cron":
        if not cron_expr:
            return answer(h, {"kind": "bad_request", "message": "cron expression is required for a schedule"}, 400)
        if not valid_cron(cron_expr):
            return answer(h, {"kind": "bad_request", "message": "invalid cron expression"}, 400)

    now = time.time()
    webhook_token = secrets.token_urlsafe(32) if trigger_kind == "webhook" else None
    with lk:
        R["seq"] += 1
        rid = "rtn-%06x" % R["seq"]
        new_routine = dict(id=rid, project_id=pid, title=title,
                           body_template=body_template, assignee_id=assignee_id,
                           trigger_kind=trigger_kind, cron_expr=cron_expr,
                           webhook_token=webhook_token, enabled=int(enabled),
                           last_fired=None, next_fire=None,
                           created_by="usr_1", created_at=now, updated_at=now)
        R["routines"].setdefault(pid, []).append(new_routine)
    return answer(h, new_routine)


def update_routine(h, routine, body):
    if "trigger_kind" in body and body["trigger_kind"] != routine["trigger_kind"]:
        return answer(h, {"kind": "bad_request",
                          "message": "the trigger kind cannot be changed once a routine is created"}, 400)
    with lk:
        if "title" in body:
            routine["title"] = body["title"]
        if "body_template" in body:
            routine["body_template"] = body["body_template"]
        if "assignee_id" in body:
            routine["assignee_id"] = body["assignee_id"]
        if "cron_expr" in body:
            if routine["trigger_kind"] == "cron" and body["cron_expr"] is not None:
                if not valid_cron(body["cron_expr"]):
                    return answer(h, {"kind": "bad_request", "message": "invalid cron expression"}, 400)
            routine["cron_expr"] = body["cron_expr"]
        if "enabled" in body:
            routine["enabled"] = bool(body["enabled"])
            if not (routine["trigger_kind"] == "cron" and routine["enabled"]):
                routine["next_fire"] = None
        routine["updated_at"] = time.time()
    return answer(h, dict(routine))
