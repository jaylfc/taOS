#!/usr/bin/env python3
"""The foundation's fake controller, extended for the Memory app.

native/testing/fake_memory.py serves the memory routes. This adds:
  GET /api/agents               -> state["agents"], shaped like the controller's list
  GET /api/providers            -> a short list whose models the picker offers
  member: true                  -> the sign-in answer itself says so

Controls (POST /__fake/config), beside the base ones (fail, delay_ms, delay_path, member, memory):
  {"seed": "design"}    the filled controller of the pictures
  {"seed": "empty"}     nothing kept, nothing sorted, no agent
  {"agents": [...]}     replace the agent list
"""
import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "testing"))
import fake_controller as fc  # noqa: E402

AGENTS = [
    dict(name="mira", display_name="Mira", color="#1F6FE0", memory_mode="shared", model="qwen3:8b"),
    dict(name="scout", display_name="Scout", color="#0B7D74", model="llama3.2"),
    dict(name="pip", display_name="Pip", color="#B4570C", model="phi4"),
]
PROVIDERS = [dict(name="Ollama", type="ollama", status="ok", enabled=True,
                  models=[{"name": m, "size_mb": 0} for m in ("qwen3:4b", "qwen3:8b", "llama3.2")]
                  + [{"id": "phi4"}])]


def seed(which):
    fc.fake_memory.reset(fc.state)
    fc.state["agents"] = copy.deepcopy(AGENTS)
    fc.state["providers"] = copy.deepcopy(PROVIDERS)
    if which != "empty":
        return
    m = fc.state["memory"]
    fc.state["agents"] = []
    m.update(sessions=[], lines=[], agent_configs={})
    m["stats"] = {"kg": {"entities": 0, "triples": 0, "active_triples": 0}, "vector": {},
                  "archive": {"total_events": 0, "oldest_event": None, "newest_event": None, "active_files": 0,
                              "compressed_files": 0, "disk_usage_mb": 0.0, "user_tracking_enabled": True},
                  "catalog": {}, "crystals": {}}
    m["catalog_stats"] = {"total_sessions": 0, "total_sub_sessions": 0, "days_cataloged": 0, "categories": {},
                          "last_split_date": None}


class H(fc.H):
    def send_json(self, obj, status=200, headers=()):
        if status == 200 and self.path == "/auth/login" and fc.state.get("member"):
            answer = json.loads(obj)
            obj = dict(answer, user=dict(answer.get("user", {}), is_admin=False))
        super().send_json(obj, status, headers)

    def control(self, verb, path):
        b = self.body()
        if b.get("seed"):
            with fc.lock:
                seed(b["seed"])
        if "agents" in b:
            with fc.lock:
                fc.state["agents"] = b["agents"]
        return super().control(verb, path)

    def r_GET(self, path, q):
        if path == "/auth/me":
            user = json.loads(fc.fx("auth_me.json"))["user"]
            return self.send_json({"user": dict(user, is_admin=True)})
        if path == "/api/agents":
            with fc.lock:
                return self.send_json(fc.state.get("agents", []))
        return super().r_GET(path, q)


if __name__ == "__main__":
    fc.H = H
    fc.main()
