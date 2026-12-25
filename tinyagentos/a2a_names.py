"""The signed list of agent names the controller sends to taOSmd (tsk-rgrmbh).

taOSmd resolves a message's recipient names to permanent ids, so it must know
that ``taos-dev``, ``@taos-dev`` and the permanent id are one agent. The
registry of the controller owns the names; this module builds the list and
hands it to the sender (``tinyagentos/a2a_names_sender.py``), which posts it
to taOSmd over ``POST /a2a/names``.

The list is a standard JWS (``{"v": 1, "payload": <base64url>, "signatures":
[...]}``) signed with the registry Ed25519 key, the same key that signs agent
tokens. The payload carries ``typ`` ``taos-a2a-names``, ``iss`` ``taos-registry``
and ``aud`` = the bus id, and NO ``sub``: ``sub`` is what makes a token, so a
list that carried one could be turned into a token, and the taOSmd side refuses
a payload with ``sub`` outright.

The private key never leaves the process: it is loaded from the registry key
file only to sign, and only the public half is ever exposed.

Wire form (matches taOSmd ``a2a_delivery.read_name_list`` and its test vectors):

    outer  = {"v": 1,
              "payload": <base64url of the payload json>,
              "signatures": [{"alg": "EdDSA",
                              "protected": <base64url of {"alg": "EdDSA"}>,
                              "signature": <base64url of the Ed25519 sig>}]
    payload = {"typ": "taos-a2a-names", "iss": "taos-registry", "aud": <bus id>,
               "revision": <int>, "iat": <int>,
               "agents": [{"agent_id": <canonical_id>, "names": [<name>, ...]}]

Name selection (tsk-rgrmbh rework). Handles come before display names, in two
passes: first every active agent's permanent id and handle, then the display
names. An older active agent whose DISPLAY name happens to be another agent's
handle must not steal that handle, or that agent's mail goes to the wrong one.
A display name two active agents share, or one that equals any other agent's
handle or permanent id, is given to NOBODY: first-come is a guess. A name that
taOSmd would refuse (over its length limit, not printable, empty after the @,
spaces around it, or reading as a human id) is left out by the same rules and
warned once; an agent whose permanent id itself is bad is left out whole.
"""

from __future__ import annotations

import base64
import json
import logging
import time
import unicodedata
from typing import Optional

logger = logging.getLogger(__name__)

LIST_TYP = "taos-a2a-names"
REGISTRY_ISS = "taos-registry"

# The registry_meta key holding the revision of the last list sent.
_REVISION_KEY = "a2a_names_last_revision"

# taOSmd refuses a name over this many characters (a2a_delivery.MAX_NAME_CHARS)
# and a name that reads as a human id after NFKC + casefold (registry_auth).
_MAX_NAME_CHARS = 200
_HUMAN_PREFIX = "human:"


async def ensure_registry_meta(conn) -> None:
    """Add the registry_meta key/value table (tsk-rgrmbh migration v11).

    Holds registry-wide scalar state that is not about any one agent; the one
    key today is ``a2a_names_last_revision``. A restored old copy has no row,
    so the next revision comes from the clock. Idempotent: CREATE TABLE IF
    NOT EXISTS. Lives here, not in the store, so the store stays under its
    size baseline; the store's _post_init calls it on every init.
    """
    await conn.execute(
        "CREATE TABLE IF NOT EXISTS registry_meta ("
        "key TEXT PRIMARY KEY, value TEXT NOT NULL)"
    )
    await conn.commit()


async def get_last_revision(store) -> Optional[int]:
    """The revision of the last name list this controller sent, or None.

    None means "never sent" (or a registry restored from a copy that predates
    the row), so the next revision is computed from the clock.
    """
    db = getattr(store, "_db", None)
    if db is None:
        return None
    cur = await db.execute(
        "SELECT value FROM registry_meta WHERE key = ?", (_REVISION_KEY,)
    )
    row = await cur.fetchone()
    if not row:
        return None
    try:
        return int(row[0])
    except (TypeError, ValueError):
        return None


async def set_last_revision(store, revision: int) -> None:
    """Record *revision* as the last list sent (insert or replace)."""
    db = getattr(store, "_db", None)
    if db is None:
        raise RuntimeError("registry store has no database")
    async with store._write_lock:
        await db.execute(
            "INSERT INTO registry_meta (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (_REVISION_KEY, str(int(revision))),
        )
        await db.commit()


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _normalise_name(name: str) -> str:
    """The form taOSmd stores a name under: no leading @, case-folded.

    The same rule as taOSmd ``mentions._normalise_handle``.
    """
    return name.lstrip("@").casefold()


