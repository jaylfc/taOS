"""Logging for passes of a background loop that may fail again and again.

Used by the cluster monitor loop: the first error of a kind is logged with
its traceback, the same error again as one line, and a pass that works
starts over, so an error that keeps coming back cannot fill the log.
"""

from __future__ import annotations

import logging
from types import TracebackType

logger = logging.getLogger(__name__)


class RepeatedErrorLog:
    """Wrap one pass of a loop: ``with errors: ...``.

    An ``Exception`` is logged and swallowed, so the loop goes on. Anything
    else (``asyncio.CancelledError`` above all) passes through. Two errors
    are the same kind when their type and the line that raised them match;
    the message may differ, for example when it holds a time.
    """

    def __init__(self, what: str) -> None:
        self._what = what
        self._seen: set[tuple[type[BaseException], str, int]] = set()

    def __enter__(self) -> None:
        return None

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> bool:
        if exc_type is None:
            self._seen.clear()
            return False
        if not issubclass(exc_type, Exception):
            return False
        while tb is not None and tb.tb_next is not None:
            tb = tb.tb_next
        kind = (
            exc_type,
            tb.tb_frame.f_code.co_filename if tb else "",
            tb.tb_lineno if tb else 0,
        )
        if kind in self._seen:
            logger.error("%s again: %s: %s", self._what, exc_type.__name__, exc)
        else:
            logger.error(self._what, exc_info=exc)
        self._seen.add(kind)
        return True
