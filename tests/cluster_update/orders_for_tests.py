"""A signed order as the controller makes it, written out here on purpose: a
change of what is signed must be seen by a test."""
from __future__ import annotations

import json

from tinyagentos.worker.pairing import sign_request_headers

KEY, NAME, ID = b"k" * 32, "one", "p1:0:1"


def order(commit: str = "a" * 40, ident: str = ID, branch: str = "master", *,
          key: bytes = KEY, name: str = NAME, **changed) -> dict:
    said = {"id": ident, "commit": commit, "branch": branch}
    text = json.dumps({**said, "worker": name}, sort_keys=True, separators=(",", ":")).encode()
    headers = sign_request_headers(key, name, "ORDER", "/worker/update-order", text)
    return {**said, "timestamp": headers["X-TAOS-Timestamp"], "signature": headers["X-TAOS-Signature"], **changed}
