"""Errors raised by the cryptosuite. Every refusal carries a stable `code`
string so a client in another language can assert the same outcome."""
from __future__ import annotations


class CryptosuiteError(ValueError):
    """A refused input. `code` is stable; the message is for people."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code


class CryptosuiteUnavailable(RuntimeError):
    """The crypto library on this host cannot do what the suite requires.

    Raised at import time, so a host without the hybrid KEM never starts a
    sealing path that would have to fall back to a classical-only one."""


def refuse(code: str, message: str) -> CryptosuiteError:
    return CryptosuiteError(code, message)
