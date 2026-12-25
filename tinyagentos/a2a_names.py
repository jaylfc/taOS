"""The signed list of agent names the controller sends to taOSmd (tsk-rgrmbh).

taOSmd resolves a message's recipient names to permanent ids, so it must know
that ``taos-dev``, ``@taos-dev`` and the permanent id are one agent. The
registry of the controller owns the names; this module builds the list and
hands it to taOSmd over ``POST /a2a/names``.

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
                              "signature": <base64url of the Ed25519 sig>}]}
    payload = {"typ": "taos-a2a-names", "iss": "taos-registry", "aud": <bus id>,
               "revision": <int>, "iat": <int>,
               "agents": [{"agent_id": <canonical_id>, "names": [<name>, ...]}]}

A name that equals the permanent id of ANY other agent in the registry (active,
suspended, revoked or rejected) is left out of the list and logged once: old
mail of a removed agent must not reach somebody who later takes its id.
"""

from __future__ import annotations

import base64
import json
import logging
import time
from typing import Optional

logger = logging.getLogger(__name__)

LIST_TYP = "taos-a2a-names"
REGISTRY_ISS = "taos-registry"

# The registry_meta key holding the revision of the last list sent.
_REVISION_KEY = "a2a_names_last_revision"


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
    """The form taOSmd stores a name under: no leading @, case-folded."""
    return name.lstrip("@").casefold()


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


def filter_colliding_names(registry_rows: list[dict]) -> list[dict]:
    """Build the agent/name entries, dropping names that collide with another
    agent's permanent id.

    *registry_rows* is the full registry (every status), as ``list_all()``
    returns it. For each ACTIVE agent, its permanent id is always a name, and
    so is every non-empty handle and display name. A name (compared without a
    leading ``@`` and case-folded) that equals the permanent id of ANY other
    agent, active or not, is left out and logged once.

    Returns ``[{"agent_id": ..., "names": [...]}, ...]`` for active agents only,
    in registry order.
    """
    # Every permanent id in the registry, normalised, mapped to its owner.
    all_ids: dict[str, str] = {}
    for row in registry_rows:
        cid = row.get("canonical_id") or ""
        if cid:
            all_ids.setdefault(_normalise_name(cid), cid)

    # A name is unique across the whole list: handles are unique among active
    # agents by the registry index, but display names are not, and taOSmd
    # refuses a list that gives one name to two agents. The first active agent
    # (registry order) to claim a normalised name keeps it; a later agent that
    # would repeat it loses that name, never the list.
    claimed: dict[str, str] = {}

    entries: list[dict] = []
    for row in registry_rows:
        if row.get("status") != "active":
            continue
        cid = row.get("canonical_id") or ""
        if not cid:
            continue
        own_norm = _normalise_name(cid)
        names: list[str] = [cid]  # the permanent id always counts as a name
        seen = {own_norm}
        claimed.setdefault(own_norm, cid)
        for field in ("handle", "display_name"):
            value = (row.get(field) or "").strip()
            if not value:
                continue
            norm = _normalise_name(value)
            if norm in seen:
                continue
            # A name that is the permanent id of any OTHER agent is left out.
            owner = all_ids.get(norm)
            if owner is not None and owner != cid:
                logger.warning(
                    "a2a-names: name %r of agent %r equals the permanent id of "
                    "another agent and is left out of the list",
                    value,
                    cid,
                )
                continue
            # A name another active agent already claimed is left out, so the
            # list never gives one name to two agents.
            first = claimed.get(norm)
            if first is not None and first != cid:
                logger.warning(
                    "a2a-names: name %r of agent %r is already given to agent "
                    "%r and is left out of the list",
                    value,
                    cid,
                    first,
                )
                continue
            claimed[norm] = cid
            seen.add(norm)
            names.append(value)
        entries.append({"agent_id": cid, "names": names})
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

# ---------------------------------------------------------------------------
# Sending the list to taOSmd (tsk-rgrmbh)
# ---------------------------------------------------------------------------

# Retry backoff when taOSmd is not reachable: 1, 2, 5, 15 s, then every 60 s.
_RETRY_BACKOFF_S = (1, 2, 5, 15)
_RETRY_FLOOR_S = 60


