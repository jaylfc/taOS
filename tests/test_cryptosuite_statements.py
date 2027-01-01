"""Q01 cryptosuite: roster statement shapes, the gen/prev chain and pairing MACs.

These are pure functions: no routes and no storage (Q07 owns those)."""
from __future__ import annotations

import pytest

from cryptosuite_testkeys import base_obj, cs, desktop_signer, watch_signer

SECRET = 5124095576030430  # the existing v1 pairing-secret vector (60 bits)


def _possess(new, request_id="req_0001"):
    obj = base_obj(
        new, "device.possess",
        by_did="dev_new", device_id="dev_new", install_id="inst_new",
        device_kind="watch", key_set=new.key_set.obj, ksid=new.ksid, request_id=request_id,
    )
    return new.sign_framed("device.possess", obj)


def _endorse(endorser, new, gen, prev, possess_env):
    m = cs()
    obj = base_obj(
        endorser, "device.endorse",
        device_id="dev_new", install_id="inst_new", device_kind="watch",
        key_set=new.key_set.obj, ksid=new.ksid, request_id="req_0001",
        possess_hash=m.entry_hash(m.b64u_decode(possess_env["signed"])),
        gen=gen, prev=prev,
    )
    return endorser.sign_framed("device.endorse", obj)


def test_possession_self_contained():
    m = cs()
    new = watch_signer("n")
    env = _possess(new)
    obj = m.verify_possession(env)
    assert obj["ksid"] == new.ksid
    # signed by another key than the one it claims
    other = watch_signer("x")
    bad = other.sign_framed("device.possess", dict(m.tcj2_decode(m.b64u_decode(env["signed"])),
                                                   by_ksid=other.ksid, sig_kids=other.key_set.signing_kids))
    with pytest.raises(m.CryptosuiteError):
        m.verify_possession(bad)


def test_three_entry_log_chain():
    m = cs()
    d = desktop_signer()
    new = watch_signer("n")
    first = m.make_marker("account.first_device", account_id="acct0001", gen=1, prev=m.ZERO_HEAD,
                          ts=1765000000, device_id="dev_a", ksid=d.ksid)
    gen, head = m.check_chain(None, first)
    assert (gen, head) == (1, m.entry_hash(first))
    env = _endorse(d, new, 2, head, _possess(new))
    signed = m.b64u_decode(env["signed"])
    m.verify_framed("device.endorse", env, d.key_set, "desktop")
    gen, head = m.check_chain((gen, head), signed)
    assert gen == 2
    third = m.make_marker("account.remove", account_id="acct0001", gen=3, prev=head,
                          ts=1765000100, device_id="dev_new", ksid=new.ksid)
    assert m.check_chain((gen, head), third)[0] == 3
    # R15 stale prev, R16 fork at the same gen, R17 lower gen
    stale = m.make_marker("account.remove", account_id="acct0001", gen=3, prev=m.ZERO_HEAD,
                          ts=1765000100, device_id="dev_new", ksid=new.ksid)
    for entry, pin, code in (
        (stale, (gen, head), "stale_prev"),
        (first, (gen, head), "rollback"),
        (third, (3, m.entry_hash(stale)), "fork"),
        (third, (1, m.entry_hash(first)), "gap"),
    ):
        with pytest.raises(m.CryptosuiteError) as e:
            m.check_chain(pin, entry)
        assert e.value.code == code


def test_markers_are_never_signed():
    m = cs()
    d = desktop_signer()
    with pytest.raises(m.CryptosuiteError) as e:
        d.sign_framed("account.first_device", base_obj(d, "account.first_device"))
    assert e.value.code == "unknown_kind"
    with pytest.raises(m.CryptosuiteError):
        m.make_marker("device.endorse", account_id="a", gen=1, prev=m.ZERO_HEAD, ts=1)


