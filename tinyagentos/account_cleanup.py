from __future__ import annotations

import logging

from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)


def account_gone(app_state, user_id: str) -> bool:
    """Whether *user_id* names an account that no longer exists.

    Ask this right AFTER storing something for a person. The account goes
    first and its things are swept second, so a row the sweep missed was
    stored when the account was already gone, and this says so. An empty id
    (an old install with one password) has no account that could go.

    The last account cannot be removed, so a list with no accounts at all is a
    missing account file, not a removal: that raises, and nothing is swept.
    """
    if not user_id:
        return False
    auth = app_state.auth
    accounts = auth.list_users()  # one read, so both answers are about the same list
    if not accounts and not auth.is_legacy_single_password():
        raise LookupError("the account list is missing")
    return bool(accounts) and all(a["id"] != user_id for a in accounts)


async def dropped_with_account(app_state, user_id: str) -> bool:
    """Call right after storing something for *user_id*: when the account was
    removed on the way, what was stored goes too, and the answer is True."""
    if not account_gone(app_state, user_id):
        return False
    await remove_account_devices(app_state, user_id)
    return True


async def dropped_or_unknown(app_state, user_id: str) -> bool:
    """The same, but an account that cannot be looked up counts as gone too.

    For a caller that takes back the one thing it just stored. Nothing else of
    the person is removed: not knowing is no reason to do that.
    """
    try:
        return await dropped_with_account(app_state, user_id)
    except Exception:  # noqa: BLE001
        logger.warning("could not look up the account after storing", exc_info=True)
        return True


async def refused_after_storing(app_state, user_id: str, take_back,
                                put_back=None) -> JSONResponse | None:
    """The refusal a write route must answer with, or None when all is well.

    Call right after storing something for *user_id*. *take_back* removes the
    one thing just stored. It also runs when the account is gone, because the
    sweep may have missed the new thing. An account that cannot be looked up is
    no reason to remove what the person already has: *put_back*, for a route
    that can overwrite something older, brings the older one back instead.
    """
    try:
        if not await dropped_with_account(app_state, user_id):
            return None
    except Exception:  # noqa: BLE001
        logger.warning("could not look up the account after storing", exc_info=True)
        await (put_back or take_back)()
        return JSONResponse({"error": "could not check the account, try again"}, status_code=503)
    try:
        await take_back()
    except Exception:  # noqa: BLE001
        logger.warning("could not take back what a removed account just stored", exc_info=True)
    return JSONResponse({"error": "this account no longer exists"}, status_code=401)


async def alert_stored(app_state, store, user_id: str, endpoint: str,
                       p256dh: str, auth: str) -> JSONResponse | None:
    """Store a browser alert subscription; the refusal to answer with, or None.

    Subscribing again overwrites the keys of the same browser, so the older
    keys are read first and come back when the account cannot be looked up.
    """
    rows = await store.list_all_for_user(user_id)
    old = next((r for r in rows if r["endpoint"] == endpoint), None)
    await store.upsert(user_id=user_id, endpoint=endpoint, p256dh=p256dh, auth=auth)

    async def take_back():
        await store.delete_for_user(user_id, endpoint)

    async def put_back():
        await store.upsert(user_id=user_id, endpoint=endpoint, p256dh=old["p256dh"], auth=old["auth"])

    return await refused_after_storing(app_state, user_id, take_back, put_back if old else None)


async def pairing_accepted(app_state, requests, request_id: str, device: dict,
                           owner_id: str, decided_by: str) -> bool:
    """Accept a pairing whose *device* was just stored, or leave no key behind.

    False when the account is gone or unknown (the pairing is then denied) or
    when the request was already decided. The new device goes in both cases,
    and also when the write fails.
    """
    gone = await dropped_or_unknown(app_state, owner_id)
    updated = None
    try:
        updated = await requests.set_decision(
            request_id, "denied" if gone else "accepted",
            device_id=None if gone else device["device_id"], decided_by=decided_by,
        )
    finally:
        if updated is None or gone:
            await app_state.device_store.revoke(device["device_id"])
    return updated is not None and not gone


async def remove_account_devices(app_state, user_id: str) -> None:
    """Leave nothing behind that can still deliver something to *user_id*.

    The account's devices (blocked ones included), the casts it started or
    that run on those devices, its screensaver keys, computer links, opt-ins
    and screensaver rows, and its browser alert subscriptions go. Each part is
    guarded on its own: a failure in one does not stop the others, and none
    changes the answer of the route.
    """
    if not user_id:
        return

    device_ids: list[str] = []
    store = getattr(app_state, "device_store", None)
    if store is None:
        logger.warning("no device store, cannot clean up devices of a removed account")
    else:
        try:  # only for the casts below: the devices go also when this fails
            device_ids = [d["device_id"] for d in await store.list_for_user(user_id)]
        except Exception:  # noqa: BLE001
            logger.warning("could not list devices of a removed account", exc_info=True)
        try:
            removed = await store.remove_user(user_id)
            logger.info("removed %d device row(s) of removed account", removed)
        except Exception:  # noqa: BLE001
            logger.warning("could not clean up devices of a removed account", exc_info=True)

    casts = getattr(app_state, "cast_tokens", None)
    if casts is not None:
        try:
            casts.revoke_for_user(user_id)
            for device_id in device_ids:
                casts.revoke_for_device(device_id)
        except Exception:  # noqa: BLE001
            logger.warning("could not end the casts of a removed account", exc_info=True)

    keys = getattr(app_state, "saver_tokens", None)
    if keys is not None:
        try:
            keys.revoke_for_user(user_id)
        except Exception:  # noqa: BLE001
            logger.warning("could not end the screensaver keys of a removed account", exc_info=True)

    sso = getattr(app_state, "sso", None)
    if sso is not None and getattr(sso, "_db", None) is not None:
        try:
            await sso.forget_saver_user(user_id=user_id)
        except Exception:  # noqa: BLE001
            logger.warning("could not remove the computer links of a removed account", exc_info=True)

    push_store = getattr(app_state, "notif_push_store", None)
    if push_store is None:
        logger.warning("no push store, cannot clean up alerts of a removed account")
    else:
        try:
            rows = await push_store.list_all_for_user(user_id)
        except Exception:  # noqa: BLE001
            logger.warning("could not list alerts of a removed account", exc_info=True)
            return
        for row in rows:
            try:
                await push_store.delete_for_user(user_id, row["endpoint"])
            except Exception:  # noqa: BLE001
                logger.warning(
                    "could not remove a browser alert of a removed account",
                    exc_info=True,
                )
