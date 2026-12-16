"""Fixed test keys for the cryptosuite tests.

The private keys are built with the `cryptography` library directly so a test
can also forge envelopes the module itself would refuse to produce (wrong
kind in the frame, stripped signature list, non-canonical bytes). Nothing here
is a secret: every seed is a hash of a public label.
"""
from __future__ import annotations

import hashlib
import importlib

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, mldsa

P256_N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551


def cs():
    """Import the module under test lazily so an absent module fails each
    test by name instead of breaking collection."""
    return importlib.import_module("tinyagentos.cryptosuite")


def seed(label: str, n: int = 32) -> bytes:
    return hashlib.sha256(("taos/test/" + label).encode()).digest()[:n]


def ed_key(label="ed"):
    return ed25519.Ed25519PrivateKey.from_private_bytes(seed(label))


def mldsa_key(label="mldsa"):
    return mldsa.MLDSA65PrivateKey.from_seed_bytes(seed(label))


def p256_key(label="p256"):
    scalar = int.from_bytes(seed(label), "big") % (P256_N - 1) + 1
    return ec.derive_private_key(scalar, ec.SECP256R1())


def kem_key(label="kem"):
    return cs().KemPrivateKey.from_seed(seed(label))


def desktop_signer(label="d"):
    m = cs()
    kem = kem_key(label + "kem")
    return m.Signer(
        "desktop",
        [("os", ed_key(label + "ed")), ("os", mldsa_key(label + "ml"))],
        kem_pub=("os", kem.public_raw),
    )


def watch_signer(label="w"):
    m = cs()
    kem = kem_key(label + "kem")
    return m.Signer("watch", [("hw", p256_key(label + "p"))], kem_pub=("os", kem.public_raw))


def page_signer(label="pg"):
    return cs().Signer("web", [("page", p256_key(label + "p"))])


def raw_sig(alg: str, priv, msg: bytes) -> bytes:
    """Sign arbitrary bytes with the library: used only to forge test input."""
    if alg == "ed25519":
        return priv.sign(msg)
    if alg == "ml-dsa-65":
        return priv.sign(msg)
    if alg == "ecdsa-p256-sha256":
        from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

        r, s = decode_dss_signature(priv.sign(msg, ec.ECDSA(hashes.SHA256())))
        return r.to_bytes(32, "big") + s.to_bytes(32, "big")
    raise AssertionError(alg)


def forge_envelope(signed: bytes, frame_kind: str, signers) -> dict:
    """Envelope over arbitrary bytes. `signers` is a list of (alg, priv, kid)."""
    m = cs()
    to_sign = b"taos/sig/v2\x00" + frame_kind.encode() + b"\x00" + signed
    sigs = [
        {"alg": alg, "kid": kid, "sig": m.b64u_encode(raw_sig(alg, priv, to_sign))}
        for alg, priv, kid in sorted(signers, key=lambda t: t[2])
    ]
    return {"signed": m.b64u_encode(signed), "sigs": sigs}


def signing_privs(signer, label="d"):
    """(alg, priv, kid) for the keys desktop_signer(label) holds."""
    out = []
    for entry in signer.key_set.obj["keys"]:
        if entry["use"] != "sig":
            continue
        if entry["alg"] == "ed25519":
            out.append(("ed25519", ed_key(label + "ed"), entry["kid"]))
        elif entry["alg"] == "ml-dsa-65":
            out.append(("ml-dsa-65", mldsa_key(label + "ml"), entry["kid"]))
    return out


def base_obj(signer, kind: str, **extra) -> dict:
    obj = {
        "account_id": "acct0001",
        "by_did": "dev_a",
        "by_ksid": signer.ksid,
        "kind": kind,
        "sig_kids": signer.key_set.signing_kids,
        "ts": 1765000000,
        "v": 2,
    }
    obj.update(extra)
    return obj
