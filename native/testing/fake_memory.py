"""Memory routes for fake_controller.py, shaped like `routes/memory_management.py`, `routes/catalog.py`,
`routes/librarian.py`, `routes/settings.py` (memory-url) and the taosmd 0.4.0 backend behind them.

Controls (POST /__fake/config):
  memory: {key: value}   replace parts of state["memory"]: caps, stats, catalog_stats, sessions, lines,
                         settings, schema, model, model_supported, url, reachable, agent_configs, index
  member: true           (see fake_providers.py) admin routes answer 403
GET /__fake/stats adds memory_calls ("VERB /path" in order) and memory (the state after the changes).

No route here deletes a kept record, as on the controller.
"""
import copy
import datetime
import json
import re
from urllib.parse import parse_qs, unquote, urlparse

LOCAL_URL = "http://localhost:7900"
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")

# TaOSmdBackend.get_settings_schema(), taosmd 0.4.0: no titles
SCHEMA = {"type": "object", "properties": {
    "default_strategy": {"type": "string", "enum": ["thorough", "fast", "minimal", "custom"],
                         "description": "Default memory processing strategy for agents."},
    "processing_schedule": {"type": "string", "description": "Cron expression for scheduled memory processing."},
    "enricher_model": {"type": "string", "description": "Model name used for memory enrichment."},
    "crystallize_enabled": {"type": "boolean", "description": "Whether session crystallization is enabled."},
    "secret_filter_mode": {"type": "string", "enum": ["redact", "reject", "warn"],
                           "description": "How to handle detected secrets in memory."},
    "retention_hot_threshold": {"type": "number", "minimum": 0, "maximum": 1,
                                "description": "Retention score threshold for hot tier."},
    "retention_warm_threshold": {"type": "number", "minimum": 0, "maximum": 1,
                                 "description": "Retention score threshold for warm tier."},
    "retention_cold_threshold": {"type": "number", "minimum": 0, "maximum": 1,
                                 "description": "Retention score threshold for cold tier."},
    "archive_compress_days": {"type": "integer", "description": "Number of days before archive files are compressed."},
}}
SETTINGS = {"default_strategy": "thorough", "processing_schedule": "0 2 * * *", "enricher_model": "qwen3:4b",
            "crystallize_enabled": True, "secret_filter_mode": "redact", "retention_hot_threshold": 0.8,
            "retention_warm_threshold": 0.5, "retention_cold_threshold": 0.2, "archive_compress_days": 7}
CAPS = {"name": "taosmd", "version": "0.4.0", "capabilities": [
    "kg", "vector", "archive", "catalog", "crystals", "pipeline", "retention", "leases", "mesh_sync"]}


def today():
    return datetime.datetime.now(datetime.timezone.utc).date()


def row(i, day, start, minutes, topic, description, category, turns):
    at = datetime.datetime.combine(day, datetime.time(start[0], start[1]), datetime.timezone.utc)
    end = at + datetime.timedelta(minutes=minutes)
    return dict(id=i, date=day.isoformat(), start_time=at.timestamp(), end_time=end.timestamp(), topic=topic,
                description=description, category=category,
                archive_file="/srv/fake-private/archive/%s.jsonl" % day.isoformat(),
                split_file="/srv/fake-private/sessions/%d.jsonl" % i, line_start=1, line_end=turns,
                turn_count=turns, tier=2, partial=0, created_at=end.timestamp(), start_str=at.strftime("%H:%M"),
                end_str=end.strftime("%H:%M"), date_str=at.strftime("%A %B %d, %Y"), duration_str="%dmin" % minutes)


def reset(state):
    t = today()
    y = t - datetime.timedelta(days=1)
    sessions = [
        row(41, y, (9, 5), 42, "Backup plan for the studio", "Where the second copies go and how often they are "
            "checked.", "planning", 34),
        row(42, y, (11, 20), 18, "Printer keeps dropping off the network", "Traced to the address changing after "
            "a restart; fixed with a reservation.", "troubleshooting", 12),
        row(43, y, (15, 2), 65, "Holiday guide, first draft", "Outline, tone and the places to include.",
            "writing", 51),
        row(40, t - datetime.timedelta(days=3), (16, 40), 25, "Bakery poster ideas",
            "Three directions for the window poster.", "design", 20),
        row(44, t, (8, 10), 12, "Morning summary", "What is due today.", "planning", 8),
    ]
    lines = [
        {"timestamp": sessions[0]["start_time"] + 1, "event_type": "conversation", "agent_name": None,
         "summary": "Where should the second copy of the studio files live?",
         "data": {"content": "Where should the second copy of the studio files live?"}},
        {"timestamp": sessions[0]["start_time"] + 40, "event_type": "conversation", "agent_name": "mira",
         "summary": "On the machine in the office, checked every Sunday.",
         "data": {"content": "On the machine in the office, checked every Sunday. A third copy off site is worth it."}},
        {"timestamp": sessions[0]["start_time"] + 70, "event_type": "tool_call", "agent_name": "mira",
         "summary": "Checked free space on the office machine", "data": {"tool": "disk_usage"}},
    ]
    state.update(memory_calls=[], memory=dict(
        caps=copy.deepcopy(CAPS),
        stats={"kg": {"entities": 184, "triples": 612, "active_triples": 571}, "vector": {},
               "archive": {"total_events": 12480, "oldest_event": 1790000000.0, "newest_event":
                           datetime.datetime.now(datetime.timezone.utc).timestamp() - 300, "active_files": 4,
                           "compressed_files": 88, "disk_usage_mb": 46.2, "user_tracking_enabled": True},
               "catalog": {}, "crystals": {}},
        catalog_stats={"total_sessions": 326, "total_sub_sessions": 0, "days_cataloged": 92,
                       "categories": {"planning": 120}, "last_split_date": y.isoformat()},
        sessions=sessions, lines=[json.dumps(x) for x in lines], settings=copy.deepcopy(SETTINGS),
        schema=copy.deepcopy(SCHEMA), model=None, model_supported=True, url=LOCAL_URL, reachable=True,
        agent_configs={"mira": {"strategy": "fast", "layers": ["archive", "catalog", "kg"]}}, index=None))


