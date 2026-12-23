"""Where the controller is now.

``controller_address`` is the one place the collector learns it, so that
discovery by installation can replace it. The credential belongs to the
installation, not to an address: which server may have it is decided by the
pinned certificate (``pinning``), not here.
"""
from __future__ import annotations

import ipaddress
import logging
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import httpx

from tinyagentos.session_collector.private_file import read_private

logger = logging.getLogger(__name__)


def _loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def check_url(url: str, allow_http: bool, *, pinned: bool = False,
              tls_port: int | None = None) -> str:
    """``url`` as a base address, or ``SystemExit`` with one plain line. An
    https address without a port gets ``tls_port``."""
    if url.split() != [url] or not url.isprintable():
        raise SystemExit("the controller address must be one address on one line")
    try:
        parts = urlsplit(url)
        parts.port  # raises when out of range
        (parts.hostname or "").encode("idna")  # raises on an empty or over-long label
        httpx.URL(url)
    except (ValueError, httpx.InvalidURL):
        raise SystemExit("the controller address is not a valid address") from None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise SystemExit("the controller address must be an http or https address")
    if "@" in parts.netloc or parts.query or parts.fragment:
        raise SystemExit("the controller address may not hold a user name, query or fragment")
    if parts.scheme == "http":
        if pinned:
            raise SystemExit("a pinned certificate can only be checked over https")
        if not (allow_http and _loopback(parts.hostname)):
            raise SystemExit("plain http is only for this machine, with --allow-http; use https")
    if tls_port and parts.scheme == "https" and parts.port is None:
        url = urlunsplit(parts._replace(netloc=f"{parts.netloc.rstrip(':')}:{tls_port}"))
    return url.rstrip("/")


def controller_address(url: str | None, path: Path | None, allow_http: bool, *,
                       pinned: bool = False,
                       tls_port: int | None | Callable[[], int | None] = None
                       ) -> Callable[[], str | None]:
    """A function giving the present address: a fixed ``url``, or ``path``
    read on every call. A file that goes bad keeps the last good address; None
    until there has been one. Each new trouble is logged once. ``tls_port`` may
    be a function, for a port that changes with the credential file."""
    port = tls_port if callable(tls_port) else lambda: tls_port
    if path is None:
        check_url(url or "", allow_http, pinned=pinned, tls_port=port())
        return lambda: check_url(url or "", allow_http, pinned=pinned, tls_port=port())
    last: str | None = None  # as written, so a new port applies to it too
    trouble: str | None = None

    def current() -> str | None:
        nonlocal last, trouble
        try:
            try:
                text = read_private(path, forbidden=0o022)
            except SystemExit as exc:
                raise SystemExit(f"the controller address file {exc}") from None
            check_url(text, allow_http, pinned=pinned, tls_port=port())
            last = text
            trouble = None
        except SystemExit as exc:
            if str(exc) != trouble:
                trouble = str(exc)
                logger.warning("%s; %s", trouble, "still using the last address" if last
                               else "waiting for a usable one")
        return check_url(last, allow_http, pinned=pinned, tls_port=port()) if last else None

    current()  # read now, so that a later bad edit has an address to fall back on
    return current
