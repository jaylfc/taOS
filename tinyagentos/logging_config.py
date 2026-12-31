import logging
import os

_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}

# These write the full address of every request, and an address can carry a key. At every level, DEBUG included.
_ADDRESS_LOGGERS = ("httpx", "httpcore", "hpack", "urllib3")


def configure_logging() -> None:
    """Record taOS's own lines with time, level and name. ``TAOS_LOG_LEVEL`` sets how much; INFO by default."""
    root = logging.getLogger()
    asked = os.environ.get("TAOS_LOG_LEVEL", "").strip()
    known = asked.upper() in _LEVELS
    level = getattr(logging, asked.upper()) if known else logging.INFO

    for name in _ADDRESS_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)

    if not root.handlers:
        logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    else:
        root.setLevel(level)

    if asked and not known:
        root.warning("Unknown TAOS_LOG_LEVEL %r; using INFO", asked)
