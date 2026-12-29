"""Background reminder sweep for To do items.

Polls TodoStore for open items in active lists whose ``remind_at`` has passed
and that have not yet been reminded. Each due item is atomically claimed via
``TodoStore.claim_reminder`` before posting a single notification to the list's
owner through ``NotificationStore.add``.
"""

from __future__ import annotations

import asyncio
import logging
import time

logger = logging.getLogger(__name__)

TICK_INTERVAL = 30  # seconds between reminder sweeps


async def run_due_reminders_once(app_state, now: float | None = None) -> int:
    """Sweep due To do reminders once and notify each list's owner.

    Returns the number of reminder notifications dispatched. Failure-isolated
    per item so one bad row cannot block other reminders.
    """
    todo_store = getattr(app_state, "todo_store", None)
    notifications = getattr(app_state, "notifications", None)
    if todo_store is None or notifications is None:
        return 0

    ts = time.time() if now is None else float(now)
    due_items = await todo_store.list_due_reminders(ts)
    sent = 0
    for item in due_items:
        claimed = False
        try:
            claimed = await todo_store.claim_reminder(
                item["id"], item["remind_at"], ts
            )
            if not claimed:
                continue
            if not await todo_store.is_reminder_still_eligible(
                item["id"], item["remind_at"]
            ):
                await todo_store.unclaim_reminder(item["id"], ts)
                continue
            text = item.get("text", "")
            list_title = item.get("list_title") or ""
            title = f"Reminder: {text[:120]}" if text else "To do reminder"
            message = f"{text} ({list_title})" if list_title else text
            # The dedupe key carries the reminder generation: retries of the
            # same schedule stay idempotent (same gen), while clearing a
            # reminder and setting the same time again advances the gen and
            # delivers a new notification instead of hitting the stale
            # os_client_id idempotency row.
            dedupe_id = (
                f"todo-reminder:{item['id']}:{item['remind_at']}"
                f":{item.get('remind_gen', 0)}"
            )
            await notifications.add(
                title=title,
                message=message,
                level="info",
                source="todo",
                user_id=item["owner_user_id"],
                os_client_id=dedupe_id,
                data={
                    "kind": "todo_reminder",
                    "list_id": item["list_id"],
                    "item_id": item["id"],
                    "remind_at": item["remind_at"],
                    "due_at": item.get("due_at"),
                },
            )
            await todo_store.mark_reminded(item["id"], item["remind_gen"], ts)
            sent += 1
        except asyncio.CancelledError:
            # Leave claimed_at recoverable (5-min lease) and propagate cancellation.
            raise
        except Exception:
            if claimed:
                try:
                    await todo_store.unclaim_reminder(item["id"], ts)
                except Exception:
                    logger.exception(
                        "todo reminder tick: failed to release claim for item %s",
                        item.get("id"),
                    )
            logger.exception(
                "todo reminder tick: failed for item %s", item.get("id")
            )
    return sent


async def todo_reminder_tick_loop(app_state) -> None:
    """Sweep due To do reminders every TICK_INTERVAL seconds."""
    while True:
        try:
            await run_due_reminders_once(app_state)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("todo reminder tick: sweep crashed")
        await asyncio.sleep(TICK_INTERVAL)
