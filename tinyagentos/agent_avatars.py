from __future__ import annotations

import hashlib
import os
from pathlib import Path

#: Where lock-screen agent avatars are read from. One flat directory of
#: "<slug>.jpg" files, slug being the agent name lowercased with non-alphanumerics
#: collapsed to "-". Overridable so a packaged install can point it at its own
#: data dir rather than this default.
LOCK_AVATAR_DIR = os.environ.get("TAOS_LOCK_AVATAR_DIR", "/var/lib/taos/lock-avatars")


_MAX_AVATAR_FILENAME_BYTES = 255


def _avatar_slug(name: str) -> str:
    """Slug for an agent name, restricted to characters that cannot traverse.

    Anything outside [a-z0-9-] is dropped rather than escaped: this value is
    used to build a filesystem path, so a conservative whitelist is the control
    that keeps "../" and absolute paths out, not a sanitiser that tries to spot
    bad input. Never truncated (truncation could collide with another agent's
    picture); over-long slugs are rejected in ``avatar_source_path``.
    """
    out = []
    for ch in name.strip().lower():
        if ch.isalnum() and ch.isascii():
            out.append(ch)
        elif out and out[-1] != "-":
            out.append("-")
    return "".join(out).strip("-")


def avatar_source_path(name: str) -> Path | None:
    """Path to the avatar image file for *name*, or None if it is not installed."""
    slug = _avatar_slug(name)
    if not slug or len(slug.encode("utf-8")) + 4 > _MAX_AVATAR_FILENAME_BYTES:
        return None
    path = Path(LOCK_AVATAR_DIR) / f"{slug}.jpg"
    try:
        return path if path.is_file() else None
    except OSError:
        return None


def avatar_hash(name: str) -> str | None:
    """SHA-256 hex of the avatar image bytes, first 16 chars, or None."""
    try:
        path = avatar_source_path(name)
        if path is None:
            return None
        data = path.read_bytes()
    except OSError:
        return None
    return hashlib.sha256(data).hexdigest()[:16]