class NameListSender:
    """Builds the signed name list from the registry and sends it to taOSmd.

    The registry is the owner of names; this is the one place that turns the
    registry into the signed ``taos-a2a-names`` list and hands it over. The
    registry private key is loaded only to sign and never leaves the process.

    *registry* is an :class:`AgentRegistryStore`; *private_key_pem* is the
    registry signing key; *bus_url* is the taOSmd base URL; *bus_id* is the
    logical bus id (the payload ``aud``); *http_post* is an injectable
    ``async (url, body) -> (status, body_dict)`` for tests.
    """

    def __init__(
        self,
        *,
        registry,
        private_key_pem: bytes,
        bus_url: str,
        bus_id: str,
        http_post=None,
        clock=None,
    ) -> None:
        self._registry = registry
        self._private_key_pem = private_key_pem
        self._bus_url = bus_url.rstrip("/")
        self._bus_id = bus_id
        self._http_post = http_post or _default_http_post
        self._clock = clock or time.time
        # The last revision taOSmd answered 400 for. A 400 is logged once and
        # not retried until the list changes, so we remember the content we
        # already reported (its sha256) and stay quiet about the same list.
        self._last_refused_sha: Optional[str] = None

    # -- building ---------------------------------------------------------

    async def build(self) -> dict:
        """Return the signed outer object for the CURRENT registry state.

        The revision is ``max(last_sent + 1, now)`` from the registry database,
        so a list sent after a restore from an old copy goes ahead by itself.
        """
        rows = await self._registry.list_all()  # every status, for the collision rule
        agents = filter_colliding_names(rows)
        last = await get_last_revision(self._registry)
        revision = next_revision(last, now=int(self._clock()))
        payload = build_payload(agents, revision=revision, bus_id=self._bus_id)
        return sign_name_list(payload, self._private_key_pem)

    # -- sending ----------------------------------------------------------

    async def send_once(self) -> dict:
        """Build and send one list. Returns an outcome dict, never raises.

        Outcome ``{"status": ...}`` where status is one of:
          ``accepted``  -- taOSmd took it (200)
          ``resent``    -- 409, resent once with the held revision + 1
          ``refused``   -- 400, logged once, not retried until the list changes
          ``no_route``  -- 404, an older taOSmd; quiet, look again later
          ``unreachable`` -- taOSmd down; the caller retries on its backoff
        """
        signed = await self.build()
        return await self._deliver(signed)

    async def _deliver_ok(self, revision: int) -> None:
        """Record *revision* as the last accepted one (taOSmd answered 200)."""
        await set_last_revision(self._registry, revision)
        self._last_refused_sha = None

    async def _deliver(self, signed: dict) -> dict:
        url = f"{self._bus_url}/a2a/names"
        try:
            status, body = await self._http_post(url, signed)
        except Exception as exc:  # noqa: BLE001 - unreachable is a normal state
            logger.warning("a2a-names: taOSmd not reachable (%s); will retry", exc)
            return {"status": "unreachable"}

        if status == 200:
            revision = signed_payload_revision(signed)
            await set_last_revision(self._registry, revision)
            self._last_refused_sha = None
            return {"status": "accepted", "response": body}

        if status == 409:
            # taOSmd holds a higher revision than we sent. Resend ONCE with
            # max(held + 1, now); if that also 409s, give up (the next list
            # change will carry a fresh revision).
            held = body.get("held_revision") if isinstance(body, dict) else None
            if not isinstance(held, int):
                logger.warning("a2a-names: 409 without a held_revision; not retrying")
                return {"status": "refused", "response": body}
            await set_last_revision(self._registry, max(held, 0))
            again = await self.build()  # build() now uses max(held+1, now)
            try:
                status2, body2 = await self._http_post(url, again)
            except Exception as exc:  # noqa: BLE001
                logger.warning("a2a-names: resend not reachable (%s); will retry", exc)
                return {"status": "unreachable"}
            if status2 == 200:
                revision = signed_payload_revision(again)
                await set_last_revision(self._registry, revision)
                self._last_refused_sha = None
                return {"status": "resent", "response": body2}
            return {"status": "refused", "response": body2}

        if status == 400:
            # Log once with the reason, show in the health report, do not retry
            # until the list changes.
            sha = _payload_sha(signed)
            if sha != self._last_refused_sha:
                reason = body.get("error") if isinstance(body, dict) else str(body)
                logger.warning("a2a-names: taOSmd refused the list (400): %s", reason)
                self._last_refused_sha = sha
            return {"status": "refused", "response": body}

        if status == 404:
            # An older taOSmd without the route: quiet, look again at the next
            # start of taOSmd or once an hour.
            logger.info("a2a-names: taOSmd has no /a2a/names route (404); will look again later")
            return {"status": "no_route"}

        logger.warning("a2a-names: taOSmd answered %s", status)
        return {"status": "refused", "response": body}

    async def run_until_accepted(self, *, max_attempts: int = 4) -> dict:
        """Send with the 1, 2, 5, 15 s backoff, then give up (never block).

        Used at start and after a list change. Returns the last outcome.
        """
        outcome = {"status": "unreachable"}
        for attempt in range(max_attempts):
            outcome = await self.send_once()
            if outcome["status"] in ("accepted", "resent", "refused", "no_route"):
                return outcome
            if attempt < max_attempts - 1:
                import asyncio
                await asyncio.sleep(_RETRY_BACKOFF_S[min(attempt, len(_RETRY_BACKOFF_S) - 1)])
        return outcome


