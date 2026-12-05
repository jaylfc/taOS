#!/usr/bin/env python3
"""The foundation's fake controller, extended for the Cluster app (stdlib only).

Adds, on top of native/testing/fake_controller.py:
  GET  /api/cluster/workers            the cluster roster (seed | empty | fail)
  GET /__fake/calls                    recorded requests: [{"path", "method"}]
  POST /__fake/config                  {"workers": "seed"|"empty"},
                                       {"list_fail": <http status>},
                                       {"delay_ms": N, "delay_path": "/api/cluster/workers"},
                                       {"admin": bool};
  /auth/me (is_admin follows the `admin` control).
Every request is recorded so tests can count polls and prove the newest-response
guard. Runs off `native/testing/fake_controller.py`.
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "testing"))
import fake_controller as fc  # noqa: E402


def worker(name, status="online", kind="worker", tier="x86-cuda-12gb", platform="linux",
           hb=None, owner="u-alex"):
    return dict(name=name, url="http://10.0.0.%d:7000" % (10 + abs(hash(name)) % 80),
                status=status, kind=kind, tier_id=tier, platform=platform,
                last_heartbeat=hb if hb is not None else time.time(),
                backends=[{"name": "ollama:11434", "type": "ollama",
                           "models": ["llama3"], "loaded_models": ["llama3"]}],
                models=[], capabilities=["chat"], _owner=owner)


def seed():
    t = time.time()
    fc.state["admin"] = False
    fc.state["workers_calls"] = []
    fc.state["list_fail"] = 0
    fc.state["worker_rows"] = [
        worker("pc", "online", "worker", "x86-cuda-12gb", "linux", t),
        worker("laptop", "online", "laptop", "arm-book", "linux", t - 30),
        worker("nas", "offline", "nas", None, None, 0),
        worker("board", "online", "board", None, None, t - 200),  # limited view: no hardware
    ]


def public(w):
    return {k: v for k, v in w.items() if not k.startswith("_")}


class H(fc.H):
    def record(self, path, method):
        fc.state.setdefault("workers_calls", []).append(dict(path=path, method=method))

    def r_GET(self, path, q):
        st = fc.state
        if path == "/__fake/calls":
            return self.send_json(st.get("workers_calls", []))
        if path == "/auth/me" and self.headers.get("Authorization", "") == "":
            return self.send_json({"user": {"id": "usr_1", "username": "alex", "is_admin": bool(st.get("admin"))}})
        if path == "/api/cluster/workers":
            self.record(path, "GET")
            if st.get("list_fail"):
                return self.send_json({"detail": "forbidden"}, st["list_fail"])
            return self.send_json([public(w) for w in st["worker_rows"]])
        return super().r_GET(path, q)

    def r_POST(self, path, q):
        parts = path.strip("/").split("/")
        if parts[:2] == ["api", "cluster"] and len(parts) == 3 and parts[2] == "workers":
            self.record(path, "POST")
            return super().r_POST(path, q)
        return super().r_POST(path, q)


_orig_control = fc.H.control


def control(self, verb, path):
    if path == "/__fake/calls":
        return self.send_json(fc.state.get("workers_calls", []))
    body = self.body()
    handled = False
    with fc.lock:
        if body.get("workers") == "seed":
            seed(); handled = True
        elif body.get("workers") == "empty":
            seed(); fc.state["worker_rows"] = []; handled = True
        for k in ("admin", "list_fail", "delay_ms", "delay_path"):
            if k in body:
                fc.state[k] = body[k]; handled = True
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
