"""The check of a signature made with a worker's key. It needs no web framework,
so the worker uses it too (cluster_update/orders.py)."""
from __future__ import annotations

import hashlib
import hmac
import time

NOT_PAIRED = "Worker not paired. Run the worker installer to pair this device with the controller."
TIMESTAMP_WINDOW_S = 300


def verify_worker_hmac_headers(
    name: str,
    ts: str,
    sig: str,
    method: str,
    path: str,
    body_hash: str,
    key: bytes | None,
    *,
    now: float | None = None,
) -> tuple[str, str] | None:
    """Pure check of a worker's HMAC headers; None when valid.

    Otherwise returns ``(code, message)``: ``worker_not_paired`` (a header or
    the key is missing), ``stale_timestamp`` (unparseable or outside the
    300 s window) or ``bad_signature``. It reads no request, so the worker
    link's websocket upgrade (which has no body) shares it with
    :func:`require_worker_hmac`.
    """
    if not name or not ts or not sig:
        return "worker_not_paired", NOT_PAIRED
    try:
        ts_int = int(ts)
    except ValueError:
        return "stale_timestamp", "Invalid timestamp"
    if abs((time.time() if now is None else now) - ts_int) > TIMESTAMP_WINDOW_S:
        return "stale_timestamp", "Timestamp too far from server time"
    if key is None:
        return "worker_not_paired", NOT_PAIRED
    message = f"{ts}.{method.upper()}.{path}.{body_hash}".encode()
    expected = hmac.new(key, message, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, sig):
        return "bad_signature", "Signature verification failed"
    return None
