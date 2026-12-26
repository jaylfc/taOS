# SPDX-License-Identifier: AGPL-3.0-or-later
"""Members and agent invites for the fake projects controller. Shapes and refusals come from
tinyagentos/routes/projects.py (list_members, remove_member: owner or admin, 404 otherwise) and
tinyagentos/routes/project_invites.py (mint_invite, list_invites, revoke_invite): the mint answer
carries the PIN once, revoke answers 204 with no body, a redeemed or revoked invite answers 409, and a
cloud_agent invite without a public relay URL answers 400 with the controller's own words.

Control (POST /__fake/projects): {"members": {"owner": {"prj-x": "usr_2"}, "admin": true|false|null,
"relay": true|false, "registry_fails": true, "invites_delay_ms": n}}: the invite list answers n ms late. GET /__fake/projects adds {"invite_reqs": [...]}.
"""
import json
import threading
import time

lk = threading.RLock()
M = {}

CLOUD_REFUSAL = "this taOS is not reachable from the internet: set up taOSgo first"
VALID_SCOPES = {"project_tasks", "project_tasks_create", "canvas_read", "canvas_write", "files_read", "files_write",
                "a2a_send", "a2a_receive"}


def seed():
    with lk:
        M.clear()
        now = time.time()
        M.update(
            owner={}, admin=None, relay=False, registry_fails=False, invites_delay_ms=0, seq=0, reqs=[],
            members={"prj-taos": [
                dict(project_id="prj-taos", member_id="ag-7f3a21", member_kind="native", role="member", is_lead=1, added_at=1.0),
                dict(project_id="prj-taos", member_id="hognek", member_kind="native", role="member", is_lead=0, added_at=2.0),
                dict(project_id="prj-taos", member_id="ct-maya", member_kind="human", role="member", is_lead=0, added_at=3.0),
                dict(project_id="prj-taos", member_id="ag-gone99", member_kind="native", role="member", is_lead=0, added_at=4.0),
            ]},
            registry=[
                dict(canonical_id="ag-7f3a21", handle="taos-dev", display_name="taOS dev", status="active",
                     origin="external-selfjoin", framework="claude-code", user_id="usr_1"),
                dict(canonical_id="ag-1b2c3d", handle="hognek", display_name=None, status="suspended",
                     origin="deployed", framework="hermes", user_id="usr_1"),
            ],
            invites={"510204": dict(invite_id="510204", project_id="prj-taos", scopes='["project_tasks"]',
                                            status="pending", expires_ts=now + 1800, redeemed_by=None, kind="agent"),
                     "510205": dict(invite_id="510205", project_id="prj-taos", scopes='["project_tasks"]',
                                            status="redeemed", expires_ts=now + 600, redeemed_by="taos-claude", kind="agent")},
        )


def control(b):
    m = b.get("members")
    if not m:
        return
    with lk:
        for k in ("admin", "relay", "registry_fails", "invites_delay_ms"):
            if k in m:
                M[k] = m[k]
        if "owner" in m:
            M["owner"] = dict(m["owner"])


def stats():
    with lk:
        return {"invite_reqs": list(M["reqs"])}


def control_extra(b):
    """Knobs this card owns, for its own tests."""
    with lk:
        for k in ("lead_refused", "canvas_refused", "members_refused", "registry_refused",
                  "agents_fails", "registry_fails"):
            if k in b:
                M[k] = bool(b[k])


