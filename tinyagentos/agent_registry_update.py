"""Return-type helper for ``AgentRegistryStore.update`` (tsk-mqkv4c).

``update()`` reads the row under its write lock, so the previous ``handle``
and ``display_name`` are available right there. To hand them back WITHOUT
changing the return shape for the many existing callers, ``update()`` returns
an :class:`UpdatedRegistryRecord`: a plain ``dict`` (the updated record, so it
serialises and behaves exactly as before) that also carries the previous
handle and display name as attributes. Only the registry patch route reads
those attributes; every other caller of ``update()`` sees an ordinary dict.
"""

from __future__ import annotations

from typing import Optional


class UpdatedRegistryRecord(dict):
    """The updated record plus its previous handle / display_name."""

    previous_handle: Optional[str] = None
    previous_display_name: Optional[str] = None


def updated_with_previous(
    updated: Optional[dict], previous: Optional[dict] = None
) -> Optional[UpdatedRegistryRecord]:
    """Wrap *updated*, attaching the previous handle / display name.

    None stays None: a row that is gone must not look like an empty record.
    """
    if updated is None:
        return None
    out = UpdatedRegistryRecord(updated)
    if previous is not None:
        out.previous_handle = previous.get("handle")
        out.previous_display_name = previous.get("display_name")
    return out
