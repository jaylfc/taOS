"""Cluster-SSO vouching for the device-link store (tsk-fmz7xa).

Mixed into ``DeviceLinkStore``. This is the local (origin) half of cluster SSO:
a paired remote controller asks THIS controller to vouch for a linked local
account, and this controller signs a ``taos-device-link-sso-issue-v1`` envelope
and POSTs it to the remote's ``/api/cluster/sso/issue`` so the remote mints a
normal session for that account.

Fail-closed by construction: only an ACTIVE paired peer whose ``base_url``
matches the requested remote url is vouched to; anything else (unknown peer,
revoked peer, malformed url) raises ``DeviceLinkAuthError``. The envelope is
signed with the peer's own key through ``sign_envelope`` exactly like the
decision and notification envelopes, so the remote verifies it with the same
device-link signature path.

The mixin uses the host store's ``_db``, ``sign_envelope`` and ``_http_client``
through ``self``, the same contract ``DecisionLinkMixin`` relies on.
"""
from __future__ import annotations

from typing import Any

import httpx

# Cluster SSO issue (tsk-fmz7xa): a paired node vouches for a linked local
# account and the home controller mints a normal session for it.
DOMAIN_SSO_ISSUE = "taos-device-link-sso-issue-v1"


class SsoLinkMixin:
    async def vouch_remote_session(self, username: str, remote_url: str) -> dict[str, Any]:
        """Ask a paired remote controller to issue a session for *username* (tsk-fmz7xa).

        The local side of cluster SSO: the SSO socket hands this the person its
        link file maps the caller's uid to, and the remote controller's url.
        Only an ACTIVE paired peer whose base_url matches *remote_url* is
        vouched to (fail closed on anything else), with a signed
        ``taos-device-link-sso-issue-v1`` envelope. Returns the remote's issue
        response, or raises DeviceLinkAuthError when the controller refuses.
        """
        from tinyagentos.device_link import DeviceLinkAuthError

        assert self._db is not None
        if not remote_url or not isinstance(remote_url, str):
            raise DeviceLinkAuthError(400, "invalid_remote", "remote url must be a string")
        cleaned = remote_url.rstrip("/")
        async with self._db.execute(
            "SELECT peer_did, base_url, outbound_token FROM device_link_peers WHERE status = 'active'"
        ) as cur:
            peers = await cur.fetchall()
        match = None
        for row in peers:
            base = (row["base_url"] or "").rstrip("/")
            if base and (base == cleaned or base == cleaned.rstrip("/")):
                match = row
                break
        if match is None:
            raise DeviceLinkAuthError(403, "unknown_remote", "remote controller is not a paired peer")
        env = self.sign_envelope(
            domain=DOMAIN_SSO_ISSUE,
            payload={"username": username},
            recipient_did=match["peer_did"],
        )
        client = self._http_client or httpx.AsyncClient(timeout=10.0)
        own_client = self._http_client is None
        try:
            resp = await client.post(
                f"{cleaned}/api/cluster/sso/issue",
                headers={"Authorization": f"Bearer {match['outbound_token']}"},
                json=env,
            )
        finally:
            if own_client:
                await client.aclose()
        try:
            body = resp.json()
        except Exception:
            body = {}
        if resp.status_code >= 400:
            code = body.get("error") if isinstance(body, dict) else None
            raise DeviceLinkAuthError(resp.status_code, str(code or "remote_refused"), str(body.get("detail", "") if isinstance(body, dict) else ""))
        if not isinstance(body, dict) or not body.get("session"):
            raise DeviceLinkAuthError(502, "remote_bad_response", "remote controller returned no session")
        return body