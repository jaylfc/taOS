"""Q01 cryptosuite: the committed vectors, checked the way any client will.

tests/vectors/cryptosuite/vectors.json is the cross-language contract: a Rust
or JavaScript client loads the same file and must reach the same answers.
SHA256SUMS pins the file so a copy in another repository can be compared."""
from __future__ import annotations

import hashlib
import importlib
import importlib.util
import json
from pathlib import Path

import pytest

from cryptosuite_testkeys import cs

VDIR = Path(__file__).resolve().parent / "vectors" / "cryptosuite"


def _load():
    return json.loads((VDIR / "vectors.json").read_text())


def _gen():
    spec = importlib.util.spec_from_file_location("cs_make_vectors", VDIR / "gen_cryptosuite_vectors.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _algs():
    return importlib.import_module("tinyagentos.cryptosuite.algs")


def test_vector_file_hash_pinned():
    cs()
    sums = (VDIR / "SHA256SUMS").read_text().split()
    assert sums[1] == "vectors.json"
    assert hashlib.sha256((VDIR / "vectors.json").read_bytes()).hexdigest() == sums[0]


def test_vectors_regenerate():
    """Every deterministic byte regenerates exactly; randomised fields
    (ML-DSA signatures, sealed boxes) are verify-only and are masked."""
    cs()
    gen = _gen()
    assert gen.mask(gen.build()) == gen.mask(_load())


def test_alg_vectors():
    m = cs()
    v = _load()
    for a in v["algs"]:
        assert m.kid_for(a["alg"], m.b64u_decode(a["pub"])) == a["kid"]
        if a.get("sig"):
            _algs().verify_raw(a["alg"], m.b64u_decode(a["pub"]), m.b64u_decode(a["sig"]),
                               bytes.fromhex(a["msg_hex"]))
    for n in v["negative"]:
        with pytest.raises(m.CryptosuiteError) as e:
            _algs().verify_raw(n["alg"], bytes.fromhex(n["pub_hex"]), bytes.fromhex(n["sig_hex"]),
                               bytes.fromhex(n["msg_hex"]))
        assert e.value.code in n["expect"], (n["case"], e.value.code)
    for n in v["kem_negative"]:
        with pytest.raises(m.CryptosuiteError) as e:
            m.key_entry(n["alg"], "os", bytes.fromhex(n["pub_hex"]))
        assert e.value.code in n["expect"], n["case"]
    for n in v["accept"]:
        _algs().verify_raw(n["alg"], bytes.fromhex(n["pub_hex"]), bytes.fromhex(n["sig_hex"]),
                           bytes.fromhex(n["msg_hex"]))


def test_tcj2_vectors():
    m = cs()
    v = _load()["tcj2"]
    for hx in v["accept_hex"]:
        assert m.tcj2_encode(m.tcj2_decode(bytes.fromhex(hx))) == bytes.fromhex(hx)
    for case in v["refuse"]:
        with pytest.raises(m.CryptosuiteError) as e:
            m.tcj2_decode(bytes.fromhex(case["hex"]))
        assert e.value.code == case["expect"]


def test_keyset_and_frame_vectors():
    m = cs()
    v = _load()
    for ks in v["key_sets"]:
        parsed = m.KeySet.parse(ks["key_set"])
        assert parsed.ksid == ks["ksid"]
        assert parsed.bytes.hex() == ks["tcj2_hex"]
        m.check_device_policy(parsed, ks["device_kind"], roster=ks["roster"])
    f = v["frame"]
    a, b = (m.frame_bytes(k, bytes.fromhex(f["payload_hex"])) for k in f["kinds"])
    assert a.hex() == f["frames_hex"][0] and b.hex() == f["frames_hex"][1] and a != b


def test_statement_vectors():
    m = cs()
    v = _load()
    sets = {ks["ksid"]: (m.KeySet.parse(ks["key_set"]), ks["device_kind"]) for ks in v["key_sets"]}
    pin = None
    for entry in v["log"]:
        if entry["type"] == "marker":
            raw = bytes.fromhex(entry["tcj2_hex"])
        else:
            env = entry["envelope"]
            signer = entry["signer_ksid"]
            m.verify_framed(entry["kind"], env, sets[signer][0], sets[signer][1])
            raw = m.b64u_decode(env["signed"])
        pin = m.check_chain(pin, raw)
        assert list(pin) == [entry["gen"], entry["head"]]
    for st in v["statements"]:
        if st["kind"] == "device.possess":
            m.verify_possession(st["envelope"])
        else:
            ks, dk = sets[st["signer_ksid"]]
            m.verify_framed(st["kind"], st["envelope"], ks, dk)


def test_mac_vectors():
    m = cs()
    for mac in _load()["macs"]:
        fn = m.key_mac if mac["purpose"] == "join.keymac" else m.confirm_mac
        assert fn(mac["s_int"], **mac["fields"]) == mac["mac"]


def test_hpke_vectors():
    m = cs()
    for h in _load()["hpke"]:
        kem = m.KemPrivateKey.from_seed(bytes.fromhex(h["xwing_seed_hex"]))
        assert m.b64u_encode(kem.public_raw) == h["pub"]
        pt = m.open_sealed(h["suite"], kem, m.b64u_decode(h["sealed"]), h["purpose"],
                           bytes.fromhex(h["context_hex"]))
        assert pt.hex() == h["plaintext_hex"]
        assert m.hpke_info(h["purpose"], bytes.fromhex(h["context_hex"])).hex() == h["info_hex"]


def test_external_xwing_draft_vectors():
    """Library agreement with the X-Wing draft's own keygen vectors and the
    HPKE-PQ draft's X-Wing (KEM 0x647a) encryption vector."""
    m = cs()
    ext = json.loads((VDIR / "external_xwing.json").read_text())
    for kv in ext["xwing_keygen"]:
        kem = m.KemPrivateKey.from_seed(bytes.fromhex(kv["seed"]))
        assert kem.public_raw.hex() == kv["pk"]
    h = ext["hpke_pq"]
    kem = m.KemPrivateKey.from_seed(bytes.fromhex(h["skRm"]))
    assert kem.public_raw.hex() == h["pkRm"]
    # The draft vector carries an AAD; the library's public API has none, so
    # this cross-check alone reaches the library's internal AAD entry point.
    from cryptography.hazmat.bindings._rust import openssl as rust_openssl
    from cryptography.hazmat.primitives import hpke

    suite = hpke.Suite(hpke.KEM.MLKEM768_X25519, hpke.KDF.HKDF_SHA256, hpke.AEAD.CHACHA20_POLY1305)
    assert h["aead_id"] == 3 and h["kdf_id"] == 1 and h["kem_id"] == 0x647A
    pt = rust_openssl.hpke._decrypt_with_aad(
        suite, bytes.fromhex(h["enc"]) + bytes.fromhex(h["ct"]), kem._hpke_private,
        info=bytes.fromhex(h["info"]), aad=bytes.fromhex(h["aad"]))
    assert pt.hex() == h["pt"]
