"""Decision mirroring and signed answers for the device-link store.

Mixed into ``DeviceLinkStore``. Two halves:

* Origin controller (holds the decision): mirrors pending decisions to opted-in
  peers, verifies an inbound answer's lock state, and keeps the audit trail.
* Answering controller (the device the person is holding): signs the answer
  together with ITS OWN lock state, read from the local console, never from a
  request body.

Lock threat model: the answering controller refuses to sign unless its screen
is unlocked and was unlocked within 60 seconds. It signs ``lock_session_id``
(a counter that only moves forward, seeded from the clock so a restart cannot
repeat a value) and ``unlocked_at_ts``. The origin refuses an unlock time in
the future or older than 60 seconds, and a ``lock_session_id`` lower than the
last one it accepted from that device. This keeps a stolen-but-locked or
unattended device from approving; it does not protect against someone who
holds both the unlocked device and the paired key, which is the same trust as
the person themselves.
"""
from __future__ import annotations

import json
import time
from typing import Any

import httpx

AUDIT_MAX_ROWS = 5000
UNLOCK_FRESH_SECS = 60
UNLOCK_FUTURE_SKEW_SECS = 10
LOCK_SESSION_MAX = 2**42

#: Origin refusal codes that are safe to hand back to the answering device.
RELAYED_CODES = frozenset({
    "not_opted_in", "device_locked", "stale_lock_state", "stale_lock_session", "invalid_answer",
    "already_answered", "decision_not_found", "rate_limited", "session_only_kind", "sender_mismatch",
    "wrong_origin", "invalid_payload", "wrong_recipient", "stale_timestamp", "replayed_nonce",
    "invalid_signature", "peer_revoked", "invalid_peer_token",
})
RELAYED_STATUSES = frozenset({200, 400, 401, 403, 404, 409, 429})