def _registry_handle(h, verb, path, body, admin):
    """The registry routes this page needs: GET /api/agents/registry, PATCH one entry, and GET
    /api/agents. A PATCH that is refused changes nothing and answers 409 with the controller's words."""
    with lk:
        M["reqs"].append(dict(method=verb, path=path, body=body))
    if path == "/api/agents/registry" and verb == "GET":
        if M["registry_fails"]:
            return h.send_json({"error": "registry offline"}, 500)
        return h.send_json(list(M["registry"]))
    if path == "/api/agents" and verb == "GET":
        if M["agents_fails"]:
            return h.send_json({"error": "agents offline"}, 500)
        return h.send_json(list(M["agents"]))
    if verb == "PATCH" and path.startswith("/api/agents/registry/"):
        cid = path.rsplit("/", 1)[1]
        entry = next((r for r in M["registry"] if r.get("canonical_id") == cid), None)
        if entry is None:
            return h.send_json({"error": "not found"}, 404)
        if M.get("registry_refused"):
            return h.send_json({"error": "the registry is not accepting changes right now"}, 409)
        if "display_name" in body and str(body["display_name"]).strip():
            entry["display_name"] = str(body["display_name"]).strip()
        return h.send_json(entry)
    if admin is None:
        return h.send_json({"error": "not found"}, 404)
    return False


def owner_of(project):
    with lk:
        return M["owner"].get(project["id"], project["user_id"])


def me_admin(default):
    with lk:
        return default if M["admin"] is None else bool(M["admin"])


def allowed(project, fixture_admin):
    # require_owner_or_admin: the signed-in fixture user is usr_1
    return me_admin(fixture_admin) or owner_of(project) == "usr_1"


def registry(h):
    with lk:
        if M["registry_fails"]:
            return h.send_json({"error": "registry offline"}, 500)
        return h.send_json(list(M["registry"]))


def _put_member(pid, member_id, **fields):
    with lk:
        rows = M["members"].setdefault(pid, [])
        for m in rows:
            if m["member_id"] == member_id:
                m.update(fields)
                return dict(m)
    raise KeyError(member_id)


