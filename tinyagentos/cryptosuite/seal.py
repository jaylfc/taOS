"""The one sealing suite: HPKE with the X-Wing hybrid KEM (ML-KEM-768 plus
X25519), HKDF-SHA256 and AES-256-GCM, all from the `cryptography` library.

There is no classical-only path: the only suite is hybrid, a recipient key
must be the whole 1216-byte X-Wing key, and the halves are never used alone.
Binding goes through HPKE `info` = "taos/hpke/v1" 00 purpose 00 context, so
one KEM key can serve several purposes without a box for one opening as
another.
"""
from __future__ import annotations

import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import mlkem, x25519

from .algs import load_pub
from .errors import CryptosuiteUnavailable, refuse
from .registry import ALGS, HPKE_PREFIX, KIND_RE, MAX_SEAL_PLAINTEXT, SEAL_SUITES

_TAG = 16


def _suite():
    from cryptography.hazmat.primitives import hpke

    return hpke.Suite(hpke.KEM.MLKEM768_X25519, hpke.KDF.HKDF_SHA256, hpke.AEAD.AES_256_GCM)


def _check_suite(suite: str) -> None:
    if not isinstance(suite, str) or suite not in SEAL_SUITES:
        raise refuse("unknown_suite", f"unknown sealing suite {suite!r}")


class KemPrivateKey:
    """An X-Wing private key held as its 32-byte seed.

    Key generation follows the X-Wing draft: SHAKE256(seed, 96) gives the
    64-byte ML-KEM seed then the X25519 private key. The committed vectors
    check this against the draft's own keygen vectors."""

    def __init__(self, seed: bytes) -> None:
        if not isinstance(seed, (bytes, bytearray)) or len(seed) != 32:
            raise refuse("bad_length", "an X-Wing seed is 32 bytes")
        from cryptography.hazmat.primitives import hpke

        h = hashes.Hash(hashes.SHAKE256(96))
        h.update(bytes(seed))
        expanded = h.finalize()
        km = mlkem.MLKEM768PrivateKey.from_seed_bytes(expanded[:64])
        kx = x25519.X25519PrivateKey.from_private_bytes(expanded[64:])
        self._seed = bytes(seed)
        self._hpke_private = hpke.MLKEM768X25519PrivateKey(km, kx)
        self.public_raw = km.public_key().public_bytes_raw() + kx.public_key().public_bytes_raw()

    @classmethod
    def from_seed(cls, seed: bytes) -> "KemPrivateKey":
        return cls(seed)

    @classmethod
    def generate(cls) -> "KemPrivateKey":
        return cls(os.urandom(32))

    def private_seed(self) -> bytes:
        """The 32-byte seed, for the caller's own encrypted key store."""
        return self._seed

    def __repr__(self) -> str:
        return "KemPrivateKey(<secret>)"


def hpke_info(purpose: str, context: bytes) -> bytes:
    if not isinstance(purpose, str) or not KIND_RE.fullmatch(purpose):
        raise refuse("bad_purpose", "purpose matches [a-z0-9._-]{1,48}")
    if not isinstance(context, (bytes, bytearray)):
        raise refuse("bad_purpose", "context is bytes")
    return HPKE_PREFIX + b"\x00" + purpose.encode("ascii") + b"\x00" + bytes(context)


def seal(suite: str, recipient_pub: bytes, plaintext: bytes, purpose: str, context: bytes) -> bytes:
    """Seal to a 1216-byte X-Wing public key. Returns enc || ciphertext."""
    _check_suite(suite)
    info = hpke_info(purpose, context)
    pub = load_pub("xwing-d06", recipient_pub)
    if not isinstance(plaintext, (bytes, bytearray)) or len(plaintext) > MAX_SEAL_PLAINTEXT:
        raise refuse("too_large", f"plaintext over {MAX_SEAL_PLAINTEXT} bytes")
    try:
        return _suite().encrypt(plaintext, pub, info=info)
    except ValueError:
        raise refuse("bad_key", "the library refused the recipient key") from None


def open_sealed(suite: str, key: KemPrivateKey, sealed: bytes, purpose: str, context: bytes) -> bytes:
    _check_suite(suite)
    info = hpke_info(purpose, context)
    if not isinstance(key, KemPrivateKey):
        raise refuse("bad_key", "an X-Wing KemPrivateKey is required")
    if not isinstance(sealed, (bytes, bytearray)) or len(sealed) < ALGS["xwing-d06"].out_len + _TAG:
        raise refuse("open_failed", "sealed box too short")
    if len(sealed) > ALGS["xwing-d06"].out_len + _TAG + MAX_SEAL_PLAINTEXT:
        raise refuse("too_large", "sealed box over the compiled size limit")
    try:
        return _suite().decrypt(bytes(sealed), key._hpke_private, info=info)
    except (InvalidTag, ValueError):
        raise refuse("open_failed", "the box does not open with this key, purpose and context") from None


def require_hybrid_kem() -> None:
    """Fail unless the library can really seal and open with the hybrid KEM.

    An attribute check is not enough: the enum can exist on a backend that
    lacks ML-KEM. So this does a full round trip."""
    try:
        k = KemPrivateKey.generate()
        box = _suite().encrypt(b"probe", load_pub("xwing-d06", k.public_raw), info=b"taos/probe")
        if _suite().decrypt(box, k._hpke_private, info=b"taos/probe") != b"probe":
            raise RuntimeError("round trip mismatch")
    except Exception as exc:  # any failure means the suite cannot run here
        raise CryptosuiteUnavailable(
            "the hybrid KEM (X-Wing: ML-KEM-768 + X25519 through HPKE) is not available "
            f"from the installed cryptography library: {exc!r}"
        ) from exc
