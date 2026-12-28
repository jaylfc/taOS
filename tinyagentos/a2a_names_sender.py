"""Sending the signed agent-name list to taOSmd, and the loop that owns it.

The controller runs ONE loop, started at boot, that owns all sending of the
signed name list (tsk-rgrmbh): every 5 seconds it reads
the registry, hashes the ``agents`` list alone, and sends when the hash
differs from the last accepted one. The first pass is the send at start. That
catches every way a name can change (consent, invite, rename, adopt, revoke,
delete) without a hook in each route, and several changes at once are one
list. An idle pass writes nothing.

Send policy against taOSmd (the card's rules):

- 200: the revision is recorded; the agents hash becomes the accepted one.
- 409: the ``held_revision`` taOSmd names is used for ONE resend with
  ``max(held + 1, now)`` and is never saved to the database; a revision is
  saved only after a 200. A held revision that is a bool, below 1, or 2**53
  or above is refused and the pass retries on the backoff step.
- 400: logged once with its reason, shown in the health report, and not
  re-sent until the agents list changes (the content hash covers ``agents``
  alone, so a moving clock cannot make the same list look new).
- 404: an older taOSmd without the route; quiet, asked again once an hour.
- not reachable, or any other status: retried on the 1, 2, 5, 15 s then every
  60 s backoff, forever, until it is through.

One lock around build + send + save means two sends cannot cross. The last
outcome (accepted with time and revision, refused with reason, no route, not
reachable) is kept for the health report. The private key never leaves the
process and no key, token or full list ever reaches a log line.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from typing import Optional

from tinyagentos.a2a_names import (
    build_payload,
    decode_payload,
    filter_colliding_names,
    get_last_revision,
    next_revision,
    set_last_revision,
    sign_name_list,
    signed_payload_revision,
)

logger = logging.getLogger(__name__)

# Retry backoff when taOSmd is not reachable or answers with a server error:
# 1, 2, 5, 15 s, then every 60 s until it is through (the card's ladder).
_RETRY_BACKOFF_S = (1, 2, 5, 15)
_RETRY_FLOOR_S = 60
# An older taOSmd (404) is asked again once an hour.
_NO_ROUTE_RECHECK_S = 3600
# The loop reads the registry every 5 s.
_POLL_INTERVAL_S = 5.0
# taOSmd refuses a revision of 2**53 or above (and bools are not revisions).
_MAX_REVISION = 2**53


def agents_content_sha(entries: list[dict]) -> str:
    """The content hash of a name list: the ``agents`` list alone.

    Revision and iat change on every build, so they are NOT part of the hash;
    the same agents list under a new revision is the same list and must not be
    sent (or logged) again.
    """
    text = json.dumps(entries, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def _valid_held_revision(value) -> bool:
    """A held revision taOSmd may be asked to move past: int, not bool, 1..2**53-1."""
    if isinstance(value, bool) or not isinstance(value, int):
        return False
    return 1 <= value < _MAX_REVISION


class NameListSender:
    """Builds the signed name list from the registry and sends it to taOSmd.

    *registry* is an :class:`AgentRegistryStore`; *private_key_pem* is the
    registry signing key; *bus_url* is the taOSmd base URL; *bus_id* is the
    logical bus id (the payload ``aud``); *http_post* is an injectable
    ``async (url, body) -> (status, body_dict)`` for tests; *clock* is an
    injectable ``() -> float``.

    ``last_outcome`` holds the last non-idle outcome for the health report.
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
        # One lock around build + send + save, so two sends cannot cross.
        self._lock = asyncio.Lock()
        # Warn once per (agent, name) pair, across builds.
        self._warned: set = set()
        # The agents hash of the last accepted list and of the last list
        # taOSmd refused with 400. An idle pass sends neither again.
        self._last_accepted_sha: Optional[str] = None
        self._last_refused_sha: Optional[str] = None
        # The agents hash of the last list a pass looked at, sent or not.
        self._last_tried_sha: Optional[str] = None
        # Consecutive retryable failures, for the 1, 2, 5, 15, 60... s ladder.
        self._fail_streak = 0
        # The last outcome that was not an idle pass (for /api/health).
        self.last_outcome: Optional[dict] = None

    # -- building ---------------------------------------------------------

    async def build(self, rows: Optional[list[dict]] = None) -> dict:
        """Return the signed outer object for the CURRENT registry state.

        The revision is ``max(last_sent + 1, now)`` from the registry database,
        so a list sent after a restore from an old copy goes ahead by itself.
        """
        if rows is None:
            rows = await self._registry.list_all()
        entries = filter_colliding_names(rows, warned=self._warned)
        return await self._sign_entries(entries)

    async def _sign_entries(self, entries: list[dict], revision: Optional[int] = None) -> dict:
        if revision is None:
            last = await get_last_revision(self._registry)
            revision = next_revision(last, now=int(self._clock()))
        payload = build_payload(entries, revision=revision, bus_id=self._bus_id)
        return sign_name_list(payload, self._private_key_pem)

    # -- sending ----------------------------------------------------------

    async def pass_once(self) -> Optional[dict]:
        """One loop pass: send when the list changed, else do nothing.

        Returns the outcome dict, or None for an idle pass (the agents hash
        equals the last accepted or last refused one). What taOSmd answers
        never raises; a fault of the registry or the key does, and the loop
        handles it. One lock around build + send + save, so two passes cannot
        cross.
        """
        async with self._lock:
            rows = await self._registry.list_all()
            entries = filter_colliding_names(rows, warned=self._warned)
            sha = agents_content_sha(entries)
            self._last_tried_sha = sha
            if sha != self._last_refused_sha:
                self._last_refused_sha = None  # a refusal counts until the list changes
            if sha == self._last_accepted_sha or sha == self._last_refused_sha:
                self._fail_streak = 0
                return None
            signed = await self._sign_entries(entries)
            # From here taOSmd may hold this list even if the answer is lost or
            # cannot be recorded, so the older acceptance proves nothing now.
            self._last_accepted_sha = None
            return await self._deliver(signed, sha)

    async def changed_since_last_try(self) -> bool:
        """True when the names differ from the list of the last pass.

        Asked during a long retry wait. A registry that cannot be read is no
        change: the wait goes on and the next pass reports the fault.
        """
        try:
            rows = await self._registry.list_all()
        except Exception:  # noqa: BLE001 - the next pass reports it
            return False
        return agents_content_sha(filter_colliding_names(rows, warned=self._warned)) != self._last_tried_sha

    def _retry_in(self, status: str) -> Optional[float]:
        """When the loop should try again after *status*, or None for a 5 s tick."""
        if status in ("unreachable", "server_error", "conflict", "local_error"):
            streak = self._fail_streak
            if streak <= len(_RETRY_BACKOFF_S):
                return float(_RETRY_BACKOFF_S[streak - 1])
            return float(_RETRY_FLOOR_S)
        if status == "no_route":
            return float(_NO_ROUTE_RECHECK_S)
        return None

    async def _deliver(self, signed: dict, sha: str) -> dict:
        url = f"{self._bus_url}/a2a/names"
        try:
            status, body = await self._http_post(url, signed)
        except Exception as exc:  # noqa: BLE001 - unreachable is a normal state
            logger.warning("a2a-names: taOSmd not reachable (%s); will retry", type(exc).__name__)
            return self._finish({"status": "unreachable"})

        if status == 200:
            revision = signed_payload_revision(signed)
            await set_last_revision(self._registry, revision)
            self._last_accepted_sha = sha
            return self._finish({"status": "accepted", "revision": revision, "at": int(self._clock())})

        if status == 409:
            # taOSmd holds a higher revision than we sent. The held revision is
            # used for ONE resend and never saved; a revision is saved only
            # after a 200.
            held = body.get("held_revision") if isinstance(body, dict) else None
            if not _valid_held_revision(held):
                logger.warning("a2a-names: 409 with an unusable held_revision; will retry")
                return self._finish({"status": "conflict"})
            again = await self._sign_entries(_entries_of(signed), revision=next_revision(held, now=int(self._clock())))
            try:
                status2, body2 = await self._http_post(url, again)
            except Exception as exc:  # noqa: BLE001
                logger.warning("a2a-names: resend not reachable (%s); will retry", type(exc).__name__)
                return self._finish({"status": "unreachable"})
            if status2 == 200:
                revision = signed_payload_revision(again)
                await set_last_revision(self._registry, revision)
                self._last_accepted_sha = sha
                return self._finish({
                    "status": "resent", "revision": revision, "at": int(self._clock()),
                })
            if status2 == 400:
                return self._refused(body2, sha)
            logger.warning("a2a-names: resend answered %s; will retry", status2)
            return self._finish({"status": "conflict"})

        if status == 400:
            return self._refused(body, sha)

        if status == 404:
            # An older taOSmd without the route: quiet, ask again once an hour.
            logger.info("a2a-names: taOSmd has no /a2a/names route (404); will look again in an hour")
            return self._finish({"status": "no_route"})

        logger.warning("a2a-names: taOSmd answered %s; will retry", status)
        return self._finish({"status": "server_error", "status_code": int(status)})

    def _refused(self, body, sha: str) -> dict:
        """taOSmd refused the list (400), at the first send or at the resend.

        Logged once with the reason and shown in the health report; not sent
        again until the agents list changes (the hash covers agents alone).
        """
        reason = body.get("error") if isinstance(body, dict) else str(body)
        reason = str(reason)[:200]
        logger.warning("a2a-names: taOSmd refused the list (400): %s", reason)
        self._last_refused_sha = sha
        return self._finish({"status": "refused", "reason": reason})

    def pass_failed(self, exc: Exception) -> dict:
        """The outcome of a pass that raised before taOSmd was asked or after it answered."""
        logger.warning("a2a-names: the list could not be built or recorded (%s); will retry", type(exc).__name__)
        return self._finish({"status": "local_error", "reason": type(exc).__name__})

    def _finish(self, outcome: dict) -> dict:
        """Record the outcome, keep the fail streak, add the retry hint."""
        status = outcome["status"]
        if status in ("accepted", "resent", "refused"):
            self._fail_streak = 0
        else:
            self._fail_streak += 1
        self.last_outcome = outcome
        retry_in = self._retry_in(status)
        if retry_in is not None:
            outcome["retry_in"] = retry_in
        return outcome


