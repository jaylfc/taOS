"""Where the controller is now.

``controller_address`` is the one place the collector learns it, so that
discovery by installation can replace it. The credential belongs to the
installation, not to an address: a changed address needs no new one.
"""
from __future__ import annotations

import ipaddress
import logging
import stat
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

logger = logging.getLogger(__name__)


def _loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def check_url(url: str, allow_http: bool) -> str:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise SystemExit("the controller address must be an http or https address")
    if parts.scheme == "http" and not allow_http and not _loopback(parts.hostname):
        raise SystemExit("plain http would send the credential in the clear; "
                         "use https, or pass --allow-http on a network you trust")
    return url.rstrip("/")


def _read(path: Path, allow_http: bool) -> str:
    try:
        # Whoever can write this file chooses where the credential is sent.
        if stat.S_IMODE(path.stat().st_mode) & 0o022:
            raise SystemExit("the controller address file is writable by others; chmod 600 it")
        text = path.read_text().strip()
    except OSError as exc:
        raise SystemExit(f"cannot read the controller address file: {exc.strerror}") from None
    return check_url(text, allow_http)


def controller_address(url: str | None, path: Path | None, allow_http: bool) -> Callable[[], str]:
    """A function giving the present address: a fixed ``url``, or ``path``
    read on every call. A file that goes bad keeps the last good address."""
    if path is None:
        fixed = check_url(url or "", allow_http)
        return lambda: fixed
    last = _read(path, allow_http)

    def current() -> str:
        nonlocal last
        try:
            last = _read(path, allow_http)
        except SystemExit as exc:
            logger.warning("%s; still using the last address", exc)
        return last

    return current
