"""The controller hub fingerprint a worker is pinned to (design D5).

Written at pairing (worker/pairing.py ``pin_controller_after_pairing``) to
``<state_dir>/controller_fingerprint`` with mode 0600. A worker paired before
the worker link existed has no pin: its first verified link pins once, with a
logged migration line. After that a link whose proof names any other hub key
is refused. Fingerprints are public (the controller advertises its own over
mDNS), so logging them is safe; no key material is ever logged.
"""
from __future__ import annotations

import hmac
import re
from pathlib import Path

from tinyagentos.atomic_io import atomic_write_bytes

_FP_RE = re.compile(r"^[0-9a-f]{64}$")
PIN_FILENAME = "controller_fingerprint"


def pin_path(state_dir: Path) -> Path:
    return Path(state_dir) / PIN_FILENAME


def load_pin(state_dir: Path) -> str | None:
    """The pinned fingerprint, or None when unpinned.

    A pin file that exists but does not hold a fingerprint raises: an
    unreadable pin must never silently fall back to trust on first use.
    """
    try:
        raw = pin_path(state_dir).read_text(encoding="ascii").strip()
    except FileNotFoundError:
        return None
    if not _FP_RE.match(raw):
        raise ValueError(f"controller pin at {pin_path(state_dir)} is not a fingerprint")
    return raw


def save_pin(state_dir: Path, fingerprint: str) -> None:
    if not _FP_RE.match(fingerprint or ""):
        raise ValueError("not a hub fingerprint")
    Path(state_dir).mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(pin_path(state_dir), fingerprint.encode("ascii"), mode=0o600)


def pin_matches(pinned: str, got: str) -> bool:
    return hmac.compare_digest(pinned, got)