def _entries_of(signed: dict) -> list[dict]:
    """The agents list of a signed object, for the 409 resend."""
    return decode_payload(signed)["agents"]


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
# Wiring: the one loop that owns all sending (tsk-rgrmbh)
# ---------------------------------------------------------------------------


def make_sender(
    *,
    registry,
    private_key_pem: bytes,
    config=None,
    http_post=None,
) -> Optional[NameListSender]:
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


async def registry_loop(sender: NameListSender, *, sleep=None, interval: float = _POLL_INTERVAL_S, max_passes: Optional[int] = None) -> None:
    """The one loop that owns all sending. Runs until cancelled.

    Every *interval* seconds (5 by default) it reads the registry, hashes the
    agents and sends when the hash differs from the last accepted one; the
    first pass is the send at start. A pass that could not be delivered asks
    for its own retry time (the 1, 2, 5, 15, 60... s ladder, or an hour after
    a 404); the registry is still read every *interval* during that wait, and
    a changed list ends it. An idle pass writes nothing and waits the interval. A pass that
    fails here (a locked database, an unreadable key) is tried again on the
    same ladder: the loop outlives it. *max_passes*
    bounds the run for tests; *sleep* is injectable for the same reason.
    """
    sleep = sleep or asyncio.sleep
    passes = 0
    while True:
        try:
            outcome = await sender.pass_once()
        except Exception as exc:  # noqa: BLE001 - one bad pass must not end the loop
            outcome = sender.pass_failed(exc)
        passes += 1
        if max_passes is not None and passes >= max_passes:
            return
        left = (outcome or {}).get("retry_in") or interval
        while left > 0:
            step = min(left, interval)
            await sleep(step)
            left -= step
            if left > 0 and await sender.changed_since_last_try():
                break


def start_registry_loops(app) -> None:
    """Start the registry loops the controller owns at boot (tsk-rgrmbh).

    Starts the request sweep (what app.py started before this module) and,
    when a bus id is configured, the name-list registry loop. Returns
    immediately: the first send runs as a supervised task, so start is never
    delayed by taOSmd being down.
    """
    from tinyagentos.request_sweep import request_sweep_loop
    from tinyagentos.task_utils import _create_supervised_task

    _create_supervised_task(request_sweep_loop(app), app.state._background_tasks)

    registry = getattr(app.state, "agent_registry", None)
    keypair = getattr(app.state, "agent_registry_keypair", None)
    if registry is None or keypair is None:
        return
    sender = make_sender(
        registry=registry,
        private_key_pem=keypair[0],
        config=getattr(app.state, "config", None),
    )
    if sender is None:
        logger.info("a2a-names: no bus id configured; the name list is not sent")
        return
    app.state.a2a_names = sender
    _create_supervised_task(registry_loop(sender), app.state._background_tasks)