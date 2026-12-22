"""taOS side of the bridge: bootstrap, SSE subscription, reply posting.

Copied behaviour from the Hermes bridge heredoc in install_hermes.sh:
fetch the bootstrap config snapshot, subscribe to the agent's taOS SSE
channel (taOS pushes user_message events; no polling), and POST replies
back to the channel's reply_url. Stdlib + httpx only.

The Bearer token is never logged or printed by this module.
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, AsyncIterator, Callable

import httpx

logger = logging.getLogger("kilo-bridge.taos")

#: Bootstrap payload schema this client understands.
BOOTSTRAP_SCHEMA_VERSION = 1

#: Maximum concurrently running turn handlers (mirrors the Hermes bridge).
MAX_INFLIGHT = 4


class TaosClient:
    """Talks to the taOS controller on behalf of one agent."""

    def __init__(self, bridge_url: str, agent_name: str, local_token: str,
                 max_retries: int = 3) -> None:
        self._base = bridge_url.rstrip("/")
        self._agent = agent_name
        self._token = local_token
        self._max_retries = max_retries
        self._client = httpx.AsyncClient(timeout=30.0)
        self._semaphore = asyncio.Semaphore(MAX_INFLIGHT)

    @property
    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._token}"}

    # ---------------------------------------------------------------- bootstrap

    async def fetch_bootstrap(self) -> dict[str, Any]:
        """Fetch the bootstrap snapshot for this agent (schema_version 1)."""
        url = f"{self._base}/api/openclaw/bootstrap?agent={self._agent}"
        last: Exception | None = None
        for attempt in range(1, self._max_retries + 1):
            try:
                resp = await self._client.get(url, headers=self._headers)
                resp.raise_for_status()
                boot = resp.json()
                if boot.get("schema_version") != BOOTSTRAP_SCHEMA_VERSION:
                    raise RuntimeError(
                        f"unsupported bootstrap schema_version={boot.get('schema_version')}"
                    )
                return boot
            except Exception as exc:  # noqa: BLE001 - retry any transport error
                last = exc
                if attempt < self._max_retries:
                    delay = 2.0 ** attempt
                    logger.warning("bootstrap attempt %d failed (%s), retry in %.1fs",
                                   attempt, exc, delay)
                    await asyncio.sleep(delay)
        raise RuntimeError(f"bootstrap failed after {self._max_retries} attempts: {last}")

    # ---------------------------------------------------------------- SSE in

    async def subscribe_events(self, channel: dict[str, Any]) -> AsyncIterator[dict]:
        """Yield parsed ``user_message`` event dicts from the taOS SSE channel.

        Live push: the controller holds the connection and pushes each new
        message the moment it is enqueued. Reconnects are the caller's job
        (main.py wraps this with backoff); this iterator simply ends when
        the stream does.
        """
        url = channel["events_url"]
        async with self._client.stream(
            "GET",
            url,
            headers={**self._headers, "Accept": "text/event-stream",
                     "Cache-Control": "no-cache"},
            timeout=None,
        ) as resp:
            if resp.status_code != 200:
                raise RuntimeError(f"taOS SSE returned {resp.status_code}")
            evt_type = ""
            evt_data = ""
            async for raw in resp.aiter_lines():
                if raw == "":
                    if evt_type == "user_message" and evt_data:
                        try:
                            yield json.loads(evt_data)
                        except json.JSONDecodeError:
                            logger.warning("taOS SSE: unparseable user_message payload")
                    evt_type, evt_data = "", ""
                    continue
                if raw.startswith(":"):
                    continue
                if raw.startswith("event:"):
                    evt_type = raw[6:].strip()
                elif raw.startswith("data:"):
                    evt_data = raw[5:].lstrip()

    # ---------------------------------------------------------------- replies

    async def post_reply(self, channel: dict[str, Any], msg_id: str, trace_id: str,
                         kind: str, content: str = "", channel_id: str | None = None,
                         **extra: Any) -> bool:
        """POST one reply of any kind to the channel's reply_url.

        Retries on 429/5xx and transport errors with linear backoff, the
        same policy as the Hermes bridge. Returns True when the controller
        accepted the reply (it answers 202 for every well-formed body).
        """
        body: dict[str, Any] = {
            "kind": kind,
            "id": msg_id,
            "trace_id": trace_id,
            "content": content,
        }
        if channel_id:
            body["channel_id"] = channel_id
        body.update(extra)
        headers = {**self._headers, "Content-Type": "application/json"}
        url = channel["reply_url"]
        for attempt in range(1, self._max_retries + 1):
            try:
                resp = await self._client.post(url, json=body, headers=headers, timeout=30)
                if 200 <= resp.status_code < 300:
                    return True
                if (resp.status_code == 429 or resp.status_code >= 500) and attempt < self._max_retries:
                    delay = 1.0 * attempt
                    logger.warning("reply POST %s (attempt %d/%d), retry in %.1fs",
                                   resp.status_code, attempt, self._max_retries, delay)
                    await asyncio.sleep(delay)
                    continue
                logger.warning("reply POST %s: %s", resp.status_code, resp.text[:300])
                return False
            except httpx.TransportError as exc:
                if attempt < self._max_retries:
                    delay = 1.0 * attempt
                    logger.warning("reply POST error %s (attempt %d/%d), retry in %.1fs",
                                   exc, attempt, self._max_retries, delay)
                    await asyncio.sleep(delay)
                    continue
                logger.warning("reply POST failed: %s", exc)
                return False
            except Exception as exc:  # noqa: BLE001
                logger.warning("reply POST failed: %s", exc)
                return False
        return False

    async def post_thinking(self, channel: dict[str, Any], state: str,
                            channel_id: str | None = None) -> None:
        """Best-effort thinking indicator (start/end); never blocks a reply."""
        if not channel_id:
            return
        body = {"slug": self._agent, "state": state}
        try:
            await self._client.post(
                f"{self._base}/api/chat/channels/{channel_id}/thinking",
                json=body,
                headers=self._headers,
                timeout=5,
            )
        except Exception:
            pass  # best-effort; an indicator must never break a turn

    # ---------------------------------------------------------------- lifecycle

    async def run_turn(self, handler: Callable[[dict], Any], evt: dict) -> bool:
        """Run one user-message handler under the inflight semaphore."""
        async with self._semaphore:
            result = handler(evt)
            if asyncio.iscoroutine(result):
                return await result
            return bool(result)

    async def close(self) -> None:
        if not self._client.is_closed:
            await self._client.aclose()
