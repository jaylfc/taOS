"""Which build a git checkout holds: commit, commit time and distance to another one."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone


async def _git(folder, *args: str) -> list[str]:
    """The lines git answers, none when it cannot. Reads the checkout only, never the network."""
    try:
        p = await asyncio.create_subprocess_exec(
            "git", *args, cwd=folder, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )
        out, _ = await p.communicate()
    except OSError:
        return []
    return out.decode(errors="replace").split() if p.returncode == 0 else []


async def build_info(folder, ref: str, since: str | None = None) -> dict | None:
    """{commit, date (UTC), changes} of *ref*; changes = commits it has that *since* has not."""
    found = await _git(folder, "log", "-1", "--no-show-signature", "--format=%H%n%cI", ref, "--")
    try:
        commit, made = found
        date = datetime.fromisoformat(made).astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    except ValueError:   # git answered nothing, or not what was asked
        return None
    changes = None
    if since and since != commit:
        count = await _git(folder, "rev-list", "--count", f"{since}..{commit}", "--")
        changes = int(count[0]) if count else None
    return {"commit": commit[:9], "date": date, "changes": changes}


_dates: dict[tuple[str, str], str] = {}


async def build_date(folder, commit: str | None) -> str | None:
    """When *commit* was made (UTC), or None while this checkout does not know it.

    Only a found date is remembered: a commit that is unknown now may be fetched later.
    """
    if not commit:
        return None
    key = (str(folder), commit)
    if key not in _dates:
        found = await build_info(folder, commit)
        if found is None:
            return None
        _dates[key] = found["date"]
    return _dates[key]
