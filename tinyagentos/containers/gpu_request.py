"""Turn a GPU grant into Docker device requests.

A container gets no GPU unless one is granted. A grant names a placement:
``"any"`` (one card, the runtime picks) or a specific card by index
(``"0"``) or by UUID (``"GPU-..."``). The same value renders both as a compose
``deploy.resources.reservations.devices`` entry and as a ``docker run --gpus``
argument, so the two paths cannot disagree.

With a specific device the container only sees that card, and it appears
inside as index 0, so an in-container ``--cuda-device`` flag is not needed.
"""
from __future__ import annotations

import re

ANY = "any"

_INDEX_RE = re.compile(r"^\d{1,3}$")
_UUID_RE = re.compile(r"^(GPU|MIG)-[0-9a-fA-F][0-9a-fA-F-]{7,}$")


class GpuRequestError(ValueError):
    """The requested GPU placement is not a card index, a UUID or ``any``."""


def resolve_gpu_device(value) -> str:
    """Normalise a placement value; empty or None means ``any``.

    Strict on purpose: the value ends up in a docker argument, so anything
    that is not a plain index or a GPU/MIG UUID is rejected.
    """
    if value is None:
        return ANY
    text = str(value).strip()
    if not text or text.lower() == ANY:
        return ANY
    if _INDEX_RE.match(text) or _UUID_RE.match(text):
        return text
    raise GpuRequestError(f"invalid GPU device {text!r}: use 'any', an index or a GPU UUID")


def compose_gpu_reservation(device: str) -> dict:
    """The compose service fragment that reserves *device* (already resolved)."""
    entry: dict = {"driver": "nvidia", "capabilities": ["gpu"]}
    if device == ANY:
        entry["count"] = 1
    else:
        entry["device_ids"] = [device]
    return {"deploy": {"resources": {"reservations": {"devices": [entry]}}}}


def docker_gpus_arg(device: str) -> str:
    """The value for ``docker run --gpus`` (already resolved)."""
    if device == ANY:
        return "1"
    return f'"device={device}"'
