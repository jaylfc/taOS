"""The compiled policy tables applied to key sets and signers.

- `check_device_policy`: a key set must fit its device kind's row exactly.
- `check_signer_rights`: what a signer of a given kind and custody may sign.
- `check_rotation`: a rotation never drops an algorithm class or the KEM.
"""
from __future__ import annotations

from .errors import CryptosuiteError, refuse
from .keyset import KeySet
from .registry import ALGS, CLASSICAL_SIG_ALGS, DEVICE_TABLE, KINDS


def device_rows(device_kind) -> tuple:
    rows = DEVICE_TABLE.get(device_kind) if isinstance(device_kind, str) else None
    if rows is None:
        raise refuse("policy_refused", f"unknown device kind {device_kind!r}")
    return rows


def is_roster_kind(device_kind) -> bool:
    return device_rows(device_kind)[0].roster


def check_device_policy(ks: KeySet, device_kind: str, roster: bool = True) -> None:
    """Refuse a key set that does not fit one compiled row for its kind.

    `roster=True` is the account roster; `roster=False` is a streaming
    engine's own device list, the only place a `web`/`page` set may live."""
    first = None
    for row in device_rows(device_kind):
        try:
            _check_row(ks, device_kind, row, roster)
            return
        except CryptosuiteError as exc:
            first = first or exc
    raise first


def _check_row(ks: KeySet, device_kind: str, row, roster: bool) -> None:
    if row.roster != roster:
        where = "the account roster" if roster else "an engine device list"
        raise refuse("policy_refused", f"device kind {device_kind!r} is not allowed in {where}")
    algs = ks.algs
    classical = [a for a in algs if a in CLASSICAL_SIG_ALGS]
    if classical != [row.classical]:
        raise refuse("policy_refused", f"{device_kind} signs with {row.classical}")
    if ks.entry(row.classical)["custody"] not in row.classical_custody:
        raise refuse("policy_refused", f"{device_kind} classical key custody must be "
                     + "/".join(sorted(row.classical_custody)))
    if roster and any(e["custody"] == "page" for e in ks.obj["keys"]):
        raise refuse("policy_refused", "page-held keys are never account roster members")
    has_mldsa = "ml-dsa-65" in algs
    if row.mldsa == "required" and not has_mldsa:
        raise refuse("policy_refused", f"{device_kind} requires ml-dsa-65")
    if row.mldsa == "absent" and has_mldsa:
        raise refuse("policy_refused", f"{device_kind} has no ml-dsa-65 row")
    has_kem = "xwing-d06" in algs
    if row.kem == "required" and not has_kem:
        raise refuse("policy_refused", f"{device_kind} requires an xwing-d06 key")


def check_signer_rights(kind: str, ks: KeySet, device_kind: str, roster: bool | None = None) -> None:
    """Refuse a signature kind the signer may not make (compiled kind table)."""
    spec = KINDS.get(kind) if isinstance(kind, str) else None
    if spec is None:
        raise refuse("unknown_kind", f"unknown signature kind {kind!r}")
    kind_roster = is_roster_kind(device_kind)
    check_device_policy(ks, device_kind, roster=kind_roster if roster is None else roster)
    is_page = not kind_roster
    if is_page and not spec.page_may_sign:
        raise refuse("policy_refused", f"a page-held key may not sign {kind}")
    if spec.signer_kinds is not None and device_kind not in spec.signer_kinds:
        raise refuse("policy_refused", f"{device_kind} may not sign {kind}")


def _classes(ks: KeySet) -> set:
    return {ALGS[a].cls for a in ks.algs if ALGS[a].use == "sig"}


def check_rotation(old: KeySet, new: KeySet) -> None:
    """A rotation may replace keys within an algorithm and add ML-DSA. It
    never reduces the signature classes (classical, post-quantum), never
    changes the classical algorithm (so a secure-chip P-256 phone cannot
    rotate itself to a software key), and never removes the KEM."""
    missing = _classes(old) - _classes(new)
    if missing:
        raise refuse("policy_refused", "rotation drops signature class " + ", ".join(sorted(missing)))
    if old.algs & CLASSICAL_SIG_ALGS != new.algs & CLASSICAL_SIG_ALGS:
        raise refuse("policy_refused", "rotation changes the classical signing algorithm")
    if "xwing-d06" in old.algs and "xwing-d06" not in new.algs:
        raise refuse("policy_refused", "rotation removes the KEM key")