def test_endorse_shape_refusals():
    m = cs()
    d = desktop_signer()
    new = watch_signer("n")
    poss = _possess(new)
    good = m.tcj2_decode(m.b64u_decode(_endorse(d, new, 2, m.ZERO_HEAD, poss)["signed"]))
    m.check_statement(good)
    missing = dict(good)
    del missing["install_id"]
    extra = dict(good, note="x")
    web = dict(good, device_kind="web")
    wrong_ksid = dict(good, ksid=d.ksid)
    as_desktop = dict(good, device_kind="desktop")  # a P-256 set fails the desktop row
    for bad, code in ((missing, "shape"), (extra, "shape"), (web, "policy_refused"),
                      (wrong_ksid, "ksid_mismatch"), (as_desktop, "policy_refused")):
        with pytest.raises(m.CryptosuiteError) as e:
            m.check_statement(bad)
        assert e.value.code == code
    with pytest.raises(m.CryptosuiteError):
        d.sign_framed("device.endorse", missing)


def test_removal_cosign_uses_request_hash():
    m = cs()
    x = desktop_signer("x")
    y = desktop_signer("y")
    req = base_obj(x, "device.remove_request", by_did="dev_x", removed_did="dev_z",
                   removed_ksid=watch_signer("z").ksid, at=1765000000, expires_at=1765086400,
                   nonce="n0000001")
    req_env = x.sign_framed("device.remove_request", req)
    req_bytes = m.b64u_decode(req_env["signed"])
    removed = {
        "account_id": "acct0001", "at": 1765000000, "by_did": "dev_x", "by_ksid": x.ksid,
        "cosigned_at": 1765000500, "cosigned_by_did": "dev_y", "cosigned_by_ksid": y.ksid,
        "expires_at": 1765086400, "gen": 5, "kind": "device.removed", "nonce": "n0000001",
        "prev": m.ZERO_HEAD, "removed_did": "dev_z", "removed_ksid": req["removed_ksid"],
        "req_hash": m.entry_hash(req_bytes), "sig_kids": y.key_set.signing_kids,
        "ts": 1765000500, "v": 2,
    }
    env = y.sign_framed("device.removed", removed)
    got = m.verify_framed("device.removed", env, y.key_set, "desktop")
    assert got["req_hash"] == m.entry_hash(req_bytes)
    # X's key set is not the signer of device.removed
    with pytest.raises(m.CryptosuiteError):
        m.verify_framed("device.removed", env, x.key_set, "desktop")
    with pytest.raises(m.CryptosuiteError) as e:
        y.sign_framed("device.removed", dict(removed, cosigned_by_did="dev_x"))
    assert e.value.code == "shape"


def test_rotation_never_drops_a_class():
    """N4 / R20, R21: a rotation may not drop ML-DSA or the KEM."""
    m = cs()
    d = desktop_signer()
    keys = d.key_set.obj["keys"]
    no_pq = m.KeySet.parse({"keys": [k for k in keys if k["alg"] != "ml-dsa-65"], "v": 2})
    no_kem = m.KeySet.parse({"keys": [k for k in keys if k["use"] != "kem"], "v": 2})
    replaced = desktop_signer("r").key_set
    m.check_rotation(d.key_set, replaced)
    swapped = desktop_signer("s").key_set  # a phone set rotating to the desktop shape
    with pytest.raises(m.CryptosuiteError) as e:
        m.check_rotation(watch_signer("p").key_set, swapped)
    assert e.value.code == "policy_refused"
    for new in (no_pq, no_kem):
        with pytest.raises(m.CryptosuiteError) as e:
            m.check_rotation(d.key_set, new)
        assert e.value.code == "policy_refused"


def test_pairing_macs():
    m = cs()
    a = m.key_mac(SECRET, "acct0001", "dev_new", "watch", "inst_new", "ks1_aaaa")
    assert a == m.key_mac(SECRET, "acct0001", "dev_new", "watch", "inst_new", "ks1_aaaa")
    # R26: key set swapped under an unchanged key_mac
    assert not m.mac_equal(a, m.key_mac(SECRET, "acct0001", "dev_new", "watch", "inst_new", "ks1_bbbb"))
    assert not m.mac_equal(a, m.key_mac(SECRET ^ 1, "acct0001", "dev_new", "watch", "inst_new", "ks1_aaaa"))
    c = m.confirm_mac(SECRET, "acct0001", "ks1_aaaa", "0" * 64, 2, "1" * 64)
    assert not m.mac_equal(c, m.confirm_mac(SECRET, "acct0001", "ks1_aaaa", "0" * 64, 3, "1" * 64))
    with pytest.raises(m.CryptosuiteError):
        m.key_mac(1 << 60, "acct0001", "d", "watch", "i", "ks1_a")
