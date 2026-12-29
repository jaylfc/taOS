"""What each worker last said about itself, from its signed heartbeat.

Memory only: after a controller restart it fills again within seconds. A field
the worker did not send stays None, which means unknown.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from tinyagentos.cluster.worker_protocol import canonical_capabilities
from tinyagentos.cluster_update.git import COMMIT

_WORD = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def _word(value) -> str | None:
    return value if isinstance(value, str) and _WORD.match(value) else None


@dataclass
class Report:
    at: float
    commit: str | None = None
    boot: str | None = None
    boot_since: float = 0.0              # when this start of the worker was first heard
    machine: str | None = None
    order: dict | None = None            # {"id", "state", "reason"} of the last order it took
    services: set[str] = field(default_factory=set)


def services_of(backends: list | None, services: list | None = None, capabilities: list | None = None) -> set[str]:
    """The names of everything a device offers right now: engines, services and
    what it can do. An engine that is only switched off until somebody needs it
    (its lifecycle says so) is offered, with all it can do."""
    found, able = set(), list(capabilities or [])
    for kind, rows in (("", backends), ("service ", services)):
        for row in rows or []:
            if isinstance(row, dict) and (
                    row.get("status", "ok") == "ok" or row.get("lifecycle_state", "running") != "running"):
                name = row.get("name") or row.get("id") or row.get("type")
                if name:
                    found.add(f"{kind}{name}")
                able += row.get("capabilities") or [] if not kind else []
    return found | {f"capability {name}" for name in canonical_capabilities(filter(_word, able))}


def read(body, now: float, before: Report | None = None) -> Report:
    """The report inside one heartbeat body. Odd values are dropped, not believed."""
    said = body.update_state if isinstance(body.update_state, dict) else {}
    commit = said.get("commit")
    order = said.get("request")
    if isinstance(order, dict) and _word(order.get("id")):
        order = {"id": order["id"], "state": str(order.get("state") or ""),
                 "reason": str(order.get("reason") or "")[:500]}
    else:
        order = None
    boot = _word(said.get("boot"))
    return Report(
        at=now, commit=commit if isinstance(commit, str) and COMMIT.match(commit) else None,
        boot=boot, boot_since=before.boot_since if before and before.boot == boot else now,
        machine=_word(said.get("machine")), order=order,
        services=services_of(body.backends, body.services, body.capabilities))