class DecisionLinkMixin:
    async def record_audit(
        self,
        *,
        answering_did: str,
        origin_id: str,
        kind: str = "",
        outcome: str,
        refusal_code: str | None = None,
        claimed_did: str | None = None,
    ) -> None:
        """Append one audit row for a decision answer attempt (never the answer text)."""
        if self._db is None:
            return
        await self._db.execute(
            "INSERT INTO device_link_audit (ts, answering_did, origin_id, kind, outcome, refusal_code, claimed_did) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                int(time.time()),
                str(answering_did or "unauthenticated")[:128],
                str(origin_id or "")[:128],
                str(kind or "")[:64],
                str(outcome)[:32],
                str(refusal_code)[:64] if refusal_code else None,
                str(claimed_did)[:64] if claimed_did else None,
            ),
        )
        await self._db.execute(
            "DELETE FROM device_link_audit WHERE id <= (SELECT MAX(id) FROM device_link_audit) - ?",
            (AUDIT_MAX_ROWS,),
        )
        await self._db.commit()

    async def audit_wire_refusal(self, *, path: str, request: Any, envelope: Any, error: Any) -> None:
        """Wire-gate hook: one audit row per refused answer attempt.

        A refusal before the bearer token matched a paired device is recorded
        as ``unauthenticated``; whatever the envelope claimed is kept only in a
        truncated, separate column.
        """
        if not path.endswith("/decisions/answer"):
            return
        claimed = payload_origin = None
        if isinstance(envelope, dict):
            claimed = envelope.get("sender_did") if isinstance(envelope.get("sender_did"), str) else None
            payload = envelope.get("payload")
            if isinstance(payload, dict) and isinstance(payload.get("origin_id"), str):
                payload_origin = payload["origin_id"]
        known = getattr(error, "peer_did", None)
        await self.record_audit(
            answering_did=known or "unauthenticated",
            origin_id=payload_origin if known else "",
            outcome="refused",
            refusal_code=getattr(error, "code", "refused"),
            claimed_did=None if known else claimed,
        )

    async def list_audit(self, *, limit: int = 100, peer_dids: list[str] | None = None) -> list[dict[str, Any]]:
        """Newest-first audit rows; *peer_dids* limits them to those devices (None means all)."""
        assert self._db is not None
        capped = max(1, min(int(limit), 500))
        where, params = "", []
        if peer_dids is not None:
            where = f"WHERE answering_did IN ({','.join('?' * len(peer_dids)) or 'NULL'})"
            params = list(peer_dids)
        async with self._db.execute(
            "SELECT id, ts, answering_did, origin_id, kind, outcome, refusal_code "
            f"FROM device_link_audit {where} ORDER BY id DESC LIMIT ?",
            (*params, capped),
        ) as cur:
            rows = await cur.fetchall()
        return [
            {
                "id": int(r["id"]),
                "ts": int(r["ts"]),
                "answering_did": r["answering_did"],
                "origin_id": r["origin_id"],
                "kind": r["kind"],
                "outcome": r["outcome"],
                "refusal_code": r["refusal_code"],
            }
            for r in rows
        ]

    def check_answer_rate_limit(self, peer_did: str) -> bool:
        """Enforce 10 decision answer attempts per minute per answering device."""
        return self._answer_limiter.check(peer_did)

    async def check_lock_gate(
        self, peer_did: str, *, unlocked: Any, lock_session_id: Any, unlocked_at_ts: Any
    ) -> int:
        """Origin side: the signed lock state must be fresh, not from the future, and not regress."""
        from tinyagentos.device_link import DeviceLinkAuthError

        if unlocked is not True:
            raise DeviceLinkAuthError(403, "device_locked", "answering device is locked")
        if (
            isinstance(lock_session_id, bool)
            or not isinstance(lock_session_id, int)
            or not (1 <= lock_session_id <= LOCK_SESSION_MAX)
        ):
            raise DeviceLinkAuthError(403, "device_locked", "invalid lock_session_id")
        if isinstance(unlocked_at_ts, bool) or not isinstance(unlocked_at_ts, (int, float)):
            raise DeviceLinkAuthError(403, "stale_lock_state", "missing or invalid unlocked_at_ts")
        age = time.time() - float(unlocked_at_ts)
        if age > UNLOCK_FRESH_SECS or age < -UNLOCK_FUTURE_SKEW_SECS:
            raise DeviceLinkAuthError(403, "stale_lock_state", "lock state timestamp is not fresh")
        peer = await self.get_peer(peer_did)
        if peer is None:
            raise DeviceLinkAuthError(401, "invalid_peer_token", "unknown peer")
        if lock_session_id < int(peer.get("last_lock_session_id") or 0):
            raise DeviceLinkAuthError(403, "stale_lock_session", "lock_session_id regressed")
        return lock_session_id

    async def advance_lock_session_id(self, peer_did: str, lock_session_id: int) -> None:
        """Persist monotonic lock_session_id for *peer_did* after an accepted answer."""
        assert self._db is not None
        await self._db.execute(
            "UPDATE device_link_peers SET last_lock_session_id = MAX(last_lock_session_id, ?) WHERE peer_did = ?",
            (int(lock_session_id), peer_did),
        )
        await self._db.commit()

    async def enqueue_decision_mirror(self, decision: dict[str, Any]) -> int:
        """Queue a pending decision as a decision.mirror card for the owner's opted-in peers."""
        if self._db is None or not isinstance(decision, dict):
            return 0
        self._ensure_keys()
        dec_id = str(decision.get("id") or "")
        user_id = decision.get("user_id") or ""
        if not dec_id or not user_id:
            return 0  # an unowned decision belongs to nobody's devices
        meta = decision.get("metadata") if isinstance(decision.get("metadata"), dict) else {}
        priority = str(decision.get("priority") or "normal")
        question = str(decision.get("question") or "")
        from_agent = str(decision.get("from_agent") or "")
        item = {
            "origin_id": f"decision:{dec_id}",
            "title": "Decision needed",
            "message": f"{from_agent or 'Agent'} needs a decision: {question[:120]}",
            "level": "warning" if priority == "blocking" else "info",
            "source": "decisions",
            "data": {
                "kind": "decision.mirror",
                "decision_id": dec_id,
                "origin_did": self.device_id,
                "origin_id": dec_id,
                "decision_type": str(decision.get("type") or ""),
                "question": question,
                "options": decision.get("options") if isinstance(decision.get("options"), list) else [],
                "priority": priority,
                "decision_kind": str(meta.get("kind") or ""),
                "deadline": decision.get("deadline"),
                "from_agent": from_agent,
            },
            "timestamp": int(decision.get("created_at") or time.time()),
        }
        queued = 0
        for p in await self.list_peers(active_only=True):
            if not p["send_enabled"] or p["local_user_id"] != user_id:
                continue
            if "decisions" in (p.get("excluded_sources") or []):
                continue
            await self._enqueue(p["peer_did"], "notification", item)
            queued += 1
        if queued:
            self._schedule_flush()
        return queued

    async def forward_decision_answer(
        self,
        *,
        origin_did: str,
        origin_id: str,
        answer: Any,
        lock_session_id: int,
        unlocked_at_ts: int,
        other_value: str | None = None,
        note: str | None = None,
    ) -> tuple[int, dict[str, Any]]:
        """Sign and send a decision answer to *origin_did*.

        The caller passes this controller's own lock state. The result is a
        status plus a body of fixed codes only: the origin's text and network
        errors are never relayed.
        """
        from tinyagentos.device_link import DOMAIN_DECISION_ANSWER, DeviceLinkAuthError

        assert self._db is not None
        self._ensure_keys()
        prow = await self._get_peer_raw(origin_did)
        if prow is None or prow["status"] != "active":
            raise DeviceLinkAuthError(404, "unknown_origin_peer", "origin controller is not linked or is revoked")
        payload: dict[str, Any] = {
            "origin_did": origin_did,
            "origin_id": str(origin_id),
            "answering_did": self.device_id,
            "answer": answer,
            "unlocked": True,
            "lock_session_id": int(lock_session_id),
            "unlocked_at_ts": int(unlocked_at_ts),
        }
        if other_value is not None:
            payload["other_value"] = other_value
        if note is not None:
            payload["note"] = note
        env = self.sign_envelope(domain=DOMAIN_DECISION_ANSWER, payload=payload, recipient_did=origin_did)
        own_client = self._http_client is None
        client = self._http_client or httpx.AsyncClient(timeout=10.0)
        try:
            resp = await client.post(
                f"{prow['base_url']}/api/device-link/v1/decisions/answer",
                headers={"Authorization": f"Bearer {prow['outbound_token']}"},
                json=env,
            )
            try:
                body = resp.json()
            except (ValueError, json.JSONDecodeError):
                body = None
        except httpx.HTTPError:
            return 502, {"error": "origin_unreachable"}
        finally:
            if own_client:
                await client.aclose()
        if resp.status_code == 200:
            return 200, {"ok": True}
        code = body.get("error") if isinstance(body, dict) else None
        status = resp.status_code if resp.status_code in RELAYED_STATUSES else 502
        return status, {"error": code if code in RELAYED_CODES else "origin_refused"}
