"""Key entries, key sets and their ids.

    key entry : {"alg":..,"custody":..,"kid":"k1_..","pub":"<b64url>","use":..}
    key set   : {"keys":[ ...entries sorted by (use, alg)... ],"v":2}

`ksid` names the whole set: "ks1_" + base32(SHA-256("taos/ksid/v1" 00
TCJ2(set))). It is what is endorsed, pinned, shown and revoked, so dropping
or relabelling any member (alg, custody, key) changes it.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass

from .algs import b32, kid_for, load_pub, spec
from .errors import refuse
from .registry import (
    CLASSICAL_SIG_ALGS,
    CUSTODIES,
    FORMAT_V,
    KSID_PREFIX,
    MAX_KEYS,
    MAX_KEYSET_BYTES,
    MIN_FORMAT_V,
    version_ok,
)
from .tcj2 import b64u_decode, b64u_encode, tcj2_decode, tcj2_encode

_ENTRY_FIELDS = frozenset({"alg", "custody", "kid", "pub", "use"})


def key_entry(alg: str, custody: str, raw_pub: bytes) -> dict:
    """Build a checked key entry from a raw public key."""
    s = spec(alg)
    if not isinstance(custody, str) or custody not in CUSTODIES:
        raise refuse("keyset_invalid", f"unknown custody {custody!r}")
    load_pub(alg, raw_pub)
    return {"alg": alg, "custody": custody, "kid": kid_for(alg, raw_pub),
            "pub": b64u_encode(raw_pub), "use": s.use}


def ksid_for(keyset_bytes: bytes) -> str:
    return "ks1_" + b32(hashlib.sha256(KSID_PREFIX + b"\x00" + keyset_bytes).digest())


@dataclass(frozen=True)
class KeySet:
    obj: dict
    bytes: bytes
    ksid: str
    raw: dict  # alg -> raw public key bytes

    @property
    def signing_kids(self) -> list:
        return sorted(e["kid"] for e in self.obj["keys"] if e["use"] == "sig")

    @property
    def algs(self) -> frozenset:
        return frozenset(e["alg"] for e in self.obj["keys"])

    def entry(self, alg: str) -> dict | None:
        for e in self.obj["keys"]:
            if e["alg"] == alg:
                return e
        return None

    @classmethod
    def parse(cls, obj) -> "KeySet":
        """Check a key set completely. Unknown alg refuses; it is never skipped."""
        if not isinstance(obj, dict) or set(obj) != {"keys", "v"}:
            raise refuse("keyset_invalid", "a key set has exactly the fields keys and v")
        if not version_ok(obj["v"]):
            raise refuse("version_refused", f"key set version {obj['v']!r} is outside {MIN_FORMAT_V}..{FORMAT_V}")
        keys = obj["keys"]
        if not isinstance(keys, list) or not keys:
            raise refuse("keyset_invalid", "keys is a non-empty list")
        if len(keys) > MAX_KEYS:
            raise refuse("too_large", f"more than {MAX_KEYS} keys")
        raw = {}
        for e in keys:
            if not isinstance(e, dict) or set(e) != _ENTRY_FIELDS:
                raise refuse("keyset_invalid", "a key entry has exactly alg, custody, kid, pub, use")
            s = spec(e["alg"])
            if e["use"] != s.use:
                raise refuse("keyset_invalid", f"{e['alg']} has use {s.use}")
            if not isinstance(e["custody"], str) or e["custody"] not in CUSTODIES:
                raise refuse("keyset_invalid", f"unknown custody {e['custody']!r}")
            pub = b64u_decode(e["pub"])
            load_pub(e["alg"], pub)
            if kid_for(e["alg"], pub) != e["kid"]:
                raise refuse("kid_mismatch", "kid does not match alg and key")
            raw[e["alg"]] = pub
        order = [(e["use"], e["alg"]) for e in keys]
        if order != sorted(order) or len(set(e["alg"] for e in keys)) != len(keys):
            raise refuse("keyset_invalid", "entries sorted by (use, alg), one per alg")
        classical = [e for e in keys if e["alg"] in CLASSICAL_SIG_ALGS]
        if len(classical) != 1:
            raise refuse("keyset_invalid", "exactly one classical signing key per set")
        data = tcj2_encode(obj)
        if len(data) > MAX_KEYSET_BYTES:
            raise refuse("too_large", f"key set over {MAX_KEYSET_BYTES} bytes")
        # keep a private copy so a caller mutating its dict cannot change us
        return cls(obj=tcj2_decode(data), bytes=data, ksid=ksid_for(data), raw=raw)
