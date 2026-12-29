"""Tells two programs on one computer apart from two computers.

A one-way mark of the computer's own id: a worker and a controller that send
the same mark run on the same computer. The id itself is never sent.
"""
from __future__ import annotations

import hashlib
from pathlib import Path


def machine_mark(path: Path = Path("/etc/machine-id")) -> str | None:
    """None when the computer has no such id: then nothing is claimed."""
    try:
        own = path.read_text(encoding="ascii").strip()
    except (OSError, UnicodeError):
        return None
    return hashlib.sha256(f"taos-machine:{own}".encode()).hexdigest()[:16] if own else None
