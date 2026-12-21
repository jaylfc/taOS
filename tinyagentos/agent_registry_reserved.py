"""Reserved agent handles and canonical-id prefixes (moved out of
``agent_registry_store``, which re-exports every name here)."""
from __future__ import annotations

import re

from tinyagentos.config import slugify_agent_name as _slugify

_RESERVED_PREFIXES = ("user-", "human-", "admin-", "taos-")

# Handles the OS keeps for itself.  The controller's service identity registers
# "service:controller"; anyone else holding it first would stop that identity
# from ever being minted.  Reserved: the whole "service:" namespace and any
# spelling that slugs to the controller's handle.
RESERVED_HANDLE_PREFIX = "service:"
CONTROLLER_HANDLE = "service:controller"


def is_reserved_handle(handle: str) -> bool:
    raw = (handle or "").strip().lstrip("@").lower()
    return raw.startswith(RESERVED_HANDLE_PREFIX) or _slugify(raw) == "service-controller"


def _check_reserved_handle(handle: str) -> None:
    if is_reserved_handle(handle):
        raise ValueError(
            f"handle {handle!r} is reserved for the OS; choose a different handle"
        )


def _check_reserved_prefix(
    slug: str,
    raw_name: str = "",
    *,
    allow_taos_team_prefix: bool = False,
) -> None:
    """Raise ValueError if *slug* (or the raw display name) would collide with a
    reserved canonical-id prefix.

    The check catches:
    - slug equals a bare reserved word (e.g. ``user`` -> ``user-YYYYMMDD-HHMMSS``)
    - slug starts with a reserved prefix (e.g. ``user-agent``)
    - raw display names that obfuscate a reserved word with spacing or
      punctuation (e.g. ``U s e r``, ``user!``)

    When ``allow_taos_team_prefix`` is True (admin-verified team member approval),
    explicit ``taos-*`` team member names (e.g. ``taos-quickfix``) are permitted
    while bare ``taos`` and all other reserved prefixes (``user-``, ``human-``,
    ``admin-``) remain strictly blocked.
    """
    for prefix in _RESERVED_PREFIXES:
        bare = prefix.rstrip("-")
        if allow_taos_team_prefix and prefix == "taos-" and slug.startswith("taos-") and slug != "taos":
            continue
        if slug == bare or slug.startswith(prefix):
            raise ValueError(
                f"cannot register agent: name {raw_name!r} resolves to reserved "
                f"prefix {prefix!r}; choose a different name"
            )
    if raw_name:
        normalized = re.sub(r"[^a-z0-9]", "", raw_name.lower())
        for prefix in _RESERVED_PREFIXES:
            bare = prefix.rstrip("-")
            if normalized == bare:
                raise ValueError(
                    f"cannot register agent: name {raw_name!r} resolves to reserved "
                    f"prefix {prefix!r}; choose a different name"
                )
