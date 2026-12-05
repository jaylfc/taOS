#!/usr/bin/env python3
"""Fake cluster controller for native Cluster app tests (stdlib only).

Extends native/testing/fake_controller.py with cluster routes:
  GET  /api/cluster/workers (three tiers: reduced, cluster_read, full)
  GET  /api/cluster/map
  GET  /api/cluster/resources
  GET  /api/devices
  GET  /api/cluster/optimise
  POST /api/cluster/workers/{name}/revoke
  POST /api/cluster/workers/{name}/block
  POST /api/cluster/workers/{name}/unblock
  DELETE /api/cluster/workers/{name}
  POST /api/cluster/workers/{name}/drain
  POST /api/cluster/workers/{name}/cancel-drain
  POST /api/cluster/workers/{name}/update
  POST /api/cluster/update-all
  POST /api/devices/{device_id}/block
  POST /api/devices/{device_id}/unblock
  DELETE /api/devices/{device_id}

Controls (POST /__fake/config):
  {"workers": "seed"|"empty"}, {"admin": bool}, {"tier": "reduced"|"cluster_read"|"full"},
  {"capability_map": {...}}, {"resources": {...}}, {"devices": [...]},
  {"optimise": {...}}, {"worker_delay_ms": N}
GET /__fake/calls returns recorded cluster mutating POSTs: [{"path", "body"}]
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "testing"))
import fake_controller as fc  # noqa: E402


def seed():
    t = time.time()
    fc.state["admin"] = False
    fc.state["tier"] = "full"
    fc.state["worker_delay_ms"] = 0
    fc.state["cluster_calls"] = []
    fc.state["workers"] = [
        dict(
            name="pc",
            url="http://10.0.0.5:7000",
            status="online",
            kind="worker",
            tier_id="x86-cuda-12gb",
            platform="linux",
            last_heartbeat=t,
            backends=[dict(name="ollama:11434", type="ollama", models=["llama3"], loaded_models=["llama3"], capabilities=["chat"], status="ok")],
            models=["llama3"],
            capabilities=["chat"],
            potential_capabilities=["image-gen"],
            hardware=dict(ram_mb=32768, cpu={"cores": 16}, gpu={"type": "nvidia", "vram_mb": 12288}, npu={}, disk={}),
            free_vram_mb=8192,
            used_vram_mb=4096,
            revoked=False,
            blocked=False,
            live_token=True,
            load=0.3,
            resources=["gpu:nvidia", "cpu:x86"],
        ),
        dict(
            name="laptop",
            url="http://10.0.0.6:7000",
            status="offline",
            kind="worker",
            tier_id="apple-m2",
            platform="macos",
            last_heartbeat=0,
            backends=[],
            models=[],
            capabilities=[],
            potential_capabilities=["image-gen"],
            hardware=dict(ram_mb=16384, cpu={"cores": 8}, gpu={"type": "apple", "vram_mb": 0}, npu={"type": "apple"}, disk={}),
            free_vram_mb=0,
            used_vram_mb=0,
            revoked=False,
            blocked=False,
            live_token=True,
            load=0.0,
            resources=["cpu:arm"],
        ),
    ]
    fc.state["capability_map"] = dict(
        generated_at=t,
        nodes=[
            dict(
                name="pc",
                url="http://10.0.0.5:7000",
                platform="linux",
                status="online",
                health="online",
                last_heartbeat=t,
                heartbeat_age_s=0.0,
                load=0.3,
                tier_id="x86-cuda-12gb",
                hardware=dict(ram_mb=32768, cpu={"cores": 16}, gpu={"type": "nvidia", "vram_mb": 12288}, npu={}, disk={}),
                vram=dict(free_mb=8192, used_mb=4096, total_mb=12288),
                capabilities=["chat"],
                potential_capabilities=["image-gen"],
                backends=[dict(name="ollama:11434", type="ollama", kind="ollama", status="ok", capabilities=["chat"], model_count=1, available_model_count=1)],
                placement=[dict(model_id="llama3", capability="chat", backend="ollama:11434", backend_type="ollama", backend_status="ok", state="loaded", vram_required_gb=4.0, health_url="")],
                leases=[],
            ),
            dict(
                name="laptop",
                url="http://10.0.0.6:7000",
                platform="macos",
                status="offline",
                health="offline",
                last_heartbeat=0,
                heartbeat_age_s=None,
                load=0.0,
                tier_id="apple-m2",
                hardware=dict(ram_mb=16384, cpu={"cores": 8}, gpu={"type": "apple", "vram_mb": 0}, npu={"type": "apple"}, disk={}),
                vram=dict(free_mb=0, used_mb=0, total_mb=0),
                capabilities=[],
                potential_capabilities=["image-gen"],
                backends=[],
                placement=[],
                leases=[],
            ),
        ],
        capabilities=[
            dict(capability="chat", active_nodes=["pc"], installed_nodes=[], potential_nodes=["laptop"]),
            dict(capability="image-gen", active_nodes=[], installed_nodes=[], potential_nodes=["pc", "laptop"]),
        ],
    )
    fc.state["resources"] = dict(
        generated_at=t,
        resources=[
            dict(id="controller:local", type="controller", name="local", worker="local", project=None, state="running", cpu_cores=None, memory_mb=None, warnings=[]),
            dict(id="agent:researcher", type="agent", name="researcher", worker="local", project=None, state="running", cpu_cores=2, memory_mb=512, warnings=[]),
            dict(id="backend:pc:ollama:11434", type="backend", name="ollama:11434", worker="pc", project=None, state="running", cpu_cores=None, memory_mb=None, warnings=[]),
            dict(id="app:browser", type="app", name="browser", worker="local", project=None, state="running", cpu_cores=None, memory_mb=None, warnings=[]),
        ],
        errors=[],
    )
    fc.state["devices"] = [
        dict(device_id="dev-1", platform="ios", display_name="iPhone", push_token="", revoked=False, blocked=False, live_token=True, created_at=t),
        dict(device_id="dev-2", platform="android", display_name="Pixel", push_token="https://fcm.googleapis.com/fcm/send/abc", revoked=False, blocked=False, live_token=True, created_at=t),
    ]
    fc.state["optimise"] = dict(
        suggestions=[
            dict(model="embedding-model", current=None, suggested="laptop", reason="laptop has enough resources for embedding — frees up GPU workers for larger tasks", improvement="Frees GPU for chat/image/video inference"),
            dict(model="qwen3-8b", current=None, suggested="pc", reason="pc has 12GB VRAM — best for large model inference", improvement="Fastest inference in the cluster"),
            dict(model="image-generation", current=None, suggested="pc", reason="pc has GPU with 12GB VRAM", improvement="Enable image and video generation"),
        ],
        summary="2 workers online, 3 optimisation suggestions",
        workers=[
            dict(name="pc", status="online", platform="linux", load=0.3, capabilities=["chat"], hardware_summary="32GB RAM · nvidia 12GB"),
            dict(name="laptop", status="offline", platform="macos", load=0.0, capabilities=[], hardware_summary="16GB RAM · apple · apple NPU"),
        ],
    )


def tiered_worker(w, tier):
    """Return a worker dict filtered to the requested tier."""
    if tier == "reduced":
        return dict(name=w["name"], status=w["status"], tier_id=w.get("tier_id", ""), kind=w.get("kind", "worker"))
    if tier == "cluster_read":
        return dict(
            name=w["name"],
            url=w.get("url"),
            status=w["status"],
            kind=w.get("kind"),
            tier_id=w.get("tier_id"),
            platform=w.get("platform"),
            last_heartbeat=w.get("last_heartbeat"),
            backends=[{k: b[k] for k in ("name", "type", "capabilities", "models", "loaded_models", "status") if k in b} for b in w.get("backends", [])],
            models=w.get("models", []),
            capabilities=w.get("capabilities", []),
            potential_capabilities=w.get("potential_capabilities", []),
            free_vram_mb=w.get("free_vram_mb"),
            resources=w.get("resources", []),
        )
    return w


def record_call(path, body):
    fc.state.setdefault("cluster_calls", []).append(dict(path=path, body=body, t=time.time()))


class H(fc.H):
    def record(self, path, body=None):
        record_call(path, body or self.body())

    def r_GET(self, path, q):
        st = fc.state
        tier = st.get("tier", "full")
        delay = st.get("worker_delay_ms", 0)
        if delay and path.startswith("/api/cluster"):
            time.sleep(delay / 1000.0)

        if path == "/__fake/calls":
            return self.send_json(st.get("cluster_calls", []))

        if path == "/api/cluster/workers":
            return self.send_json([tiered_worker(w, tier) for w in st["workers"]])

        if path == "/api/cluster/map":
            return self.send_json(st["capability_map"])

        if path == "/api/cluster/resources":
            return self.send_json(st["resources"])

        if path == "/api/devices":
            return self.send_json(dict(items=st["devices"]))

        if path == "/api/cluster/optimise":
            return self.send_json(st["optimise"])

        # /api/cluster/workers/{name}/... handled in r_POST/r_DELETE
        parts = path.strip("/").split("/")
        if parts[:3] == ["api", "cluster", "workers"] and len(parts) == 4:
            # GET /api/cluster/workers/{name} - not implemented in real controller, but allow for debugging
            name = parts[3]
            w = next((w for w in st["workers"] if w["name"] == name), None)
            if w:
                return self.send_json(tiered_worker(w, tier))
            return self.send_json({"error": "Worker not found"}, 404)

        return super().r_GET(path, q)

    def r_POST(self, path, q):
        st = fc.state
        parts = path.strip("/").split("/")
        delay = st.get("worker_delay_ms", 0)
        if delay and path.startswith("/api/cluster"):
            time.sleep(delay / 1000.0)

        # /api/cluster/workers/{name}/revoke
        if parts[:4] == ["api", "cluster", "workers"] and len(parts) == 5 and parts[4] == "revoke":
            name = parts[3]
            w = next((w for w in st["workers"] if w["name"] == name), None)
            if not w:
                return self.send_json({"error": f"Worker '{name}' not found"}, 404)
            self.record(path)
            w["revoked"] = True
            w["live_token"] = False
            w["status"] = "offline"
            return self.send_json(dict(revoked=True, changed=True))

        # /api/cluster/workers/{name}/block
        if parts[:4] == ["api", "cluster", "workers"] and len(parts) == 5 and parts[4] == "block":
            name = parts[3]
            w = next((w for w in st["workers"] if w["name"] == name), None)
            if not w:
                return self.send_json({"error": f"Worker '{name}' not found"}, 404)
            self.record(path)
            w["blocked"] = True
            w["revoked"] = True
            w["live_token"] = False
            w["status"] = "offline"
            return self.send_json(dict(blocked=True, changed=True))

        # /api/cluster/workers/{name}/unblock
        if parts[:4] == ["api", "cluster", "workers"] and len(parts) == 5 and parts[4] == "unblock":
            name = parts[3]
            w = next((w for w in st["workers"] if w["name"] == name), None)
            if not w:
                return self.send_json({"error": f"Worker '{name}' not found"}, 404)
            self.record(path)
            w["blocked"] = False
            # revoked stays True, live_token stays False
            return self.send_json(dict(unblocked=True, changed=True))

        # /api/cluster/workers/{name}/drain
        if parts[:4] == ["api", "cluster", "workers"] and len(parts) == 5 and parts[4] == "drain":
            name = parts[3]
            w = next((w for w in st["workers"] if w["name"] == name), None)
            if not w:
                return self.send_json({"error": f"Worker '{name}' not found"}, 404)
            self.record(path)
            w["status"] = "draining"
            return self.send_json(dict(status="draining", name=name))

        # /api/cluster/workers/{name}/cancel-drain
        if parts[:4] == ["api", "cluster", "workers"] and len(parts) == 5 and parts[4] == "cancel-drain":
            name = parts[3]
            w = next((w for w in st["workers"] if w["name"] == name), None)
            if not w:
                return self.send_json({"error": f"Worker '{name}' not found"}, 404)
            self.record(path)
            w["status"] = "online"
            return self.send_json(dict(status="drain_cancelled", name=name))

        # /api/cluster/workers/{name}/update
        if parts[:4] == ["api", "cluster", "workers"] and len(parts) == 5 and parts[4] == "update":
            name = parts[3]
            w = next((w for w in st["workers"] if w["name"] == name), None)
            if not w:
                return self.send_json({"error": f"Worker '{name}' not found"}, 404)
            self.record(path)
            return self.send_json(dict(status="update_started", name=name, job_id=f"job-{name}-1"))

        # /api/cluster/update-all
        if path == "/api/cluster/update-all":
            self.record(path)
            jobs = [dict(name=w["name"], job_id=f"job-{w['name']}-1") for w in st["workers"]]
            return self.send_json(dict(status="update_all_started", jobs=jobs))

        # /api/devices/{device_id}/block
        if parts[:3] == ["api", "devices"] and len(parts) == 4 and parts[3] == "block":
            device_id = parts[2]
            d = next((d for d in st["devices"] if d["device_id"] == device_id), None)
            if not d:
                return self.send_json({"error": "not found"}, 404)
            self.record(path)
            d["blocked"] = True
            d["revoked"] = True
            d["live_token"] = False
            return self.send_json(dict(blocked=True, changed=True))

        # /api/devices/{device_id}/unblock
        if parts[:3] == ["api", "devices"] and len(parts) == 4 and parts[3] == "unblock":
            device_id = parts[2]
            d = next((d for d in st["devices"] if d["device_id"] == device_id), None)
            if not d:
                return self.send_json({"error": "not found"}, 404)
            self.record(path)
            d["blocked"] = False
            return self.send_json(dict(unblocked=True, changed=True))

        return super().r_POST(path, q)

    def r_DELETE(self, path, q):
        st = fc.state
        parts = path.strip("/").split("/")
        delay = st.get("worker_delay_ms", 0)
        if delay and path.startswith("/api/cluster"):
            time.sleep(delay / 1000.0)

        # DELETE /api/cluster/workers/{name}
        if parts[:3] == ["api", "cluster", "workers"] and len(parts) == 4:
            name = parts[3]
            idx = next((i for i, w in enumerate(st["workers"]) if w["name"] == name), None)
            if idx is None:
                return self.send_json({"error": "Worker not found"}, 404)
            self.record(path)
            unpinned = []
            # In real controller this unpins agents; here we just return empty list
            st["workers"].pop(idx)
            return self.send_json(dict(status="removed", name=name, unpinned_agents=unpinned))

        # DELETE /api/devices/{device_id}
        if parts[:3] == ["api", "devices"] and len(parts) == 3:
            device_id = parts[2]
            idx = next((i for i, d in enumerate(st["devices"]) if d["device_id"] == device_id), None)
            if idx is None:
                return self.send_json({"error": "not found"}, 404)
            self.record(path)
            st["devices"].pop(idx)
            return self.send_json(dict(revoked=True))

        return super().r_DELETE(path, q)


_orig_control = fc.H.control


def control(self, verb, path):
    if path == "/__fake/calls":
        return self.send_json(fc.state.get("cluster_calls", []))
    body = self.body()
    handled = False
    with fc.lock:
        if body.get("workers") == "seed":
            seed()
            handled = True
        elif body.get("workers") == "empty":
            seed()
            fc.state["workers"] = []
            handled = True
        for k in ("admin", "tier", "capability_map", "resources", "devices", "optimise", "worker_delay_ms"):
            if k in body:
                fc.state[k] = body[k]
                handled = True
    return _orig_control(self, verb, path)


H.control = control


def main():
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
