#!/usr/bin/env python3
"""The foundation's fake controller, extended for the Providers app.

native/testing/fake_providers.py serves the provider and secret routes. This adds:
  GET /api/agents               -> the agents in state["agents"]
  PUT and PATCH as their own verbs, so "fail" can be aimed at one of them
  GET /__fake/calls             -> "VERB /path" of every provider and secret call, in order

Controls (POST /__fake/config), beside the base ones (fail, delay_ms, delay_path):
  {"seed": "design"}    the rows of the approved pictures
  {"seed": "empty"}     no provider
  {"agents": [...]}     replace the agent list
  {"add_then_fail": 500}  POST /api/providers adds the provider and then answers with that status
"""
import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "testing"))
import fake_controller as fc  # noqa: E402


def _row(name, kind, url, models, **extra):
    row = dict(name=name, type=kind, url=url, status="ok", response_ms=200, source="local", enabled=True,
               category="cloud" if kind in ("openai", "openrouter", "deepseek", "nous") else "local",
               models=[{"id": m, "name": m} for m in models])
    row.update(extra)
    return row


ROUTER_MODELS = ["anthropic/claude-sonnet", "deepseek/deepseek-chat", "google/gemma-3-27b-it",
                 "qwen/qwen3-coder"] + ["vendor/model-%03d" % i for i in range(308)]

DESIGN = [
    _row("OpenRouter", "openrouter", "https://openrouter.ai/api/v1", ROUTER_MODELS,
         api_key_secret="provider-OpenRouter-key"),
    _row("DeepSeek", "deepseek", "https://api.deepseek.com",
         ["deepseek-chat", "deepseek-reasoner", "deepseek-coder", "deepseek-v3"],
         api_key_secret="provider-DeepSeek-key"),
    _row("Nous Portal", "nous", "https://inference-api.nousresearch.com/v1", ["hermes-4-70b"],
         status="error", api_key_secret="provider-Nous Portal-key"),
    _row("OpenAI", "openai", "https://api.openai.com/v1", ["gpt-5"], enabled=False, api_key="sk-fake-inline"),
    _row("Ollama", "ollama", "http://localhost:11434",
         ["llama3.2", "qwen3:8b", "gemma3:12b", "phi4", "mistral", "nomic-embed-text"],
         auto_manage=False, keep_alive_minutes=10),
    _row("studio/llama-cpp", "llama-cpp", "http://studio.local:8080", ["qwen3-32b", "gemma-3-27b"],
         status="online", source="worker:studio", category="network", worker_name="Studio PC",
         worker_platform="linux"),
]
AGENTS = [
    dict(name="mira", display_name="Mira", model="anthropic/claude-sonnet", permitted_models=[]),
    dict(name="scout", display_name="Scout", model="llama3.2", permitted_models=["qwen/qwen3-coder"]),
    dict(name="pip", display_name="Pip", model="google/gemma-3-27b-it", permitted_models=[]),
]
SECRETS = ["provider-OpenRouter-key", "provider-DeepSeek-key", "provider-Nous Portal-key"]


def seed(which):
    fc.state["providers"] = copy.deepcopy(DESIGN) if which == "design" else []
    fc.state["secrets"] = {n: "seeded-fake" for n in SECRETS} if which == "design" else {}
    fc.state["agents"] = copy.deepcopy(AGENTS)
    fc.state["provider_calls"] = []
    fc.state["add_then_fail"] = 0


class H(fc.H):
    def do_PUT(self):
        self.route("PUT")

    def do_PATCH(self):
        self.route("PATCH")

    def send_json(self, obj, status=200, headers=()):
        late = fc.state.get("add_then_fail")
        if late and status == 200 and self.command == "POST" and self.path == "/api/providers":
            obj, status = {"detail": "late failure"}, late
        if status == 200 and self.path == "/auth/login" and fc.state.get("member"):
            # the sign-in answer itself says who this is
            answer = json.loads(obj)
            obj = dict(answer, user=dict(answer.get("user", {}), is_admin=False))
        super().send_json(obj, status, headers)

    def control(self, verb, path):
        if path == "/__fake/calls":
            with fc.lock:
                return self.send_json(list(fc.state["provider_calls"]))
        b = self.body()
        if b.get("seed"):
            with fc.lock:
                seed(b["seed"])
        for k in ("agents", "add_then_fail"):
            if k in b:
                with fc.lock:
                    fc.state[k] = b[k]
        return super().control(verb, path)

    def r_GET(self, path, q):
        if path == "/auth/me":  # a member is answered before this; here it is the administrator
            user = json.loads(fc.fx("auth_me.json"))["user"]
            return self.send_json({"user": dict(user, is_admin=True)})
        if path == "/api/agents":
            with fc.lock:
                return self.send_json(fc.state.get("agents", []))
        return super().r_GET(path, q)


if __name__ == "__main__":
    fc.H = H
    fc.main()
