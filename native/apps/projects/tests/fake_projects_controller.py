#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The foundation's fake controller extended with the Projects routes and the per-project event
stream. Shapes come from tinyagentos/routes/projects.py and tinyagentos/projects/task_store.py
(re-read for P02): task rows, `{items: [...]}` lists, the 409 and 422 refusals with their
words, and the SSE payloads of task_store._publish (task.created carries the whole task, the
others carry ids and the change).

Projects: prj-taos (the live-shaped 2,822-card board), prj-site (small), prj-empty, and
prj-locked (every route 403s). The signed-in user is usr_1.

Control: POST /__fake/projects with any of
  {"seed": true}                      back to the seeded state, no recorded requests
  {"project_id": p, "event": {kind, payload}}   publish an event as the controller would
  {"act": "claim|release|close|reopen|update|comment|create|quarantine|delete", "project_id", "task_id",
   "actor", "patch", "body", "fields"}          change a card as another actor (state and event)
  {"drop": true}                      close every project event stream
  {"fail_next": {"status": 409, "error": "text", "path": "/claim"}}   refuse the next matching request
  {"forbid": ["prj-x"]}               403 on those projects
  {"unreachable": true}               reset every connection: stop answering (until false)
  {"delay_ms": n}                     delay every project route
  {"hold": {"path": "/x", "ms": n}}   answer the next GET (or "times" GETs) whose path and query contain "path" n ms late, with what it
                                      held when it was asked (only routes that answer outside the lock: one card,
                                      the aggregate)
  {"members": {...}}                  members and invites knobs (see fake_members.py)
GET /__fake/projects -> {"reqs": [{method, path, query, body}], "streams": n, "stream_total": n,
"last_event_ids": [..]}.

Tab fakes: every ../<tab>/tests/fake_*.py is loaded (module names are unique across tabs) and may define
  seed()                                         back to its seeded state
  handle(handler, verb, path, query, body)       True when it answered; asked for EVERY path, before a
                                                 project is looked up by id (files routes carry the slug).
                                                 A GET with a WebSocket upgrade comes here too and may
                                                 keep the connection.
  control(body)                                  every control POST
  stats() -> dict                                merged into GET /__fake/projects
