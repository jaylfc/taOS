import logging
import os

_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}

# These write what must not stand in a log: full addresses (they can carry a key), the headers of a connection
# (sign-in included) and the values of every database statement. Quiet at every level, DEBUG included.
_QUIET_LOGGERS = ("httpx", "httpcore", "hpack", "urllib3", "websockets", "aiosqlite")


def configure_logging() -> None:
    """Record taOS's own lines with time, level and name. ``TAOS_LOG_LEVEL`` sets how much; INFO by default."""
    root = logging.getLogger()
    asked = os.environ.get("TAOS_LOG_LEVEL", "").strip()
    known = asked.upper() in _LEVELS
    level = getattr(logging, asked.upper()) if known else logging.INFO

    for name in _QUIET_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)

    if not root.handlers:
        logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    else:
        root.setLevel(level)

    if asked and not known:
        root.warning("Unknown TAOS_LOG_LEVEL %r; using INFO", asked)
