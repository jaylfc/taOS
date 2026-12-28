from __future__ import annotations

"""HMAC authentication dependency for cluster worker endpoints.

Workers sign every request with a key they obtained from the pairing flow.
The signing string is:

    f"{timestamp}.{METHOD}.{path}.{sha256(raw_body).hexdigest()}"

keyed with the worker's 32-byte signing_key (HMAC-SHA256).

Required headers:
    X-TAOS-Worker-Name   — the worker's registered name
    X-TAOS-Timestamp     — unix seconds (integer string)
    X-TAOS-Signature     — hex-encoded HMAC-SHA256

The body name field must equal the header worker name; a paired worker
cannot register or heartbeat on behalf of a different name.
"""

import hashlib
import hmac
import time

from fastapi import Request
from fastapi.responses import JSONResponse


def _err(code: str, msg: str, status: int) -> JSONResponse:
    return JSONResponse({"error": msg, "code": code}, status_code=status)


_NOT_PAIRED = "Worker not paired. Run the worker installer to pair this device with the controller."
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
        return "worker_not_paired", _NOT_PAIRED
    try:
        ts_int = int(ts)
    except ValueError:
        return "stale_timestamp", "Invalid timestamp"
    if abs((time.time() if now is None else now) - ts_int) > TIMESTAMP_WINDOW_S:
        return "stale_timestamp", "Timestamp too far from server time"
    if key is None:
        return "worker_not_paired", _NOT_PAIRED
    message = f"{ts}.{method.upper()}.{path}.{body_hash}".encode()
    expected = hmac.new(key, message, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, sig):
        return "bad_signature", "Signature verification failed"
    return None


async def require_worker_hmac(request: Request) -> None:
    """FastAPI dependency — 401/403 on any auth failure, else None.

    Attach with: ``Depends(require_worker_hmac)``.
    """
    worker_name = request.headers.get("x-taos-worker-name", "").strip()
    timestamp_str = request.headers.get("x-taos-timestamp", "").strip()
    signature = request.headers.get("x-taos-signature", "").strip()

    # Header and timestamp failures answer before any key lookup.
    early = verify_worker_hmac_headers(worker_name, timestamp_str, signature, "", "", "", b"")
    if early is not None and early[0] != "bad_signature":
        raise _HMACError(_err(early[0], early[1], 401))

    pairing_store = getattr(request.app.state, "cluster_pairing", None)
    signing_key = None
    if pairing_store is not None:
        signing_key = await pairing_store.get_signing_key(worker_name)
    if signing_key is None:
        raise _HMACError(_err("worker_not_paired", _NOT_PAIRED, 401))

    raw_body = await request.body()
    failure = verify_worker_hmac_headers(
        worker_name, timestamp_str, signature, request.method, request.url.path,
        hashlib.sha256(raw_body).hexdigest(), signing_key,
    )
    if failure is not None:
        raise _HMACError(_err(failure[0], failure[1], 401))

    # Store for route-level body/header name cross-check
    request.state.hmac_worker_name = worker_name


class _HMACError(Exception):
    """Wraps a JSONResponse so the route can return it directly."""

    def __init__(self, response: JSONResponse):
        self.response = response
        super().__init__()
