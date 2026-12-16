"""Per-algorithm public key checks and signature verification.

Every primitive comes from the `cryptography` library. What this module adds
is input checking the library does not do the same way on every platform:
exact lengths, Ed25519 canonical encodings and small-order keys, P-256 raw
signature ranges. The pre-checks are byte and integer comparisons only; no
curve arithmetic is written here.

`verify_raw` checks UNFRAMED bytes and is internal: callers outside this
package use `verify_framed`, which applies the signing frame.
"""
from __future__ import annotations

import base64
import hashlib

from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, mldsa, mlkem, x25519
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

from .errors import refuse
from .registry import ALGS, KID_PREFIX

_P = 2**255 - 19
_P256_N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551

# y-coordinates of the eight small-order Edwards25519 points (either sign of
# x). Same set as libsodium's blocklist; recomputed and checked in the tests.
_ED_SMALL_ORDER_Y = frozenset({
    0,
    1,
    _P - 1,
    0x05FC536D880238B13933C6D305ACDFD5F098EFF289F4C345B027B2C28F95E826,
    0x7A03AC9277FDC74EC6CC392CFA53202A0F67100D760B3CBA4FD84D3D706A17C7,
})


def spec(alg: str):
    try:
        return ALGS[alg]
    except (KeyError, TypeError):
        raise refuse("unknown_alg", f"unknown algorithm {alg!r}") from None


def kid_for(alg: str, raw_pub: bytes) -> str:
    """k1_ + lower-case unpadded base32 of SHA-256(prefix 00 alg 00 pub).

    The algorithm is inside the hash, so a key cannot be relabelled."""
    digest = hashlib.sha256(KID_PREFIX + b"\x00" + alg.encode("ascii") + b"\x00" + raw_pub).digest()
    return "k1_" + b32(digest)


def b32(digest: bytes) -> str:
    return base64.b32encode(digest).decode("ascii").rstrip("=").lower()


def _ed_point_check(enc: bytes, what: str) -> None:
    y = int.from_bytes(enc, "little") & ((1 << 255) - 1)
    if y >= _P:
        raise refuse("noncanonical", f"Ed25519 {what} is not a canonical encoding")
    if what == "public key" and y in _ED_SMALL_ORDER_Y:
        raise refuse("small_order", "Ed25519 public key has small order")
    # x = 0 with the sign bit set is a non-canonical encoding (y = 1 or p - 1)
    if enc[31] & 0x80 and y in (1, _P - 1):
        raise refuse("noncanonical", f"Ed25519 {what} is not a canonical encoding")


def load_pub(alg: str, raw: bytes):
    """Check a raw public key for `alg` and return the library key object."""
    s = spec(alg)
    if not isinstance(raw, (bytes, bytearray)) or len(raw) != s.pub_len:
        raise refuse("bad_length", f"{alg} public key is {s.pub_len} bytes")
    raw = bytes(raw)
    try:
        if alg == "ed25519":
            _ed_point_check(raw, "public key")
            return ed25519.Ed25519PublicKey.from_public_bytes(raw)
        if alg == "ecdsa-p256-sha256":
            if raw[0] != 0x04:
                raise refuse("bad_key", "P-256 key must be SEC1 uncompressed (04 X Y)")
            return ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), raw)
        if alg == "ml-dsa-65":
            return mldsa.MLDSA65PublicKey.from_public_bytes(raw)
        if alg == "xwing-d06":
            from cryptography.hazmat.primitives import hpke

            # ML-KEM key validity (coefficients < q) is checked by the library.
            return hpke.MLKEM768X25519PublicKey(
                mlkem.MLKEM768PublicKey.from_public_bytes(raw[:1184]),
                x25519.X25519PublicKey.from_public_bytes(raw[1184:]),
            )
    except (ValueError, UnsupportedAlgorithm) as exc:
        if hasattr(exc, "code"):
            raise
        raise refuse("bad_key", f"{alg} public key refused by the library") from None
    raise refuse("unknown_alg", f"no loader for {alg!r}")


def verify_raw(alg: str, raw_pub: bytes, sig: bytes, msg: bytes) -> None:
    """Verify `sig` over `msg` exactly. Raises on any failure."""
    s = spec(alg)
    if s.use != "sig":
        raise refuse("unknown_alg", f"{alg} is not a signature algorithm")
    key = load_pub(alg, raw_pub)
    if not isinstance(sig, (bytes, bytearray)) or len(sig) != s.out_len:
        raise refuse("bad_length", f"{alg} signature is {s.out_len} bytes")
    sig = bytes(sig)
    try:
        if alg == "ed25519":
            _ed_point_check(sig[:32], "signature R")
            key.verify(sig, msg)  # the library refuses S >= L
        elif alg == "ecdsa-p256-sha256":
            r = int.from_bytes(sig[:32], "big")
            s_ = int.from_bytes(sig[32:], "big")
            if not (1 <= r < _P256_N and 1 <= s_ < _P256_N):
                raise refuse("bad_signature", "P-256 r or s out of range")
            # high-S is accepted: secure chips and WebCrypto do not normalise
            key.verify(encode_dss_signature(r, s_), msg, ec.ECDSA(hashes.SHA256()))
        elif alg == "ml-dsa-65":
            key.verify(sig, msg)  # FIPS 204 pure, empty context
    except (InvalidSignature, ValueError) as exc:
        if hasattr(exc, "code"):
            raise
        raise refuse("bad_signature", f"{alg} signature does not verify") from None
