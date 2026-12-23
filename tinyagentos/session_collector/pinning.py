"""Knowing the controller by its certificate rather than by its address.

The check is part of the TLS handshake of every connection made with the
context, so nothing is written to a server that does not show the certificate.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import re
import ssl
from urllib.parse import urlsplit

import httpx

MISMATCH = "the server does not show the pinned certificate"


def parse_fingerprint(text: str) -> str:
    """SHA-256 of the certificate, with or without colons, as 64 hex digits."""
    plain = text.strip().lower().replace(":", "")
    if not re.fullmatch(r"[0-9a-f]{64}", plain):
        raise SystemExit("the certificate fingerprint is not a SHA-256 value")
    return plain


def pinned_context(fingerprint: str) -> ssl.SSLContext:
    """A client context that accepts that one certificate and no other. No
    authority or host name is consulted: the certificate is the identity."""
    pin = parse_fingerprint(fingerprint)

    def check(connection) -> None:
        der = connection.getpeercert(binary_form=True)
        if der is None or not hmac.compare_digest(hashlib.sha256(der).hexdigest(), pin):
            raise ssl.SSLCertVerificationError(MISMATCH)

    class PinnedObject(ssl.SSLObject):  # what asyncio and httpx use
        def do_handshake(self):
            super().do_handshake()
            check(self)

    class PinnedSocket(ssl.SSLSocket):  # so that no other path skips the check
        def do_handshake(self, *args):
            super().do_handshake(*args)
            check(self)

    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE  # replaced by the check above
    context.sslobject_class = PinnedObject
    context.sslsocket_class = PinnedSocket
    return context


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
