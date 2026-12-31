"""Which agent names and containers belong to removed (archived) agents.

A removed agent whose container still exists (a snapshot archive or a kept
container) still owns ``taos-agent-<name>``, so that name is not free.
"""
from __future__ import annotations

_PREFIX = "taos-agent-"
# On an archive entry: the name a restore was about to give the container. It
# is saved before the rename, so an interrupted restore still finds it.
RESTORE_NAME = "restore_name"
# On a live agent: its restore is saved, but the archive marks of its container
# are not off yet. Holds the archive id and the autostart setting to put back.
RESTORE_UNFINISHED = "restore_unfinished"
# On a live agent whose Remove did not finish: how it was before the first try.
REMOVE_PENDING = "remove_pending"


def holds_container(entry: dict) -> bool:
    """True when the archive entry has a container of its own on this host."""
    return bool(entry.get("kept_container") or entry.get("snapshot_name"))


def _slug_of(entry: dict) -> str:
    return entry.get("archived_slug") or (entry.get("original") or {}).get("name") or ""


def _held_entries(config, own_entry_id: str | None) -> list[dict]:
    return [
        e for e in config.archived_agents
        if holds_container(e) and (own_entry_id is None or e.get("id") != own_entry_id)
    ]


def names_held_by_archive(config, own_entry_id: str | None = None) -> set[str]:
    """Agent names a new agent may not take. Restore passes its own entry id."""
    names: set[str] = set()
    for entry in _held_entries(config, own_entry_id):
        names.add(_slug_of(entry))
        for container in (entry.get("container_name"), entry.get(RESTORE_NAME)):
            if container and container.startswith(_PREFIX):
                names.add(container[len(_PREFIX):])
    names.discard("")
    return names


def containers_of_others(config, slug: str, *, live: bool = True) -> set[str]:
    """Container names that Remove of the live agent *slug* must not touch.

    Its display name may be another agent's name (``x-2`` shows as ``x``), and
    that agent's container is not this one's. With ``live=False`` only those of
    removed agents.
    """
    held: set[str] = set()
    for agent in config.agents if live else ():
        other = agent.get("name")
        if other and other != slug:
            held.update({f"{_PREFIX}{other}", f"taos-{other}"})
    held.discard(f"{_PREFIX}{slug}")
    for entry in _held_entries(config, None):
        held.add(entry.get("container_name") or f"{_PREFIX}{_slug_of(entry)}")
        if entry.get(RESTORE_NAME):
            held.add(entry[RESTORE_NAME])
    return held
