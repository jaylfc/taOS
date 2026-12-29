"""An update order is signed for one worker.

The answer to a heartbeat may travel over plain http, so the worker takes only
an order that carries a signature made with its own key: the key and the way of
signing that its own requests use, with a method and path no request has.
"""
from __future__ import annotations

import hashlib
import json

from tinyagentos.cluster.worker_signature import verify_worker_hmac_headers
from tinyagentos.worker.pairing import sign_request_headers

_METHOD, _PATH = "ORDER", "/worker/update-order"


def _text(order: dict, name: str) -> bytes:
    said = {"id": order.get("id"), "commit": order.get("commit"), "branch": order.get("branch"), "worker": name}
    return json.dumps(said, sort_keys=True, separators=(",", ":")).encode()


def sign(order: dict, name: str, key: bytes) -> dict:
    headers = sign_request_headers(key, name, _METHOD, _PATH, _text(order, name))
    return {**order, "timestamp": headers["X-TAOS-Timestamp"], "signature": headers["X-TAOS-Signature"]}


def check(order: dict, name: str, key: bytes | None) -> str:
    """Why this order must not be taken by worker *name*, or ""."""
    at, signature = order.get("timestamp"), order.get("signature")
    if not all(isinstance(v, str) and v.isascii() for v in (at, signature)):
        return "it is not signed"
    wrong = verify_worker_hmac_headers(
        name, at, signature, _METHOD, _PATH, hashlib.sha256(_text(order, name)).hexdigest(), key)
    return wrong[1] if wrong else ""
