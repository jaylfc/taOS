"""Q01 cryptosuite: framed signatures, key sets, the hybrid seal.

Red-first names from the build order: test_required_algs_all_must_verify,
test_unknown_suite_refused, test_stripped_signature_refused,
test_wrong_kind_frame_refused, test_reencode_mismatch_refused.
R-numbers refer to the red-first list of the format document
(docs/specs/cryptosuite-v2.md).
"""
from __future__ import annotations

import importlib
import subprocess
import sys
from pathlib import Path

import pytest

from cryptosuite_testkeys import (
    base_obj,
    cs,
    desktop_signer,
    forge_envelope,
    kem_key,
    page_signer,
    signing_privs,
    watch_signer,
)


def _code(exc_info):
    return exc_info.value.code


def _flip(b64: str) -> str:
    m = cs()
    raw = bytearray(m.b64u_decode(b64))
    raw[5] ^= 0x01
    return m.b64u_encode(bytes(raw))


# --- the five named red-first tests -------------------------------------


def test_required_algs_all_must_verify():
    m = cs()
    signer = desktop_signer()
    env = signer.sign_framed("payload.sign", base_obj(signer, "payload.sign"))
    # positive control in the same harness
    got = m.verify_framed("payload.sign", env, signer.key_set, "desktop")
    assert got["by_ksid"] == signer.ksid
    for i in range(len(env["sigs"])):
        bad = {"signed": env["signed"], "sigs": [dict(s) for s in env["sigs"]]}
        bad["sigs"][i]["sig"] = _flip(bad["sigs"][i]["sig"])
        with pytest.raises(m.CryptosuiteError) as e:
            m.verify_framed("payload.sign", bad, signer.key_set, "desktop")
        assert _code(e) == "bad_signature", bad["sigs"][i]["alg"]


def test_unknown_suite_refused():
    m = cs()
    kem = kem_key()
    for suite in ("hpke-x25519-hkdfsha256-a256gcm", "HPKE-MLKEM768X25519-HKDFSHA256-A256GCM", ""):
        with pytest.raises(m.CryptosuiteError) as e:
            m.seal(suite, kem.public_raw, b"x", "test.purpose", b"ctx")
        assert _code(e) == "unknown_suite"
        assert "unknown sealing suite" in str(e.value)
    sealed = m.seal(m.SEAL_SUITE, kem.public_raw, b"x", "test.purpose", b"ctx")
    with pytest.raises(m.CryptosuiteError) as e:
        m.open_sealed("xwing-d06", kem, sealed, "test.purpose", b"ctx")
    assert _code(e) == "unknown_suite"


def test_stripped_signature_refused():
    """R1: a list missing one signature of the set is refused."""
    m = cs()
    signer = desktop_signer()
    env = signer.sign_framed("payload.sign", base_obj(signer, "payload.sign"))
    for keep in env["sigs"]:
        with pytest.raises(m.CryptosuiteError) as e:
            m.verify_framed("payload.sign", {"signed": env["signed"], "sigs": [keep]}, signer.key_set, "desktop")
        assert _code(e) == "sig_set_mismatch"


def test_wrong_kind_frame_refused():
    """R9, R10, R11."""
    m = cs()
    signer = desktop_signer()
    privs = signing_privs(signer)
    # R11: a token.request signature replayed as something else
    env = signer.sign_framed("token.request", base_obj(signer, "token.request"))
    with pytest.raises(m.CryptosuiteError) as e:
        m.verify_framed("payload.sign", env, signer.key_set, "desktop")
    assert _code(e) == "bad_signature"
    # R9: right signature over the right object, wrong kind in the frame
    signed = m.tcj2_encode(base_obj(signer, "payload.sign"))
    forged = forge_envelope(signed, "token.request", privs)
    with pytest.raises(m.CryptosuiteError) as e:
        m.verify_framed("payload.sign", forged, signer.key_set, "desktop")
    assert _code(e) == "bad_signature"
    # R10: frame and signatures say payload.sign, object says token.request
    signed = m.tcj2_encode(base_obj(signer, "token.request"))
    forged = forge_envelope(signed, "payload.sign", privs)
    with pytest.raises(m.CryptosuiteError) as e:
        m.verify_framed("payload.sign", forged, signer.key_set, "desktop")
    assert _code(e) == "kind_mismatch"
    # the module itself refuses to produce such an envelope
    with pytest.raises(m.CryptosuiteError):
        signer.sign_framed("payload.sign", base_obj(signer, "token.request"))


