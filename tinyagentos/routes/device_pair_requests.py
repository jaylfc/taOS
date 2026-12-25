from __future__ import annotations

"""Routes for the device pairing consent loop (taOS S4e).

POST /api/devices/pair-requests            -- create a request + Decision
GET  /api/devices/pair-requests/{id}       -- poll status / retrieve token
POST /api/devices/pair-requests/{id}/scan  -- report the scanned QR secret

All three are open without a sign-in to a device that uses a poll secret.

An ``embedded`` request is shown to the owner as a QR code
(routes/device_pair_dialog.py) and cannot be approved before the device has
scanned it (device_pairing_qr.py).

A request made with ``poll_secret_sha256`` can be polled only with the secret,
so it belongs to the device that made it.  Approval is
surfaced through the existing Decisions system: creation raises a Decision whose
``metadata={kind: "device_pairing", pair_request_id}``; answering that Decision
with "approve" runs ``_apply_device_pairing_grant`` in routes/decisions.py, which
mints the device (bound to the ANSWERING user -- F1) and atomically transitions
THAT request (F2).  Denying the Decision transitions the same request to
"denied".  No separate approve/deny route exists.

Security notes (from the security review, bus 1490):
* verify_code is a human-comparison nonce only (F3): generated with ``secrets``,
  >= 6 digits, returned only on creation, never server-checked, never accepted
  as input.
* TOTAL pending cap mirrors the agent auth-request cap (F4); per-IP limiting
  alone is defeated by CGNAT / distributed floods.
* Minting reuses DeviceStore.register (taosdev_ token, per-user cap of 50,
  touch/last_seen, revoke, require_device -- all for free) with an
  ios/watchos/android platform whitelist (F5), guarded by a per-request approve
  lock to prevent a TOCTOU double-mint (F5).
* Expiry is enforced at APPROVE time, not merely hidden from the poll (F6).
"""

import base64
import hashlib
import hmac
import logging
import re
import secrets
import unicodedata

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from tinyagentos.device_pair_requests_store import (
    _PENDING_CAP,
    DevicePairRequestsStore,
    _live_status,
)
from tinyagentos.device_pairing_qr import (
    PAIR_METHODS,
    SCAN_MAX_FAILURES,
    end_if_certificate_changed,
    fingerprint_hex,
    limit_key as _limit_key,
    new_pin,
    new_scan_secret,
    pair_ref,
    publish,
    relayed,
)
from tinyagentos.rate_limit import MovingWindowLimiter
from tinyagentos.routes.decisions import SERVER_RAISED_KEY

router = APIRouter()
logger = logging.getLogger(__name__)

# F5: the store does not validate the platform, so the whitelist lives here.
# embedded (ESP32 class) and wearos are pair-request platforms; neither has a
# push channel, so neither may carry a push token.
_VALID_PLATFORMS = frozenset({"ios", "watchos", "android", "embedded", "wearos"})
_NO_PUSH_PLATFORMS = frozenset({"embedded", "wearos"})
_VERIFY_CODE_DIGITS = 6
_MAX_DISPLAY_NAME = 200
# Requests one address may raise without signing in, per request lifetime.
# Below the pending cap, so that one address cannot hold every place.
_PER_ADDRESS_MAX = 3
_PER_ADDRESS_WINDOW_SECS = 600.0
# A request belongs to the device that made it: the device keeps 32 random
# bytes, sends their SHA-256 here and the bytes (base64url, no padding) on each poll.
_POLL_SECRET_HEADER = "x-taos-pair-secret"
_B64_32 = re.compile(r"[A-Za-z0-9_-]{43}")
_HEX_32 = re.compile(r"[0-9a-fA-F]{64}")


class ScanIn(BaseModel):
    scan_secret: str | None = Field(default=None, max_length=64)
    pin: str | None = Field(default=None, max_length=16)


class CreatePairRequest(BaseModel):
    platform: str
    display_name: str = Field(default="", max_length=_MAX_DISPLAY_NAME)
    # Never stored (pairing mints with no push token); declared only so a
    # non-empty one on a no-push platform is refused instead of ignored.
    push_token: str = Field(default="", max_length=4096)
    poll_secret_sha256: str = Field(default="", max_length=64)
    pair_method: str = Field(default="qr", max_length=16)


