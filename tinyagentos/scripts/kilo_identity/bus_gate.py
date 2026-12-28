"""Hold a Kilo agent offline until the owner approves its bus access.

The deployer already gave this agent a registry identity (canonical id, JWT).
That identity is not enough for the bus: it needs a2a_send, a2a_receive and
chat_session. The gate asks for exactly those as a SCOPE REQUEST on the
existing identity (no second identity is minted), then waits for the owner to
approve in taOS. Pending, denied, unreachable or missing credentials all keep
the agent offline and write a status the Agents app can show.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Callable

from . import http_client, status_file

BUS_SCOPES = ["a2a_send", "a2a_receive", "chat_session"]
POLL_SECS = 10
DENIED_POLL_SECS = 300


class GateStop(Exception):
    """Raised by an injected sleep to end the wait loop (tests, shutdown)."""


class BusGate:
    def __init__(self, *, base_url: str, canonical_id: str, token: str, state_dir: Path,
                 http: Callable = http_client.request, sleep: Callable = time.sleep):
        self.base = base_url.rstrip("/")
        self.cid = canonical_id
        self.token = token
        self.dir = Path(state_dir)
        self.http = http
        self.sleep = sleep

    def _call(self, method: str, path: str, body: dict | None = None):
        url = f"{self.base}/api/agents/registry/{self.cid}/scope-requests{path}"
        return self.http(method, url, {"Authorization": f"Bearer {self.token}"}, body)

    def _set(self, state: str, message: str, online: bool = False) -> None:
        status_file.write_status(self.dir, state, message, online)

    def _ensure_request(self) -> str:
        rid = status_file.load_request_id(self.dir)
        if rid:
            return rid
        code, body = self._call("POST", "", {
            "requested_scopes": BUS_SCOPES,
            "reason": "Kilo agent: join the taOS bus and taOStalk",
        })
        if code != 200 or not body.get("request_id"):
            raise OSError(f"scope request refused by controller (http {code})")
        status_file.save_request_id(self.dir, body["request_id"])
        return body["request_id"]

    def check_once(self) -> str:
        """One step: approved, pending, denied, unreachable or no_credentials."""
        if not self.token or not self.cid:
            self._set("no_credentials",
                      "Offline: this agent has no taOS identity token. Redeploy the agent.")
            return "no_credentials"
        try:
            rid = self._ensure_request()
            code, body = self._call("GET", f"/{rid}")
            if code == 404:  # stored request vanished: file a new one next round
                status_file.save_request_id(self.dir, "")
                self._set("pending", "Offline: re-filing the bus access request.")
                return "pending"
            if code != 200:
                raise OSError(f"status check failed (http {code})")
        except OSError as exc:
            self._set("unreachable", f"Offline: cannot reach taOS to check approval ({exc}).")
            return "unreachable"
        status = body.get("status")
        if status == "accepted":
            self._set("approved", "Online: bus access approved.", online=True)
            return "approved"
        if status == "refused":
            why = (body.get("deny_reason") or "").strip()
            self._set("denied", "Offline: bus access was denied by the owner."
                      + (f" Reason: {why}" if why else ""))
            return "denied"
        if status == "expired":
            # The controller expired the stale request. Clear the saved id so
            # the next check files a fresh request instead of polling a dead
            # one forever (an expired row can no longer be approved).
            status_file.save_request_id(self.dir, "")
            self._set(
                "pending",
                "Offline: bus access request expired; filing a fresh request for owner approval.",
            )
            return "pending"
        self._set("pending", "Offline: waiting for approval of bus access by the owner in taOS.")
        return "pending"

    def wait_for_approval(self) -> bool:
        """Block until approved. Never returns while pending or denied."""
        while True:
            state = self.check_once()
            if state == "approved":
                return True
            self.sleep(DENIED_POLL_SECS if state == "denied" else POLL_SECS)