def test_reencode_mismatch_refused():
    """R29: bytes that verify but are not the canonical encoding."""
    m = cs()
    signer = desktop_signer()
    privs = signing_privs(signer)
    canon = m.tcj2_encode(base_obj(signer, "payload.sign"))
    variants = [
        canon.replace(b",", b", ", 1),  # whitespace
        b'{"v":2,' + canon[1:].replace(b',"v":2', b""),  # unsorted keys
        canon[:-1] + b',"ts":1}',  # duplicate key
        canon + b" ",  # trailing byte
    ]
    for raw in variants:
        assert raw != canon
        forged = forge_envelope(raw, "payload.sign", privs)
        with pytest.raises(m.CryptosuiteError) as e:
            m.verify_framed("payload.sign", forged, signer.key_set, "desktop")
        assert _code(e).startswith("tcj2_"), raw
    ok = forge_envelope(canon, "payload.sign", privs)
    assert m.verify_framed("payload.sign", ok, signer.key_set, "desktop")["kind"] == "payload.sign"


# --- signature list and key set ------------------------------------------


def test_stripped_mldsa_key_changes_ksid_and_fails():
    """R2: dropping the ML-DSA key gives a different ksid and a set the
    compiled desktop row refuses."""
    m = cs()
    signer = desktop_signer()
    obj = signer.key_set.obj
    stripped = {"keys": [k for k in obj["keys"] if k["alg"] != "ml-dsa-65"], "v": 2}
    ks = m.KeySet.parse(stripped)
    assert ks.ksid != signer.ksid
    with pytest.raises(m.CryptosuiteError) as e:
        m.check_device_policy(ks, "desktop")
    assert _code(e) == "policy_refused"
    env = signer.sign_framed("payload.sign", base_obj(signer, "payload.sign"))
    with pytest.raises(m.CryptosuiteError):
        m.verify_framed("payload.sign", env, ks, "desktop")


def test_short_sig_kids_refused():
    """R3: sig_kids naming fewer keys than the signer's set."""
    m = cs()
    signer = desktop_signer()
    privs = signing_privs(signer)
    ed_only = [p for p in privs if p[0] == "ed25519"]
    obj = base_obj(signer, "payload.sign", sig_kids=[ed_only[0][2]])
    forged = forge_envelope(m.tcj2_encode(obj), "payload.sign", ed_only)
    with pytest.raises(m.CryptosuiteError) as e:
        m.verify_framed("payload.sign", forged, signer.key_set, "desktop")
    assert _code(e) == "sig_set_mismatch"


def test_extra_signature_refused():
    """R4: a present but unverifiable extra signature is refused."""
    m = cs()
    signer = desktop_signer()
    env = signer.sign_framed("payload.sign", base_obj(signer, "payload.sign"))
    other = watch_signer().sign_framed("payload.sign", base_obj(watch_signer(), "payload.sign"))
    env["sigs"] = sorted(env["sigs"] + other["sigs"], key=lambda s: s["kid"])
    with pytest.raises(m.CryptosuiteError) as e:
        m.verify_framed("payload.sign", env, signer.key_set, "desktop")
    assert _code(e) == "sig_set_mismatch"


def test_reordered_signatures_refused():
    m = cs()
    signer = desktop_signer()
    env = signer.sign_framed("payload.sign", base_obj(signer, "payload.sign"))
    env["sigs"] = list(reversed(env["sigs"]))
    with pytest.raises(m.CryptosuiteError) as e:
        m.verify_framed("payload.sign", env, signer.key_set, "desktop")
    assert _code(e) == "sig_set_mismatch"


def test_relabelled_alg_refused():
    """R5: a key entry whose alg is changed no longer matches its kid."""
    m = cs()
    obj = desktop_signer().key_set.obj
    entry = dict(obj["keys"][1])
    assert entry["alg"] == "ed25519"
    entry["alg"] = "ecdsa-p256-sha256"
    keys = [obj["keys"][0], entry] + obj["keys"][2:]
    with pytest.raises(m.CryptosuiteError) as e:
        m.KeySet.parse({"keys": keys, "v": 2})
    assert _code(e) in ("bad_length", "kid_mismatch")


def test_relabelled_custody_changes_ksid():
    """R6."""
    m = cs()
    obj = desktop_signer().key_set.obj
    keys = [dict(k) for k in obj["keys"]]
    keys[1]["custody"] = "hw"
    assert m.KeySet.parse({"keys": keys, "v": 2}).ksid != m.KeySet.parse(obj).ksid


