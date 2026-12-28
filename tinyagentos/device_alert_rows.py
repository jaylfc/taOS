"""The notification rows a paired device may show: the query behind
``GET /api/device/v1/alerts``, beside ``NotificationStore`` whose rows it reads."""
from __future__ import annotations

from tinyagentos.notifications import NotificationStore, _serialize_row


async def list_device_alerts(
    store: NotificationStore,
    user_id: str,
    kinds: tuple[str, ...],
    since: int,
    limit: int = 5,
) -> list[dict]:
    """Unread, unarchived rows of ``kinds`` for ``user_id`` (own and broadcast),
    no older than ``since``, newest first, at most ``limit``.

    Kinds this person does not get live (muted, style "none", Do Not
    Disturb) are dropped first, and read / archived state is filtered in
    SQL, so hidden rows never take a place under ``limit``.
    """
    allowed = [k for k in kinds if await store.live_delivery_allowed(user_id, k)]
    if not allowed:
        return []
    kind_placeholders = ",".join("?" * len(allowed))
    sql = (
        "SELECT n.id, n.timestamp, n.level, n.title, n.message, "
        "COALESCE(nus.read_at, n.read) as read, n.source, n.data, n.user_id "
        "FROM notifications n "
        "LEFT JOIN notification_user_state nus ON n.id = nus.notification_id AND nus.user_id = ? "
        "WHERE (n.user_id IS NULL OR n.user_id = ?) AND n.archived = 0 "
        "AND (n.user_id IS NOT NULL OR nus.archived_at IS NULL) "
        "AND COALESCE(nus.read_at, n.read) = 0 "
        f"AND n.source IN ({kind_placeholders}) AND n.timestamp >= ? "
        "ORDER BY n.timestamp DESC, n.id DESC LIMIT ?"
    )
    params = (user_id, user_id) + tuple(allowed) + (since, limit)
    async with store._db.execute(sql, params) as cursor:
        rows = await cursor.fetchall()
    return [_serialize_row(r) for r in rows]