A path a plugin answers never reaches the project routes, so "delay_ms", "unreachable", "fail_next" and "reqs" do
not apply to it: a tab fake that needs those keeps its own knobs in control() and its own record in stats().
$TAOS_PROJECTS_FAKE_PLUGINS names one more folder with a tests/ of its own (the shell test's probe).
"""
import glob
import importlib.util
import json
import os
import queue
import select
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "testing"))
sys.path.insert(0, HERE)
import fake_controller as fc  # noqa: E402
import board_gen  # noqa: E402
import fake_members  # noqa: E402


def load_plugins():
    extra = os.environ.get("TAOS_PROJECTS_FAKE_PLUGINS")
    paths = glob.glob(os.path.join(HERE, "..", "*", "tests", "fake_*.py"))
    if extra:
        paths += glob.glob(os.path.join(extra, "tests", "fake_*.py"))
    out = []
    for path in sorted(paths):
        name = os.path.splitext(os.path.basename(path))[0]
        if name in sys.modules:
            raise RuntimeError("two fakes are called %s: module names must be unique across tabs" % name)
        spec = importlib.util.spec_from_file_location(name, path)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        sys.path.append(os.path.dirname(path))
        spec.loader.exec_module(mod)
        out.append(mod)
    return out


PLUGINS = load_plugins()


def hook(name, *args):
    return [getattr(p, name)(*args) for p in PLUGINS if hasattr(p, name)]

lk = threading.RLock()
# For send_json only, and never held while another lock is taken: the parts answer while they hold their own
# lock, and the control route asks the parts while it holds lk. With lk in send_json the two stop each other.
hold_lk = threading.Lock()
P = {}
replay = {}      # project id -> [(id, payload)] last 32
streams = {}     # project id -> [queue]
meta = {"seq": 0, "stream_total": 0, "epoch": 0}


def seed():
    with lk:
        P.clear()
        P.update(
            projects=[
                dict(id="prj-taos", name="taOS", slug="taos", description="The OS itself", status="active",
                     user_id="usr_1", lead_member_id="taos-dev", created_at=board_gen.BASE - 86400 * 90),
                dict(id="prj-site", name="Website", slug="site", description="taos.my", status="active",
                     user_id="usr_1", lead_member_id=None),
                dict(id="prj-empty", name="Scratch", slug="scratch", description="", status="active",
                     user_id="usr_1", lead_member_id=None),
                dict(id="prj-locked", name="Private", slug="private", description="", status="active",
                     user_id="usr_2", lead_member_id=None),
            ],
            tasks={}, comments={}, checklist={}, rels={}, activity={}, reqs=[], forbid=set(), fail=None,
            delay_ms=0, unreachable=False, hold=None, seq=1000)
        for t in board_gen.big_board("prj-taos") + board_gen.small_board("prj-site"):
            P["tasks"][t["id"]] = t
        mine = [t for t in P["tasks"].values() if t["project_id"] == "prj-taos" and t["status"] == "open"][:4]
        for t in mine:
            t["assignee_id"] = "usr_1"
        site_claimed = [t for t in P["tasks"].values() if t["project_id"] == "prj-site" and t["status"] == "claimed"][0]
        site_claimed["claimed_by"] = site_claimed["assignee_id"] = "usr_1"
        first_open = next(t["id"] for t in P["tasks"].values() if t["project_id"] == "prj-taos" and t["status"] == "open")
        P["comments"][first_open] = [
            dict(id="cm-1", task_id=first_open, author_id="taos-dev", body="Started reading the **spec**.\n\nFirst cut is the board.", replies_to_comment_id=None, created_at=board_gen.BASE - 3600),
            dict(id="cm-2", task_id=first_open, author_id="usr_1", body="Good. Keep it small.", replies_to_comment_id=None, created_at=board_gen.BASE - 1800),
        ]
        P["checklist"][first_open] = [
            dict(id="ck-1", task_id=first_open, text="Write the failing test", done=True, verified=True, reported=True, archived=False, created_by="usr_1", created_at=1.0, updated_at=2.0),
            dict(id="ck-2", task_id=first_open, text="Make it pass", done=False, verified=False, reported=False, archived=False, created_by="usr_1", created_at=3.0, updated_at=3.0),
            dict(id="ck-3", task_id=first_open, text="Screenshots", done=False, verified=False, reported=False, archived=False, created_by="usr_1", created_at=4.0, updated_at=4.0),
        ]
        P["activity"]["prj-taos"] = [
            dict(id="ac-%d" % i, project_id="prj-taos", actor_id=a, kind=k, payload={"task_id": first_open}, created_at=board_gen.BASE - 600 * i)
            for i, (a, k) in enumerate([("taos-dev", "task.claimed"), ("usr_1", "task.created"), ("hognek", "task.closed")])
        ]
        P["seed_open"] = first_open
    fake_members.seed()
    hook("seed")


def now():
    return time.time()


def publish(pid, kind, payload):
    with lk:
        meta["seq"] += 1
        ev = (str(meta["seq"]), {"kind": kind, "payload": payload, "ts": now()})
        replay.setdefault(pid, []).append(ev)
        del replay[pid][:-32]
        for q in list(streams.get(pid, [])):
            q.put(ev)


def log_activity(pid, actor, kind, payload):
    with lk:
        P["activity"].setdefault(pid, []).insert(0, dict(id="ac-%d" % (len(P["activity"].get(pid, [])) + 100), project_id=pid,
                                                         actor_id=actor, kind=kind, payload=payload, created_at=now()))


def held_by(actor):
    for t in P["tasks"].values():
        if t["status"] == "claimed" and t["claimed_by"] == actor:
            return t["id"]
    return None


def do(act, pid, tid, actor, body=None, silent=False):
    """Run a lifecycle action like the controller. Returns (status, json)."""
    with lk:
        t = P["tasks"].get(tid)
        if t is None or t["project_id"] != pid:
            return 404, {"error": "not found"}
        n = now()
        if act == "claim":
            if t["status"] != "open" or t["claimed_by"]:
                return 409, {"error": "already claimed"}
            held = held_by(actor)
            if held and held != tid and actor != "usr_1":
                return 409, {"error": "agent already holds an active task", "held_task": held,
                             "detail": "complete or release your current task before claiming another"}
            t.update(status="claimed", claimed_by=actor, claimed_at=n, updated_at=n)
            ev = ("task.claimed", {"id": tid, "claimed_by": actor})
        elif act == "release":
            if t["status"] != "claimed" or t["claimed_by"] != actor:
                return 409, {"error": "not claimed by releaser"}
            t.update(status="open", claimed_by=None, claimed_at=None, updated_at=n)
            ev = ("task.released", {"id": tid, "releaser_id": actor})
        elif act == "close":
            if t["status"] in ("closed", "cancelled"):
                return 409, {"error": "cannot close"}
            t.update(status="closed", closed_at=n, closed_by=actor, updated_at=n)
            ev = ("task.closed", {"id": tid, "closed_by": actor})
        elif act == "reopen":
            if t["status"] != "closed":
                return 409, {"error": "task is not closed"}
            t.update(status="open", closed_at=None, closed_by=None, claimed_by=None, claimed_at=None, updated_at=n)
            ev = ("task.reopened", {"id": tid, "reopened_by": actor})
        elif act == "unquarantine":
            if t["status"] != "quarantined":
                return 409, {"error": "task is not quarantined"}
            t.update(status="open", strike_count=0, latest_strike=None, updated_at=n)
            ev = ("task.unquarantined", {"id": tid, "actor": actor})
        elif act == "quarantine":
            t.update(status="quarantined", claimed_by=None, claimed_at=None, strike_count=3, updated_at=n,
                     latest_strike=dict(id="st-x", task_id=tid, step="dispatch_failed", log_tail="", actor=actor, created_at=n))
            ev = ("task.quarantined", {"id": tid, "actor": actor, "strike_count": 3, "latest_strike": t["latest_strike"]})
        elif act == "update":
            allowed = {"title", "body", "priority", "labels", "status", "assignee_id", "parent_task_id", "element_id"}
            bad = [k for k in (body or {}) if k not in allowed]
            if bad:
                return 422, {"detail": [{"loc": ["body", bad[0]], "msg": "Extra inputs are not permitted", "type": "extra_forbidden"}]}
            if "title" in (body or {}) and not str(body["title"]).strip():
                return 422, {"detail": [{"loc": ["body", "title"], "msg": "title must not be empty"}]}
            t.update(body or {})
            t["updated_at"] = n
            ev = ("task.updated", {"id": tid, "patch": body or {}})
        else:
            return 400, {"error": "unknown action"}
        log_activity(pid, actor, ev[0], {"task_id": tid})
        snap = dict(t)
    if not silent:
        publish(pid, ev[0], ev[1])
    return 200, snap


class H(fc.H):
    protocol_version = "HTTP/1.1"

    def do_PATCH(self):
        self.route("PATCH")

    def do_PUT(self):
        self.route("PUT")

    def plugged(self, verb, path, q):
        """True when a tab fake answered."""
        body = self.body() if verb != "GET" else {}
        return any(p.handle(self, verb, path, q, body) for p in PLUGINS if hasattr(p, "handle"))

    def r_PUT(self, path, q):
        if not self.plugged("PUT", path, q):
            self.send_json({"detail": "Not Found"}, 404)

    def r_PATCH(self, path, q):
        if self.plugged("PATCH", path, q):
            return
        return self.projects("PATCH", path, q)

    def r_GET(self, path, q):
        if self.plugged("GET", path, q):
            return
        if path.startswith("/api/projects"):
            return self.projects("GET", path, q)
        if path == "/auth/me" and not self.headers.get("Authorization", "").startswith("Bearer "):
            me = json.loads(fc.fx("auth_me.json"))
            me["user"]["is_admin"] = fake_members.me_admin(me["user"]["is_admin"])
            return self.send_json(me)
        if path == "/api/agents/registry":
            return fake_members.registry(self)
        return fc.H.r_GET(self, path, q)

    def r_DELETE(self, path, q):
        if self.plugged("DELETE", path, q):
            return
        if path.startswith("/api/projects"):
            return self.projects("DELETE", path, q)
        return self.send_json({"detail": "Not Found"}, 404)

    def r_POST(self, path, q):
        if self.plugged("POST", path, q):
            return
        if path.startswith("/api/projects"):
            return self.projects("POST", path, q)
        return fc.H.r_POST(self, path, q)

    def send_json(self, obj, status=200, headers=()):
        with hold_lk:
            hold = P.get("hold")
            if hold and self.command == "GET" and hold["path"] in self.path:
                hold["times"] = hold.get("times", 1) - 1
                if hold["times"] <= 0:
                    P["hold"] = None
            else:
                hold = None
        if hold:
            obj = json.dumps(obj)  # the picture is taken now, and sent late
            time.sleep(hold["ms"] / 1000.0)
        return super().send_json(obj, status, headers)

    # ---- the project routes -------------------------------------------------------------------
    def projects(self, verb, path, q):
        body = self.body() if verb != "GET" else {}
        refuse = None
        with lk:
            P["reqs"].append(dict(method=verb, path=path, query=q, body=body))
            delay, fail, unreachable = P["delay_ms"], P["fail"], P["unreachable"]
            if fail and fail.get("path", "") in path and not (path.endswith("/events") and not fail.get("events")):
                if fail.get("times", 1) > 0:
                    fail["times"] = fail.get("times", 1) - 1
                    refuse = fail
        if unreachable:
            self.close_connection = True
            try:
                self.connection.shutdown(2)
            except OSError:
                pass
            return
        if delay:
            time.sleep(delay / 1000.0)
        if refuse:
            return self.send_json({"error": refuse.get("error", "injected failure")}, refuse.get("status", 500))
        parts = [p for p in path.split("/") if p][2:]   # after api/projects
        pid = parts[0] if parts else None
        if not parts:
            if verb == "GET":
                st = q.get("status", "active")
                with lk:
                    return self.send_json({"items": [dict(p) for p in P["projects"] if p["status"] == st and p["user_id"] == "usr_1"]})
            return self.send_json({"error": "not in the fake"}, 404)
        if pid == "tasks":
            if parts[1:] == ["aggregate"]:
                with lk:
                    items = [dict(project_id=p["id"], name=p["name"], slug=p["slug"],
                                  tasks=[t for t in P["tasks"].values() if t["project_id"] == p["id"]
                                         and (not q.get("status") or t["status"] == q["status"])])
                             for p in P["projects"] if p["user_id"] == "usr_1" and p["id"] not in P["forbid"]]
                return self.send_json({"items": items})
            if len(parts) == 3 and parts[2] == "context":
                with lk:
                    t = P["tasks"].get(parts[1])
                    if not t:
                        return self.send_json({"error": "not found"}, 404)
                    anc = []
                    par = t.get("parent_task_id")
                    while par and par in P["tasks"] and len(anc) < 5:
                        anc.insert(0, dict(id=par, title=P["tasks"][par]["title"], status=P["tasks"][par]["status"]))
                        par = P["tasks"][par].get("parent_task_id")
                return self.send_json(dict(task_id=t["id"], goal=dict(project=dict(id=t["project_id"]), ancestry=anc), blockers=[]))
        with lk:
            known = any(p["id"] == pid for p in P["projects"])
            forbidden = pid in P["forbid"] or pid == "prj-locked"
        if not known:
            return self.send_json({"error": "not found"}, 404)
        if forbidden:
            return self.send_json({"error": "forbidden"}, 403)
        rest = parts[1:]
        with lk:
            project = next(dict(p) for p in P["projects"] if p["id"] == pid)
        if not rest:
            project["user_id"] = fake_members.owner_of(project)
            return self.send_json(project)
        if rest[0] in ("members", "invites"):
            return fake_members.handle(self, verb, project, rest, body, json.loads(fc.fx("auth_me.json"))["user"]["is_admin"])
        if rest == ["events"]:
            return self.events(pid)
        if rest == ["activity"]:
            with lk:
                return self.send_json({"items": P["activity"].get(pid, [])[: int(q.get("limit", "100"))]})
        if rest[0] != "tasks":
            return self.send_json({"error": "not in the fake"}, 404)
        if len(rest) == 1:
            if verb == "GET":
                with lk:
                    rows = [t for t in P["tasks"].values() if t["project_id"] == pid and (not q.get("status") or t["status"] == q["status"])]
                return self.send_json({"items": rows})
            if not str(body.get("title", "")).strip():
                return self.send_json({"detail": [{"loc": ["body", "title"], "msg": "Field required"}]}, 422)
            with lk:
                P["seq"] += 1
                tid = "tsk-%06x" % P["seq"]
                n = now()
                t = dict(id=tid, project_id=pid, parent_task_id=body.get("parent_task_id"), title=body["title"], body=body.get("body", ""),
                         status="open", priority=body.get("priority", 0), labels=body.get("labels", []), assignee_id=body.get("assignee_id"),
                         claimed_by=None, claimed_at=None, closed_at=None, closed_by=None, element_id=None, created_by="usr_1",
                         created_at=n, updated_at=n)
                P["tasks"][tid] = t
                log_activity(pid, "usr_1", "task.created", {"task_id": tid, "title": t["title"]})
                snap = dict(t)
            publish(pid, "task.created", {"id": tid, "task": snap})
            return self.send_json(snap)
        if rest[1:] == [] or rest[1] == "ready":
            pass
        if rest[1] == "ready":
            with lk:
                rows = [t for t in P["tasks"].values() if t["project_id"] == pid and t["status"] == "open"]
            return self.send_json({"items": rows[: int(q.get("limit", "50"))]})
        tid = rest[1]
        with lk:
            t = P["tasks"].get(tid)
            if t is None or t["project_id"] != pid:
                return self.send_json({"error": "not found"}, 404)
            t = dict(t)
        tail = rest[2] if len(rest) > 2 else None
        if tail is None:
            if verb == "GET":
                return self.send_json(t)
            if verb == "PATCH":
                st, out = do("update", pid, tid, "usr_1", body)
                return self.send_json(out, st)
        if tail in ("claim", "release", "close", "reopen", "unquarantine") and verb == "POST":
            actor = body.get("claimer_id") or body.get("releaser_id") or body.get("closed_by") or body.get("reopened_by") or "usr_1"
            st, out = do(tail, pid, tid, actor)
            return self.send_json(out, st)
        if tail == "comments":
            if verb == "GET":
                with lk:
                    return self.send_json({"items": P["comments"].get(tid, [])})
            if not str(body.get("body", "")).strip():
                return self.send_json({"error": "comment body must not be empty"}, 422)
            with lk:
                P["seq"] += 1
                c = dict(id="cm-%d" % P["seq"], task_id=tid, author_id=body.get("author_id"), body=body["body"],
                         replies_to_comment_id=None, created_at=now())
                P["comments"].setdefault(tid, []).append(c)
            publish(pid, "comment.added", {"task_id": tid, "comment": c})
            return self.send_json(c)
        if tail == "checklist-items":
            if verb == "GET":
                with lk:
                    return self.send_json({"items": P["checklist"].get(tid, [])})
            with lk:
                P["seq"] += 1
                it = dict(id="ck-%d" % P["seq"], task_id=tid, text=body.get("text", ""), done=False, verified=False,
                          reported=False, archived=False, created_by="usr_1", created_at=now(), updated_at=now())
                P["checklist"].setdefault(tid, []).append(it)
            publish(pid, "checklist.item.created", {"id": it["id"], "text": it["text"], "task_id": tid})
            return self.send_json(it)
        if tail == "relationships":
            if verb == "GET":
                with lk:
                    items = [r for r in P["rels"].get(tid, [])]
                    if q.get("direction") == "to":
                        items = [dict(from_task_id=r["from_task_id"], to_task_id=tid, kind=r["kind"]) for r in P["rels"].get("__to__" + tid, [])]
                return self.send_json({"items": items})
            with lk:
                r = dict(id="rl-%d" % len(P["rels"]), from_task_id=tid, to_task_id=body["to_task_id"], kind=body["kind"])
                P["rels"].setdefault(tid, []).append(r)
                P["rels"].setdefault("__to__" + body["to_task_id"], []).append(r)
            publish(pid, "relationship.added", {"from": tid, "to": body["to_task_id"], "kind": body["kind"]})
            return self.send_json(r)
        return self.send_json({"error": "not in the fake"}, 404)

    # ---- the project event stream -----------------------------------------------------------
    def events(self, pid):
        q = queue.Queue()
        with lk:
            meta["stream_total"] += 1
            streams.setdefault(pid, []).append(q)
            epoch = meta["epoch"]
            last = self.headers.get("Last-Event-ID")
            P["reqs"][-1]["last_event_id"] = last
            if last:
                for eid, ev in replay.get(pid, []):
                    if int(eid) > int(last):
                        q.put((eid, ev))
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            self.wfile.write(b": connected\n\n")
            self.wfile.flush()
            beat = time.time()
            while True:
                with lk:
                    if meta["epoch"] != epoch or P["unreachable"]:
                        return
                try:
                    eid, ev = q.get(timeout=0.05)
                    self.wfile.write(("data: %s\nid: %s\n\n" % (json.dumps(ev), eid)).encode())
                    self.wfile.flush()
                except queue.Empty:
                    pass
                if time.time() - beat > 15:
                    beat = time.time()
                    self.wfile.write(b": heartbeat\n\n")
                    self.wfile.flush()
                r, _, _ = select.select([self.connection], [], [], 0)
                if r and self.connection.recv(1, 2) == b"":
                    return
        except (BrokenPipeError, ConnectionResetError, OSError):
            return
        finally:
            with lk:
                if q in streams.get(pid, []):
                    streams[pid].remove(q)

    # ---- control ---------------------------------------------------------------------------
    def control(self, verb, path):
        if path == "/__fake/projects":
            if verb == "GET":
                with lk:
                    return self.send_json(dict(reqs=P["reqs"], streams=sum(len(v) for v in streams.values()),
                                               stream_total=meta["stream_total"],
                                               tasks={k: v for k, v in P["tasks"].items() if k == self.headers.get("X-Task")},
                                               **fake_members.stats(), **{k: v for d in hook("stats") for k, v in d.items()}))
            b = self.body()
            if b.get("seed"):
                seed()
                with lk:
                    meta["epoch"] += 1
            fake_members.control(b)
            hook("control", b)
            if "event" in b:
                publish(b.get("project_id", "prj-taos"), b["event"]["kind"], b["event"].get("payload", {}))
            if "act" in b:
                a = b["act"]
                pid, actor = b.get("project_id", "prj-taos"), b.get("actor", "taos-dev")
                if a == "comment":
                    with lk:
                        P["seq"] += 1
                        c = dict(id="cm-%d" % P["seq"], task_id=b["task_id"], author_id=actor, body=b.get("body", "hi"),
                                 replies_to_comment_id=None, created_at=now())
                        P["comments"].setdefault(b["task_id"], []).append(c)
                    publish(pid, "comment.added", {"task_id": b["task_id"], "comment": c})
                elif a == "create":
                    with lk:
                        P["seq"] += 1
                        tid = "tsk-%06x" % P["seq"]
                        t = dict(id=tid, project_id=pid, parent_task_id=None, title=b.get("title", "New card"), body="", status="open", priority=0,
                                 labels=[], assignee_id=None, claimed_by=None, claimed_at=None, closed_at=None, closed_by=None,
                                 element_id=None, created_by=actor, created_at=now(), updated_at=now())
                        P["tasks"][tid] = t
                    publish(pid, "task.created", {"id": tid, "task": dict(t)})
                elif a == "delete":  # gone without a word
                    with lk:
                        P["tasks"].pop(b["task_id"], None)
                else:
                    do(a, pid, b["task_id"], actor, b.get("patch"), silent=bool(b.get("silent")))
            if b.get("drop"):
                with lk:
                    meta["epoch"] += 1
            for k in ("delay_ms", "unreachable", "hold"):
                if k in b:
                    with lk:
                        P[k] = b[k]
            if "forbid" in b:
                with lk:
                    P["forbid"] = set(b["forbid"])
            if "fail_next" in b:
                with lk:
                    P["fail"] = dict(b["fail_next"]) if b["fail_next"] else None
            return self.send_json({"ok": True})
        return fc.H.control(self, verb, path)


def main():
    fc.end_with_parent()  # tsk-rq3vxj: end with the test that started us
    import argparse
    from http.server import ThreadingHTTPServer
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=0)
    a = ap.parse_args()
    fc.reset()
    seed()
    ThreadingHTTPServer.daemon_threads = True
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), H)
    print("LISTENING %d" % srv.server_address[1], flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