def test_page_keys_never_roster_members():
    """R7: a page custody set or a web kind is refused for the roster."""
    m = cs()
    pg = page_signer()
    with pytest.raises(m.CryptosuiteError) as e:
        m.check_device_policy(pg.key_set, "phone")
    assert _code(e) == "policy_refused"
    with pytest.raises(m.CryptosuiteError):
        m.check_device_policy(pg.key_set, "web", roster=True)
    m.check_device_policy(pg.key_set, "web", roster=False)


def test_page_key_signs_only_channel_auth():
    """R7b: an engine-list page key is refused for every kind but channel.auth.v3."""
    m = cs()
    pg = page_signer()
    with pytest.raises(m.CryptosuiteError) as e:
        pg.sign_framed("device.endorse", {"kind": "device.endorse"})
    assert _code(e) == "policy_refused"
    sigs = pg.sign_framed("channel.auth.v3", b"\x01transcript")
    m.verify_framed_binary("channel.auth.v3", b"\x01transcript", sigs, pg.key_set, "web")
    # a desktop verifier is told the signer is a page key: still refused for other kinds
    env = desktop_signer().sign_framed("payload.sign", base_obj(desktop_signer(), "payload.sign"))
    with pytest.raises(m.CryptosuiteError) as e:
        m.verify_framed("payload.sign", env, desktop_signer().key_set, "web")
    assert _code(e) == "policy_refused"


def test_ledger_entry_desktop_and_server_only():
    m = cs()
    w = watch_signer()
    with pytest.raises(m.CryptosuiteError) as e:
        w.sign_framed("ledger.entry", base_obj(w, "ledger.entry"))
    assert _code(e) == "policy_refused"
    d = desktop_signer()
    env = d.sign_framed("ledger.entry", base_obj(d, "ledger.entry"))
    assert m.verify_framed("ledger.entry", env, d.key_set, "desktop")["kind"] == "ledger.entry"


def test_no_raw_sign_api():
    """R12 (structural half): nothing in the module signs unframed bytes."""
    m = cs()
    d = desktop_signer()
    public = [n for n in dir(d) if not n.startswith("_")]
    assert [n for n in public if "sign" in n] == ["sign_framed"]
    with pytest.raises(m.CryptosuiteError) as e:
        d.sign_framed("hub.challenge", {"kind": "hub.challenge"})
    assert _code(e) == "unknown_kind"
    with pytest.raises(m.CryptosuiteError):
        d.sign_framed("channel.auth.v3", {"kind": "channel.auth.v3"})  # binary kind, object payload


def test_unknown_alg_refused_in_keys_and_sigs():
    """R31: refused, never skipped."""
    m = cs()
    signer = desktop_signer()
    keys = [dict(k) for k in signer.key_set.obj["keys"]]
    keys.append({"alg": "slh-dsa-128s", "custody": "os", "kid": "k1_x", "pub": "AA", "use": "sig"})
    with pytest.raises(m.CryptosuiteError) as e:
        m.KeySet.parse({"keys": keys, "v": 2})
    assert _code(e) == "unknown_alg"
    env = signer.sign_framed("payload.sign", base_obj(signer, "payload.sign"))
    env["sigs"][0]["alg"] = "slh-dsa-128s"
    with pytest.raises(m.CryptosuiteError) as e:
        m.verify_framed("payload.sign", env, signer.key_set, "desktop")
    assert _code(e) == "unknown_alg"


def test_two_classical_keys_refused():
    """R32."""
    m = cs()
    d = desktop_signer().key_set.obj["keys"]
    w = watch_signer().key_set.obj["keys"]
    p256 = [k for k in w if k["alg"] == "ecdsa-p256-sha256"]
    keys = sorted(d + p256, key=lambda k: (k["use"], k["alg"]))
    with pytest.raises(m.CryptosuiteError) as e:
        m.KeySet.parse({"keys": keys, "v": 2})
    assert _code(e) == "keyset_invalid"


def test_oversize_refused():
    """R30: key count, signature count and statement size limits."""
    m = cs()
    signer = desktop_signer()
    env = signer.sign_framed("payload.sign", base_obj(signer, "payload.sign"))
    env["sigs"] = env["sigs"] * 3
    with pytest.raises(m.CryptosuiteError) as e:
        m.verify_framed("payload.sign", env, signer.key_set, "desktop")
    assert _code(e) == "too_large"
    big = base_obj(signer, "payload.sign", pad="A" * (25 * 1024))
    with pytest.raises(m.CryptosuiteError) as e:
        signer.sign_framed("payload.sign", big)
    assert _code(e) == "too_large"


