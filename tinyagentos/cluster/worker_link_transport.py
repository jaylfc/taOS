"""``taos-worker://`` for httpx, and the one shared outbound client factory.

``make_http_client(**kw)`` is an ``httpx.AsyncClient`` with the worker link
transport mounted, so any engine, ComfyUI or gateway URL of the form
``taos-worker://<worker>/<service-id>/<path>?<query>`` reaches that service
over the worker's link with no other change. Every other scheme behaves
exactly as a plain ``httpx.AsyncClient``.
"""
from __future__ import annotations

from urllib.parse import unquote

import httpx

from tinyagentos.cluster.link_frames import SCHEME
from tinyagentos.cluster.worker_link import WorkerLinkRegistry, WorkerUnreachable, get_registry
from tinyagentos.cluster.worker_link_session import ControllerLink, _Stream

DEFAULT_CONNECT_S = 10.0
_HOP_BY_HOP = frozenset({
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "proxy-connection",
    "te", "trailer", "transfer-encoding", "upgrade", "host",
})


def _strip(pairs) -> list[list[str]]:
    return [[k.lower(), v] for k, v in pairs if k.lower() not in _HOP_BY_HOP]


class _LinkBody(httpx.AsyncByteStream):
    def __init__(self, link: ControllerLink, st: _Stream, read_timeout: float | None):
        self._link, self._st, self._timeout = link, st, read_timeout

    async def __aiter__(self):
        while True:
            item = await self._link.next_item(self._st, self._timeout)
            if item[0] == "data":
                yield item[1]
            elif item[0] == "end":
                await self._link.finish(self._st)
                return
            else:  # an error after the head: never a clean, truncated end
                await self._link.finish(self._st)
                raise httpx.RemoteProtocolError(f"worker {self._link.name!r} stream failed: {item[1]}")

    async def aclose(self) -> None:
        if not self._st.done:
            await self._link.finish(self._st, cancel="caller closed")


class WorkerLinkTransport(httpx.AsyncBaseTransport):
    def __init__(self, registry: WorkerLinkRegistry | None = None):
        self._registry = registry

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        registry = self._registry or get_registry()
        timeouts = request.extensions.get("timeout") or {}
        connect = timeouts.get("connect")
        read = timeouts.get("read")
        host = unquote(request.url.host)  # URL parsing percent-encodes e.g. a space in a worker name
        link = await registry.wait_for(host, DEFAULT_CONNECT_S if connect is None else connect)
        if link is None:
            raise WorkerUnreachable(host)
        body = await _read_capped(request, registry.settings.body_cap)
        if body is None:
            return httpx.Response(413, json={"error": "request body over the worker link cap",
                                             "code": "body_too_large"}, request=request)
        path = request.url.raw_path.split(b"?", 1)[0].decode("ascii")
        st = await link.open_stream(
            request.method, path, request.url.query.decode("ascii"),
            _strip((k.decode("latin-1"), v.decode("latin-1")) for k, v in request.headers.raw),
            body, read, timeouts.get("pool", connect),
        )
        item = await link.next_item(st, read)
        if item[0] != "head":  # the worker failed the stream before answering
            await link.finish(st)
            code = item[1] or "worker_error"
            status = 413 if code == "too_large" else 504 if code == "timeout" else 502
            return httpx.Response(status, json={"error": "worker link request failed", "code": code},
                                  request=request)
        return httpx.Response(item[1], headers=_strip(item[2]), stream=_LinkBody(link, st, read),
                              request=request)


async def _read_capped(request: httpx.Request, cap: int) -> bytes | None:
    """The whole request body, or None when it is over ``cap`` (never truncated)."""
    parts, size = [], 0
    async for chunk in request.stream:
        size += len(chunk)
        if size > cap:
            return None
        parts.append(chunk)
    return b"".join(parts)


def make_http_client(**kw) -> httpx.AsyncClient:
    """An ``httpx.AsyncClient`` that also serves ``taos-worker://`` URLs."""
    mounts = dict(kw.pop("mounts", None) or {})
    mounts.setdefault(f"{SCHEME}://", WorkerLinkTransport(kw.pop("worker_links", None)))
    return httpx.AsyncClient(mounts=mounts, **kw)
