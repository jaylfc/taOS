"""Worker side of the link's request streams (wire rules: cluster/link_frames.py).

Reads frames from a verified link and runs one task per request stream:
the handler's response goes back as ``head``, body frames of at most
64 KiB (each spends one credit the controller granted with ``more``), and
``end``. ``cancel`` cancels that stream's task, which cancels the handler
and closes its body iterator, so the upstream call is aborted.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field

from tinyagentos.cluster.link_frames import (
    FrameError,
    LinkSettings,
    decode_control,
    decode_data,
    encode_control,
    encode_data,
    iter_chunks,
)

logger = logging.getLogger(__name__)

# Closing an upstream body after a cancel or a dropped link must not hang the
# stream task: serve() waits for every stream task before the worker reconnects.
BODY_CLOSE_TIMEOUT_S = 5.0


@dataclass
class _WStream:
    sid: int
    frame: dict
    body: list = field(default_factory=list)
    size: int = 0
    credit: int = 0
    credit_event: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task | None = None
    refused: bool = False


def _split(path: str) -> tuple[str, str]:
    """``/svc-x/a/b`` -> (``svc-x``, ``/a/b``)."""
    rest = path.lstrip("/")
    service, _, sub = rest.partition("/")
    return service, "/" + sub


class StreamServer:
    def __init__(self, conn, handler, settings: LinkSettings, request_cls):
        self._conn, self._handler, self._settings, self._req_cls = conn, handler, settings, request_cls
        self._streams: dict[int, _WStream] = {}
        self._send_lock = asyncio.Lock()

    async def _send(self, text: str | None = None, data: bytes | None = None) -> None:
        async with self._send_lock:
            await self._conn.send(text if text is not None else data)

    async def serve(self) -> None:
        try:
            while True:
                msg = await self._conn.recv()
                if isinstance(msg, (bytes, bytearray)):
                    await self._on_data(bytes(msg))
                else:
                    await self._on_control(decode_control(msg))
        finally:
            tasks = [st.task for st in self._streams.values() if st.task is not None]
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _on_data(self, data: bytes) -> None:
        sid, payload = decode_data(data)
        st = self._streams.get(sid)
        if st is None or st.task is not None or st.refused:
            return
        st.size += len(payload)
        if st.size > self._settings.body_cap:
            st.refused = True
            st.body.clear()
            await self._send(encode_control("error", stream=sid, code="too_large"))
            return
        st.body.append(payload)

    async def _on_control(self, f: dict) -> None:
        kind, sid = f["type"], f.get("stream")
        st = self._streams.get(sid) if sid is not None else None
        if kind == "open":
            if st is not None or len(self._streams) >= self._settings.max_streams:
                await self._send(encode_control("error", stream=sid, code="busy"))
                return
            self._streams[sid] = _WStream(sid, f)
        elif kind == "end" and st is not None and st.task is None:
            if st.refused:
                self._streams.pop(sid, None)
            else:
                st.task = asyncio.create_task(self._run(st))
        elif kind == "more" and st is not None:
            st.credit += max(0, int(f.get("n", 0)))
            st.credit_event.set()
        elif kind == "cancel":
            if st is not None and st.task is not None:
                st.task.cancel()
            elif st is not None:
                self._streams.pop(sid, None)
        elif kind not in ("end", "more", "cancel"):
            raise FrameError(f"unexpected {kind!r} frame from controller")

    async def _send_body(self, st: _WStream, chunk: bytes) -> None:
        for piece in iter_chunks(chunk):
            while st.credit <= 0:
                st.credit_event.clear()
                await st.credit_event.wait()
            st.credit -= 1
            await self._send(data=encode_data(st.sid, piece))

    async def _run(self, st: _WStream) -> None:
        f = st.frame
        service, sub = _split(str(f.get("path", "/")))
        timeout_s = f.get("timeout_s")
        req = self._req_cls(stream=st.sid, method=str(f.get("method", "GET")), service=service, path=sub,
                            query=str(f.get("query", "")), headers=list(f.get("headers") or []),
                            body=b"".join(st.body), timeout_s=timeout_s)
        st.body = []
        body = None
        try:
            resp = await asyncio.wait_for(self._handler(req), timeout_s)
            headers = resp.headers.items() if isinstance(resp.headers, dict) else resp.headers
            await self._send(encode_control("head", stream=st.sid, status=int(resp.status),
                                            headers=[[str(k), str(v)] for k, v in headers]))
            body = resp.body
            if isinstance(body, (bytes, bytearray)):
                await self._send_body(st, bytes(body))
            else:
                async for chunk in body:
                    await self._send_body(st, chunk)
            await self._send(encode_control("end", stream=st.sid))
        except asyncio.CancelledError:
            raise
        except asyncio.TimeoutError:
            await self._safe_error(st.sid, "timeout")
        except Exception:  # noqa: BLE001 -- the stream fails, the link stays up
            logger.warning("worker link stream %s handler failed", st.sid, exc_info=True)
            await self._safe_error(st.sid, "handler_failed")
        finally:
            self._streams.pop(st.sid, None)
            aclose = getattr(body, "aclose", None)
            if aclose is not None:
                try:
                    await asyncio.wait_for(aclose(), BODY_CLOSE_TIMEOUT_S)
                except asyncio.TimeoutError:
                    logger.warning("worker link stream %s: upstream body did not close in %ss; left behind",
                                   st.sid, BODY_CLOSE_TIMEOUT_S)
                except Exception:  # noqa: BLE001 -- closing an aborted upstream body
                    pass

    async def _safe_error(self, sid: int, code: str) -> None:
        try:
            await self._send(encode_control("error", stream=sid, code=code))
        except Exception:  # noqa: BLE001 -- the link is gone; nothing to tell
            pass