def test_v1_and_unknown_version_refused():
    """MIN_FORMAT_V is compiled in: an object or key set at v1 is refused."""
    m = cs()
    assert m.MIN_FORMAT_V == 2 and m.FORMAT_V == 2
    signer = desktop_signer()
    with pytest.raises(m.CryptosuiteError) as e:
        m.KeySet.parse({"keys": signer.key_set.obj["keys"], "v": 1})
    assert _code(e) == "version_refused"
    privs = signing_privs(signer)
    forged = forge_envelope(m.tcj2_encode(base_obj(signer, "payload.sign", v=1)), "payload.sign", privs)
    with pytest.raises(m.CryptosuiteError) as e:
        m.verify_framed("payload.sign", forged, signer.key_set, "desktop")
    assert _code(e) == "version_refused"


def test_by_ksid_must_match_signer_set():
    m = cs()
    signer = desktop_signer()
    other = desktop_signer("o")
    env = signer.sign_framed("payload.sign", base_obj(signer, "payload.sign"))
    with pytest.raises(m.CryptosuiteError):
        m.verify_framed("payload.sign", env, other.key_set, "desktop")
    privs = signing_privs(signer)
    obj = base_obj(signer, "payload.sign", by_ksid=other.ksid)
    forged = forge_envelope(m.tcj2_encode(obj), "payload.sign", privs)
    with pytest.raises(m.CryptosuiteError) as e:
        m.verify_framed("payload.sign", forged, signer.key_set, "desktop")
    assert _code(e) == "ksid_mismatch"


# --- hybrid seal ---------------------------------------------------------


def test_seal_round_trip_and_swapped_info_fails():
    m = cs()
    kem = kem_key()
    sealed = m.seal(m.SEAL_SUITE, kem.public_raw, b"hello", "notify.payload", b"acct0001")
    assert m.open_sealed(m.SEAL_SUITE, kem, sealed, "notify.payload", b"acct0001") == b"hello"
    for purpose, ctx in (("notify.payload", b"acct0002"), ("clip.payload", b"acct0001")):
        with pytest.raises(m.CryptosuiteError) as e:
            m.open_sealed(m.SEAL_SUITE, kem, sealed, purpose, ctx)
        assert _code(e) == "open_failed"
    with pytest.raises(m.CryptosuiteError):
        m.open_sealed(m.SEAL_SUITE, kem_key("other"), sealed, "notify.payload", b"acct0001")
    bad = bytearray(sealed)
    bad[-1] ^= 1
    with pytest.raises(m.CryptosuiteError):
        m.open_sealed(m.SEAL_SUITE, kem, bytes(bad), "notify.payload", b"acct0001")


def test_no_classical_only_path_under_hybrid_suite():
    m = cs()
    from cryptography.hazmat.primitives.asymmetric import mlkem, x25519

    x_only = x25519.X25519PrivateKey.generate().public_key().public_bytes_raw()
    k_only = mlkem.MLKEM768PrivateKey.generate().public_key().public_bytes_raw()
    for raw in (x_only, k_only, b"\x00" * 1216):
        with pytest.raises(m.CryptosuiteError):
            m.seal(m.SEAL_SUITE, raw, b"x", "test.purpose", b"")
    assert m.SEAL_SUITES == frozenset({m.SEAL_SUITE})
    assert m.SEAL_SUITE == "hpke-xwing-d06-hkdfsha256-a256gcm"


def test_fails_at_start_without_hybrid_kem():
    """Importing the module where the library has no hybrid KEM must fail."""
    code = (
        "import cryptography.hazmat.primitives.hpke as h\n"
        "class K: pass\n"
        "h.KEM = K\n"
        "try:\n"
        "    import tinyagentos.cryptosuite\n"
        "except Exception as e:\n"
        "    print(type(e).__name__)\n"
        "else:\n"
        "    print('IMPORTED')\n"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60,
        cwd=Path(__file__).resolve().parents[1],
    )
    assert out.stdout.strip() == "CryptosuiteUnavailable", out.stdout + out.stderr
    cs().require_hybrid_kem()  # positive control: passes on this host


def test_compiled_tables_are_read_only():
    m = cs()
    for table in (m.ALGS, m.KINDS, m.DEVICE_TABLE):
        with pytest.raises(TypeError):
            table["x"] = None
    with pytest.raises(AttributeError):
        m.DEVICE_TABLE["desktop"][0].mldsa = "absent"


def test_version_range_and_seal_size_limit():
    m = cs()
    reg = importlib.import_module("tinyagentos.cryptosuite.registry")
    assert [reg.version_ok(v) for v in (1, 2, 3, True, "2")] == [False, True, False, False, False]
    kem = kem_key()
    huge = b"\x00" * (1120 + 16 + reg.MAX_SEAL_PLAINTEXT + 1)
    with pytest.raises(m.CryptosuiteError) as e:
        m.open_sealed(m.SEAL_SUITE, kem, huge, "test.purpose", b"")
    assert _code(e) == "too_large"
    assert m.mac_equal("abc", "abc") and not m.mac_equal("abc", None) and not m.mac_equal("é", "é")


