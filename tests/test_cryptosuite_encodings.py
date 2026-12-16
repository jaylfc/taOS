"""Q01 cryptosuite: per-algorithm encodings and TCJ2 canonical bytes."""
from __future__ import annotations

import importlib

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

from cryptosuite_testkeys import P256_N, cs, ed_key, mldsa_key, p256_key

L = 2**252 + 27742317777372353535851937790883648493
P = 2**255 - 19
SMALL_ORDER_Y = [0, 1, P - 1,
                 0x05FC536D880238B13933C6D305ACDFD5F098EFF289F4C345B027B2C28F95E826,
                 0x7A03AC9277FDC74EC6CC392CFA53202A0F67100D760B3CBA4FD84D3D706A17C7]


def _algs():
    """Internal per-algorithm verifier (not exported: it checks unframed bytes)."""
    return importlib.import_module("tinyagentos.cryptosuite.algs")


def _refused(code, fn, *a):
    m = cs()
    with pytest.raises(m.CryptosuiteError) as e:
        fn(*a)
    assert e.value.code == code, (e.value.code, str(e.value))


def test_ed25519_strictness():
    m = cs()
    k = ed_key()
    pub = k.public_key().public_bytes_raw()
    sig = k.sign(b"m")
    _algs().verify_raw("ed25519", pub, sig, b"m")
    s = int.from_bytes(sig[32:], "little")
    _refused("bad_signature", _algs().verify_raw, "ed25519", pub, sig[:32] + (s + L).to_bytes(32, "little"), b"m")
    ident = (1).to_bytes(32, "little")
    for y in SMALL_ORDER_Y:
        for sign in (0, 0x80):
            enc = bytearray(y.to_bytes(32, "little"))
            enc[31] |= sign
            _refused_any(_algs().verify_raw, "ed25519", bytes(enc), ident + bytes(32), b"m")
    # non-canonical A: y >= p
    for y in (P, P + 1, 2**255 - 1):
        _refused("noncanonical", _algs().verify_raw, "ed25519", y.to_bytes(32, "little"), sig, b"m")
    # non-canonical R
    bad_r = (P + 3).to_bytes(32, "little") + sig[32:]
    _refused("noncanonical", _algs().verify_raw, "ed25519", pub, bad_r, b"m")
    _refused("bad_length", _algs().verify_raw, "ed25519", pub[:31], sig, b"m")
    _refused("bad_length", _algs().verify_raw, "ed25519", pub, sig[:63], b"m")


def _refused_any(fn, *a):
    m = cs()
    with pytest.raises(m.CryptosuiteError) as e:
        fn(*a)
    assert e.value.code in ("small_order", "noncanonical"), e.value.code


def _p256_raw(priv, msg):
    r, s = decode_dss_signature(priv.sign(msg, ec.ECDSA(hashes.SHA256())))
    return r, s


def test_p256_encodings():
    m = cs()
    k = p256_key()
    from cryptography.hazmat.primitives import serialization as ser

    pub = k.public_key().public_bytes(ser.Encoding.X962, ser.PublicFormat.UncompressedPoint)
    comp = k.public_key().public_bytes(ser.Encoding.X962, ser.PublicFormat.CompressedPoint)
    r, s = _p256_raw(k, b"m")
    raw = r.to_bytes(32, "big") + s.to_bytes(32, "big")
    _algs().verify_raw("ecdsa-p256-sha256", pub, raw, b"m")
    high = r.to_bytes(32, "big") + (P256_N - s).to_bytes(32, "big")
    if s > P256_N // 2:
        high = raw  # already high-S
    _algs().verify_raw("ecdsa-p256-sha256", pub, high, b"m")  # high-S ACCEPTED
    _refused("bad_length", _algs().verify_raw, "ecdsa-p256-sha256", comp, raw, b"m")
    _refused("bad_length", _algs().verify_raw, "ecdsa-p256-sha256", pub[1:], raw, b"m")
    off = b"\x04" + bytes(63) + b"\x01"
    _refused("bad_key", _algs().verify_raw, "ecdsa-p256-sha256", off, raw, b"m")
    wrongtag = b"\x05" + pub[1:]
    _refused("bad_key", _algs().verify_raw, "ecdsa-p256-sha256", wrongtag, raw, b"m")
    der = k.sign(b"m", ec.ECDSA(hashes.SHA256()))
    _refused_len_or_sig(m, pub, der)
    for rr, ss in ((0, s), (r, 0), (P256_N, s), (r, P256_N), (r, P256_N + 1)):
        bad = rr.to_bytes(32, "big") + ss.to_bytes(32, "big")
        _refused("bad_signature", _algs().verify_raw, "ecdsa-p256-sha256", pub, bad, b"m")


def _refused_len_or_sig(m, pub, der):
    with pytest.raises(m.CryptosuiteError) as e:
        _algs().verify_raw("ecdsa-p256-sha256", pub, der, b"m")
    assert e.value.code in ("bad_length", "bad_signature")


