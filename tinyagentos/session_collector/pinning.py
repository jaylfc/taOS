"""The pinned certificate (``coding_start.pinned``), and a look whether a server
shows it."""
from __future__ import annotations

import asyncio
import ssl
from urllib.parse import urlsplit

import httpx

from tinyagentos.coding_start.pinned import MISMATCH, parse_fingerprint, pinned_context

__all__ = ["MISMATCH", "parse_fingerprint", "pinned_context", "shows_pin"]


async def shows_pin(url: str, context: ssl.SSLContext, *, timeout: float = 10.0) -> bool:
    """A handshake only, nothing sent: is the pinned certificate at ``url``?"""
    parts = urlsplit(url)
    try:
        # The name the requests resolve: httpx's IDNA rules, not the socket's.
        host = httpx.URL(url).raw_host.decode("ascii")
        _, writer = await asyncio.wait_for(
            asyncio.open_connection(host, parts.port or 443, ssl=context), timeout)
    except (OSError, TimeoutError, ValueError, httpx.InvalidURL):  # ValueError: no such host name can exist
        return False
    writer.close()
    return True
