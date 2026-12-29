"""A stateful stand-in for the ``incus`` CLI (tsk-qpo2al). No real daemon.

``incus(argv, state)`` mutates the plain-dict *state* the way the real CLI
would for the few commands enrolment uses, and returns ``(code, stdout,
stderr)``. Run as a script it is the ``incus`` stub on PATH: the state lives in
``$FAKE_INCUS_STATE`` and every argv is appended to ``state["calls"]``.
Anything else (``list``, ``delete``, ``stop`` ...) is recorded and refused, so
a test sees any attempt to look at or change a container.
"""
from __future__ import annotations

import base64
import json
import os
import sys

WRITES = (("project", "create"), ("project", "set"), ("config", "set"),
          ("config", "trust", "add"), ("config", "trust", "remove"),
          ("config", "trust", "revoke-token"))


def new_state(**over) -> dict:
    return {
        "projects": [{"name": "default", "config": {},
                      "used_by": ["/1.0/instances/team-agent-1", "/1.0/instances/team-agent-2"]}],
        "profiles": [{"name": "default", "devices": {
            "eth0": {"type": "nic", "network": "incusbr0"},
            "root": {"type": "disk", "pool": "team", "path": "/"}}}],
        "listener": "", "trust": [], "pending": [], "fail": {}, "calls": [], **over,
    }


def writes(calls: list) -> list:
    return [c for c in calls if any(tuple(c[: len(w)]) == w for w in WRITES)]


def _pairs(args: list) -> dict:
    return dict(a.split("=", 1) for a in args if a != "-c")


def incus(argv: list, state: dict) -> tuple[int, str, str]:
    state["calls"].append(argv)
    head2, head3 = " ".join(argv[:2]), " ".join(argv[:3])
    for prefix, message in state["fail"].items():
        if " ".join(argv).startswith(prefix):
            return 1, "", message
    if head2 == "project list":
        return 0, json.dumps(state["projects"]), ""
    if head2 == "profile list":
        return 0, json.dumps(state["profiles"]), ""
    if head2 == "project create":
        state["projects"].append({"name": argv[2], "config": _pairs(argv[3:]), "used_by": []})
        return 0, "", ""
    if head2 == "project set":
        next(p for p in state["projects"] if p["name"] == argv[2])["config"].update(_pairs(argv[3:]))
        return 0, "", ""
    if head3 == "config get core.https_address":
        return 0, state["listener"] + "\n", ""
    if head2 == "config set" and argv[2].startswith("core.https_address="):
        state["listener"] = argv[2].split("=", 1)[1]
        return 0, "", ""
    if head3 == "config trust list":
        return 0, json.dumps(state["trust"]), ""
    if head3 == "config trust remove":
        state["trust"] = [t for t in state["trust"] if t["fingerprint"] != argv[3]]
        return 0, "", ""
    if head3 == "config trust add":
        projects = argv[argv.index("--projects") + 1].split(",") if "--projects" in argv else []
        token = base64.b64encode(json.dumps({
            "client_name": argv[3], "restricted": "--restricted" in argv,
            "projects": projects, "secret": "s3cret-%d" % len(state["calls"]),
        }).encode()).decode()
        state["pending"].append(token)
        return 0, f"Client {argv[3]} certificate add token:\n{token}\n", ""
    if head3 == "config trust list-tokens":
        names = [json.loads(base64.b64decode(t))["client_name"] for t in state["pending"]]
        return 0, "".join(f"{n},hidden,\n" for n in names), ""
    if head3 == "config trust revoke-token":
        if not state["pending"]:
            return 1, "", "no pending token"
        state["pending"] = []
        return 0, "", ""
    return 1, "", f"fake incus: unexpected command {argv}"


if __name__ == "__main__":
    path = os.environ["FAKE_INCUS_STATE"]
    with open(path) as handle:
        current = json.load(handle)
    code, out, err = incus(sys.argv[1:], current)
    with open(path, "w") as handle:
        json.dump(current, handle)
    sys.stdout.write(out)
    sys.stderr.write(err)
    sys.exit(code)
