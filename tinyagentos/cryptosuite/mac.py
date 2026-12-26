"""Pairing MACs (the server relays them and cannot check them; clients must).

    key_mac     = HMAC-SHA256(s, "taos/mac/v2" 00 "join.keymac"  00 TCJ2{account_id, device_id, device_kind, install_id, ksid, v:2})
    confirm_mac = HMAC-SHA256(s, "taos/mac/v2" 00 "join.confirm" 00 TCJ2{account_id, by_ksid, endorse_hash, gen, head, v:2})

`s` is the 60-bit pairing secret as an integer, keyed as its 8-byte
big-endian form (the same rule as the existing pairing-secret vector).
The 10-minute life and the attempt count are enforced by the devices, not
here: these are pure functions.
"""
from __future__ import annotations

import hmac as _hmac

from cryptography.hazmat.primitives import hashes, hmac

from .errors import refuse
from .registry import FORMAT_V, MAC_PREFIX
from .tcj2 import b64u_encode, tcj2_encode


def _key(s: int) -> bytes:
    if type(s) is not int or not 0 <= s < (1 << 60):
        raise refuse("bad_secret", "the pairing secret is a 60-bit integer")
    return s.to_bytes(8, "big")


def _mac(s: int, purpose: bytes, fields: dict) -> str:
    for k, v in fields.items():
        if not (type(v) is int if k == "gen" else isinstance(v, str) and v):
            raise refuse("shape", f"MAC field {k!r} has the wrong type")
    h = hmac.HMAC(_key(s), hashes.SHA256())
    h.update(MAC_PREFIX + b"\x00" + purpose + b"\x00" + tcj2_encode(dict(fields, v=FORMAT_V)))
    return b64u_encode(h.finalize())


def key_mac(s: int, account_id: str, device_id: str, device_kind: str, install_id: str, ksid: str) -> str:
    return _mac(s, b"join.keymac", {"account_id": account_id, "device_id": device_id,
                                    "device_kind": device_kind, "install_id": install_id, "ksid": ksid})


def confirm_mac(s: int, account_id: str, by_ksid: str, endorse_hash: str, gen: int, head: str) -> str:
    return _mac(s, b"join.confirm", {"account_id": account_id, "by_ksid": by_ksid,
                                     "endorse_hash": endorse_hash, "gen": gen, "head": head})


def mac_equal(a: str, b: str) -> bool:
    """Constant-time comparison of two MAC strings. Anything that is not an
    ASCII string compares unequal."""
    if not (isinstance(a, str) and isinstance(b, str) and a.isascii() and b.isascii()):
        return False
    return _hmac.compare_digest(a.encode("ascii"), b.encode("ascii"))
