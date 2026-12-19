"""Roster statement shapes, the gen/prev chain and unsigned server markers.

Pure functions only: no routes, no storage. The roster is an append-only log;
each entry names the SHA-256 of the previous entry's bytes (`prev`) and an
integer `gen` that rises by one. `check_chain` does NOT verify signatures:
call `verify_framed` on a signed entry first.
"""
from __future__ import annotations

import hashlib
import re

from .errors import refuse
from .keyset import KeySet
from .policy import check_device_policy
from .registry import FORMAT_V, MARKER_KINDS, version_ok
from .tcj2 import tcj2_decode, tcj2_encode

ZERO_HEAD = "0" * 64
_HEX64 = re.compile(r"[0-9a-f]{64}")

COMMON = frozenset({"v", "kind", "account_id", "ts", "by_did", "by_ksid", "sig_kids"})
CHAIN = frozenset({"gen", "prev"})
_REQ = frozenset({"removed_did", "removed_ksid", "at", "expires_at", "nonce"})
_NEW_DEVICE = frozenset({"device_id", "install_id", "device_kind", "key_set", "ksid"})

SHAPES = {
    "device.possess": COMMON | _NEW_DEVICE,  # plus exactly one of request_id, ticket_id
    "device.endorse": COMMON | CHAIN | _NEW_DEVICE | {"request_id", "possess_hash"},
    "device.remove_request": COMMON | _REQ,
    "device.removed": COMMON | CHAIN | _REQ
    | {"req_hash", "cosigned_by_did", "cosigned_by_ksid", "cosigned_at"},
    "device.rotate": COMMON | CHAIN | {"device_id", "old_ksid", "key_set", "ksid", "possess_hash"},
}
CHAINED = frozenset(k for k, f in SHAPES.items() if "gen" in f)
MARKER_FIELDS = frozenset({"v", "kind", "account_id", "gen", "prev", "ts", "device_id", "ksid"})

# The field naming the signer's key set, per kind (default by_ksid). In
# device.removed, by_* name the requester X and the co-signer Y signs.
SIGNER_FIELD = {"device.removed": "cosigned_by_ksid"}

_INTS = frozenset({"v", "ts", "gen", "at", "expires_at", "cosigned_at"})
_HASHES = frozenset({"prev", "possess_hash", "req_hash"})


def signer_field(kind: str) -> str:
    return SIGNER_FIELD.get(kind, "by_ksid") if isinstance(kind, str) else "by_ksid"


def entry_hash(entry_bytes: bytes) -> str:
    return hashlib.sha256(entry_bytes).hexdigest()


def _types(obj: dict, only=None) -> None:
    for k, v in obj.items():
        if only is not None and k not in only:
            continue
        if k in _INTS:
            ok = type(v) is int and v >= 0
        elif k in _HASHES:
            ok = isinstance(v, str) and bool(_HEX64.fullmatch(v))
        elif k == "key_set":
            ok = isinstance(v, dict)
        elif k == "sig_kids":
            ok = isinstance(v, list) and all(isinstance(x, str) for x in v)
        else:
            ok = isinstance(v, str) and v != ""
        if not ok:
            raise refuse("shape", f"field {k!r} has the wrong type")
    if "gen" in obj and obj["gen"] < 1:
        raise refuse("shape", "gen starts at 1")
    if not version_ok(obj.get("v")):
        raise refuse("version_refused", "statement version outside the compiled range")


def _embedded_set(obj: dict) -> None:
    ks = KeySet.parse(obj["key_set"])
    if ks.ksid != obj["ksid"]:
        raise refuse("ksid_mismatch", "ksid does not name the embedded key set")
    if "device_kind" in obj:
        check_device_policy(ks, obj["device_kind"], roster=True)


def check_statement(obj: dict) -> None:
    """Exact field set, field types and the shape rules for a 2.6 statement.

    Kinds without a fixed shape need the common fields and may add their own."""
    if not isinstance(obj, dict) or not isinstance(obj.get("kind"), str):
        raise refuse("shape", "a statement is an object with a string kind")
    kind = obj["kind"]
    shape = SHAPES.get(kind)
    keys = set(obj)
    if shape is None:
        if not COMMON <= keys or keys & CHAIN:
            raise refuse("shape", f"{kind} needs the common signed fields and no chain fields")
    elif kind == "device.possess":
        extra = keys - shape
        if extra not in ({"request_id"}, {"ticket_id"}) or not shape <= keys:
            raise refuse("shape", "device.possess fields (with one of request_id, ticket_id)")
    elif keys != shape:
        raise refuse("shape", f"{kind} has exactly: " + ", ".join(sorted(shape)))
    _types(obj, only=COMMON if shape is None else None)
    if shape is not None and "key_set" in obj:
        _embedded_set(obj)
    if kind == "device.rotate" and obj["old_ksid"] != obj["by_ksid"]:
        raise refuse("shape", "a rotation is signed by the old key set")
    if kind in ("device.remove_request", "device.removed"):
        if obj["expires_at"] <= obj["at"] or obj["removed_did"] == obj["by_did"]:
            raise refuse("shape", "removal window or requester invalid")
    if kind == "device.removed":
        if obj["cosigned_by_did"] in (obj["by_did"], obj["removed_did"]):
            raise refuse("shape", "the co-signer is a third device")


def make_marker(kind: str, *, account_id: str, gen: int, prev: str, ts: int, **fields) -> bytes:
    """TCJ2 bytes of an unsigned server marker (never an endorsement)."""
    if kind not in MARKER_KINDS:
        raise refuse("unknown_kind", f"{kind!r} is not a marker kind")
    obj = dict(fields, v=FORMAT_V, kind=kind, account_id=account_id, gen=gen, prev=prev, ts=ts)
    _check_marker(obj)
    return tcj2_encode(obj)


def _check_marker(obj: dict) -> None:
    if set(obj) != MARKER_FIELDS:
        raise refuse("shape", "a marker has exactly: " + ", ".join(sorted(MARKER_FIELDS)))
    _types(obj)


def check_chain(pin, entry_bytes: bytes):
    """Accept the next log entry against a pinned (gen, head), or None for an
    empty log. Returns the new (gen, head). Refuses rollback, forks, gaps and
    a stale prev."""
    obj = tcj2_decode(entry_bytes)
    kind = obj.get("kind")
    if not isinstance(kind, str):
        raise refuse("not_log_entry", "an entry has a string kind")
    if kind in MARKER_KINDS:
        _check_marker(obj)
    elif kind in CHAINED:
        check_statement(obj)
    else:
        raise refuse("not_log_entry", f"{kind!r} is not a log entry")
    gen, prev, h = obj["gen"], obj["prev"], entry_hash(entry_bytes)
    pgen, phead = pin if pin is not None else (0, ZERO_HEAD)
    if gen < pgen:
        raise refuse("rollback", f"gen {gen} is below the pinned {pgen}")
    if gen == pgen:
        if h == phead:
            return (pgen, phead)
        raise refuse("fork", f"a different entry at the pinned gen {gen}")
    if gen > pgen + 1:
        raise refuse("gap", f"gen {gen} skips past {pgen + 1}")
    if prev != phead:
        raise refuse("stale_prev", "prev is not the pinned head")
    return (gen, h)
