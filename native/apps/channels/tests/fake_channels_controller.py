#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The fake controller for the Channels tests and pictures.

Routes and answers are copied from tinyagentos/routes/channels.py, channels.py,
routes/channel_hub.py and routes/secrets.py. Test controls:
  GET /__fake/calls    -> "VERB /path" of every channel and secret call, no bodies
  GET /__fake/rows     -> the stored channels
  GET /__fake/secrets  -> the stored secrets, values included (made-up ones only)
  POST /__fake/config  {"member": true} {"channels": []} {"live": null}
"""
import copy
import json
import os
import re
import sys
from urllib.parse import unquote

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "testing"))
import fake_controller as fc  # noqa: E402

SECRET = {"name": "bot_token_secret", "label": "Bot Token (from Secrets)", "type": "secret-select", "required": True}


def _field(name, label, kind="text", required=True, default=None):
    f = {"name": name, "label": label, "type": kind, "required": required}
    if default is not None:
        f["default"] = default
    return f


def _kind(name, difficulty, description, *fields):
    return {"name": name, "difficulty": difficulty, "description": description, "config_fields": list(fields)}


TYPES = {
    "web-chat": _kind("Web Chat", "easy", "Built-in chat in TinyAgentOS UI, zero config"),
    "telegram": _kind("Telegram", "easy", "Telegram bot, just need a token from @BotFather", SECRET),
    "email": _kind("Email", "easy", "Send and receive email",
                   _field("smtp_host", "SMTP Host"), _field("smtp_port", "SMTP Port", "number", default=587),
                   _field("imap_host", "IMAP Host"),
                   _field("email_secret", "Email Credentials (from Secrets)", "secret-select")),
    "discord": _kind("Discord", "advanced", "Discord bot, needs a Discord Developer Application", SECRET,
                     _field("guild_id", "Server/Guild ID", required=False)),
    "slack": _kind("Slack", "advanced", "Slack app, needs Slack API app creation", SECRET,
                   _field("signing_secret", "Signing Secret (from Secrets)", "secret-select")),
    "signal": _kind("Signal", "advanced", "Signal messenger, needs Signal CLI setup",
                    _field("phone_number", "Phone Number")),
    "matrix": _kind("Matrix", "advanced", "Matrix chat, needs homeserver access",
                    _field("homeserver", "Homeserver URL", "url"),
                    _field("access_token_secret", "Access Token (from Secrets)", "secret-select")),
    "webhook": _kind("Webhook", "advanced", "Generic HTTP webhook",
                     _field("url", "Webhook URL", "url"),
                     _field("auth_secret", "Auth Header (from Secrets)", "secret-select", False)),
}

LEAKED = "raw-NOT-A-TOKEN-91aa"


def _row(i, agent, kind, config, enabled=True):
    return {"id": i, "agent_name": agent, "type": kind, "config": config, "enabled": enabled}


DESIGN = [
    _row(1, "mira", "telegram", {"bot_token_secret": "tg-mira"}),
    _row(2, "mira", "email", {"smtp_host": "smtp.example.com", "smtp_port": 587,
                              "imap_host": "imap.example.com", "email_secret": "mail-mira"}, False),
    _row(3, "scout", "webhook", {"url": "https://example.com/hook?key=hook-NOT-A-KEY-33"}),
    # typed into the web form's "from Secrets" box: the token itself, not a name
    _row(4, "scout", "discord", {"bot_token_secret": LEAKED, "guild_id": "4411"}),
]
SECRETS = [dict(name="tg-mira", value="seed-NOT-A-TOKEN-1", agents=["mira"]),
           dict(name="mail-mira", value="seed-NOT-A-TOKEN-2", agents=["mira"])]
AGENTS = [dict(name="mira", display_name="Mira"), dict(name="scout", display_name="Scout"),
          dict(name="pip", display_name="Pip")]
MINE = ["mira"]  # what the member may act on


def seed():
    fc.state["channels"] = copy.deepcopy(DESIGN)
    fc.state["secrets"] = copy.deepcopy(SECRETS)
    fc.state["live"] = {"telegram:mira": {"platform": "telegram", "agent": "mira"}}
    fc.state["channel_calls"] = []
    fc.state["next_id"] = 5


class H(fc.H):
    def send_json(self, obj, status=200, headers=()):
        if status == 200 and self.path == "/auth/login" and fc.state.get("member"):
            answer = json.loads(obj)
            obj = dict(answer, user=dict(answer.get("user", {}), is_admin=False))
        super().send_json(obj, status, headers)

    def control(self, verb, path):
        views = {"/__fake/calls": "channel_calls", "/__fake/rows": "channels", "/__fake/secrets": "secrets"}
        if path in views:
            with fc.lock:
                return self.send_json(list(fc.state[views[path]]))
        b = self.body()
        for k in ("member", "channels", "live"):
            if k in b:
                with fc.lock:
                    fc.state[k] = b[k]
        return super().control(verb, path)

    def allowed(self, agent):
        return not fc.state.get("member") or agent in MINE

    def forbidden(self):
        return self.send_json({"detail": "forbidden"}, 403)

    def channels(self, verb, path):
        with fc.lock:
            fc.state["channel_calls"].append(verb + " " + path)
        b = self.body() if verb == "POST" else {}
        with fc.lock:
            rows, secrets = fc.state["channels"], fc.state["secrets"]
            if path == "/api/channels/types":
                return self.send_json(TYPES)
            if path == "/api/channel-hub/status":
                if fc.state["live"] is None:
                    return self.send_json({"error": "down"}, 500)
                return self.send_json({"connectors": fc.state["live"], "adapters": {},
                                       "channel_assignments": {}})
            if path.startswith("/api/secrets"):
                if fc.state.get("member"):
                    return self.send_json({"detail": "admin privileges required"}, 403)
                if verb == "GET":
                    return self.send_json([dict(s, value="***") for s in secrets])
                if verb == "POST":
                    if any(s["name"] == b["name"] for s in secrets):
                        return self.send_json({"error": "Secret already exists"}, 409)
                    secrets.append(dict(name=b["name"], value=b["value"], agents=b.get("agents", [])))
                    return self.send_json({"id": len(secrets), "status": "created"})
                name = unquote(path.rsplit("/", 1)[1])
                secrets[:] = [s for s in secrets if s["name"] != name]
                return self.send_json({"status": "deleted"})
            if path == "/api/channels" and verb == "GET":
                return self.send_json([dict(r, **TYPES.get(r["type"], {})) for r in
                                       sorted(rows, key=lambda r: (r["agent_name"], r["type"]))
                                       if self.allowed(r["agent_name"])])
            if path == "/api/channels" and verb == "POST":
                if b.get("type") not in TYPES:
                    return self.send_json({"error": "Unknown channel type"}, 400)
                if not self.allowed(b.get("agent_name")):
                    return self.forbidden()
                rows[:] = [r for r in rows if (r["agent_name"], r["type"]) != (b["agent_name"], b["type"])]
                new = fc.state["next_id"]
                fc.state["next_id"] = new + 1
                rows.append(_row(new, b["agent_name"], b["type"], b.get("config", {})))
                return self.send_json({"id": new, "status": "added"})
            toggle = re.fullmatch(r"/api/channels/(\d+)/toggle", path)
            if toggle:
                row = next((r for r in rows if r["id"] == int(toggle[1])), None)
                if not row:
                    return (self.forbidden() if fc.state.get("member")
                            else self.send_json({"error": "Channel not found"}, 404))
                if not self.allowed(row["agent_name"]):
                    return self.forbidden()
                row["enabled"] = b["enabled"]
                return self.send_json({"status": "toggled", "enabled": b["enabled"]})
            one = re.fullmatch(r"/api/channels/([^/]+)/([^/]+)", path)
            if one and verb == "DELETE":
                agent, kind = unquote(one[1]), unquote(one[2])
                if not self.allowed(agent):
                    return self.forbidden()
                before = len(rows)
                rows[:] = [r for r in rows if (r["agent_name"], r["type"]) != (agent, kind)]
                if len(rows) == before:
                    return self.send_json({"error": "Channel not found"}, 404)
                return self.send_json({"status": "removed"})
        return self.send_json({"detail": "Not Found"}, 404)

    def ours(self, path):
        return path.startswith(("/api/channels", "/api/channel-hub", "/api/secrets"))

    def r_GET(self, path, q):
        if self.ours(path):
            return self.channels("GET", path)
        if path == "/auth/me":
            user = json.loads(fc.fx("auth_me.json"))["user"]
            return self.send_json({"user": dict(user, is_admin=not fc.state.get("member"))})
        if path == "/api/agents":
            return self.send_json([a for a in AGENTS if self.allowed(a["name"])])
        return super().r_GET(path, q)

    def r_POST(self, path, q):
        if self.ours(path):
            return self.channels("POST", path)
        return super().r_POST(path, q)

    def r_DELETE(self, path, q):
        if self.ours(path):
            return self.channels("DELETE", path)
        return super().r_DELETE(path, q)


if __name__ == "__main__":
    fc.H = H
    # the secret routes are answered here, not by the providers fake
    providers = fc.fake_providers.handle
    fc.fake_providers.handle = lambda h, state, path: (
        False if path.startswith("/api/secrets") else providers(h, state, path))
    seed()
    reset = fc.reset

    def reset_and_seed():
        reset()
        seed()

    fc.reset = reset_and_seed
    fc.main()
