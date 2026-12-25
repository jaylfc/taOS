from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


async def remove_account_devices(app_state, user_id: str) -> None:
    """Leave nothing behind that can still deliver something to *user_id*.

    The account's devices (blocked ones included) and its browser alert
    subscriptions go. Each part is guarded on its own: a failure in one does
    not stop the other, and neither changes the answer of the route.
    """
    if not user_id:
        return

    store = getattr(app_state, "device_store", None)
    if store is None:
        logger.warning("no device store, cannot clean up devices of a removed account")
    else:
        try:
            removed = await store.remove_user(user_id)
            logger.info("removed %d device row(s) of removed account", removed)
        except Exception:  # noqa: BLE001
            logger.warning("could not clean up devices of a removed account", exc_info=True)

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