def _get_pair_requests_store(request: Request) -> DevicePairRequestsStore:
    store = getattr(request.app.state, "device_pair_requests", None)
    if store is None:
        raise RuntimeError("device_pair_requests store not on app.state")
    return store


def _get_device_store(request: Request):
    store = getattr(request.app.state, "device_store", None)
    if store is None:
        raise RuntimeError("device_store not on app.state")
    return store


def _generate_verify_code() -> str:
    """A 6-digit human-comparison nonce (F3): never server-checked, never
    re-served except in the creation response."""
    # randbelow(900_000) + 100_000 yields 100000..999999 -- always 6 digits.
    return f"{secrets.randbelow(900_000) + 100_000:06d}"


def _requester_ip(request: Request) -> str:
    client = request.client
    if client is None:
        return ""
    return client.host or ""


def _without_sign_in(request: Request) -> bool:
    """The same test the sign-in gate uses to let a pair call through."""
    return "authorization" not in request.headers and "taos_session" not in request.cookies


def _sign_in_needed() -> JSONResponse:
    return JSONResponse({"error": "Authentication required"}, status_code=401)


def _holds_secret(request: Request, stored: str) -> bool:
    presented = request.headers.get(_POLL_SECRET_HEADER, "")
    if not _B64_32.fullmatch(presented):
        return False
    digest = hashlib.sha256(base64.urlsafe_b64decode(presented + "=")).hexdigest()
    return hmac.compare_digest(digest, stored)


def _address_limiter(request: Request) -> MovingWindowLimiter:
    limiter = getattr(request.app.state, "device_pair_limiter", None)
    if limiter is None:
        limiter = request.app.state.device_pair_limiter = MovingWindowLimiter(
            _PER_ADDRESS_MAX, _PER_ADDRESS_WINDOW_SECS
        )
    return limiter


def _has_control_characters(text: str) -> bool:
    """Controls, format characters (direction overrides, zero width),
    unassigned code points and line or paragraph separators."""
    return any(
        (cat := unicodedata.category(ch))[0] == "C" or cat in ("Zl", "Zp") for ch in text
    )


def _admin_user_id(request: Request) -> str:
    """Resolve the instance user the pairing Decision is addressed to (the
    primary admin), mirroring the OS-level decider in routes/decisions.py."""
    users = request.app.state.auth.list_users()
    admins = [u for u in users if u.get("is_admin")]
    if not admins:
        return ""
    return admins[0].get("id") or ""