def control(state, b):
    if "memory" in b:
        state["memory"].update(copy.deepcopy(b["memory"]))


def stats(state):
    return {"memory_calls": list(state["memory_calls"]), "memory": state["memory"]}


def day_result(m, date):
    have = sum(1 for s in m["sessions"] if s["date"] == date)
    split = {"date": date, "sessions_created": have or 0}
    if have:
        split["skipped"] = True
    else:
        split["error"] = "no archive file"
    return {"date": date, "split": split, "intake_classify": {"count": 0, "results": [], "errors": []},
            "enrich": {"enriched": have, "tier": 2, "model": "qwen3:4b", "errors": []},
            "crystallize": {"crystallized": have, "errors": []}, "total_time": 1.2}


def endpoint(m):
    host = urlparse(m["url"]).hostname or ""
    out = {"url": m["url"], "is_local": host in ("localhost", "127.0.0.1", "::1"), "reachable": m["reachable"]}
    if m["reachable"]:
        out["tier"] = "gpu-8gb"
    return out


def handle(h, state, path, query):
    """True when the request was one of ours (it is already authenticated)."""
    verb = h.command
    agent = re.fullmatch(r"/api/agents/([^/]+)/memory-config", path)
    catalog = path.startswith("/api/memory/catalog/")
    if not (agent or path.startswith("/api/memory/") or path == "/api/settings/memory-url"):
        return False
    state["memory_calls"].append("%s %s" % (verb, path))
    m = state["memory"]
    send = h.send_json
    open_to_members = catalog or (path == "/api/memory/model" and verb == "GET")
    if state["member"] and not open_to_members:
        send({"detail": "Admin access required"}, 403)
        return True
    b = h.body()
    if agent:
        name = unquote(agent.group(1))
        if verb == "PUT":
            m["agent_configs"][name] = b
        send(m["agent_configs"].get(name, {"strategy": "thorough", "layers": []}))
    elif path == "/api/memory/backend/capabilities":
        send(m["caps"])
    elif path == "/api/memory/stats":
        send(m["stats"])
    elif path == "/api/memory/backend/settings-schema":
        send(m["schema"])
    elif path == "/api/memory/settings":
        if verb == "PUT":
            m["settings"].update(b)
        send(m["settings"])
    elif path == "/api/memory/model":
        if verb == "PUT":
            if not b.get("clear") and not str(b.get("model") or "").strip():
                send({"detail": "model is required unless clear=true"}, 400)
                return True
            m["model"] = None if b.get("clear") else b["model"]
            send({"model": m["model"]})
        else:
            send({"model": m["model"], "supported": m["model_supported"]})
    elif path == "/api/settings/memory-url":
        if verb == "PUT":
            url = str(b.get("url", "")).strip().rstrip("/")
            if urlparse(url).scheme not in ("http", "https") or not urlparse(url).hostname:
                send({"error": "URL must use http:// or https:// scheme"}, 400)
                return True
            m["url"], m["reachable"] = url, "nowhere" not in url
        send(endpoint(m))
    elif path == "/api/memory/catalog/stats":
        send(m["catalog_stats"])
    elif path.startswith("/api/memory/catalog/date/"):
        d = path.rsplit("/", 1)[1]
        send(sorted((s for s in m["sessions"] if s["date"] == d), key=lambda s: s["start_time"]))
    elif path == "/api/memory/catalog/search":
        q = parse_qs(query).get("q", [""])[0].lower()
        send([s for s in m["sessions"] if q in (s["topic"] + " " + s["description"]).lower()][:20])
    elif re.fullmatch(r"/api/memory/catalog/session/\d+/context", path):
        want = int(path.split("/")[-2])
        found = [s for s in m["sessions"] if s["id"] == want]
        if found:
            send(dict(found[0], archive_lines=m["lines"], lines_returned=len(m["lines"])))
        else:
            send({"detail": "Session not found"}, 404)
    elif path == "/api/memory/catalog/index" and verb == "POST":
        days = [b.get(k) for k in ("date", "start_date", "end_date")]
        if any(d and not DATE.fullmatch(d) for d in days):
            send({"error": "dates must be YYYY-MM-DD"}, 400)
        elif m["index"] is not None:
            send(m["index"])
        elif b.get("date"):
            send(day_result(m, b["date"]))
        elif b.get("start_date") and b.get("end_date"):
            a, z = (datetime.date.fromisoformat(b[k]) for k in ("start_date", "end_date"))
            send([day_result(m, (a + datetime.timedelta(days=i)).isoformat()) for i in range((z - a).days + 1)])
        else:
            send(day_result(m, (today() - datetime.timedelta(days=1)).isoformat()))
    elif path == "/api/memory/catalog/rebuild" and verb == "POST":
        send([day_result(m, d) for d in sorted({s["date"] for s in m["sessions"]})])
    else:
        send({"detail": "Not Found"}, 404)
    return True
