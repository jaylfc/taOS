#!/usr/bin/env python3
"""The foundation's fake controller, extended for the Cluster Devices page.

Adds, on top of native/testing/fake_controller.py:
  GET  /api/devices                         -> {"items": [device, ...]}
  GET  /api/devices/<id>/rights             -> {device_id, platform, last_seen, rights}
  PUT  /api/devices/<id>/rights             body exactly {"right", "enabled"}
The base handler aliases PUT to DELETE, so this subclass answers PUT itself.

Controls (POST /__fake/config):
  {"devices": "seed"|"empty"}
  {"rights_missing": true}     the rights route is not on this controller (404 "Not Found")
  {"list_fail": 500}           GET /api/devices answers with that status
  {"list_delay_ms", "rights_delay_ms", "save_delay_ms": N}
  {"save_fail": {"status": 500, "body": {"error": "disk full"}}}
  {"rename": {"id", "display_name"}}
  {"remove": "<device id>"}
GET /__fake/calls returns the recorded PUTs: [{"path", "body"}].
last_seen is filled in when the list is read, from last_seen_age seconds before that moment.
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "testing"))
import fake_controller as fc  # noqa: E402


PHONE_RIGHTS = [
    ("agents:read", True),
    ("decisions:answer", True),
    ("sessions:read", False),
    ("sessions:content", False),
    ("sessions:steps", False),
    ("tasks:read", True),
    ("activity:read", False),
    ("secrets:all", True),  # the web screen has no label for this, so the app must hide it
]
WATCH_RIGHTS = [
    ("agents:read", True),
    ("decisions:answer", False),
    ("sessions:read", True),
    ("sessions:content", True),
    ("sessions:steps", False),
    ("tasks:read", False),
]
BOARD_RIGHTS = [
    ("agents:read", True),
    ("decisions:answer", True),
]


def seed():
    fc.state["devices"] = [
        dict(device_id="phone-1", display_name="Jay's iPhone", platform="ios",
             last_seen_age=120, live_token=True, blocked=0, revoked=0, rights=list(PHONE_RIGHTS)),
        dict(device_id="watch-1", display_name="Kitchen Watch", platform="watchos",
             last_seen_age=7200, live_token=True, blocked=0, revoked=0, rights=list(WATCH_RIGHTS)),
        dict(device_id="board-1", display_name="", platform="embedded",
             last_seen_age=3 * 86400, live_token=True, blocked=0, revoked=0, rights=list(BOARD_RIGHTS)),
        dict(device_id="pixel-1", display_name="Pixel", platform="android",
             last_seen_age=None, live_token=False, blocked=1, revoked=1, rights=list(PHONE_RIGHTS)),
    ]
    fc.state["rights_missing"] = False
    fc.state["list_fail"] = 0
    fc.state["list_delay_ms"] = 0
    fc.state["rights_delay_ms"] = 0
    fc.state["save_delay_ms"] = 0
    fc.state["save_fail"] = {}
    fc.state["cluster_calls"] = []
    fc.state["device_gets"] = 0


def _device(device_id):
    return next((d for d in fc.state.get("devices", []) if d["device_id"] == device_id), None)


def _public(d, now):
    out = dict(device_id=d["device_id"], user_id="usr_1", platform=d["platform"],
               display_name=d["display_name"], registered_at=now - 86400,
               revoked=d["revoked"], blocked=d["blocked"], live_token=bool(d["live_token"]))
    if d.get("last_seen_age") is not None:
        out["last_seen"] = now - d["last_seen_age"]
    return out


def _rights_view(d, now):
    return dict(device_id=d["device_id"], platform=d["platform"],
                last_seen=None if d.get("last_seen_age") is None else now - d["last_seen_age"],
                rights=[{"right": r, "on": on} for r, on in d["rights"]])


class H(fc.H):
    def do_PUT(self):
        # The base class points do_PUT at do_DELETE, which would route this as DELETE.
        self.route("PUT")

    def r_GET(self, path, q):
        st = fc.state
        if path == "/__fake/calls":
            return self.send_json(st.get("cluster_calls", []))
        if path == "/api/devices":
            with fc.lock:
                st["device_gets"] = st.get("device_gets", 0) + 1
            if st.get("list_delay_ms"):
                time.sleep(st["list_delay_ms"] / 1000.0)
            if st.get("list_fail"):
                return self.send_json({"detail": "unavailable"}, st["list_fail"])
            now = time.time()
            return self.send_json({"items": [_public(d, now) for d in st.get("devices", [])]})
        if path.startswith("/api/devices/") and path.endswith("/rights"):
            return self._rights(path, None)
        return super().r_GET(path, q)

    def r_PUT(self, path, q):
        if path.startswith("/api/devices/") and path.endswith("/rights"):
            return self._rights(path, self.body())
        return self.send_json({"detail": "Not Found"}, 404)

    def _rights(self, path, body):
        st = fc.state
        if st.get("rights_missing"):
            return self.send_json({"detail": "Not Found"}, 404)
        device_id = path[len("/api/devices/"):-len("/rights")].strip("/")
        delay = st.get("save_delay_ms") if body is not None else st.get("rights_delay_ms")
        if delay:
            time.sleep(delay / 1000.0)
        d = _device(device_id)
        # A revoked device, including a blocked one, is not found. Same words as the route.
        if d is None or d.get("revoked"):
            return self.send_json({"error": "not found"}, 404)
        if body is None:
            return self.send_json(_rights_view(d, time.time()))
        st.setdefault("cluster_calls", []).append(dict(path=path, body=body))
        fail = st.get("save_fail") or {}
        if fail:
            return self.send_json(fail.get("body", {"error": "failed"}), fail.get("status", 500))
        if set(body.keys()) != {"right", "enabled"} or not isinstance(body.get("right"), str) or not isinstance(body.get("enabled"), bool):
            return self.send_json({"error": "unknown right for this device"}, 422)
        known = [r for r, _on in d["rights"]]
        if body["right"] not in known:
            return self.send_json({"error": "unknown right for this device"}, 422)
        d["rights"] = [(r, body["enabled"] if r == body["right"] else on) for r, on in d["rights"]]
        return self.send_json(_rights_view(d, time.time()))


_orig_control = fc.H.control


def control(self, verb, path):
    if path == "/__fake/calls":
        return self.send_json(fc.state.get("cluster_calls", []))
    if path == "/__fake/cluster":
        return self.send_json({"device_gets": fc.state.get("device_gets", 0)})
    body = self.body()
    with fc.lock:
        if body.get("devices") == "seed":
            seed()
        elif body.get("devices") == "empty":
            seed()
            fc.state["devices"] = []
        for k in ("rights_missing", "list_fail", "list_delay_ms", "rights_delay_ms", "save_delay_ms", "save_fail"):
            if k in body:
                fc.state[k] = body[k]
        if "rename" in body:
            d = _device(body["rename"].get("id"))
            if d is not None:
                d["display_name"] = body["rename"].get("display_name", "")
        if "remove" in body:
            fc.state["devices"] = [d for d in fc.state.get("devices", []) if d["device_id"] != body["remove"]]
    return _orig_control(self, verb, path)


H.control = control


if __name__ == "__main__":
    seed()
    fc.H = H
    fc.main()