@router.post("/api/devices/pair-requests")
async def create_pair_request(request: Request, body: CreatePairRequest):
    """Submit a pairing request from an external device/app.

    No authentication required -- the device has no credentials yet.  Returns
    ``{pair_request_id, verify_code}`` and raises a blocking Decision to the
    instance admin surfacing the requester IP + platform.
    """
    poll_hash = body.poll_secret_sha256.lower()
    if not poll_hash and body.platform == "embedded":
        raise HTTPException(status_code=400, detail="embedded devices must send poll_secret_sha256")
    if not poll_hash and _without_sign_in(request):
        return _sign_in_needed()
    if poll_hash and not _HEX_32.fullmatch(poll_hash):
        raise HTTPException(status_code=400, detail="poll_secret_sha256 must be 64 hex characters")

    # F5: platform whitelist (the store does not validate).
    if body.platform not in _VALID_PLATFORMS:
        raise HTTPException(
            status_code=400,
            detail=f"platform must be one of {sorted(_VALID_PLATFORMS)}",
        )

    if body.platform in _NO_PUSH_PLATFORMS and body.push_token:
        raise HTTPException(
            status_code=400,
            detail=f"push_token is not accepted for {body.platform} devices",
        )

    # Shown on the owner's screen, and anyone on the network may send it.
    if _has_control_characters(body.display_name):
        raise HTTPException(
            status_code=400, detail="display_name must not contain control characters"
        )

    if body.pair_method not in PAIR_METHODS:
        raise HTTPException(
            status_code=400, detail=f"pair_method must be one of {list(PAIR_METHODS)}"
        )

    store = _get_pair_requests_store(request)

    if not _admin_user_id(request):
        raise HTTPException(
            status_code=409,
            detail="no admin exists to approve pairing requests",
        )

    verify_code = _generate_verify_code()
    requester_ip = _requester_ip(request)
    display = (body.display_name or "").strip() or body.platform

    # The lock is what makes the cap atomic; a store without it must fail
    # loudly rather than fall back to the racy count-then-create this fix
    # removed.
    async with store._create_lock:
        # A device that starts again (restarted, or locked after wrong codes)
        # replaces its own open request. Not behind a proxy, where one address
        # stands for several devices.
        replaced = []
        if (body.platform == "embedded" and requester_ip
                and _without_sign_in(request) and not relayed(request)):
            replaced = await store.open_from(requester_ip)
        pending_count = await store.count_pending() - len(replaced)
        if pending_count >= _PENDING_CAP:
            raise HTTPException(
                status_code=429,
                detail=(
                    f"too many pending pair requests ({pending_count} pending; "
                    f"resolve existing requests first)"
                ),
            )
        if _without_sign_in(request):
            limiter = _address_limiter(request)
            key = _limit_key(requester_ip)
            if not limiter.check(key):
                raise HTTPException(
                    status_code=429,
                    detail="too many pair requests from this address; try again later",
                    headers={"Retry-After": str(limiter.retry_after(key))},
                )
        for old in replaced:  # only now: a refused request ends nothing
            await store.set_decision(old["id"], "expired", decided_by="replaced")
        # A small device is approved only after it has sent back the code on
        # the owner's screen: a scanned QR, or a typed PIN.
        scans = body.platform == "embedded"
        code = ""
        if scans:
            code = new_pin(verify_code) if body.pair_method == "pin" else new_scan_secret()
        record = await store.create(
            platform=body.platform,
            display_name=display,
            verify_code=verify_code,
            requester_ip=requester_ip,
            poll_secret_sha256=poll_hash,
            dialog_user=_admin_user_id(request) if scans else "",
            scan_secret=code,
            pair_method=body.pair_method if scans else "qr",
            cert_fingerprint=fingerprint_hex(request.app.state) if scans else "",
        )
    pair_request_id = record["id"]
    for old in replaced:
        await publish(request.app.state, old, "ended")

    # Raise a Decision to the instance admin.  The metadata binds the approval to
    # THIS pair_request (F2) so a racing attacker's request cannot ride the
    # victim's approval.  Approval is surfaced through Decisions exactly like the
    # agent consent loop -- no taOSgo-specific shortcut (F7).
    _fingerprint = getattr(request.app.state, "device_tls_fingerprint", None)
    admin_id = _admin_user_id(request)
    decision_store = getattr(request.app.state, "decision_store", None)
    # A device paired by QR code or PIN has no number for the owner to compare.
    shown_code = "" if body.platform == "embedded" else verify_code
    if decision_store is not None and admin_id:
        try:
            decision = await decision_store.create(
                from_agent="@taOSc",
                question=(
                    f"taOSc on {display!r} wants to connect. "
                    + (f"Code {shown_code}. " if shown_code else "")
                    + "Allow?"
                ),
                type="approve_deny",
                priority="blocking",
                project_id=None,
                user_id=admin_id,
                metadata={
                    SERVER_RAISED_KEY: True,
                    "kind": "device_pairing",
                    "pair_request_id": pair_request_id,
                    **({"server_cert_fingerprint": _fingerprint} if _fingerprint else {}),
                },
                context=(
                    f"Pairing request from {body.platform} device "
                    f"at {requester_ip or 'unknown IP'}"
                    + (". It can be approved once the device has sent back the "
                       "code shown on your desktop." if scans else
                       ". No code was checked for this device: approve only if "
                       "you started this pairing yourself.")
                ),
            )
            await store.set_decision_id(pair_request_id, decision["id"])
            if scans and not await store.is_muted(record):
                await publish(request.app.state, record, "new")
        except Exception:
            logger.warning("device_pair_requests: could not raise Decision", exc_info=True)

        # Best-effort bell notification so the request leaves an auditable
        # trail in the inbox.  Must not fail the created request.
        notifs = getattr(request.app.state, "notifications", None)
        if notifs is not None:
            try:
                await notifs.add(
                    title="Pair request",
                    message=f"{display} wants to connect"
                    + (f" (code {shown_code})" if shown_code else ""),
                    level="warning",
                    source="pair_requests",
                    user_id=admin_id,
                    data={"platform": body.platform,
                          **({"pair_ref": pair_ref(pair_request_id)} if scans else {})},
                )
            except Exception:
                logger.warning(
                    "device_pair_requests: could not record bell notification",
                    exc_info=True,
                )

    # F3 / criterion 5: verify_code is returned ONLY here -- never on the poll.
    # ``pair_method`` as stored: a device stops if it is missing or differs.
    result: dict = {"pair_request_id": pair_request_id, "verify_code": verify_code,
                    "pair_method": record["pair_method"]}
    _fingerprint = getattr(request.app.state, "device_tls_fingerprint", None)
    if _fingerprint:
        result["server_cert_fingerprint"] = _fingerprint
    return result