def _name_is_bad(value) -> bool:
    """True when taOSmd's ``_clean_name`` would refuse *value*.

    Mirrors ``taosmd/a2a_delivery._clean_name`` with ``is_human`` always False
    (the controller builds from its own registry, so there is no human check
    to run): a name must be printable text of at most ``_MAX_NAME_CHARS``
    characters, non-empty after stripping, with no spaces around it, and must
    not read as a human id (a ``human:`` prefix after NFKC + casefold, which
    catches ``human:jay``, ``HUMAN:jay`` and full-width forms).
    """
    if not isinstance(value, str) or len(value) > _MAX_NAME_CHARS or not value.isprintable():
        return True
    name = _normalise_name(value)
    if not name.strip() or name != name.strip():
        return True
    bare = unicodedata.normalize("NFKC", value).lstrip("@")
    if bare.startswith(_HUMAN_PREFIX):
        return True
    if unicodedata.normalize("NFKC", bare).casefold().startswith(_HUMAN_PREFIX):
        return True
    return False


def build_payload(
    agents: list[dict],
    *,
    revision: int,
    bus_id: str,
    iat: Optional[int] = None,
) -> dict:
    """Return the unsigned payload dict for the name list.

    *agents* is a list of ``{"agent_id": ..., "names": [...]}`` already
    filtered by :func:`filter_colliding_names`. ``iat`` defaults to now.
    """
    return {
        "typ": LIST_TYP,
        "iss": REGISTRY_ISS,
        "aud": bus_id,
        "revision": int(revision),
        "iat": int(time.time()) if iat is None else int(iat),
        "agents": agents,
    }


def sign_name_list(payload: dict, private_key_pem: bytes) -> dict:
    """Return the signed outer object ``{"v", "payload", "signatures"}``.

    Signs the standard JWS input ``<protected_b64>.<payload_b64>`` with the
    registry Ed25519 key. The private key is used here and nowhere else; it is
    never returned, logged or stored.
    """
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    private_key = load_pem_private_key(private_key_pem, password=None)
    payload_b64 = _b64url(
        json.dumps(payload, separators=(",", ":"), sort_keys=False).encode()
    )
    protected = _b64url(json.dumps({"alg": "EdDSA"}, separators=(",", ":")).encode())
    signature = _b64url(private_key.sign(f"{protected}.{payload_b64}".encode()))
    return {
        "v": 1,
        "payload": payload_b64,
        "signatures": [
            {"alg": "EdDSA", "protected": protected, "signature": signature}
        ],
    }


def decode_payload(signed: dict) -> dict:
    """The payload dict inside a signed outer object."""
    payload_b64 = signed["payload"]
    pad = "=" * (-len(payload_b64) % 4)
    return json.loads(base64.urlsafe_b64decode(payload_b64 + pad))


def signed_payload_revision(signed: dict) -> int:
    """The revision inside a signed outer object (for the registry record)."""
    return int(decode_payload(signed)["revision"])


