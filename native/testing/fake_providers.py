"""Providers and secrets for fake_controller.py, shaped like the controller at v1.0.0-beta.59.

Controls (POST /__fake/config):
  providers: [row, ...]  replace the list
  member: true           signed in, not an admin: reads work, every change and every secret route is 403
  models_source: "..."   add it to the add reply (newer controllers send it)
  priority_ignored: true an older controller: PATCH answers "updated" and leaves the order as it was
                         (a newer one takes 1 to 999 and answers 422 to anything else)
  echo_secret: shape     secret routes refuse and quote the request back; shape is one of ECHO
GET /__fake/stats adds provider_calls, providers and secrets (names with a SHA-256 of each value, never a value).
"""
import copy
import hashlib
import json
import os
from urllib.parse import unquote

FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "taos-client", "tests", "fixtures",
                       "providers.json")
CLOUD = ["anthropic", "deepseek", "kilocode", "nous", "openai", "openai-compatible", "openrouter"]
LOCAL = ["exo", "llama-cpp", "mlx", "ollama", "rkllama", "sd-cpp", "vllm"]
ECHO = {
    "raw_text": (500, lambda body: "failed: " + body),
    "error_string": (400, lambda body: json.dumps({"error": "bad request: " + body})),
    "detail_object": (422, lambda body: json.dumps({"detail": {"input": body}})),
    "detail_list": (422, lambda body: json.dumps({"detail": [{"loc": ["body"], "msg": body}]})),
    "conflict": (409, lambda body: json.dumps({"error": "Secret already exists", "sent": body})),
}
CONTROLS = ("providers", "member", "models_source", "echo_secret", "priority_ignored")


def reset(state):
    with open(FIXTURE, encoding="utf-8") as f:
        rows = json.load(f)
    state.update(providers=rows, secrets={}, member=False, models_source=None, echo_secret=None, provider_calls=[],
                 priority_ignored=False)


def control(state, b):
    for k in CONTROLS:
        if k in b:
            state[k] = copy.deepcopy(b[k])


def stats(state):
    return {"provider_calls": list(state["provider_calls"]),
            "providers": [{k: v for k, v in p.items() if k != "api_key"} for p in state["providers"]],
            "secrets": {n: hashlib.sha256(v.encode()).hexdigest() for n, v in state["secrets"].items()}}


def handle(h, state, path):
    """True when the request was one of ours (it is already authenticated)."""
    verb = h.command  # the base class folds PUT and PATCH into DELETE
    if path == "/auth/me" and state["member"]:
        h.send_json({"user": {"id": "u2", "username": "sam", "is_admin": False}})
        return True
    if not (path.startswith("/api/providers") or path.startswith("/api/secrets")):
        return False
    state["provider_calls"].append("%s %s" % (verb, path))
    admin_only = verb != "GET" or path.startswith("/api/secrets")
    if state["member"] and admin_only:
        h.send_json({"detail": "Admin access required"}, 403)
        return True
    if path.startswith("/api/secrets"):
        _secrets(h, state, verb, unquote(path[len("/api/secrets"):]).lstrip("/"))
    else:
        # Like the real router, decode first: a name with "/" in it matches no route.
        _providers(h, state, verb, unquote(path).strip("/").split("/")[2:])
    return True


def _providers(h, state, verb, rest):
    rows, body = state["providers"], h.body()
    name = rest[0] if rest else None
    row = next((p for p in rows if p["name"] == name), None)
    if verb == "GET" and not rest:
        out = [dict(p) for p in rows]
        if state["member"]:
            for p in out:
                p.pop("api_key", None)
        return h.send_json(out)
    if verb == "GET" and rest == ["types"]:
        return h.send_json({"all": sorted(CLOUD + LOCAL), "cloud": CLOUD, "local": LOCAL})
    if verb == "POST" and rest == ["test"]:
        up = "down" not in body.get("url", "")
        return h.send_json({"reachable": up, "response_ms": 12, "models": [{"name": "m1", "size_mb": 0}] if up else [],
                            "error": None if up else "Connection refused"})
    if verb == "POST" and not rest:
        if any(p["name"] == body.get("name") or (p.get("type"), p.get("url")) == (body.get("type"), body.get("url"))
               for p in rows):
            return h.send_json({"error": "Provider already exists"}, 409)
        kind = body.get("type")
        rows.append(dict(body, status="ok", response_ms=12, models=[{"id": "m1"}], source="local", enabled=True,
                         category="cloud" if kind in CLOUD else "local"))
        extra = {"models_source": state["models_source"]} if state["models_source"] else {}
        return h.send_json(dict({"status": "added", "name": body.get("name")}, **extra))
    if len(rest) == 1 and verb == "DELETE":  # the real route answers 200 for an unknown name too
        state["providers"] = [p for p in rows if p["name"] != name]
        return h.send_json({"status": "deleted", "name": name})
    if row is None:
        return h.send_json({"error": "Provider '%s' not found" % name}, 404)
    if len(rest) == 1 and verb == "PATCH":
        if state["priority_ignored"]:
            body = {k: v for k, v in body.items() if k != "priority"}
        order = body.get("priority")
        if order is not None and not (type(order) is int and 1 <= order <= 999):
            return h.send_json({"detail": "priority must be between 1 and 999"}, 422)
        row.update({k: v for k, v in body.items() if v is not None})
        return h.send_json({"status": "updated", "name": name})
    if verb == "POST" and rest[1:] == ["start"]:
        row["lifecycle_state"] = "running"
        return h.send_json({"status": "started", "name": name})
    if verb == "POST" and rest[1:] == ["stop"]:
        if not isinstance(body.get("force", False), bool) or h.headers.get("Content-Type") != "application/json":
            return h.send_json({"detail": "body required"}, 422)
        row["lifecycle_state"] = "stopped"
        return h.send_json({"status": "stopped", "name": name})
    h.send_json({"detail": "Not Found"}, 404)


def _secrets(h, state, verb, name):
    body, store = h.body(), state["secrets"]
    if state["echo_secret"]:
        status, shape = ECHO[state["echo_secret"]]
        return h.send_json(shape(h._raw.decode()).encode(), status)
    if verb == "POST" and not name:
        if body.get("name") in store:
            return h.send_json({"error": "Secret already exists"}, 409)
        store[body["name"]] = body["value"]
        return h.send_json({"id": len(store), "status": "created"})
    if name not in store:
        return h.send_json({"error": "Secret not found"}, 404)
    if verb == "PUT":
        if "value" in body:
            store[name] = body["value"]
        return h.send_json({"status": "updated"})
    if verb == "DELETE":
        del store[name]
        return h.send_json({"status": "deleted"})
    h.send_json({"detail": "Not Found"}, 404)
