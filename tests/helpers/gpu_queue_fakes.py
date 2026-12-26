"""Shared fakes for the GPU queue tests: mock strata-ctl, mock ComfyUI, fake probe."""
from __future__ import annotations

import base64
import json

import httpx

from tinyagentos.gpu_probe import GpuDevice

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)
STRATA = "http://strata.test:30187"
COMFY = "http://comfy.test:30188"
COMFYCTL = "http://comfyctl.test:30189"
GPU0 = "GPU-3090-uuid"


class World:
    """One shared state for both fake servers and the fake probe."""

    def __init__(self, *, comfy_fails=False, checkpoints=("sd15.safetensors",), loads_to_ready=2,
                 managed=False, ctl_unload_fails=False, hold_polls=0):
        self.calls: list[tuple] = []  # ordered (service, what, detail)
        self.strata = "ready"
        self.holder = None
        self.hold_max = None
        self.comfy_loaded = False
        self.comfy_fails = comfy_fails
        self.checkpoints = list(checkpoints)
        self.loads_to_ready = loads_to_ready
        self._ready_polls = 0
        self.renews = 0
        self.object_info_calls = 0
        self.last_unload_body: dict = {}
        self.last_comfyctl_load: dict = {}
        self.last_prompt: dict = {}
        # managed ComfyUI: the server only exists between comfy-ctl load and unload
        self.managed, self.ctl_unload_fails = managed, ctl_unload_fails
        self.comfy_running, self._comfy_polls = False, 0
        self.hold_polls = hold_polls  # chat 503 engine_held answers before the hold ends

    def used_mb(self) -> int:
        used = 431
        if self.strata in ("ready", "loading"):
            used += 21000
        if self.comfy_loaded:
            used += 6000
        if self.managed and self.comfy_running:
            used += 386  # the CUDA context, gone only when the server stops
        return used

    def probe(self):
        self.calls.append(("probe", "vram", self.used_mb()))
        return [GpuDevice(uuid=GPU0, index=0, name="RTX 3090", total_mb=24576, used_mb=self.used_mb())]

    def note(self, *a):
        self.calls.append(a)

    def names(self):
        return [c[:2] for c in self.calls if c[0] != "probe" or c[1] == "vram"]

    # -- strata-ctl ---------------------------------------------------
    def strata_handler(self, req: httpx.Request) -> httpx.Response:
        if req.headers.get("authorization") != "Bearer tok-strata":
            return httpx.Response(401, json={"error": "bad token"})
        path, body = req.url.path, (json.loads(req.content) if req.content else {})
        if path == "/engine/unload":
            if not body.get("holder"):
                return httpx.Response(400, json={"error": "holder required"})
            self.last_unload_body = body
            self.note("strata", "unload", body["holder"])
            self.strata, self.holder, self.hold_max = "unloaded", body["holder"], body.get("max_hold_s")
            return httpx.Response(200, json={"state": "unloaded", "held": True, "holder": body["holder"],
                                             "hold_until": 9e9, "drain_s": 1.4, "stop_s": 0.3, "total_s": 1.8})
        if path == "/engine/renew":
            if body.get("holder") != self.holder:
                return httpx.Response(409, json={"error": "different holder"})
            self.renews += 1
            self.note("strata", "renew", body["holder"])
            return httpx.Response(200, json={"hold_until": 9e9})
        if path == "/engine/load":
            self.note("strata", "load", body.get("holder"))
            self.strata, self.holder, self._ready_polls = "loading", None, 0
            return httpx.Response(202, json={"state": "loading", "load_estimate_s": 35})
        if path == "/engine/status":
            return httpx.Response(200, json={"state": self.strata, "held": self.holder is not None,
                                             "holder": self.holder,
                                             "card": {"used_mib": self.used_mb(), "total_mib": 24576}})
        if path == "/engine/ready":
            if self.strata == "loading":
                self._ready_polls += 1
                if self._ready_polls >= self.loads_to_ready:
                    self.strata = "ready"
            if self.strata == "ready":
                self.note("strata", "ready", None)
                return httpx.Response(200, json={"ready": True})
            return httpx.Response(503, json={"ready": False})
        return httpx.Response(404)

    # -- ComfyUI ------------------------------------------------------
    def comfyctl_handler(self, req: httpx.Request) -> httpx.Response:
        if req.headers.get("authorization") != "Bearer tok-comfyctl":
            return httpx.Response(401, json={"error": "bad token"})
        path, body = req.url.path, (json.loads(req.content) if req.content else {})
        if path == "/engine/load":
            self.note("comfyctl", "load", body.get("holder"))
            self.last_comfyctl_load = dict(body)
            # measured live: the server cannot start while Strata holds the card (CUDA OOM at startup)
            self.comfy_running, self._comfy_polls = self.strata == "unloaded", 0
            return httpx.Response(202, json={"state": "loading", "load_estimate_s": 12})
        if path == "/engine/ready":
            self._comfy_polls += 1
            ok = self.comfy_running and self._comfy_polls >= 2
            if ok:
                self.note("comfyctl", "ready", None)
            return httpx.Response(200 if ok else 503, json={"ready": ok})
        if path == "/engine/unload":
            self.note("comfyctl", "unload", body.get("holder"))
            if self.ctl_unload_fails:
                return httpx.Response(500, json={"error": "stop failed"})
            self.comfy_running = self.comfy_loaded = False
            return httpx.Response(200, json={"state": "unloaded", "stop_s": 0.4, "killed": False})
        if path == "/engine/status":
            holder = getattr(self, "comfyctl_holder", None)
            return httpx.Response(200, json={"state": "ready" if self.comfy_running else "unloaded",
                                             "held": holder is not None, "holder": holder})
        return httpx.Response(404)

    def comfy_handler(self, req: httpx.Request) -> httpx.Response:
        if self.managed and not self.comfy_running:
            raise httpx.ConnectError("ComfyUI is not running", request=req)
        path = req.url.path
        if path.startswith("/object_info/CheckpointLoaderSimple"):
            self.object_info_calls += 1
            return httpx.Response(200, json={"CheckpointLoaderSimple": {"input": {"required": {
                "ckpt_name": [self.checkpoints]}}}})
        if path == "/prompt":
            self.last_prompt = json.loads(req.content)["prompt"]
            self.note("comfy", "prompt", None)
            if self.comfy_fails:
                return httpx.Response(500, json={"error": "boom"})
            self.comfy_loaded = True
            return httpx.Response(200, json={"prompt_id": "p1"})
        if path == "/history/p1":
            return httpx.Response(200, json={"p1": {"outputs": {"9": {"images": [
                {"filename": "o.png", "subfolder": "", "type": "output"}]}}}})
        if path == "/view":
            return httpx.Response(200, content=PNG)
        if path == "/system_stats":
            used = 6000 * 1024**2 if self.comfy_loaded else 100 * 1024**2
            total = 24576 * 1024**2
            return httpx.Response(200, json={"devices": [{"vram_total": total, "vram_free": total - used}]})
        if path == "/free":
            self.note("comfy", "free", None)
            self.comfy_loaded = False
            return httpx.Response(200, json={})
        return httpx.Response(404)

    def router(self, req: httpx.Request) -> httpx.Response:
        if req.url.host == "strata.test":
            return self.strata_handler(req)
        if req.url.host == "comfyctl.test":
            return self.comfyctl_handler(req)
        if req.url.host == "comfy.test":
            return self.comfy_handler(req)
        return httpx.Response(404)


def install(monkeypatch, world: World):
    real = httpx.AsyncClient

    class Patched(real):
        def __init__(self, *a, **kw):
            kw["transport"] = httpx.MockTransport(world.router)
            super().__init__(*a, **kw)

    monkeypatch.setattr(httpx, "AsyncClient", Patched)
