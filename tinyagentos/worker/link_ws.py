"""The real websocket under the worker link (the in-process tests use a fake).

Works with the ``websockets`` asyncio client (13 and later) and the legacy
client of 12, the floor in pyproject. Pings every 10 s keep NAT mappings
open; incoming messages are capped at one 64 KiB frame.
"""
from __future__ import annotations

from tinyagentos.cluster.link_frames import MAX_FRAME

PING_INTERVAL_S = 10
PING_TIMEOUT_S = 20


class _Conn:
    def __init__(self, ws):
        self._ws = ws

    async def send(self, data) -> None:
        from tinyagentos.worker.link import LinkClosed
        try:
            await self._ws.send(data)
        except Exception as exc:  # noqa: BLE001 -- ConnectionClosed and transport errors
            raise LinkClosed(_code(exc)) from exc

    async def recv(self):
        from tinyagentos.worker.link import LinkClosed
        try:
            return await self._ws.recv()
        except Exception as exc:  # noqa: BLE001
            raise LinkClosed(_code(exc)) from exc

    async def close(self, code: int = 1000) -> None:
        try:
            await self._ws.close(code=code)
        except Exception:  # noqa: BLE001 -- already closed
            pass


def _code(exc: Exception) -> int:
    rcvd = getattr(exc, "rcvd", None)
    return int(getattr(rcvd, "code", None) or getattr(exc, "code", None) or 1006)


async def open_websocket(url: str, headers: dict):
    from tinyagentos.worker.link import LinkRefused
    try:
        from websockets.asyncio.client import connect
        kw = {"additional_headers": headers}
    except ImportError:  # websockets 12: the legacy client
        from websockets import connect
        kw = {"extra_headers": headers}
    try:
        ws = await connect(url, ping_interval=PING_INTERVAL_S, ping_timeout=PING_TIMEOUT_S,
                           max_size=MAX_FRAME, **kw)
    except Exception as exc:  # noqa: BLE001 -- map a refused upgrade to its HTTP status
        response = getattr(exc, "response", None)
        status = getattr(response, "status_code", None) or getattr(exc, "status_code", None)
        if status is not None:
            raise LinkRefused(int(status)) from exc
        raise
    return _Conn(ws)
