#!/usr/bin/env python3
"""The foundation's fake controller, extended for the unified Models app.

Serves provider, secret, agent, model catalogue, download, cluster worker,
and offline-model routes.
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

CATALOG_MODELS = [
    dict(id="gemma-3-4b", name="Gemma 3 4B", description="Fast on-device assistant model.",
         compatibility="green", capabilities=["chat", "code"], has_downloaded_variant=True,
         variants=[dict(id="q4_k_m", size_mb=2800, downloaded=True)]),
    dict(id="qwen3-8b", name="Qwen 3 8B", description="General reasoning and coding model.",
         compatibility="yellow", capabilities=["chat", "code", "reasoning"], has_downloaded_variant=False,
         variants=[dict(id="q4_k_m", size_mb=5120, downloaded=False)]),
]
DOWNLOADED_FILES = [
    dict(filename="gemma-3-4b-q4_k_m.gguf", size_mb=2800, format="gguf", model_id="gemma-3-4b"),
]
WORKERS = [
    dict(id="w-studio", name="Studio PC", hostname="studio.local", url="http://192.168.1.50:7840",
         backends=[dict(type="llama-cpp", models=[dict(id="qwen3-32b", name="qwen3-32b", size_mb=18400)])]),
    dict(id="w-mac", name="Lab Mac", hostname="mac.local", url="http://192.168.1.51:7840",
         backends=[dict(type="mlx", models=[dict(id="gemma-3-27b", name="gemma-3-27b", size_mb=16000)])]),
]
DEFAULT_OFFLINE = dict(
    available=True, enabled=False, running=False, healthy=False,
    model="LFM3 1.7B", licence="Liquid Open Licence", licence_version="1.0",
    licence_accepted=False, model_id="lfm3-1.7b", sha256="abc123",
    licence_note="Requires accepting the Liquid Open Licence before first download.",
    performance_note="Uses CPU when no GPU is assigned.",
    state="idle", progress=None, size_bytes=1200000000, start_error=None,
)


def seed(which):
    fc.state["providers"] = copy.deepcopy(DESIGN) if which == "design" else []
    fc.state["secrets"] = {n: "seeded-fake" for n in SECRETS} if which == "design" else {}
    fc.state["agents"] = copy.deepcopy(AGENTS)
    fc.state["provider_calls"] = []
    fc.state["add_then_fail"] = 0
    fc.state["catalog_models"] = copy.deepcopy(CATALOG_MODELS) if which == "design" else []
    fc.state["downloaded_files"] = copy.deepcopy(DOWNLOADED_FILES) if which == "design" else []
    fc.state["workers"] = copy.deepcopy(WORKERS) if which == "design" else []
    fc.state["downloads"] = {}
    fc.state["offline_model"] = copy.deepcopy(DEFAULT_OFFLINE)
    fc.state["accept_reply"] = None  # another 2xx body for accept-licence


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
        for k in ("agents", "add_then_fail", "catalog_models", "downloaded_files",
                  "workers", "downloads", "offline_model", "accept_reply"):
            if k in b:
                with fc.lock:
                    fc.state[k] = b[k]
        return super().control(verb, path)

    def r_GET(self, path, q):
        if path == "/auth/me":
            user = json.loads(fc.fx("auth_me.json"))["user"]
            return self.send_json({"user": dict(user, is_admin=True)})
        if path == "/api/agents":
            with fc.lock:
                return self.send_json(fc.state.get("agents", []))
        if path == "/api/models":
            with fc.lock:
                return self.send_json({
                    "models": fc.state.get("catalog_models", []),
                    "downloaded_files": fc.state.get("downloaded_files", []),
                })
        if path == "/api/cluster/workers":
            with fc.lock:
                return self.send_json({"workers": fc.state.get("workers", [])})
        if path == "/api/models/downloads":
            with fc.lock:
                return self.send_json({"downloads": list(fc.state.get("downloads", {}).values())})
        if path.startswith("/api/models/downloads/"):
            dl_id = path.rsplit("/", 1)[-1]
            with fc.lock:
                dl = fc.state.get("downloads", {}).get(dl_id)
                if not dl:
                    return self.send_json({"error": "not found"}, 404)
                return self.send_json(dl)
        if path == "/api/system/offline-model":
            with fc.lock:
                return self.send_json(fc.state.get("offline_model", DEFAULT_OFFLINE))
        return super().r_GET(path, q)

    def r_POST(self, path, q):
        if path == "/api/models/download":
            b = self.body()
            dl_id = f"dl-{b.get('app_id', 'm')}"
            with fc.lock:
                fc.state.setdefault("downloads", {})[dl_id] = {
                    "download_id": dl_id, "app_id": b.get("app_id", ""),
                    "name": b.get("app_id", ""), "percent": 50, "status": "downloading",
                }
            return self.send_json({"download_id": dl_id})
        if path == "/api/system/offline-model/accept-licence":
            with fc.lock:
                om = fc.state.setdefault("offline_model", copy.deepcopy(DEFAULT_OFFLINE))
                reply = fc.state.get("accept_reply")
                om["licence_accepted"] = not (reply and reply.get("accepted") is False)
            return self.send_json({"accepted": True} if reply is None else reply)
        return super().r_POST(path, q)

    def r_PUT(self, path, q):
        if path == "/api/system/offline-model":
            b = self.body()
            with fc.lock:
                om = fc.state.setdefault("offline_model", copy.deepcopy(DEFAULT_OFFLINE))
                en = bool(b.get("enabled", False))
                om["enabled"] = en
                om["running"] = en
                om["healthy"] = en
                om["state"] = "idle"
            return self.send_json({"status": "ok", "enabled": en})
        return super().r_PUT(path, q)

    def r_DELETE(self, path, q):
        if path.startswith("/api/models/"):
            mid = path.rsplit("/", 1)[-1]
            with fc.lock:
                fc.state["downloaded_files"] = [
                    f for f in fc.state.get("downloaded_files", []) if f.get("model_id") != mid
                ]
                for m in fc.state.get("catalog_models", []):
                    if m.get("id") == mid:
                        m["has_downloaded_variant"] = False
            return self.send_json({"ok": True})
        return super().r_DELETE(path, q)


if __name__ == "__main__":
    fc.H = H
    fc.main()
