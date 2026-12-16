"""Generate tests/vectors/cryptosuite/vectors.json and SHA256SUMS.

    python tests/vectors/cryptosuite/gen_cryptosuite_vectors.py          # write
    python tests/vectors/cryptosuite/gen_cryptosuite_vectors.py --check  # compare only

Every private key comes from a fixed public label, so all Ed25519 and P-256
(RFC 6979 deterministic) bytes regenerate exactly. ML-DSA signatures and the
sealed box are randomised by the library: they are verify-only / open-only
vectors and `mask()` hides them when comparing a fresh build with the file.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))

from cryptography.hazmat.primitives import serialization as ser  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, mldsa  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature  # noqa: E402
from cryptography.hazmat.primitives import hashes  # noqa: E402

import tinyagentos.cryptosuite as cs  # noqa: E402

N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
P = 2**255 - 19
L = 2**252 + 27742317777372353535851937790883648493
SECRET = 5124095576030430  # existing pairing-secret vector
ACCT = "acct0001"
TS = 1765000000


def seed(label: str) -> bytes:
    return hashlib.sha256(("taos/vector/" + label).encode()).digest()


def ed(label):
    return ed25519.Ed25519PrivateKey.from_private_bytes(seed(label))


def ml(label):
    return mldsa.MLDSA65PrivateKey.from_seed_bytes(seed(label))


def p256(label):
    return ec.derive_private_key(int.from_bytes(seed(label), "big") % (N - 1) + 1, ec.SECP256R1())


def kem(label):
    return cs.KemPrivateKey.from_seed(seed(label))


def p256_pub(k):
    return k.public_key().public_bytes(ser.Encoding.X962, ser.PublicFormat.UncompressedPoint)


def _signers():
    a = cs.Signer("desktop", [("os", ed("a.ed")), ("os", ml("a.ml"))], kem_pub=("os", kem("a.kem").public_raw))
    a2 = cs.Signer("desktop", [("os", ed("a2.ed")), ("os", ml("a2.ml"))], kem_pub=("os", kem("a2.kem").public_raw))
    b = cs.Signer("phone", [("hw", p256("b.p"))], kem_pub=("os", kem("b.kem").public_raw))
    c = cs.Signer("laptop", [("os", ed("c.ed")), ("os", ml("c.ml"))], kem_pub=("os", kem("c.kem").public_raw))
    w = cs.Signer("web", [("page", p256("w.p"))])
    lp = cs.Signer("phone", [("os", ed("lp.ed")), ("os", ml("lp.ml"))], kem_pub=("os", kem("lp.kem").public_raw))
    return {"A": a, "A2": a2, "B": b, "C": c, "W": w, "LP": lp}


def _alg_section():
    msg = cs.frame_bytes("payload.sign", b"taos vector")
    e, m, p, k = ed("alg.ed"), ml("alg.ml"), p256("alg.p"), kem("alg.kem")
    r, s = decode_dss_signature(p.sign(msg, ec.ECDSA(hashes.SHA256(), deterministic_signing=True)))
    rows = [
        {"alg": "ed25519", "seed_hex": seed("alg.ed").hex(), "pub": cs.b64u_encode(e.public_key().public_bytes_raw()),
         "msg_hex": msg.hex(), "sig": cs.b64u_encode(e.sign(msg)), "deterministic": True},
        {"alg": "ecdsa-p256-sha256", "scalar_hex": p.private_numbers().private_value.to_bytes(32, "big").hex(),
         "pub": cs.b64u_encode(p256_pub(p)), "msg_hex": msg.hex(),
         "sig": cs.b64u_encode(r.to_bytes(32, "big") + s.to_bytes(32, "big")), "deterministic": True},
        {"alg": "ml-dsa-65", "seed_hex": seed("alg.ml").hex(), "pub": cs.b64u_encode(m.public_key().public_bytes_raw()),
         "msg_hex": msg.hex(), "sig": cs.b64u_encode(m.sign(msg)), "deterministic": False},
        {"alg": "xwing-d06", "xwing_seed_hex": seed("alg.kem").hex(), "pub": cs.b64u_encode(k.public_raw)},
    ]
    for row in rows:
        row["kid"] = cs.kid_for(row["alg"], cs.b64u_decode(row["pub"]))
    return rows, (e, p, m, msg, r, s)


def _negatives(e, p, m, msg, r, s):
    epub = e.public_key().public_bytes_raw()
    esig = e.sign(msg)
    ppub = p256_pub(p)
    psig = r.to_bytes(32, "big") + s.to_bytes(32, "big")
    mpub = m.public_key().public_bytes_raw()
    ident = (1).to_bytes(32, "little")
    S = int.from_bytes(esig[32:], "little")
    neg = [
        ("ed25519 S >= L", "ed25519", epub, esig[:32] + (S + L).to_bytes(32, "little"), ["bad_signature"]),
        ("ed25519 small-order A (identity)", "ed25519", ident, ident + bytes(32), ["small_order"]),
        ("ed25519 small-order A (order 8)", "ed25519",
         bytes.fromhex("c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac037a"), ident + bytes(32), ["small_order"]),
        ("ed25519 non-canonical A (y = p + 1)", "ed25519", (P + 1).to_bytes(32, "little"), ident + bytes(32), ["noncanonical"]),
        ("ed25519 non-canonical R", "ed25519", epub, (P + 3).to_bytes(32, "little") + esig[32:], ["noncanonical"]),
        ("p256 compressed key", "ecdsa-p256-sha256",
         p.public_key().public_bytes(ser.Encoding.X962, ser.PublicFormat.CompressedPoint), psig, ["bad_length"]),
        ("p256 64-byte key", "ecdsa-p256-sha256", ppub[1:], psig, ["bad_length"]),
        ("p256 point off curve", "ecdsa-p256-sha256", b"\x04" + bytes(63) + b"\x01", psig, ["bad_key"]),
        ("p256 DER signature", "ecdsa-p256-sha256", ppub, p.sign(msg, ec.ECDSA(hashes.SHA256(), deterministic_signing=True)),
         ["bad_length", "bad_signature"]),
        ("p256 r = 0", "ecdsa-p256-sha256", ppub, bytes(32) + psig[32:], ["bad_signature"]),
        ("p256 s = n", "ecdsa-p256-sha256", ppub, psig[:32] + N.to_bytes(32, "big"), ["bad_signature"]),
        ("ml-dsa-65 wrong key length", "ml-dsa-65", mpub[:-1], m.sign(msg), ["bad_length"]),
        ("ml-dsa-65 non-empty context", "ml-dsa-65", mpub, m.sign(msg, b"ctx"), ["bad_signature"]),
        ("unknown alg", "slh-dsa-128s", epub, esig, ["unknown_alg"]),
    ]
    kem_pub = kem("alg.kem").public_raw
    bad_mlkem = b"\xff\xff" + kem_pub[2:]
    kem_neg = [{"case": "xwing-d06 wrong length", "alg": "xwing-d06", "pub_hex": kem_pub[:-1].hex(), "expect": ["bad_length"]},
               {"case": "xwing-d06 invalid ML-KEM key (coefficient >= q)", "alg": "xwing-d06",
                "pub_hex": bad_mlkem.hex(), "expect": ["bad_key"]},
               {"case": "bare x25519 key under the hybrid suite", "alg": "xwing-d06", "pub_hex": kem_pub[-32:].hex(),
                "expect": ["bad_length"]}]
    high = psig[:32] + (N - s).to_bytes(32, "big")
    accept = [{"case": "p256 high-S or low-S counterpart accepted", "alg": "ecdsa-p256-sha256",
               "pub_hex": ppub.hex(), "sig_hex": high.hex(), "msg_hex": msg.hex()}]
    return ([{"case": c, "alg": a, "pub_hex": pk.hex(), "sig_hex": sg.hex(), "msg_hex": msg.hex(), "expect": x}
             for c, a, pk, sg, x in neg], accept, kem_neg)


TCJ2_ACCEPT = [b'{"a":1,"b":[1,"x",{"c":"d"}],"z":-5}', b'{"m":-9007199254740991,"n":9007199254740991}',
               b'{"empty_list":[],"empty_obj":{}}']
TCJ2_REFUSE = [
    (b'{"a":1.5}', "tcj2_type"), (b'{"a":true}', "tcj2_type"), (b'{"a":null}', "tcj2_type"),
    (b'{"a":1,"a":2}', "tcj2_duplicate"), (b'{"b":1,"a":2}', "tcj2_noncanonical"),
    (b'{"a": 1}', "tcj2_noncanonical"), (b'{"a":"\\u0041"}', "tcj2_noncanonical"),
    ('{"a":"é"}'.encode(), "tcj2_ascii"), (b'{"a":9007199254740992}', "tcj2_range"),
    (b'{"a":01}', "tcj2_parse"), (b'{"a":-0}', "tcj2_noncanonical"), (b'{"a":1} ', "tcj2_noncanonical"),
    (b'{"a":1}x', "tcj2_parse"), (b'{"A":1}', "tcj2_key"),
]


def _possess(sig, device_id, kind, **ref):
    obj = {"account_id": ACCT, "by_did": device_id, "device_id": device_id, "device_kind": kind,
           "install_id": "inst_" + device_id, "key_set": sig.key_set.obj, "kind": "device.possess",
           "ksid": sig.ksid, "ts": TS, "v": 2, **ref}
    return sig.sign_framed("device.possess", obj)


def _endorse(by, by_did, new, device_id, kind, poss, gen, prev):
    obj = {"account_id": ACCT, "by_did": by_did, "device_id": device_id, "device_kind": kind,
           "gen": gen, "install_id": "inst_" + device_id, "key_set": new.key_set.obj, "kind": "device.endorse",
           "ksid": new.ksid, "possess_hash": cs.entry_hash(cs.b64u_decode(poss["signed"])), "prev": prev,
           "request_id": "req_" + device_id, "ts": TS + gen, "v": 2}
    return by.sign_framed("device.endorse", obj)


def _log(s):
    log, statements = [], []
    first = cs.make_marker("account.first_device", account_id=ACCT, gen=1, prev=cs.ZERO_HEAD, ts=TS,
                           device_id="dev_a", ksid=s["A"].ksid)
    pin = cs.check_chain(None, first)
    log.append({"type": "marker", "kind": "account.first_device", "tcj2_hex": first.hex(), "gen": 1, "head": pin[1]})

    def add(kind, env, signer):
        nonlocal pin
        pin = cs.check_chain(pin, cs.b64u_decode(env["signed"]))
        log.append({"type": "signed", "kind": kind, "envelope": env, "signer_ksid": signer.ksid,
                    "gen": pin[0], "head": pin[1]})

    pb = _possess(s["B"], "dev_b", "phone", request_id="req_dev_b")
    pc = _possess(s["C"], "dev_c", "laptop", request_id="req_dev_c")
    pa2 = _possess(s["A2"], "dev_a", "desktop", ticket_id="rot_dev_a")
    statements += [{"kind": "device.possess", "envelope": e} for e in (pb, pc, pa2)]
    add("device.endorse", _endorse(s["A"], "dev_a", s["B"], "dev_b", "phone", pb, 2, pin[1]), s["A"])
    endorse_b = log[-1]
    add("device.endorse", _endorse(s["A"], "dev_a", s["C"], "dev_c", "laptop", pc, 3, pin[1]), s["A"])
    rot = {"account_id": ACCT, "by_did": "dev_a", "device_id": "dev_a", "gen": 4, "key_set": s["A2"].key_set.obj,
           "kind": "device.rotate", "ksid": s["A2"].ksid, "old_ksid": s["A"].ksid,
           "possess_hash": cs.entry_hash(cs.b64u_decode(pa2["signed"])), "prev": pin[1], "ts": TS + 4, "v": 2}
    add("device.rotate", s["A"].sign_framed("device.rotate", rot), s["A"])
    req = {"account_id": ACCT, "at": TS + 5, "by_did": "dev_c", "expires_at": TS + 5 + 86400,
           "kind": "device.remove_request", "nonce": "nonce0001", "removed_did": "dev_b",
           "removed_ksid": s["B"].ksid, "ts": TS + 5, "v": 2}
    req_env = s["C"].sign_framed("device.remove_request", req)
    statements.append({"kind": "device.remove_request", "envelope": req_env, "signer_ksid": s["C"].ksid})
    removed = {k: v for k, v in cs.tcj2_decode(cs.b64u_decode(req_env["signed"])).items()
               if k not in ("kind", "sig_kids", "ts")}
    removed.update(kind="device.removed", cosigned_at=TS + 6, cosigned_by_did="dev_a", gen=5, prev=pin[1],
                   req_hash=cs.entry_hash(cs.b64u_decode(req_env["signed"])), ts=TS + 6)
    add("device.removed", s["A2"].sign_framed("device.removed", removed), s["A2"])
    return log, statements, endorse_b


def build() -> dict:
    s = _signers()
    algs, keys = _alg_section()
    negative, accept, kem_negative = _negatives(*keys)
    log, statements, endorse_b = _log(s)
    kinds = {"A": "desktop", "A2": "desktop", "B": "phone", "C": "laptop", "W": "web", "LP": "phone"}
    key_sets = [{"name": n, "device_kind": kinds[n], "roster": n != "W", "key_set": sg.key_set.obj,
                 "tcj2_hex": sg.key_set.bytes.hex(), "ksid": sg.ksid} for n, sg in s.items()]
    payload = b'{"kind":"x"}'
    frame = {"payload_hex": payload.hex(), "kinds": ["payload.sign", "token.request"],
             "frames_hex": [cs.frame_bytes(k, payload).hex() for k in ("payload.sign", "token.request")]}
    kf = {"account_id": ACCT, "device_id": "dev_b", "device_kind": "phone", "install_id": "inst_dev_b",
          "ksid": s["B"].ksid}
    cf = {"account_id": ACCT, "by_ksid": s["A"].ksid,
          "endorse_hash": cs.entry_hash(cs.b64u_decode(endorse_b["envelope"]["signed"])),
          "gen": endorse_b["gen"], "head": endorse_b["head"]}
    macs = [{"purpose": "join.keymac", "s_int": SECRET, "fields": kf, "mac": cs.key_mac(SECRET, **kf)},
            {"purpose": "join.confirm", "s_int": SECRET, "fields": cf, "mac": cs.confirm_mac(SECRET, **cf)}]
    hk = kem("hpke.kem")
    ctx = b"acct0001"
    hpke = [{"suite": cs.SEAL_SUITE, "xwing_seed_hex": seed("hpke.kem").hex(), "pub": cs.b64u_encode(hk.public_raw),
             "purpose": "notify.payload", "context_hex": ctx.hex(),
             "info_hex": cs.hpke_info("notify.payload", ctx).hex(), "plaintext_hex": b"hello from taOS".hex(),
             "sealed": cs.b64u_encode(cs.seal(cs.SEAL_SUITE, hk.public_raw, b"hello from taOS", "notify.payload", ctx))}]
    return {
        "meta": {"format": "taOS cryptosuite v2 vectors", "format_v": cs.FORMAT_V, "min_format_v": cs.MIN_FORMAT_V,
                 "seal_suite": cs.SEAL_SUITE, "doc": "docs/specs/cryptosuite-v2.md",
                 "randomised": "ml-dsa-65 sig values and hpke sealed are verify-only / open-only",
                 "not_included": "v1 to v2 upgrade statement (vector 8): owed with the v1 decision"},
        "algs": algs, "negative": negative, "accept": accept, "kem_negative": kem_negative,
        "tcj2": {"accept_hex": [x.hex() for x in TCJ2_ACCEPT],
                 "refuse": [{"hex": x.hex(), "expect": c} for x, c in TCJ2_REFUSE]},
        "key_sets": key_sets, "frame": frame, "log": log, "statements": statements, "macs": macs, "hpke": hpke,
    }


def mask(obj):
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k == "sealed" or (k in ("sig", "sig_hex") and obj.get("alg") == "ml-dsa-65"):
                out[k] = "*"
            else:
                out[k] = mask(v)
        return out
    if isinstance(obj, list):
        return [mask(v) for v in obj]
    return obj


def dump(obj) -> bytes:
    return (json.dumps(obj, indent=1, sort_keys=True) + "\n").encode("ascii")


def main(argv) -> int:
    fresh = build()
    path = HERE / "vectors.json"
    if "--check" in argv:
        same = mask(fresh) == mask(json.loads(path.read_text()))
        print("vectors match" if same else "vectors DIFFER")
        return 0 if same else 1
    data = dump(fresh)
    path.write_bytes(data)
    (HERE / "SHA256SUMS").write_text(hashlib.sha256(data).hexdigest() + "  vectors.json\n")
    print("wrote", path.name, len(data), "bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
