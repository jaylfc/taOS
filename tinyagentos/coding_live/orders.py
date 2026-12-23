"""Texts signed with the controller's hub key, for a worker and its root helper.
The signed bytes are the context line and the exact text that is sent."""
from __future__ import annotations

import json

from tinyagentos.hub import identity

ANSWER = b"taos-collector-answer-v1\n"
ORDER = b"taos-collector-order-v1\n"
# For what the helper does as root inside a container; the same texts stand there.
SETUP = b"taos-container-setup-v1\n"
ADDRESS = b"taos-container-address-v1\n"


def signed(context: bytes, field: str, payload: dict) -> dict:
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    signature = identity.sign(context + text.encode())
    return {field: text, "signature": signature,
            "hub_pubkey": identity.public_identity()["signing_pubkey"]}
