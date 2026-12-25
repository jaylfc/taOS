"""OS-level Web Push for taOS notifications.

Delivers ``NotificationStore.add()`` notifications (in particular the external
agent access-request / consent notifications, source="auth_requests") to an
installed PWA as a real web-push, so the banner shows even when the taOS app is
backgrounded or closed. This is separate from the Browser copilot push under
``routes/desktop_browser`` (a different VAPID key and purpose); only the
send/subscribe patterns are shared.

Design notes
------------
* The subscription store is a small SQLite table keyed by the push endpoint.
  Subscriptions are recorded per user_id. When a notification carries a user_id,
  the send path fans out only to that user's subscriptions; when user_id is None
  (broadcast), it fans out to every subscription for genuinely system-wide
  notices.
* pywebpush.webpush() is synchronous (uses requests). Each send runs in a
  worker thread via asyncio.to_thread so the event loop is never blocked.
* The whole send path is strictly best-effort: a missing VAPID key, no
  subscriptions, or any push error must never raise back into add().
* A 404/410 from the push service means the subscription is permanently gone,
  so its row is pruned. The device-push path does the same for APNs 410
  Unregistered: the dead push token is cleared from the device row (the row
  itself stays, so the device remains paired and visible to its owner).
* Secrets (auth, p256dh, private PEM) are never logged.
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
from urllib.parse import urlsplit

from tinyagentos.base_store import BaseStore
from tinyagentos.device_push_audience import broadcast_devices

logger = logging.getLogger(__name__)

# A real, routable address. Apple's push service is stricter than other push
# services about the VAPID `sub` claim; a reserved .local domain risks rejection.
_VAPID_SUB = "mailto:info@taos.my"
_SEND_TIMEOUT = 5.0  # seconds per upstream push-service call

NOTIF_PUSH_SCHEMA = """
CREATE TABLE IF NOT EXISTS notif_push_subscriptions (
    endpoint TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    p256dh TEXT NOT NULL,
    auth TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_notif_push_user ON notif_push_subscriptions(user_id);
"""


class NotificationPushStore(BaseStore):
    """Per-user store of PWA web-push subscriptions for OS notifications."""

    SCHEMA = NOTIF_PUSH_SCHEMA

    async def upsert(self, user_id: str, endpoint: str, p256dh: str, auth: str) -> None:
        """Insert-or-update a subscription, keyed by its push endpoint.

        Idempotent for the owner: re-subscribing the same endpoint refreshes its
        keys and leaves created_at at the first-insert value. A subscription row
        NEVER changes owner: the DO UPDATE is guarded by
        `WHERE user_id = excluded.user_id`, so a conflicting insert from a
        different user is a no-op (it cannot hijack another user's endpoint).
        """
        if not user_id:
            raise ValueError("user_id is required")
        if not endpoint:
            raise ValueError("endpoint is required")
        if not p256dh:
            raise ValueError("p256dh is required")
        if not auth:
            raise ValueError("auth is required")
        assert self._db is not None
        now = int(time.time())
        await self._db.execute(
            "INSERT INTO notif_push_subscriptions (endpoint, user_id, p256dh, auth, created_at) "
            "VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(endpoint) DO UPDATE SET "
            "  p256dh = excluded.p256dh, "
            "  auth = excluded.auth "
            "WHERE user_id = excluded.user_id",
            (endpoint, user_id, p256dh, auth, now),
        )
        await self._db.commit()

    async def list_all(self) -> list[dict]:
        """Every subscription across users. Used by the send fan-out."""
        assert self._db is not None
        async with self._db.execute(
            "SELECT endpoint, user_id, p256dh, auth, created_at FROM notif_push_subscriptions"
        ) as cursor:
            rows = await cursor.fetchall()
        return [
            {"endpoint": r[0], "user_id": r[1], "p256dh": r[2], "auth": r[3], "created_at": r[4]}
            for r in rows
        ]

    async def list_for_user(self, user_id: str) -> list[dict]:
        """Subscriptions owned by one user (endpoints + created_at, no secrets)."""
        if not user_id:
            raise ValueError("user_id is required")
        assert self._db is not None
        async with self._db.execute(
            "SELECT endpoint, created_at FROM notif_push_subscriptions WHERE user_id = ? "
            "ORDER BY created_at DESC",
            (user_id,),
        ) as cursor:
            rows = await cursor.fetchall()
        return [{"endpoint": r[0], "created_at": r[1]} for r in rows]

    async def list_all_for_user(self, user_id: str) -> list[dict]:
        """Full subscription rows (including secrets) for one user.

        Used by the send fan-out when scoping a notification to a specific
        user. Returns the same shape as list_all() — endpoint, user_id,
        p256dh, auth, created_at — so _send_one() can use it directly.
        """
        if not user_id:
            raise ValueError("user_id is required")
        assert self._db is not None
        async with self._db.execute(
            "SELECT endpoint, user_id, p256dh, auth, created_at FROM notif_push_subscriptions "
            "WHERE user_id = ? ORDER BY created_at DESC",
            (user_id,),
        ) as cursor:
            rows = await cursor.fetchall()
        return [
            {"endpoint": r[0], "user_id": r[1], "p256dh": r[2], "auth": r[3], "created_at": r[4]}
            for r in rows
        ]

    async def delete_by_endpoint(self, endpoint: str) -> int:
        """Delete the subscription for this endpoint, ignoring ownership.

        For the internal 404/410 send-path cleanup only: a dead endpoint must be
        pruned regardless of which user owns it. NEVER call this from a
        user-facing route (see delete_for_user for that). Returns rows deleted.
        """
        if not endpoint:
            raise ValueError("endpoint is required")
        assert self._db is not None
        cursor = await self._db.execute(
            "DELETE FROM notif_push_subscriptions WHERE endpoint = ?", (endpoint,)
        )
        await self._db.commit()
        return cursor.rowcount or 0

    async def delete_for_user(self, user_id: str, endpoint: str) -> int:
        """Delete this endpoint only if it belongs to user_id. Returns rows deleted.

        Ownership-scoped so one user cannot unsubscribe (or probe) another
        user's subscription. Returns 0 when the endpoint is absent or owned by
        someone else, so it cannot be used as an ownership oracle.
        """
        if not user_id:
            raise ValueError("user_id is required")
        if not endpoint:
            raise ValueError("endpoint is required")
        assert self._db is not None
        cursor = await self._db.execute(
            "DELETE FROM notif_push_subscriptions WHERE endpoint = ? AND user_id = ?",
            (endpoint, user_id),
        )
        await self._db.commit()
        return cursor.rowcount or 0


def _safe_url(raw, fallback: str = "/desktop") -> str:
    """Return raw only if it is an app-root-relative path, else the fallback.

    Guards notificationclick against open-redirect / phishing: the service
    worker eventually passes this to clients.openWindow(). Only a single-leading-
    slash path (``^/[^/]``) is accepted, which forbids a scheme (``https:``,
    ``javascript:``), a protocol-relative ``//host`` target, and a backslash
    that some URL parsers treat as a slash.
    """
    if not isinstance(raw, str) or not raw:
        return fallback
    if not raw.startswith("/"):
        return fallback
    if raw.startswith("//") or "\\" in raw:
        return fallback
    return raw


def _build_payload(row: dict) -> dict:
    """Map a notification row to the web-push payload the service worker reads.

    ``url`` is the notification's own deep link if it carries a safe one in its
    JSON data, else the desktop shell. ``tag`` collapses re-notifies for the
    same source+id so a newer push replaces the older banner.

    Routing fields (``source``, ``id``, and ``target`` when present) are
    copied into the inner ``data`` dict so the service worker can route on
    them from ``event.notification.data`` after a click.

    ``image`` (when present) is copied to BOTH the inner ``data`` dict and
    the top level. This repo's own SW (``desktop/src/sw.ts`` /
    ``tinyagentos/routes/desktop_browser/sw.js``) does not currently wire
    either shape into ``showNotification``'s ``options.image``, so neither
    copy renders a rich image today; the top-level copy matches the standard
    Notification API's ``options.image`` field so a SW implementation that
    reads it directly (as this file's native APNs/UnifiedPush payload
    builders already do for their own top-level ``image``) still sees it,
    without every consumer having to know to look inside ``data``. Non-native
    clients that ignore ``image`` entirely still get a valid text
    notification.
    """
    data = row.get("data") if isinstance(row.get("data"), dict) else {}
    url = _safe_url(data.get("url"))
    payload_data: dict = {"url": url}
    if "source" in row:
        payload_data["source"] = row["source"]
    if "id" in row:
        payload_data["id"] = row["id"]
    image = data.get("image")
    if isinstance(image, str) and image:
        payload_data["image"] = image
    target = data.get("target")
    if isinstance(target, dict):
        payload_data["target"] = target
    payload: dict = {
        "title": row.get("title") or "taOS",
        "body": row.get("message") or "",
        "tag": f"{row.get('source', 'system')}:{row.get('id', '')}",
        "source": row.get("source", "system"),
        "data": payload_data,
    }
    if isinstance(image, str) and image:
        payload["image"] = image
    return payload


def _vapid_signing_key(private_pem: str) -> str:
    """Convert the stored VAPID PEM into the base64url-DER form pywebpush wants.

    ``load_or_create_vapid_keypair`` returns the private key as a PEM string, but
    ``pywebpush.webpush(vapid_private_key=...)`` feeds it to ``py_vapid`` via
    ``Vapid.from_string``, which base64-decodes and DER-parses its input. A raw
    PEM fails that as "Could not deserialize key data" on EVERY send, and the
    per-subscription handler swallowed it as a generic warning -- so web push was
    100% broken for every user with no obvious signal. Convert once at fan-out.
    """
    from cryptography.hazmat.primitives import serialization

    key = serialization.load_pem_private_key(private_pem.encode(), password=None)
    der = key.private_bytes(
        serialization.Encoding.DER,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    return base64.urlsafe_b64encode(der).decode().rstrip("=")


def _sync_send(subscription_info: dict, data: str, signing_key: str, vapid_claims: dict) -> None:
    """Blocking pywebpush call - run in a worker thread."""
    import pywebpush

    pywebpush.webpush(
        subscription_info=subscription_info,
        data=data,
        vapid_private_key=signing_key,
        vapid_claims=vapid_claims,
        timeout=_SEND_TIMEOUT,
    )


async def _send_one(sub: dict, data_str: str, signing_key: str, store: NotificationPushStore) -> str:
    """Send to one subscription. Returns "sent", "failed", or "removed"."""
    from pywebpush import WebPushException

    endpoint = sub["endpoint"]
    parsed = urlsplit(endpoint)
    subscription_info = {
        "endpoint": endpoint,
        "keys": {"p256dh": sub["p256dh"], "auth": sub["auth"]},
    }
    vapid_claims = {"sub": _VAPID_SUB, "aud": f"{parsed.scheme}://{parsed.netloc}"}
    ep_hash = hash(endpoint) & 0xFFFFFFFF
    try:
        await asyncio.to_thread(_sync_send, subscription_info, data_str, signing_key, vapid_claims)
        return "sent"
    except WebPushException as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        if status in (404, 410):
            logger.info("notif-push: endpoint gone (hash=%08x), pruning subscription", ep_hash)
            await store.delete_by_endpoint(endpoint)
            return "removed"
        logger.warning("notif-push: delivery failed for endpoint hash=%08x status=%s", ep_hash, status)
        return "failed"
    except Exception as exc:  # noqa: BLE001 - best-effort, never propagate
        logger.warning("notif-push: unexpected error for endpoint hash=%08x: %s", ep_hash, exc)
        return "failed"


async def send_web_push(
    row: dict,
    *,
    store: NotificationPushStore,
    vapid: tuple[str, str] | None,
    delivery_check=None,
    persistent_check=None,
) -> dict:
    """Best-effort fan-out of one notification row to every subscription.

    When ``row["user_id"]`` is set, fans out only to that user's subscriptions
    via ``store.list_all_for_user()``. When ``user_id`` is None (broadcast), fans
    out to every subscription via ``store.list_all()`` for genuinely
    system-wide notices.

    ``delivery_check`` is an optional async callable ``(user_id) -> bool``
    consulted once per recipient for BROADCAST rows only: a recipient it
    rejects is skipped, so a broadcast never reaches someone whose own
    mute / style / Do Not Disturb settings suppress it (#206). Personal
    rows ignore it -- NotificationStore.add() already decided their
    delivery against the recipient's prefs. A failing check fails open
    (the recipient is kept): push is best-effort and a prefs hiccup must
    not silently swallow system notices.

    ``persistent_check`` is an optional async callable ``(user_id) -> bool``
    consulted once per recipient for BROADCAST rows only: a recipient it
    approves gets a payload built with ``persistent: true`` (their delivery
    style for the source is "alert"), so the payload is built per recipient
    instead of once for the whole fan-out. The shared row is never mutated.
    A failing check fails closed to a plain payload (the push still sends).

    Returns {"sent", "failed", "removed"} counts (also useful for tests). Never
    raises: a missing VAPID key or no subscriptions is a no-op, and every
    per-subscription error is caught and counted.
    """
    if not vapid:
        return {"sent": 0, "failed": 0, "removed": 0}
    _, private_pem = vapid
    try:
        signing_key = _vapid_signing_key(private_pem)
    except Exception:  # noqa: BLE001
        # A key that cannot be converted breaks EVERY send, not one. Log it loud
        # (error, not the swallowed per-send warning) so a global misconfig is
        # visible instead of silently disabling all push.
        logger.error("notif-push: VAPID key unusable; web push disabled", exc_info=True)
        return {"sent": 0, "failed": 0, "removed": 0}
    try:
        user_id = row.get("user_id")
        subs = await (store.list_all_for_user(user_id) if user_id else store.list_all())
    except Exception:  # noqa: BLE001 - store read must never break add()
        logger.warning("notif-push: failed to list subscriptions", exc_info=True)
        return {"sent": 0, "failed": 0, "removed": 0}
    if not subs:
        return {"sent": 0, "failed": 0, "removed": 0}

    if delivery_check is not None and not user_id:
        allowed_by_user: dict[str, bool] = {}
        kept_subs = []
        for sub in subs:
            uid = sub.get("user_id") or ""
            if uid not in allowed_by_user:
                if not uid:
                    allowed_by_user[uid] = True
                else:
                    try:
                        allowed_by_user[uid] = bool(await delivery_check(uid))
                    except Exception:  # noqa: BLE001 - fail open, see docstring
                        allowed_by_user[uid] = True
            if allowed_by_user[uid]:
                kept_subs.append(sub)
        subs = kept_subs
        if not subs:
            return {"sent": 0, "failed": 0, "removed": 0}

    if persistent_check is not None and not user_id:
        persistent_by_user: dict[str, bool] = {}

        async def _data_for(sub: dict) -> str:
            uid = sub.get("user_id") or ""
            if uid not in persistent_by_user:
                if not uid:
                    persistent_by_user[uid] = False
                else:
                    try:
                        persistent_by_user[uid] = bool(await persistent_check(uid))
                    except Exception:  # noqa: BLE001 - plain payload, see docstring
                        persistent_by_user[uid] = False
            payload = _build_payload(row)
            if persistent_by_user[uid]:
                payload["persistent"] = True
            return json.dumps(payload)

        data_strs = [await _data_for(sub) for sub in subs]
    else:
        data_strs = [json.dumps(_build_payload(row))] * len(subs)
    results = await asyncio.gather(
        *[
            _send_one(sub, data_str, signing_key, store)
            for sub, data_str in zip(subs, data_strs)
        ],
        return_exceptions=True,
    )
    sent = failed = removed = 0
    for r in results:
        if r == "sent":
            sent += 1
        elif r == "removed":
            removed += 1
        else:
            failed += 1
    return {"sent": sent, "failed": failed, "removed": removed}


def _build_device_push_payload(row: dict) -> tuple[dict, list[dict] | None]:
    title = row.get("title") or "taOS"
    body = row.get("message") or ""
    data = row.get("data") if isinstance(row.get("data"), dict) else {}
    actions: list[dict] | None = None
    category: str | None = None
    decision_type = data.get("decision_type")
    if decision_type == "approve_deny":
        category = "DECISION_APPROVE_DENY"
        actions = [
            {"id": "approve", "label": "Approve"},
            {"id": "reject", "label": "Reject"},
            {"id": "add_note", "label": "Add note"},
        ]
    elif decision_type in ("single_select", "multi_select"):
        category = "DECISION_OPTIONS"
        opts = data.get("options") or []
        capped = [
            {"label": str(o.get("label") or "")[:40], "value": str(o.get("value") or o.get("label") or "")}
            for o in opts[:4]
        ]
        actions = [{"id": str(o.get("value") or o.get("label") or ""), "label": str(o.get("label") or "")} for o in capped]
    elif decision_type == "free_text":
        category = "DECISION_FREE_TEXT"
        actions = [{"id": "quick_reply", "label": "Reply"}]
    payload_data = dict(data)
    if decision_type in ("single_select", "multi_select"):
        opts = data.get("options") or []
        payload_data["options"] = [
            {"label": str(o.get("label") or "")[:40], "value": str(o.get("value") or o.get("label") or "")}
            for o in opts[:4]
        ]
    image = data.get("image")
    if isinstance(image, str) and image:
        payload_data["image"] = image
    if actions:
        payload_data["actions"] = actions
    payload: dict = {"title": title, "body": body, "data": payload_data}
    if category:
        payload["category"] = category
    decision_id = data.get("decision_id")
    if decision_id:
        payload["thread_id"] = decision_id
    priority = data.get("priority")
    if priority == "blocking":
        payload["interruption_level"] = "time-sensitive"
    if isinstance(image, str) and image:
        payload["image"] = image
    return payload, actions


async def _clear_dead_push_token(device_store, device_id: str, push_token: str) -> None:
    """Drop a push token the push service reported as permanently gone.

    Best-effort like the rest of the fan-out: a store failure is logged and the
    send is still counted as removed, because the token is dead either way.
    """
    if device_store is None or not device_id:
        return
    try:
        await device_store.clear_push_token(device_id, push_token)
    except Exception:  # noqa: BLE001 - best-effort, never propagate
        logger.warning("notif-push: failed to clear dead push token", exc_info=True)


async def _send_one_device(
    device: dict,
    base_payload: dict,
    actions: list[dict] | None,
    apns_sender,
    up_sender,
    device_store=None,
) -> str:
    from tinyagentos.push import send_device_push
    from tinyagentos.push.apns import ApnsUnregistered

    if device_store is not None and device.get("device_id"):
        fresh = await device_store.get(device["device_id"])
        if fresh is None or fresh.get("blocked") or not fresh.get("push_token"):
            return "skipped"
        device = fresh
    push_token = device.get("push_token", "")
    if not push_token or device.get("blocked"):
        return "skipped"
    # Check if this device's push token corresponds to a blocked device.
    # This handles the case where a 410 cleared the token before the device
    # was blocked, so find_blocked_by_push_token must also check for cleared tokens.
    user_id = device.get("user_id")
    if user_id and device_store is not None:
        blocked_device_id = await device_store.find_blocked_by_push_token(user_id, push_token)
        if blocked_device_id is not None:
            return "skipped"
    platform = device.get("platform", "")
    if platform in ("ios", "watchos"):
        from tinyagentos.push.apns import build_apns_payload
        payload = build_apns_payload(
            title=base_payload["title"],
            body=base_payload["body"],
            data=base_payload.get("data"),
            category=base_payload.get("category"),
            actions=actions,
            image=base_payload.get("image"),
            thread_id=base_payload.get("thread_id"),
            interruption_level=base_payload.get("interruption_level"),
        )
    elif platform == "android":
        from tinyagentos.push.unifiedpush import build_unifiedpush_payload
        payload = build_unifiedpush_payload(
            title=base_payload["title"],
            body=base_payload["body"],
            data=base_payload.get("data"),
            actions=actions,
            image=base_payload.get("image"),
        )
    else:
        return "skipped"
    try:
        ok = await send_device_push(device, payload, apns_sender=apns_sender, up_sender=up_sender)
    except ApnsUnregistered as exc:
        # 410 is permanent, not a retryable failure: keep counting it as such
        # and the dead token is pushed to forever. Prune it instead, exactly as
        # the web-push path prunes a 404/410 endpoint.
        logger.info(
            "notif-push: APNs token gone for device %s (reason=%s); clearing",
            device.get("device_id"), exc.reason or "unknown",
        )
        await _clear_dead_push_token(device_store, device.get("device_id", ""), push_token)
        return "removed"
    except Exception:  # noqa: BLE001 - best-effort, never propagate
        logger.warning("notif-push: device send failed for platform=%s token=%s", platform, push_token[:8], exc_info=True)
        return "failed"
    return "sent" if ok else "failed"


async def send_device_push(
    row: dict,
    *,
    device_store,
    apns_sender,
    up_sender,
    delivery_check=None,
) -> dict:
    """Best-effort fan-out of one notification row to registered devices.

    Personal rows list the user's devices; a broadcast (no ``user_id``) reaches
    every non-revoked, non-blocked device only when its source is for everyone
    and ``delivery_check`` says yes for its person (see ``device_push_audience``).
    A blocked device gets nothing.  Returns {"sent", "failed", "skipped", "removed"}.
    """
    empty = {"sent": 0, "failed": 0, "skipped": 0, "removed": 0}
    user_id = row.get("user_id")
    if not user_id and delivery_check is None:
        return empty
    try:
        getter = device_store.list_for_user(user_id) if user_id else broadcast_devices(device_store, delivery_check, row.get("source"))
        devices = await getter
    except Exception:  # noqa: BLE001 - store read must never break add()
        logger.warning("notif-push: failed to list devices", exc_info=True)
        return empty
    if not devices:
        return empty

    payload, actions = _build_device_push_payload(row)
    results = await asyncio.gather(
        *[
            _send_one_device(d, payload, actions, apns_sender, up_sender, device_store)
            for d in devices
        ],
        return_exceptions=True,
    )
    sent = failed = skipped = removed = 0
    for r in results:
        if isinstance(r, Exception):
            failed += 1
        elif r == "sent":
            sent += 1
        elif r == "skipped":
            skipped += 1
        elif r == "removed":
            removed += 1
        else:
            failed += 1
    return {"sent": sent, "failed": failed, "skipped": skipped, "removed": removed}