def test_phone_takes_either_compiled_shape():
    """A native phone app holds P-256 in the secure chip; a phone on a Linux
    base holds keys like a desktop. Nothing else is a phone."""
    m = cs()
    from cryptosuite_testkeys import ed_key, mldsa_key, p256_key

    native = m.Signer("phone", [("hw", p256_key("ph"))], kem_pub=("os", kem_key("phk").public_raw))
    linux = m.Signer("phone", [("os", ed_key("lph")), ("os", mldsa_key("lpm"))], kem_pub=("os", kem_key("lpk").public_raw))
    for s in (native, linux):
        m.check_device_policy(s.key_set, "phone")
    with pytest.raises(m.CryptosuiteError) as e:
        m.Signer("phone", [("os", ed_key("lph"))], kem_pub=("os", kem_key("lpk").public_raw))  # no ML-DSA
    assert _code(e) == "policy_refused"
    with pytest.raises(m.CryptosuiteError):
        m.Signer("phone", [("os", p256_key("ph"))], kem_pub=("os", kem_key("phk").public_raw))  # P-256 not in hw


WRONG = [[], {}, 7, None, True, 1.5]


def test_wrong_types_raise_only_coded_errors():
    """Every public entry point refuses wrong-typed input with a coded
    CryptosuiteError, never a bare TypeError or KeyError."""
    m = cs()
    d = desktop_signer()
    good_entry = d.key_set.obj["keys"][1]
    env = d.sign_framed("payload.sign", base_obj(d, "payload.sign"))
    calls = []
    for w in WRONG:
        calls += [
            lambda w=w: m.KeySet.parse(w),
            lambda w=w: m.KeySet.parse({"keys": w, "v": 2}),
            lambda w=w: m.KeySet.parse({"keys": [dict(good_entry, custody=w)], "v": 2}),
            lambda w=w: m.KeySet.parse({"keys": [dict(good_entry, alg=w)], "v": 2}),
            lambda w=w: m.KeySet.parse({"keys": [dict(good_entry, pub=w)], "v": 2}),
            lambda w=w: m.KeySet.parse({"keys": [good_entry], "v": w}),
            lambda w=w: m.check_statement({"kind": w}),
            lambda w=w: m.check_statement(dict(base_obj(d, "payload.sign"), ts=[w])),
            lambda w=w: m.check_chain(None, m.tcj2_encode({"kind": w} if not isinstance(w, (bool, type(None))) else {"kind": []})),
            lambda w=w: m.verify_framed("payload.sign", w, d.key_set, "desktop"),
            lambda w=w: m.verify_framed("payload.sign", {"signed": w, "sigs": env["sigs"]}, d.key_set, "desktop"),
            lambda w=w: m.verify_framed("payload.sign", {"signed": env["signed"], "sigs": w}, d.key_set, "desktop"),
            lambda w=w: m.verify_framed("payload.sign", {"signed": env["signed"], "sigs": [w]}, d.key_set, "desktop"),
            lambda w=w: m.verify_framed(w, env, d.key_set, "desktop"),
            lambda w=w: m.verify_framed("payload.sign", env, d.key_set, w),
            lambda w=w: m.verify_possession(w),
            lambda w=w: m.check_device_policy(d.key_set, w),
            lambda w=w: m.b64u_decode(w),
            lambda w=w: m.tcj2_decode(w),
            lambda w=w: m.hpke_info(w, b""),
            lambda w=w: m.seal(m.SEAL_SUITE, w, b"x", "p", b""),
            lambda w=w: m.seal(w, kem_key().public_raw, b"x", "p", b""),
            lambda w=w: m.open_sealed(m.SEAL_SUITE, kem_key(), w, "p", b""),
            lambda w=w: m.key_mac([w], "a", "d", "phone", "i", "k"),
            lambda w=w: m.key_mac(1, "a", [w], "phone", "i", "k"),
            lambda w=w: m.key_entry(w, "os", b"\x00" * 32),
            lambda w=w: m.key_entry("ed25519", w, b"\x00" * 32),
        ]
    for i, call in enumerate(calls):
        try:
            call()
        except m.CryptosuiteError:
            continue
        except Exception as exc:  # noqa: BLE001
            pytest.fail(f"call {i} raised {type(exc).__name__}: {exc}")
        else:
            pytest.fail(f"call {i} accepted wrong-typed input")