def signed_payload_revision(signed: dict) -> int:
    """The revision inside a signed outer object (for the registry record)."""
    import base64 as _b64

    payload_b64 = signed["payload"]
    pad = "=" * (-len(payload_b64) % 4)
    payload = json.loads(_b64.urlsafe_b64decode(payload_b64 + pad))
    return int(payload["revision"])


def _payload_sha(signed: dict) -> str:
    import hashlib

    return hashlib.sha256(signed["payload"].encode()).hexdigest()


async def _default_http_post(url: str, body: dict) -> tuple:
    """POST *body* to *url*, returning ``(status, body_dict)``.

    Never raises on an HTTP error status; a transport error is raised so the
    caller can treat taOSmd as unreachable.
    """
    import httpx

    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.post(url, json=body)
    try:
        parsed = resp.json()
    except ValueError:
        parsed = {"error": resp.text[:200]}
    return resp.status_code, parsed


# ---------------------------------------------------------------------------
# Wiring: send at start and on registry changes (tsk-rgrmbh)
# ---------------------------------------------------------------------------


def make_sender(
    *,
    registry,
    private_key_pem: bytes,
    config=None,
    http_post=None,
):
    """Build a :class:`NameListSender` from the app wiring.

    The bus URL is the taOSmd base (``TAOS_A2A_BUS_URL`` or the default, the
    same place the bus proxy reads it); the bus id is the configured logical
    bus id (``TAOS_A2A_BUS_ID`` or ``config.a2a.bus_id``). Returns ``None``
    when there is no bus id, because a list with an empty ``aud`` could never
    be accepted and would only churn.
    """
    from tinyagentos.a2a_bus_access import _bus_url
    from tinyagentos.human_assertion import configured_bus_id

    bus_id = configured_bus_id(config)
    if not bus_id:
        return None
    return NameListSender(
        registry=registry,
        private_key_pem=private_key_pem,
        bus_url=_bus_url(),
        bus_id=bus_id,
        http_post=http_post,
    )


async def send_names_at_startup(app) -> None:
    """Send the current name list once at start; never blocks, never raises.

    Called as a supervised background task. A registry with no active agents
    still sends an (empty) list so taOSmd knows the controller is current.
    """
    registry = getattr(app.state, "agent_registry_store", None)
    keypair = getattr(app.state, "agent_registry_keypair", None)
    if registry is None or keypair is None:
        return
    sender = make_sender(
        registry=registry,
        private_key_pem=keypair[0],
        config=getattr(app.state, "config", None),
    )
    if sender is None:
        return
    # One attempt now; the retry loop owns the backoff when taOSmd is down.
    try:
        outcome = await sender.send_once()
    except Exception:  # noqa: BLE001 - startup must never be blocked by this
        logger.exception("a2a-names: the startup send raised")
        return
    if outcome.get("status") == "unreachable":
        _create_retry_loop(app, sender)


def _create_retry_loop(app, sender) -> None:
    """Retry on the 1, 2, 5, 15 s then 60 s backoff until accepted or changed."""
    import asyncio

    from tinyagentos.task_utils import _create_supervised_task

    async def _loop():
        for delay in (*_RETRY_BACKOFF_S, None):
            await asyncio.sleep(delay if delay is not None else _RETRY_FLOOR_S)
            outcome = await sender.send_once()
            if outcome.get("status") in ("accepted", "resent", "refused", "no_route"):
                return

    _create_supervised_task(_loop(), app.state._background_tasks)
