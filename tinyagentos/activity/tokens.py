"""How many tokens a second the owner's own model servers write right now.

Read from the servers' own counter, so a request that did not come through the
hub counts too. Only while somebody asks: ``rate()`` gives back what is known
and lets a new reading run beside it, so no answer ever waits for a server.
Nothing is estimated. A server without a counter is left out, and without any
counter there is no number.
"""
from __future__ import annotations

import asyncio
import ipaddress
import logging
import re
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

from tinyagentos.device_link_policy import TAILNET_V4, TAILNET_V6
from tinyagentos.providers import CLOUD_TYPES, IMAGE_GEN_TYPES

logger = logging.getLogger(__name__)

READ_EVERY = 1.5  # seconds between two readings while somebody asks
STALE = 10.0  # seconds: older than this a reading is no news, and nothing to count on from
NO_COUNTER = 60.0  # seconds until a server that gave no count is asked again
_TIMEOUT = 2.0  # for the whole answer: one slow server must not hold up the others
_NUMBER = re.compile(r"\d+|0x[0-9a-f]*")
# ``openai-compatible`` is how a self-hosted server is added, too. Pictures have no tokens.
_NEVER = (CLOUD_TYPES - {"openai-compatible"}) | IMAGE_GEN_TYPES


def counter_url(backend: dict) -> str | None:
    """Where the counter of *backend* would be, or None for a server that is not at home."""
    if backend.get("enabled") is False or backend.get("type") in _NEVER:
        return None
    try:
        parts = urlsplit(str(backend.get("url") or ""))
        host, port = (parts.hostname or "").lower().rstrip("."), parts.port
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not host or "@" in parts.netloc or not _at_home(host):
        return None
    # One spelling for one server, or its tokens would count twice.
    where = f"[{host}]" if ":" in host else host
    if port is not None and port != {"http": 80, "https": 443}[parts.scheme]:
        where += f":{port}"
    return f"{parts.scheme}://{where}{parts.path.rstrip('/').removesuffix('/v1')}/metrics"


def _at_home(host: str) -> bool:
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        if _NUMBER.fullmatch(host):
            return False  # another way to write an address, 134744072 is 8.8.8.8
        return "." not in host or host.endswith((".local", ".lan", ".ts.net"))
    if ip.is_link_local or ip.is_unspecified or ip.is_multicast:
        return False
    return ip.is_private or ip.is_loopback or ip in (TAILNET_V4 if ip.version == 4 else TAILNET_V6)


def _whole(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def count(body) -> tuple[object, int] | None:
    """``(run, tokens)`` out of a counter's answer: which run of the server it
    counts, and how many tokens it wrote in it, the answer being written included."""
    totals = body.get("totals") if isinstance(body, dict) else None
    if not isinstance(totals, dict) or not _whole(totals.get("output_tokens")):
        return None
    since = totals.get("since")  # without it a restart would not be seen, and the rate be wrong
    if isinstance(since, bool) or not isinstance(since, (int, float, str)):
        return None
    live = body.get("live")
    writing = live.get("generated") if isinstance(live, dict) and live.get("state") == "generating" else 0
    return since, totals["output_tokens"] + (writing if _whole(writing) else 0)


@dataclass
class _Server:
    run: object
    tokens: int
    at: float
    rate: float | None = None  # needs two readings


class TokenRate:
    def __init__(self, clock=time.monotonic) -> None:
        self.clock = clock
        self._servers: dict[str, _Server] = {}
        self._silent: dict[str, float] = {}  # address -> when it may be asked again
        self._read_at = float("-inf")
        self._task: asyncio.Task | None = None

    def rate(self, backends: list[dict], client) -> float | None:
        """Tokens a second of all of them together, or None when nothing counts."""
        now = self.clock()
        urls = {u for u in map(counter_url, backends) if u}
        if client is not None and urls and now - self._read_at >= READ_EVERY and (self._task is None or self._task.done()):
            self._read_at = now
            self._task = asyncio.create_task(self._read(urls, client))
        rates = [s.rate for url, s in self._servers.items()
                 if url in urls and s.rate is not None and now - s.at <= STALE]
        return round(sum(rates), 1) if rates else None

    async def _read(self, urls: set[str], client) -> None:
        now = self.clock()
        for gone in self._servers.keys() - urls:
            del self._servers[gone]
        self._silent = {u: t for u, t in self._silent.items() if u in urls and t > now}
        await asyncio.gather(*(self._read_one(u, client) for u in urls - self._silent.keys()))

    async def _read_one(self, url: str, client) -> None:
        try:
            # No key goes along, and a redirect is not followed: it could lead away from home.
            answer = await asyncio.wait_for(client.get(url, follow_redirects=False), _TIMEOUT)
            found = count(answer.json()) if answer.status_code == 200 else None
        except Exception:  # noqa: BLE001 - any server may stand at that address
            logger.debug("no token count from a model server", exc_info=True)
            found = None
        now, before = self.clock(), self._servers.get(url)
        if found is None:
            if before is None or now - before.at > STALE:  # one that counted gets a few more tries
                self._servers.pop(url, None)
                self._silent[url] = now + NO_COUNTER
            return
        run, tokens = found
        if before is None or before.run != run or not 0 < now - before.at <= STALE:
            self._servers[url] = _Server(run, tokens, now)
            return
        # At the end of an answer the count can be short for a moment, until the answer is
        # in the total. It never goes back, or the whole answer would count twice.
        most = max(before.tokens, tokens)
        self._servers[url] = _Server(run, most, now, (most - before.tokens) / (now - before.at))