def handle(h, verb, project, rest, body, fixture_admin):
    """rest is the path after /api/projects/{pid}: ["members"...] or ["invites"...]."""
    pid = project["id"]
    with lk:
        M["reqs"].append(dict(method=verb, path="/" + "/".join(["api", "projects", pid] + rest), body=body))
    if not allowed(project, fixture_admin):
        if rest[0] == "members":
            return h.send_json({"error": "not found"}, 404)
        return h.send_json({"detail": "forbidden"}, 403)
    if rest[0] == "members":
        if verb == "GET" and len(rest) == 1:
            with lk:
                return h.send_json({"items": [dict(m) for m in M["members"].get(pid, [])]})
        if verb == "PATCH" and len(rest) == 2 and rest[1] == "lead":
            # set_project_lead: the pointer is exclusive, one lead_member_id, and a member id that is not
            # on the project is 404. A refused PATCH leaves the rows as they were, so the page reverts.
            if M.get("lead_refused"):
                return h.send_json({"error": "not found"}, 404)
            with lk:
                _put_member(pid, rest[1], is_lead=1, role="lead")
                for m in M["members"].get(pid, []):
                    if m["member_id"] != rest[1] and m.get("is_lead"):
                        m["is_lead"] = 0
                        m["role"] = "member"
            return h.send_json({"ok": True, "lead_member_id": rest[1]})
        if verb == "DELETE" and len(rest) == 2:
            with lk:
                M["members"][pid] = [m for m in M["members"].get(pid, []) if m["member_id"] != rest[1]]
                if M["members"][pid] and M.get("lead_member_id") == rest[1]:
                    M["lead_member_id"] = None
            return h.send_json({"ok": True})
        if verb == "PATCH" and len(rest) == 3 and rest[1] == "canvas" and rest[2] == "permissions":
            # set_canvas_permission: both flags are written, "not a member" is 404, and a refused PATCH
            # leaves the row exactly as it was.
            agent = rest[2]
            if M.get("canvas_refused"):
                return h.send_json({"error": "only the project owner or an admin may change canvas permissions"}, 403)
            with lk:
                row = next((m for m in M["members"].get(pid, []) if m["member_id"] == agent), None)
                if row is None:
                    return h.send_json({"error": "member not found"}, 404)
                if "read" in body:
                    row["can_read_canvas"] = bool(body["read"])
                if "edit" in body:
                    row["can_edit_canvas"] = bool(body["edit"])
            return h.send_json({"ok": True, "agent_id": agent,
                               "can_read_canvas": bool(row.get("can_read_canvas")),
                               "can_edit_canvas": bool(row.get("can_edit_canvas"))})
        return h.send_json({"error": "not in the fake"}, 404)
    if verb == "POST" and len(rest) == 2 and rest[1] == "members":
        # projects.py POST /members: mode native|clone|human, and a member id that is not in the registry
        # is 404 (add_member's unknown agent). A refused add leaves the list as it was.
        kind = body.get("mode", "native")
        member_id = body.get("member_id") or body.get("agent_id")
        if M.get("members_refused"):
            return h.send_json({"error": "not found"}, 404)
        if kind not in ("native", "clone", "human"):
            return h.send_json({"error": "mode must be native|clone|human"}, 400)
        if kind != "human" and not any(r.get("canonical_id") == member_id for r in M.get("registry", [])):
            return h.send_json({"error": "not found"}, 404)
        if not any(m["member_id"] == member_id for m in M["members"].get(pid, [])):
            _put_member(pid, member_id, member_kind=kind, role="member", is_lead=0, added_at=999.0)
        return h.send_json({"ok": True, "member_id": member_id})
    # invites
    if len(rest) == 1 and verb == "GET":
        with lk:
            late = M["invites_delay_ms"]
        if late:
            time.sleep(late / 1000.0)
        with lk:
            rows = [i for i in M["invites"].values() if i["project_id"] == pid]
            return h.send_json([dict(invite_id=i["invite_id"], scopes=json.loads(i["scopes"]),
                                     status=i["status"], expires_ts=i["expires_ts"], redeemed_by=i["redeemed_by"],
                                     kind=i["kind"]) for i in rows])
    if len(rest) == 1 and verb == "POST":
        unknown = sorted(set(body.get("scopes", [])) - VALID_SCOPES)
        if unknown:
            return h.send_json({"error": "unknown scopes: %s" % unknown}, 400)
        kind = body.get("kind", "agent")
        if kind not in ("agent", "cloud_agent"):
            return h.send_json({"error": "invalid invite kind: %s; valid: ['agent', 'cloud_agent']" % kind}, 400)
        ttl = body.get("ttl_secs")
        if ttl is not None and not (60 <= int(ttl) <= 86400):
            return h.send_json({"detail": [{"loc": ["body", "ttl_secs"], "msg": "out of range"}]}, 422)
        with lk:
            if kind == "cloud_agent" and not M["relay"]:
                return h.send_json({"error": CLOUD_REFUSAL}, 400)
            M["seq"] += 1
            iid = "%06d" % (314000 + M["seq"])   # invite_store: a 6-digit id and a 4-digit PIN
            pin = "%04d" % (7300 + M["seq"])
            rec = dict(invite_id=iid, project_id=pid, scopes=json.dumps(body.get("scopes", [])), status="pending",
                       expires_ts=time.time() + (ttl or 3600), redeemed_by=None, kind=kind)
            M["invites"][iid] = rec
        return h.send_json(dict(invite_id=iid, pin=pin, expires_ts=rec["expires_ts"], scopes=body.get("scopes", []),
                                approval_mode=body.get("approval_mode", "auto"),
                                check_interval_secs=body.get("check_interval_secs") or (900 if kind == "cloud_agent" else 1800)))
    if len(rest) == 2 and verb == "DELETE":
        with lk:
            row = M["invites"].get(rest[1])
            if row is None or row["project_id"] != pid:
                return h.send_json({"error": "invite not found"}, 404)
            if row["status"] in ("redeemed", "revoked"):
                return h.send_json({"error": "invite already %s" % row["status"]}, 409)
            row["status"] = "revoked"
        return h.send_json(b"", 204)   # the controller's 204: no body at all
    return h.send_json({"error": "not in the fake"}, 404)
