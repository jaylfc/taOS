"""The signing frame: the only way a listed key signs anything.

    to_sign = "taos/sig/v2" 00 kind 00 payload

Every key of the signer's set signs the same `to_sign`. There is no raw sign
API. The exact signed bytes travel and are stored:

    envelope = {"signed": "<b64url of TCJ2 bytes>", "sigs": [{alg, kid, sig}, ...]}

Verifier order: (1) size limits; (2) strict-parse; (3) re-encode to byte
equality; (4) the signer's key set (from the caller's pinned log, or the
embedded set for device.possess); (5) every signature over the frame of the
RECEIVED bytes; (6) field and policy checks. Nothing parsed is acted on
until step 5 passes.
"""
from __future__ import annotations

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, mldsa
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

from .algs import spec as alg_spec
from .algs import verify_raw
from .errors import refuse
from .keyset import KeySet, key_entry
from .policy import check_device_policy, check_rotation, check_signer_rights, is_roster_kind
from .registry import (
    FORMAT_V,
    KINDS,
    MAX_BINARY_PAYLOAD,
    MAX_SIGS,
    MAX_STATEMENT_BYTES,
    SIG_PREFIX,
    version_ok,
)
from .statements import check_statement, signer_field
from .tcj2 import b64u_decode, b64u_encode, tcj2_decode, tcj2_encode

_SIG_FIELDS = frozenset({"alg", "kid", "sig"})


def _kind_spec(kind: str):
    spec = KINDS.get(kind) if isinstance(kind, str) else None
    if spec is None:
        raise refuse("unknown_kind", f"unknown signature kind {kind!r}")
    return spec


def frame_bytes(kind: str, payload: bytes) -> bytes:
    _kind_spec(kind)
    return SIG_PREFIX + b"\x00" + kind.encode("ascii") + b"\x00" + bytes(payload)


def _alg_of(priv) -> str:
    if isinstance(priv, ed25519.Ed25519PrivateKey):
        return "ed25519"
    if isinstance(priv, ec.EllipticCurvePrivateKey) and isinstance(priv.curve, ec.SECP256R1):
        return "ecdsa-p256-sha256"
    if isinstance(priv, mldsa.MLDSA65PrivateKey):
        return "ml-dsa-65"
    raise refuse("unknown_alg", f"unsupported private key {type(priv).__name__}")


def _raw_pub(alg: str, priv) -> bytes:
    from cryptography.hazmat.primitives import serialization as ser

    if alg == "ecdsa-p256-sha256":
        return priv.public_key().public_bytes(ser.Encoding.X962, ser.PublicFormat.UncompressedPoint)
    return priv.public_key().public_bytes_raw()


def _sign_one(alg: str, priv, to_sign: bytes) -> bytes:
    if alg == "ecdsa-p256-sha256":
        der = priv.sign(to_sign, ec.ECDSA(hashes.SHA256(), deterministic_signing=True))
        r, s = decode_dss_signature(der)
        return r.to_bytes(32, "big") + s.to_bytes(32, "big")
    return priv.sign(to_sign)  # Ed25519 pure; ML-DSA-65 pure, empty context


class Signer:
    """A device's signing keys plus its public key set. Signs only through
    `sign_framed`, and only kinds the compiled table lets it sign."""

    def __init__(self, device_kind: str, keys, kem_pub=None) -> None:
        entries, self._privs = [], {}
        for custody, priv in keys:
            alg = _alg_of(priv)
            if alg in self._privs:
                raise refuse("keyset_invalid", f"two {alg} keys")
            entry = key_entry(alg, custody, _raw_pub(alg, priv))
            self._privs[entry["kid"]] = (alg, priv)
            entries.append(entry)
        if kem_pub is not None:
            entries.append(key_entry("xwing-d06", kem_pub[0], kem_pub[1]))
        entries.sort(key=lambda e: (e["use"], e["alg"]))
        self.key_set = KeySet.parse({"keys": entries, "v": FORMAT_V})
        self.device_kind = device_kind
        check_device_policy(self.key_set, device_kind, roster=is_roster_kind(device_kind))

    @property
    def ksid(self) -> str:
        return self.key_set.ksid

    def _sigs(self, kind: str, payload: bytes) -> list:
        to_sign = frame_bytes(kind, payload)
        return [{"alg": self._privs[kid][0], "kid": kid,
                 "sig": b64u_encode(_sign_one(*self._privs[kid], to_sign))}
                for kid in self.key_set.signing_kids]

    def sign_framed(self, kind: str, payload):
        """Sign a TCJ2 object (returns an envelope) or, for a binary kind,
        bytes (returns the signature list)."""
        spec = _kind_spec(kind)
        check_signer_rights(kind, self.key_set, self.device_kind)
        if spec.payload == "binary":
            if not isinstance(payload, (bytes, bytearray)) or len(payload) > MAX_BINARY_PAYLOAD:
                raise refuse("bad_payload", f"{kind} signs bytes up to {MAX_BINARY_PAYLOAD}")
            return self._sigs(kind, bytes(payload))
        if not isinstance(payload, dict):
            raise refuse("bad_payload", f"{kind} signs a TCJ2 object")
        obj = dict(payload)
        obj.setdefault(signer_field(kind), self.ksid)
        obj.setdefault("sig_kids", self.key_set.signing_kids)
        _check_fields(kind, obj, self.key_set)
        data = tcj2_encode(obj)
        if len(data) > MAX_STATEMENT_BYTES:
            raise refuse("too_large", f"statement over {MAX_STATEMENT_BYTES} bytes")
        return {"signed": b64u_encode(data), "sigs": self._sigs(kind, data)}


