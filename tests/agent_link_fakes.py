"""Stand-ins for the ``incus`` command line, faked only at ``containers._run``."""
from __future__ import annotations

import json


def instance(name, address, *, card="lo", status="Running", nic="eth0", project="user-999"):
    """One row of ``incus list -f json``."""
    return {
        "name": name,
        "project": project,
        "status": status,
        "expanded_devices": {nic: {"type": "nic", "network": card, "name": "eth0"}},
        "state": {"network": {"eth0": {"addresses": [
            {"family": "inet", "address": address, "scope": "global"},
            {"family": "inet6", "address": "fe80::1", "scope": "link"},
        ]}}},
    }


class InstanceList:
    """``containers._run`` that answers ``incus list`` and records every call."""

    def __init__(self, *instances):
        self.instances = list(instances)
        self.readable = True
        self.calls: list[list[str]] = []

    async def __call__(self, cmd, timeout=120):
        self.calls.append(cmd)
        if cmd[:2] != ["incus", "list"] or not self.readable:
            return 1, "Error: not running"
        return 0, json.dumps(self.instances)

    @property
    def reads(self) -> int:
        return sum(1 for c in self.calls if c[:2] == ["incus", "list"])