def filter_colliding_names(
    registry_rows: list[dict], *, warned: Optional[set] = None
) -> list[dict]:
    """Build the agent/name entries for the list, in two passes.

    *registry_rows* is the full registry (every status), as ``list_all()``
    returns it. Pass one claims every ACTIVE agent's permanent id (always a
    name) and handle; pass two claims the display names, once every handle is
    settled, so a display name can never steal a handle. Returns
    ``[{"agent_id": ..., "names": [...]}, ...]`` for active agents only, in
    registry order.

    A name is left out, and warned once per (agent, name) pair, when taOSmd
    would refuse it, when it equals the permanent id of any other agent
    (active, suspended, revoked or rejected), when it is already given to
    another active agent, when it is a display name equal to the handle of a
    suspended agent, or when it is a display name two active agents share
    (given to nobody: first-come is a guess that can misroute mail). *warned*,
    when given, is a set the caller keeps across builds so the warning fires
    once per pair, not on every build.
    """
    if warned is None:
        warned = set()

    def warn(cid: str, value: str, message: str) -> None:
        key = (cid, value)
        if key in warned:
            return
        warned.add(key)
        logger.warning("a2a-names: %s", message)

    # The permanent id of ANY agent (any status), normalised, mapped to owner.
    all_ids: dict[str, str] = {}
    for row in registry_rows:
        cid = row.get("canonical_id") or ""
        if cid:
            all_ids.setdefault(_normalise_name(cid), cid)

    active = [r for r in registry_rows if r.get("status") == "active"]

    # Pass one: permanent ids and handles, the names mail is addressed by.
    claimed: dict[str, str] = {}
    entries: list[dict] = []
    by_cid: dict[str, dict] = {}
    for row in active:
        cid = row.get("canonical_id") or ""
        if not cid:
            continue
        if _name_is_bad(cid):
            warn(cid, cid, "permanent id is not a valid name; the agent is left out of the list")
            continue
        own = _normalise_name(cid)
        names = [cid]
        seen = {own}
        claimed.setdefault(own, cid)
        # Not trimmed: a name with spaces around it is refused by taOSmd, and a
        # trimmed one could take the name of another agent.
        handle = row.get("handle") or ""
        if handle.strip():
            norm = _normalise_name(handle)
            if norm not in seen:
                if _name_is_bad(handle):
                    warn(cid, handle, "handle %r is not a valid name and is left out of the list" % handle)
                else:
                    owner = all_ids.get(norm)
                    if owner is not None and owner != cid:
                        warn(cid, handle, "handle %r of agent %r equals the permanent id of another agent and is left out of the list" % (handle, cid))
                    elif norm in claimed and claimed[norm] != cid:
                        warn(cid, handle, "handle %r of agent %r is already given to agent %r and is left out of the list" % (handle, cid, claimed[norm]))
                    else:
                        claimed[norm] = cid
                        seen.add(norm)
                        names.append(handle)
        entry = {"agent_id": cid, "names": names}
        entries.append(entry)
        by_cid[cid] = {"entry": entry, "seen": seen}

    # A suspended agent can come back: its handle is not free as a display name.
    # A bad handle would be left out then too, so it keeps no name from others.
    for row in registry_rows:
        handle = row.get("handle") or ""
        if row.get("status") == "suspended" and handle.strip() and not _name_is_bad(handle):
            claimed.setdefault(_normalise_name(handle), row.get("canonical_id") or "")

    # How many active agents carry each normalised display name. A name two of
    # them share is given to nobody, not to the first one.
    display_counts: dict[str, int] = {}
    for row in active:
        cid = row.get("canonical_id") or ""
        if cid not in by_cid:
            continue
        dn = row.get("display_name") or ""
        if dn.strip() and not _name_is_bad(dn):
            norm = _normalise_name(dn)
            display_counts[norm] = display_counts.get(norm, 0) + 1

    # Pass two: display names, after every handle is settled.
    for row in active:
        cid = row.get("canonical_id") or ""
        slot = by_cid.get(cid)
        if slot is None:
            continue
        dn = row.get("display_name") or ""
        if not dn.strip():
            continue
        norm = _normalise_name(dn)
        if norm in slot["seen"]:
            continue
        if _name_is_bad(dn):
            warn(cid, dn, "display name %r is not a valid name and is left out of the list" % dn)
        elif display_counts.get(norm, 0) >= 2:
            warn(cid, dn, "display name %r of agent %r is shared with another agent and is given to nobody, left out of the list" % (dn, cid))
        else:
            owner = all_ids.get(norm)
            if owner is not None and owner != cid:
                warn(cid, dn, "display name %r of agent %r equals the permanent id of another agent and is left out of the list" % (dn, cid))
            elif norm in claimed and claimed[norm] != cid:
                warn(cid, dn, "display name %r of agent %r is already given to agent %r and is left out of the list" % (dn, cid, claimed[norm]))
            else:
                claimed[norm] = cid
                slot["seen"].add(norm)
                slot["entry"]["names"].append(dn)

    return entries


def next_revision(last_sent: Optional[int], *, now: Optional[int] = None) -> int:
    """``max(last_sent + 1, unix seconds)``.

    A registry restored from an old copy has no *last_sent* (or a stale one),
    so the revision jumps to the current time; the 409 that names the revision
    taOSmd holds is the second line of defence.
    """
    now = int(time.time()) if now is None else int(now)
    if last_sent is None:
        return now
    return max(int(last_sent) + 1, now)