def test_mldsa_encodings():
    m = cs()
    k = mldsa_key()
    pub = k.public_key().public_bytes_raw()
    _algs().verify_raw("ml-dsa-65", pub, k.sign(b"m"), b"m")
    _refused("bad_signature", _algs().verify_raw, "ml-dsa-65", pub, k.sign(b"m", b"ctx"), b"m")
    _refused("bad_length", _algs().verify_raw, "ml-dsa-65", pub[:-1], k.sign(b"m"), b"m")
    _refused("bad_length", _algs().verify_raw, "ml-dsa-65", pub, k.sign(b"m")[:-1], b"m")


def test_xwing_key_checked_on_acceptance():
    m = cs()
    good = m.KemPrivateKey.from_seed(bytes(32)).public_raw
    assert len(good) == 1216
    m.key_entry("xwing-d06", "os", good)
    _refused("bad_length", m.key_entry, "xwing-d06", "os", good[:-1])
    bad = bytearray(good)
    bad[0] = bad[1] = 0xFF  # ML-KEM coefficient >= q
    _refused("bad_key", m.key_entry, "xwing-d06", "os", bytes(bad))


def test_kid_binds_alg():
    m = cs()
    pub = ed_key().public_key().public_bytes_raw()
    kid = m.kid_for("ed25519", pub)
    assert kid.startswith("k1_") and len(kid) == 3 + 52
    assert kid == kid.lower()
    assert m.kid_for("ed25519", pub) != m.kid_for("x-ed25519", pub)


# --- TCJ2 ----------------------------------------------------------------

ACCEPT = [
    {"a": 1, "b": [1, "x", {"c": "d"}], "z": -5},
    {"n": 2**53 - 1, "m": -(2**53 - 1)},
    {"empty_list": [], "empty_obj": {}},
]

REFUSE = {
    b'{"a":1.5}': "tcj2_type",
    b'{"a":true}': "tcj2_type",
    b'{"a":null}': "tcj2_type",
    b'{"a":1,"a":2}': "tcj2_duplicate",
    b'{"b":1,"a":2}': "tcj2_noncanonical",
    b'{"a": 1}': "tcj2_noncanonical",
    b'{"a":"\\u0041"}': "tcj2_noncanonical",
    b'{"a":"\\"q"}': "tcj2_string",
    '{"a":"é"}'.encode(): "tcj2_ascii",
    b'{"a":9007199254740992}': "tcj2_range",
    b'{"a":01}': "tcj2_parse",
    b'{"a":-0}': "tcj2_noncanonical",
    b'{"a":1} ': "tcj2_noncanonical",
    b'{"a":1}x': "tcj2_parse",
    b'{"A":1}': "tcj2_key",
    b'{"a":NaN}': "tcj2_type",
    b'[' * 200 + b']' * 200: "tcj2_depth",
}


@pytest.mark.parametrize("obj", ACCEPT)
def test_tcj2_accepts(obj):
    m = cs()
    raw = m.tcj2_encode(obj)
    assert m.tcj2_decode(raw) == obj
    assert b" " not in raw


@pytest.mark.parametrize("raw,code", list(REFUSE.items()))
def test_tcj2_refuses(raw, code):
    m = cs()
    with pytest.raises(m.CryptosuiteError) as e:
        m.tcj2_decode(raw)
    assert e.value.code == code, (raw, e.value.code)


def test_tcj2_encode_refuses_bool_and_escapes():
    m = cs()
    for bad in ({"a": True}, {"a": 1.0}, {"a": "q\""}, {"a": "\n"}, {"a": "é"}, {"Ab": 1}, ["top-level list"]):
        with pytest.raises(m.CryptosuiteError):
            m.tcj2_encode(bad)


def test_b64u_canonical():
    m = cs()
    assert m.b64u_encode(b"\xff\xff") == "__8"
    assert m.b64u_decode("__8") == b"\xff\xff"
    for bad in ("__8=", "__9", "a", "ab+c", "ab/c", "ab c"):
        with pytest.raises(m.CryptosuiteError) as e:
            m.b64u_decode(bad)
        assert e.value.code == "bad_encoding", bad


def test_small_order_list_recomputed():
    """Test-only oracle: derive the Edwards25519 torsion points with plain
    field arithmetic and check the module's small-order list against them."""
    p = P
    d = (-121665 * pow(121666, p - 2, p)) % p

    def add(a, b):
        (x1, y1), (x2, y2) = a, b
        t = d * x1 * x2 * y1 * y2 % p
        return ((x1 * y2 + x2 * y1) * pow(1 + t, p - 2, p) % p, (y1 * y2 + x1 * x2) * pow(1 - t, p - 2, p) % p)

    def mul(k, pt):
        acc = (0, 1)
        while k:
            if k & 1:
                acc = add(acc, pt)
            pt, k = add(pt, pt), k >> 1
        return acc

    def recover(y):
        x2 = (y * y - 1) * pow(d * y * y + 1, p - 2, p) % p
        x = pow(x2, (p + 3) // 8, p)
        if (x * x - x2) % p:
            x = x * pow(2, (p - 1) // 4, p) % p
        return (x, y) if (x * x - x2) % p == 0 else None

    ys = set()
    for y in range(2, 100):
        pt = recover(y)
        if pt and mul(8 * L, pt) == (0, 1):
            torsion = mul(L, pt)
            ys |= {mul(i, torsion)[1] for i in range(8)}
        if len(ys) == 5:
            break
    assert ys == set(SMALL_ORDER_Y) == set(_algs()._ED_SMALL_ORDER_Y)
