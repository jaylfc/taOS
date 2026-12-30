"""The stopped container as an agent's archive.

Used when an install's Incus project refuses snapshots. Nothing here changes a
project setting. Every command goes through ``tinyagentos.containers._run``
with the ``--project`` of the container that was found.
"""
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from datetime import datetime, timezone

from tinyagentos import containers

ABSENT = "absent"
UNKNOWN = "unknown"
OK = "ok"
FORBIDDEN = "forbidden"

ARCHIVED_AT = "user.taos.archived-at"
ARCHIVED_BY = "user.taos.archived-by"
ARCHIVE_ID = "user.taos.archive-id"
AUTOSTART = "boot.autostart"
# What boot.autostart was before the container was kept, "" when it was not set.
# It is on the container, so it also survives a Remove that is cut off before
# the archive is saved.
AUTOSTART_BEFORE = "user.taos.autostart-before"
MARKS = (ARCHIVED_AT, ARCHIVED_BY, ARCHIVE_ID, AUTOSTART_BEFORE)


class KeptError(RuntimeError):
    """A mark could not be written or removed."""


@dataclass
class Found:
    name: str
    project: str
    status: str
    config: dict


async def lookup(names: list[str]) -> Found | str:
    """The first of *names* that exists in any project.

    :data:`ABSENT` means Incus answered and has none of them; :data:`UNKNOWN`
    means it did not give a usable answer, which is never the same thing.
    """
    try:
        code, output = await containers._run(["incus", "list", "--all-projects", "-f", "json"])
        instances = json.loads(output) if code == 0 else None
    except (asyncio.TimeoutError, OSError, ValueError):
        return UNKNOWN
    if not isinstance(instances, list):
        return UNKNOWN
    by_name = {i.get("name"): i for i in reversed(instances) if isinstance(i, dict)}
    for name in names:
        inst = by_name.get(name)
        if inst:
            return Found(
                name, inst.get("project") or "default",
                inst.get("status") or "", inst.get("config") or {},
            )
    return ABSENT


async def snapshot_plain(name: str, project: str, snapshot: str) -> str:
    """One snapshot attempt: :data:`OK`, :data:`FORBIDDEN` or the error text.

    No retry and no project setting. A timeout raises ``asyncio.TimeoutError``.
    """
    code, output = await containers._run(
        ["incus", "snapshot", "create", name, snapshot, "--project", project],
        timeout=containers.SNAPSHOT_TIMEOUT_S,
    )
    if code == 0:
        return OK
    if containers._is_snapshot_forbidden(output):
        return FORBIDDEN
    return (output or "").strip() or "unknown error"


async def _config(verb: str, name: str, project: str, *args: str) -> None:
    code, output = await containers._run(
        ["incus", "config", verb, name, *args, "--project", project]
    )
    if code != 0:
        raise KeptError(f"could not {verb} {args[0].split('=')[0]} on {name}: {output.strip()}")


async def set_values(name: str, project: str, values: dict) -> None:
    """Write each of *values* to the instance config, checking every write."""
    for key, value in values.items():
        await _config("set", name, project, f"{key}={value}")


def autostart_before(found: Found) -> str | None:
    """The owner's ``boot.autostart``, also when the container is marked already."""
    if AUTOSTART_BEFORE in found.config:
        return found.config[AUTOSTART_BEFORE] or None
    return found.config.get(AUTOSTART)


async def mark_kept(found: Found, *, archive_id: str, archived_by: str) -> str | None:
    """Mark the stopped container as an archive and keep it off at boot.

    Returns the previous ``boot.autostart`` value, ``None`` when it was not set.
    No secrets go into the marks. Marks already there are overwritten.
    """
    before = autostart_before(found)
    await set_values(found.name, found.project, {
        AUTOSTART_BEFORE: before or "",
        ARCHIVED_AT: datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        ARCHIVED_BY: archived_by,
        ARCHIVE_ID: archive_id,
        AUTOSTART: "false",
    })
    return before


async def unmark_kept(name: str, *, autostart_before: str | None) -> None:
    """Remove the marks and put ``boot.autostart`` back (unset when ``None``).

    ``AUTOSTART_BEFORE`` goes last and only once ``boot.autostart`` is back: until
    then it is the only place that still knows the owner's setting.
    Raises :class:`KeptError` naming what could not be done.
    """
    found = await lookup([name])
    if not isinstance(found, Found):
        raise KeptError(f"could not read the state of {name}")
    failed: list[str] = []

    async def attempt(verb: str, arg: str) -> bool:
        try:
            await _config(verb, name, found.project, arg)
        except KeptError as exc:
            failed.append(str(exc))
            return False
        return True

    for key in MARKS:
        if key in found.config and key != AUTOSTART_BEFORE:
            await attempt("unset", key)
    if autostart_before is not None:
        restored = await attempt("set", f"{AUTOSTART}={autostart_before}")
    else:
        restored = AUTOSTART not in found.config or await attempt("unset", AUTOSTART)
    if restored and AUTOSTART_BEFORE in found.config:
        await attempt("unset", AUTOSTART_BEFORE)
    if failed:
        raise KeptError("; ".join(failed))