@router.get("/api/devices/pair-requests/{pair_request_id}")
async def get_pair_request(request: Request, pair_request_id: str):
    """Poll a pairing request's status.

    No authentication required -- the opaque pair_request_id is the capability.
    Returns ``{status}`` for pending/denied/expired, and additionally the device
    row + ``scoped_token`` on approval (the token is handed out once).
    """
    store = _get_pair_requests_store(request)
    record = await store.get(pair_request_id)
    stored = await store.poll_secret_hash(pair_request_id) if record else ""
    # A wrong or missing secret looks exactly like an unknown id.
    if record is None or (stored and not _holds_secret(request, stored)):
        raise HTTPException(status_code=404, detail="pair request not found")
    if not stored and _without_sign_in(request):
        return _sign_in_needed()

    status = _live_status(record)
    result: dict = {"pair_request_id": pair_request_id, "status": status}
    if status == "denied":  # a closed dialog is no lasting refusal
        result["reason"] = store.refusal_reason(record)

    if status == "accepted":
        device_id = record.get("device_id")
        if device_id:
            device_store = _get_device_store(request)
            device = await device_store.get(device_id)
            if device is not None:
                # The device row excludes the scoped_token; the token is the
                # one-time credential handed to the polling caller.
                device_safe = {k: v for k, v in device.items() if k != "scoped_token"}
                result["device"] = device_safe
                # scoped_token is released exactly once (F3 / design "ONCE").
                if not record.get("token_claimed"):
                    if await store.claim_scoped_token(pair_request_id):
                        result["scoped_token"] = device["scoped_token"]
            elif not record.get("token_claimed"):
                # Approved, but the device went before it got its key (its
                # account was removed, or the approval broke off): there is
                # nothing left to wait for.
                result.update(status="denied", reason="denied")

    return result


@router.post("/api/devices/pair-requests/{pair_request_id}/scan")
async def scan_pair_request(request: Request, pair_request_id: str, body: ScanIn):
    """The device reports what it read from the owner's screen: ``scan_secret``
    from the QR code, or ``pin``. It must also hold the request's own secret;
    without it nothing is counted."""
    store = _get_pair_requests_store(request)
    record = await store.get(pair_request_id)
    stored = await store.poll_secret_hash(pair_request_id) if record else ""
    if not stored or not _holds_secret(request, stored):
        raise HTTPException(status_code=404, detail="pair request not found")
    wanted, other = (
        (body.pin, body.scan_secret) if record["pair_method"] == "pin"
        else (body.scan_secret, body.pin)
    )
    if wanted is None or other is not None:
        field = "pin" if record["pair_method"] == "pin" else "scan_secret"
        raise HTTPException(status_code=400, detail=f"this request takes only {field}")
    result = "wrong"
    if not await end_if_certificate_changed(request.app.state, record):
        result = await store.record_scan(pair_request_id, wanted)
    if result == "wrong":
        now = await store.get(pair_request_id)
        if now and now["status"] == "pending" and now["scan_failures"] == SCAN_MAX_FAILURES:
            await publish(request.app.state, record, "locked")
    if result == "locked":
        raise HTTPException(status_code=429, detail="too many wrong codes")
    if result not in ("scanned", "repeat"):
        raise HTTPException(status_code=403, detail="wrong code, or the request has ended")
    if result == "scanned":
        await publish(request.app.state, record, "scanned")
    return {"status": "scanned"}