def _check_fields(kind: str, obj: dict, ks: KeySet) -> None:
    if not version_ok(obj.get("v")):
        raise refuse("version_refused", "signed object version outside the compiled range")
    if obj.get("kind") != kind:
        raise refuse("kind_mismatch", "the object's kind differs from the frame's")
    if obj.get(signer_field(kind)) != ks.ksid:
        raise refuse("ksid_mismatch", "the object does not name the signer's key set")
    if obj.get("sig_kids") != ks.signing_kids:
        raise refuse("sig_set_mismatch", "sig_kids must be every signing key of the set")
    check_statement(obj)


def _verify_sigs(kind: str, payload: bytes, sigs, ks: KeySet) -> None:
    if not isinstance(sigs, list):
        raise refuse("sig_set_mismatch", "sigs is a list")
    if len(sigs) > MAX_SIGS:
        raise refuse("too_large", f"more than {MAX_SIGS} signatures")
    for s in sigs:
        if not isinstance(s, dict) or set(s) != _SIG_FIELDS:
            raise refuse("sig_set_mismatch", "a signature has exactly alg, kid, sig")
        alg_spec(s["alg"])  # unknown alg refuses, never skipped
    if [s["kid"] for s in sigs] != ks.signing_kids:
        raise refuse("sig_set_mismatch", "signatures must be ALL signing keys of the set, sorted")
    to_sign = frame_bytes(kind, payload)
    for s in sigs:
        entry = next(e for e in ks.obj["keys"] if e["kid"] == s["kid"])
        if entry["alg"] != s["alg"]:
            raise refuse("sig_set_mismatch", "signature alg differs from its key")
        verify_raw(entry["alg"], ks.raw[entry["alg"]], b64u_decode(s["sig"]), to_sign)


def _open_envelope(env):
    if not isinstance(env, dict) or set(env) != {"signed", "sigs"}:
        raise refuse("bad_envelope", "an envelope has exactly signed and sigs")
    if not isinstance(env["sigs"], list) or len(env["sigs"]) > MAX_SIGS:
        raise refuse("too_large", f"more than {MAX_SIGS} signatures")
    if not isinstance(env["signed"], str) or len(env["signed"]) > (MAX_STATEMENT_BYTES * 4) // 3 + 4:
        raise refuse("too_large", f"statement over {MAX_STATEMENT_BYTES} bytes")
    raw = b64u_decode(env["signed"])
    return raw, tcj2_decode(raw, max_len=MAX_STATEMENT_BYTES)


def verify_framed(kind: str, envelope, signer_set: KeySet, signer_device_kind: str) -> dict:
    """Verify an envelope of `kind` from a signer whose key set the caller
    already pins. Returns the signed object."""
    spec = _kind_spec(kind)
    if spec.payload != "tcj2":
        raise refuse("bad_payload", f"{kind} is a binary kind")
    raw, obj = _open_envelope(envelope)
    _verify_sigs(kind, raw, envelope["sigs"], signer_set)
    _check_fields(kind, obj, signer_set)
    check_signer_rights(kind, signer_set, signer_device_kind)
    if kind == "device.rotate":
        new = KeySet.parse(obj["key_set"])
        check_device_policy(new, signer_device_kind, roster=True)
        check_rotation(signer_set, new)
    return obj


def verify_framed_binary(kind: str, payload: bytes, sigs, signer_set: KeySet, signer_device_kind: str) -> None:
    spec = _kind_spec(kind)
    if spec.payload != "binary":
        raise refuse("bad_payload", f"{kind} signs a TCJ2 object")
    if not isinstance(payload, (bytes, bytearray)) or len(payload) > MAX_BINARY_PAYLOAD:
        raise refuse("too_large", f"payload over {MAX_BINARY_PAYLOAD} bytes")
    _verify_sigs(kind, bytes(payload), sigs, signer_set)
    check_signer_rights(kind, signer_set, signer_device_kind)


def verify_possession(envelope) -> dict:
    """device.possess is self-contained: verified with its embedded key set.
    It proves possession only and gives no trust by itself."""
    raw, obj = _open_envelope(envelope)
    if obj.get("kind") != "device.possess" or not isinstance(obj.get("key_set"), dict):
        raise refuse("kind_mismatch", "not a device.possess statement")
    ks = KeySet.parse(obj["key_set"])
    _verify_sigs("device.possess", raw, envelope["sigs"], ks)
    _check_fields("device.possess", obj, ks)
    if obj["ksid"] != ks.ksid:
        raise refuse("ksid_mismatch", "possession names another key set")
    check_signer_rights("device.possess", ks, obj["device_kind"])
    return obj
