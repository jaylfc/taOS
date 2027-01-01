#!/usr/bin/env python3
"""The foundation's fake controller, extended for the Agents app (stdlib only).

Adds, on top of native/testing/fake_controller.py:
  GET  /api/agents, /api/agents/containers, /api/agents/registry,
       /api/agents/<name>/trace, /api/taos-agent/config, /api/cluster/workers,
       /auth/me (is_admin follows the `admin` control), /api/agents/working (the dock's island; `moods` control);
  POST /api/agents/<name>/{start,stop,restart,pause,resume}: changes the
       container the way the controller does, records the call, and answers
       with a configured outcome when one is set (403, 409, 500, a stop that
       did not stop).
Controls (POST /__fake/config): {"agents": "seed"|"empty"}, {"admin": bool},
{"outcome": {"<name>/<action>": {"status": 403, "body": {...}}}},
{"agent_delay_ms": N} (lifecycle answers this late), {"moods": {name: mood}} (/api/agents/working).
GET /__fake/calls returns the recorded lifecycle POSTs: [{"path"}].
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "testing"))
import fake_controller as fc  # noqa: E402


def agent(name, display="", framework="openclaw", model="qwen3-8b", status="running", paused=False,
          remote="", owner="u-alex", vectors=0):
    return dict(name=name, display_name=display, host="10.0.0.%d" % (10 + abs(hash(name)) % 80), color="#3b82f6",
                emoji="", status=status, vectors=vectors, framework=framework, model=model, paused=paused,
                registry_canonical_id="%s-20261101-100000" % name, remote=remote, _owner=owner,
                llm_key="secret-never-shown")


def seed():
    t = time.time()
    fc.state["admin"] = False
    fc.state["agents_calls"] = []
    fc.state["outcome"] = {}
    fc.state["agent_delay_ms"] = 0
    fc.state["list_fail"] = 0
    fc.state["directory_404"] = False
    fc.state["directory_status"] = 0
    fc.state["directory_incomplete"] = []
    fc.state["directory_hidden_count"] = 0
    fc.state["directory_other_owners_count"] = 0
    fc.state["directory_hidden_names"] = []
    fc.state["outside_agents"] = []
    fc.state["view_labels"] = []
    fc.state["view_next_label_id"] = 1
    fc.state["view_groups"] = []
    fc.state["view_next_group_id"] = 1
    fc.state["view_group_ids"] = {}
    fc.state["view_positions"] = {}
    fc.state["view_agent_labels"] = {}
    fc.state["view_hidden_ids"] = set()
    fc.state["view_shown_names"] = {}
    fc.state["view_colours"] = {}
    fc.state["view_revision"] = 1
    fc.state["view_patches"] = []
    fc.state["view_fail"] = 0
    fc.state["view_fail_patch"] = False
    fc.state["view_delay_ms"] = 0
    fc.state["dir_delay_ms"] = 0
    fc.state["bump_rev_on_next_patch"] = False
    fc.state["moods"] = {}
    fc.state["agent_rows"] = [
        agent("researcher", "Researcher", "openclaw", "qwen3-8b", vectors=1204),
        agent("scribe", "Scribe", "hermes", "gemma-3", paused=True, remote="pixel", owner="u-amy"),
        agent("builder", "Builder", "opencode", "", status="stopped", remote="ghost-box"),
        agent("analyst", "Analyst", "openclaw", "qwen3-8b", status="error"),
        agent("courier", "Courier", "hermes", "gemma-3", remote="pixel", owner="u-amy"),
    ]
    fc.state["containers"] = {
        "researcher": "Running", "scribe": "Frozen", "builder": "Stopped", "analyst": "Error", "courier": "Running",
    }
    fc.state["workers"] = [
        dict(name="pixel", status="online", kind="phone", tier_id="arm-phone", last_heartbeat=t),
        dict(name="ghost-box", status="offline", kind="worker"),
    ]
    fc.state["trace"] = [
        dict(id="e2", kind="llm_call", created_at=t - 120, model="qwen3-8b", error=None),
        dict(id="e1", kind="tool_call", created_at=t - 900, model="qwen3-8b", error="timeout"),
    ]


def public(a):
    return dict(fc.ids(a.get("remote", "")), **{k: v for k, v in a.items() if not k.startswith("_") and k != "llm_key"})



def _emit_view_changed(rev):
    import json
    payload = json.dumps({"kind": "agents.view.changed", "revision": rev})
    for q in list(fc.state.get("sse_queues") or []):
        try:
            q.put(payload)
        except Exception:
            pass


def _all_visible_ids(st):
    ids = set()
    for a in st.get("agent_rows", []):
        ids.add(a["registry_canonical_id"])
    for ext in st.get("outside_agents", []):
        if ext.get("id"):
            ids.add(ext["id"])
    return ids


def _view_snapshot(st):
    labels = [dict(l) for l in st.get("view_labels", [])]
    groups = sorted([dict(g) for g in st.get("view_groups", [])], key=lambda g: (g.get("position", 0), g.get("id", 0)))
    hidden_ids = set(st.get("view_hidden_ids") or set())
    shown_map = st.get("view_shown_names") or {}
    colour_map = st.get("view_colours") or {}
    gid_map = st.get("view_group_ids") or {}
    pos_map = st.get("view_positions") or {}
    al_map = st.get("view_agent_labels") or {}
    agents = []
    for a in st.get("agent_rows", []):
        cid = a["registry_canonical_id"]
        own = a.get("display_name") or a["name"]
        stored = shown_map.get(cid, "")
        agents.append(dict(
            agent_id=cid,
            shown_name=stored if stored else own,
            own_name=own,
            renamed=bool(stored),
            colour=colour_map.get(cid, ""),
            labels=list(al_map.get(cid, [])),
            group_id=gid_map.get(cid),
            position=pos_map.get(cid),
            hidden=(cid in hidden_ids),
        ))
    for ext in st.get("outside_agents", []):
        cid = ext.get("id", "")
        own = ext.get("display_name") or ext.get("handle") or cid
        stored = shown_map.get(cid, "")
        agents.append(dict(
            agent_id=cid,
            shown_name=stored if stored else own,
            own_name=own,
            renamed=bool(stored),
            colour=colour_map.get(cid, ""),
            labels=list(al_map.get(cid, [])),
            group_id=gid_map.get(cid),
            position=pos_map.get(cid),
            hidden=(cid in hidden_ids),
        ))
    return dict(
        revision=int(st.get("view_revision", 1)),
        agents=agents,
        groups=groups,
        labels=labels,
        incomplete=list(st.get("directory_incomplete") or []),
    )


_VALID_COLOURS = {"", "red", "orange", "yellow", "green", "teal", "blue", "purple", "pink", "brown", "grey"}


class H(fc.H):
    def record(self, path):
        fc.state.setdefault("agents_calls", []).append(dict(path=path))

    def r_GET(self, path, q):
        st = fc.state
        if path == "/__fake/calls":
            return self.send_json(st.get("agents_calls", []))
        if path == "/__fake/view_patches":
            return self.send_json(st.get("view_patches", []))
        if path == "/__fake/view_snapshot":
            return self.send_json(_view_snapshot(st))
        if path == "/api/agents/view":
            return self.send_json(_view_snapshot(st))
        if path == "/auth/me" and self.headers.get("Authorization", "") == "":
            return self.send_json({"user": {"id": "usr_1", "username": "alex", "is_admin": bool(st.get("admin"))}})
        if path == "/api/agents/working":
            rows = [dict(name=n, mood=m) for n, m in st.get("moods", {}).items()]
            return self.send_json(dict(agents=rows, working=sum(1 for r in rows if r["mood"] == "working")))
        if path == "/api/agents" and st.get("list_fail"):
            return self.send_json({"detail": "forbidden"}, st["list_fail"])
        if path == "/api/agents/directory":
            if st.get("dir_delay_ms"):
                time.sleep(int(st["dir_delay_ms"]) / 1000.0)
            if st.get("directory_404"):
                return self.send_json({"detail": "not found"}, 404)
            if st.get("directory_status"):
                return self.send_json({"detail": "directory error"}, st["directory_status"])
            if st.get("list_fail"):
                return self.send_json({"detail": "forbidden"}, st["list_fail"])
            inc = list(st.get("directory_incomplete") or [])
            if inc:
                extra = [dict(x) for x in st.get("outside_agents", [])]
                return self.send_json(dict(
                    agents=extra, groups=[], labels=[], revision=0,
                    hidden_count=0, other_owners_count=0, unresolved_count=0,
                    incomplete=inc,
                ))
            hidden_names = set(st.get("directory_hidden_names") or [])
            hidden_ids = set(st.get("view_hidden_ids") or set())
            shown_map = st.get("view_shown_names") or {}
            colour_map = st.get("view_colours") or {}
            gid_map = st.get("view_group_ids") or {}
            pos_map = st.get("view_positions") or {}
            al_map = st.get("view_agent_labels") or {}
            rows = []
            hidden_count = 0
            for a in st["agent_rows"]:
                cid = a["registry_canonical_id"]
                is_hidden = (a["name"] in hidden_names) or (cid in hidden_ids)
                if is_hidden:
                    hidden_count += 1
                shown = shown_map.get(cid) or a.get("shown_name") or a.get("display_name") or a["name"]
                rows.append(dict(
                    id=cid,
                    canonical_id=cid,
                    handle="@" + a["name"],
                    display_name=a.get("display_name") or a["name"],
                    name=a["name"],
                    bio="",
                    bio_untrusted=True,
                    role=None,
                    title=None,
                    projects=[],
                    is_pa=False,
                    status="active",
                    framework=a.get("framework", "openclaw"),
                    origin="taos-deployed",
                    deployed=True,
                    picture="",
                    actions=["view", "message", "permissions", "start", "stop", "restart"],
                    state=a.get("status", "running"),
                    last_seen=None,
                    machine=a.get("remote", ""),
                    shown_name=shown,
                    colour=colour_map.get(cid, ""),
                    labels=list(al_map.get(cid, [])),
                    group_id=gid_map.get(cid),
                    position=pos_map.get(cid),
                    hidden=is_hidden,
                ))
            for ext in st.get("outside_agents", []):
                row = dict(ext)
                cid = row.get("id", "")
                if cid in hidden_ids:
                    row["hidden"] = True
                if row.get("hidden"):
                    hidden_count += 1
                if cid in shown_map:
                    row["shown_name"] = shown_map[cid] or row.get("display_name") or row.get("handle") or cid
                if cid in colour_map:
                    row["colour"] = colour_map[cid]
                if cid in al_map:
                    row["labels"] = list(al_map[cid])
                if cid in gid_map:
                    row["group_id"] = gid_map[cid]
                if cid in pos_map:
                    row["position"] = pos_map[cid]
                rows.append(row)
            explicit_hc = int(st.get("directory_hidden_count", 0))
            return self.send_json(dict(
                agents=rows,
                groups=sorted([dict(g) for g in st.get("view_groups", [])], key=lambda g: (g.get("position", 0), g.get("id", 0))),
                labels=[dict(l) for l in st.get("view_labels", [])],
                revision=int(st.get("view_revision", 1)),
                hidden_count=max(hidden_count, explicit_hc),
                other_owners_count=int(st.get("directory_other_owners_count", 0)),
                unresolved_count=0,
                incomplete=[],
            ))
        if path == "/api/agents":
            return self.send_json([public(a) for a in st["agent_rows"]])
        if path == "/api/agents/containers":
            return self.send_json([
                dict(name="taos-agent-" + n, agent_name=n, status=s, ip="10.1.0.5" if s == "Running" else None,
                     memory_mb=512.0 if s == "Running" else None, cpu_cores=2)
                for n, s in st["containers"].items() if any(a["name"] == n for a in st["agent_rows"])])
        if path == "/api/agents/registry":
            return self.send_json([dict(canonical_id=a["registry_canonical_id"], user_id=a["_owner"], status="active")
                                   for a in st["agent_rows"]])
        if path == "/api/cluster/workers":
            return self.send_json([dict(w, **fc.ids(w["name"])) for w in st["workers"]])
        if path == "/api/taos-agent/config":
            return self.send_json(dict(model="qwen3-8b", permitted_models=["qwen3-8b"], persona="", framework="opencode",
                                       key_masked="sk-...abcd", system=True))
        parts = path.strip("/").split("/")
        if parts[:2] == ["api", "agents"] and len(parts) == 4 and parts[3] == "trace":
            return self.send_json(dict(agent_name=parts[2], schema_version=1, events=st["trace"]))
        if parts[:2] == ["api", "agents"] and len(parts) == 3 and parts[2] not in ("containers", "registry", "archived"):
            a = next((x for x in st["agent_rows"] if x["name"] == parts[2]), None)
            if a is None:
                return self.send_json({"error": "Agent '%s' not found" % parts[2]}, 404)
            return self.send_json(public(a))
        return super().r_GET(path, q)

    def r_POST(self, path, q):
        st = fc.state
        parts = path.strip("/").split("/")
        if path == "/api/agents/view/groups":
            body = self.body()
            st.setdefault("view_patches", []).append(dict(method="POST", path=path, body=body))
            if st.get("view_delay_ms"):
                time.sleep(int(st["view_delay_ms"]) / 1000.0)
            if st.get("view_fail"):
                return self.send_json({"detail": "view error"}, st["view_fail"])
            name = str(body.get("name") or "").strip()
            colour = str(body.get("colour") or "")
            members = list(body.get("agents") or [])
            if not name or len(name) > 24:
                return self.send_json({"detail": "group name invalid"}, 400)
            if colour not in _VALID_COLOURS:
                return self.send_json({"detail": "colour invalid"}, 400)
            visible = _all_visible_ids(st)
            if any(aid not in visible for aid in members):
                if st.get("directory_incomplete"):
                    return self.send_json({"detail": "agent list is incomplete; try again"}, 503)
                return self.send_json({"detail": "not found"}, 404)
            existing_max = max((int(g.get("id", 0)) for g in st.get("view_groups", [])), default=0)
            gid = max(int(st.get("view_next_group_id", 1)), existing_max + 1)
            st["view_next_group_id"] = gid + 1
            st.setdefault("view_groups", []).append(dict(id=gid, name=name, colour=colour, position=len(st.get("view_groups", [])), collapsed=False))
            for idx, aid in enumerate(members):
                st.setdefault("view_group_ids", {})[aid] = gid
                st.setdefault("view_positions", {})[aid] = idx
            st["view_revision"] = int(st.get("view_revision", 1)) + 1
            _emit_view_changed(st["view_revision"])
            return self.send_json(_view_snapshot(st))
        if path == "/api/agents/view/labels":
            body = self.body()
            st.setdefault("view_patches", []).append(dict(method="POST", path=path, body=body))
            if st.get("view_delay_ms"):
                time.sleep(int(st["view_delay_ms"]) / 1000.0)
            if st.get("view_fail"):
                return self.send_json({"detail": "view error"}, st["view_fail"])
            text = str(body.get("text") or "").strip()
            colour = str(body.get("colour") or "")
            if not text or len(text) > 16:
                return self.send_json({"detail": "label text invalid"}, 400)
            if colour not in _VALID_COLOURS:
                return self.send_json({"detail": "colour invalid"}, 400)
            existing_max = max((int(l.get("id", 0)) for l in st.get("view_labels", [])), default=0)
            lid = max(int(st.get("view_next_label_id", 1)), existing_max + 1)
            st["view_next_label_id"] = lid + 1
            st.setdefault("view_labels", []).append(dict(id=lid, text=text, colour=colour, position=len(st.get("view_labels", []))))
            st["view_revision"] = int(st.get("view_revision", 1)) + 1
            _emit_view_changed(st["view_revision"])
            return self.send_json(_view_snapshot(st))
        if parts[:2] == ["api", "agents"] and len(parts) == 4 and parts[3] in ("start", "stop", "restart", "pause", "resume"):
            name, action = parts[2], parts[3]
            self.record(path)
            if st.get("agent_delay_ms"):
                time.sleep(st["agent_delay_ms"] / 1000.0)
            out = st["outcome"].get("%s/%s" % (name, action))
            if out:
                return self.send_json(out.get("body", {}), out.get("status", 200))
            a = next((x for x in st["agent_rows"] if x["name"] == name), None)
            if a is None:
                return self.send_json({"error": "Agent '%s' not found" % name}, 404)
            if action == "pause" and st["containers"].get(name) != "Running":
                return self.send_json({"error": "Agent '%s' is not running (container is %s)" % (name, st["containers"].get(name))}, 409)
            new = dict(start="Running", restart="Running", stop="Stopped", pause="Frozen", resume="Running")[action]
            st["containers"][name] = new
            if action == "pause":
                a["paused"] = True
            if action in ("resume", "start"):
                a["paused"] = False
            a["status"] = "stopped" if new == "Stopped" else "running"
            if action == "stop":
                return self.send_json(dict(prepare_report={}, stop_result=dict(success=True, output=""), force_killed=False))
            return self.send_json(dict(success=True))
        return super().r_POST(path, q)

    def do_PUT(self):
        self.route("PUT")

    def r_PUT(self, path, q):
        st = fc.state
        body = self.body()
        st.setdefault("view_patches", []).append(dict(method="PUT", path=path, body=body))
        if path == "/api/agents/view/layout":
            if st.get("view_delay_ms"):
                time.sleep(int(st["view_delay_ms"]) / 1000.0)
            if st.get("view_fail"):
                return self.send_json({"detail": "view error"}, st["view_fail"])
            if st.get("directory_incomplete"):
                return self.send_json({"detail": "agent list is incomplete; try again before saving layout"}, 503)
            expected = int(body.get("revision", -1))
            current = int(st.get("view_revision", 1))
            if expected != current:
                return self.send_json({"error": "stale revision", "current": _view_snapshot(st)}, 409)
            req_groups = list(body.get("groups") or [])
            req_ungrouped = list(body.get("ungrouped") or [])
            owned = {g["id"]: g for g in st.get("view_groups", [])}
            seen_groups = set()
            ordered = []
            agent_group = {}
            for g in req_groups:
                gid = int(g.get("id", 0))
                if gid in seen_groups:
                    return self.send_json({"detail": "duplicate group id in layout"}, 400)
                if gid not in owned:
                    return self.send_json({"detail": "group not found"}, 404)
                seen_groups.add(gid)
                members = list(g.get("agents") or [])
                if len(set(members)) != len(members):
                    return self.send_json({"detail": "duplicate agent in a group"}, 400)
                for aid in members:
                    agent_group[aid] = gid
                ordered.extend(members)
            ordered.extend(req_ungrouped)
            if len(set(ordered)) != len(ordered):
                return self.send_json({"detail": "agent named more than once"}, 400)
            visible = _all_visible_ids(st)
            if any(aid not in visible for aid in ordered):
                return self.send_json({"detail": "unknown agent"}, 400)
            named_ids = [int(g["id"]) for g in req_groups]
            pos = 0
            for gid in named_ids + [g["id"] for g in sorted(owned.values(), key=lambda x: (x["position"], x["id"])) if g["id"] not in seen_groups]:
                owned[gid]["position"] = pos
                pos += 1
            for idx, aid in enumerate(ordered):
                st.setdefault("view_group_ids", {})[aid] = agent_group.get(aid)
                st.setdefault("view_positions", {})[aid] = idx
            st["view_revision"] = current + 1
            _emit_view_changed(st["view_revision"])
            return self.send_json(_view_snapshot(st))
        return self.send_json({"detail": "not found"}, 404)

    def do_PATCH(self):
        self.route("PATCH")

    def r_PATCH(self, path, q):
        from urllib.parse import unquote
        st = fc.state
        parts = path.strip("/").split("/")
        body = self.body()
        st.setdefault("view_patches", []).append(dict(method="PATCH", path=path, body=body))
        if st.get("view_delay_ms"):
            time.sleep(int(st["view_delay_ms"]) / 1000.0)
        if st.get("bump_rev_on_next_patch"):
            st["bump_rev_on_next_patch"] = False
            st["view_revision"] = int(st.get("view_revision", 1)) + 1
        if st.get("view_fail"):
            return self.send_json({"detail": "view error"}, st["view_fail"])
        if st.get("view_fail_patch"):
            return self.send_json({"detail": "label update refused"}, 400)
        if parts[:4] == ["api", "agents", "view", "agents"] and len(parts) == 5:
            agent_id = unquote(parts[4])
            if agent_id not in _all_visible_ids(st):
                return self.send_json({"detail": "not found"}, 404)
            changed = False
            if "shown_name" in body and body["shown_name"] is not None:
                cleaned = str(body["shown_name"]).strip()
                if len(cleaned) > 40:
                    return self.send_json({"detail": "shown_name too long"}, 400)
                if cleaned:
                    st.setdefault("view_shown_names", {})[agent_id] = cleaned
                else:
                    st.setdefault("view_shown_names", {}).pop(agent_id, None)
                changed = True
            if "colour" in body and body["colour"] is not None:
                col = str(body["colour"])
                if col not in _VALID_COLOURS:
                    return self.send_json({"detail": "colour invalid"}, 400)
                st.setdefault("view_colours", {})[agent_id] = col
                changed = True
            if "hidden" in body and body["hidden"] is not None:
                hset = st.setdefault("view_hidden_ids", set())
                if body["hidden"]:
                    hset.add(agent_id)
                else:
                    hset.discard(agent_id)
                changed = True
            if "labels" in body and body["labels"] is not None:
                valid_ids = {l["id"] for l in st.get("view_labels", [])}
                lids = [int(x) for x in body["labels"]]
                if len(lids) > 5:
                    return self.send_json({"detail": "too many labels"}, 400)
                if any(x not in valid_ids for x in lids):
                    return self.send_json({"detail": "not found"}, 404)
                st.setdefault("view_agent_labels", {})[agent_id] = lids
                changed = True
            if changed:
                st["view_revision"] = int(st.get("view_revision", 1)) + 1
                _emit_view_changed(st["view_revision"])
            return self.send_json(_view_snapshot(st))
        if parts[:4] == ["api", "agents", "view", "groups"] and len(parts) == 5:
            try:
                gid = int(parts[4])
            except ValueError:
                return self.send_json({"detail": "not found"}, 404)
            target = next((g for g in st.get("view_groups", []) if g["id"] == gid), None)
            if target is None:
                return self.send_json({"detail": "not found"}, 404)
            if "name" in body and body["name"] is not None:
                n = str(body["name"]).strip()
                if not n or len(n) > 24:
                    return self.send_json({"detail": "group name invalid"}, 400)
                target["name"] = n
            if "colour" in body and body["colour"] is not None:
                c = str(body["colour"])
                if c not in _VALID_COLOURS:
                    return self.send_json({"detail": "colour invalid"}, 400)
                target["colour"] = c
            if "collapsed" in body and body["collapsed"] is not None:
                target["collapsed"] = bool(body["collapsed"])
            st["view_revision"] = int(st.get("view_revision", 1)) + 1
            _emit_view_changed(st["view_revision"])
            return self.send_json(_view_snapshot(st))
        if parts[:4] == ["api", "agents", "view", "labels"] and len(parts) == 5:
            try:
                lid = int(parts[4])
            except ValueError:
                return self.send_json({"detail": "not found"}, 404)
            target = next((l for l in st.get("view_labels", []) if l["id"] == lid), None)
            if target is None:
                return self.send_json({"detail": "not found"}, 404)
            if "text" in body and body["text"] is not None:
                t = str(body["text"]).strip()
                if not t or len(t) > 16:
                    return self.send_json({"detail": "label text invalid"}, 400)
                target["text"] = t
            if "colour" in body and body["colour"] is not None:
                c = str(body["colour"])
                if c not in _VALID_COLOURS:
                    return self.send_json({"detail": "colour invalid"}, 400)
                target["colour"] = c
            st["view_revision"] = int(st.get("view_revision", 1)) + 1
            _emit_view_changed(st["view_revision"])
            return self.send_json(_view_snapshot(st))
        return self.send_json({"detail": "not found"}, 404)

    def r_DELETE(self, path, q):
        st = fc.state
        parts = path.strip("/").split("/")
        st.setdefault("view_patches", []).append(dict(method="DELETE", path=path, body=None))
        if st.get("view_fail"):
            return self.send_json({"detail": "view error"}, st["view_fail"])
        if parts[:4] == ["api", "agents", "view", "groups"] and len(parts) == 5:
            try:
                gid = int(parts[4])
            except ValueError:
                return self.send_json({"detail": "not found"}, 404)
            before = len(st.get("view_groups", []))
            st["view_groups"] = [g for g in st.get("view_groups", []) if g["id"] != gid]
            if len(st["view_groups"]) == before:
                return self.send_json({"detail": "not found"}, 404)
            gid_map = st.get("view_group_ids") or {}
            for aid in list(gid_map.keys()):
                if gid_map[aid] == gid:
                    gid_map[aid] = None
            st["view_revision"] = int(st.get("view_revision", 1)) + 1
            _emit_view_changed(st["view_revision"])
            return self.send_json(_view_snapshot(st))
        if parts[:4] == ["api", "agents", "view", "labels"] and len(parts) == 5:
            try:
                lid = int(parts[4])
            except ValueError:
                return self.send_json({"detail": "not found"}, 404)
            before = len(st.get("view_labels", []))
            st["view_labels"] = [l for l in st.get("view_labels", []) if l["id"] != lid]
            if len(st["view_labels"]) == before:
                return self.send_json({"detail": "not found"}, 404)
            al_map = st.get("view_agent_labels") or {}
            for aid in list(al_map.keys()):
                al_map[aid] = [x for x in al_map[aid] if x != lid]
            st["view_revision"] = int(st.get("view_revision", 1)) + 1
            _emit_view_changed(st["view_revision"])
            return self.send_json(_view_snapshot(st))
        return self.send_json({"detail": "not found"}, 404)


_orig_control = fc.H.control


def control(self, verb, path):
    if path == "/__fake/calls":
        return self.send_json(fc.state.get("agents_calls", []))
    if path == "/__fake/view_patches":
        return self.send_json(fc.state.get("view_patches", []))
    if path == "/__fake/view_snapshot":
        return self.send_json(_view_snapshot(fc.state))
    body = self.body()
    handled = False
    with fc.lock:
        if body.get("agents") == "seed":
            seed(); fc.state["identity"] = None; fc.state["this_computer"] = None; handled = True
        elif body.get("agents") == "empty":
            seed(); fc.state["agent_rows"] = []; fc.state["containers"] = {}; handled = True
        for k in ("admin", "outcome", "agent_delay_ms", "list_fail", "trace", "moods",
                  "directory_404", "directory_status", "directory_incomplete",
                  "directory_hidden_count", "directory_other_owners_count",
                  "directory_hidden_names", "outside_agents",
                  "view_labels", "view_agent_labels", "view_shown_names", "view_fail",
                  "view_fail_patch", "view_delay_ms", "dir_delay_ms",
                  "bump_rev_on_next_patch",
                  "view_groups", "view_group_ids", "view_positions", "view_revision"):
            if k in body:
                fc.state[k] = body[k]; handled = True
        if body.get("external_reorder"):
            ext = body["external_reorder"]
            for g in (ext.get("groups") or []):
                gid = int(g["id"])
                for idx, aid in enumerate(g.get("agents") or []):
                    fc.state.setdefault("view_group_ids", {})[aid] = gid
                    fc.state.setdefault("view_positions", {})[aid] = idx
            for idx, aid in enumerate(ext.get("ungrouped") or []):
                fc.state.setdefault("view_group_ids", {})[aid] = None
                fc.state.setdefault("view_positions", {})[aid] = idx
            fc.state["view_revision"] = int(fc.state.get("view_revision", 1)) + 1
            _emit_view_changed(fc.state["view_revision"])
            handled = True
        if "sitting" in body:
            fc.set_sitting(body["sitting"]); handled = True
        if body.get("untold"):  # the controller could not tell its own id for the rows
            fc.state["identity"] = dict(fc.state["identity"], device_id=None); handled = True
        if body.get("same_name"):  # a worker that carries the controller's name, with an agent on it
            fc.state["workers"].append(dict(name=body["same_name"], status="online", kind="worker"))
            fc.state["agent_rows"].append(agent("twin", "Twin", remote=body["same_name"]))
            handled = True
        if "set_container" in body:
            fc.state["containers"][body["set_container"]["name"]] = body["set_container"]["status"]; handled = True
    return _orig_control(self, verb, path)


H.control = control

_orig_fx = fc.fx


def fx(name):
    raw = _orig_fx(name)
    if name == "auth_login.json":
        import json
        d = json.loads(raw)
        d["user"]["is_admin"] = bool(fc.state.get("admin"))
        return json.dumps(d)
    return raw


fc.fx = fx


def main():
    fc.end_with_parent()  # tsk-rq3vxj: end with the test that started us
    import argparse
    from http.server import ThreadingHTTPServer
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=0)
    a = ap.parse_args()
    fc.reset()
    seed()
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), H)
    srv.daemon_threads = True
    print("LISTENING %d" % srv.server_address[1], flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
