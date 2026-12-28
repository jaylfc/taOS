"""Shared by the AI limits tests: entries as a collector sends them, and the
two routes a signed-in person uses."""
from __future__ import annotations

from .conftest import full

LIMITS = "/api/ai-limits"
SWITCH = "/api/ai-limits/switch"
HOUR = 3600
DAY = 86400


def win(kind: str, used, resets_at) -> dict:
    return {"kind": kind, "used": used, "resets_at": resets_at}


def entry(*windows, tool="claude", bucket="main") -> dict:
    return {"tool": tool, "bucket": bucket, "windows": list(windows)}


def with_limits(*entries, rows=()) -> dict:
    return {**full(*rows), "limits": list(entries)}


async def switch(person, on: bool = True) -> None:
    r = await person.put(SWITCH, json={"on": on})
    assert r.status_code == 200, r.text
    assert r.json() == {"on": on}


async def plans(person) -> list[dict]:
    r = await person.get(LIMITS)
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    return r.json()["plans"]


async def send(live, made: dict, *entries, rows=()) -> dict:
    r = await live.sync(made["credential"], with_limits(*entries, rows=rows))
    assert r.status_code == 200, r.text
    return r.json()
