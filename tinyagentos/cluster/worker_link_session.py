"""One live worker link on the controller: multiplexed request streams.

Each request is a stream: ``open`` plus the request body as binary frames
and ``end``; the worker answers ``head``, body frames, ``end`` (or
``error``). Response bodies are credit-based (``more``), so a caller that
stops reading pauses only its own stream, and a worker that sends past its
credit has that stream failed instead of growing the controller's memory.
"""
from __future__ import annotations

import asyncio
import itertools
import logging

import httpx

from tinyagentos.cluster.link_frames import (
    FrameError,
    LinkSettings,
    decode_control,
    decode_data,
    encode_control,
    encode_data,
    iter_chunks,
)
from tinyagentos.cluster.worker_link import WorkerUnreachable

logger = logging.getLogger(__name__)


class _Stream:
    def __init__(self, sid: int):
        self.sid = sid
        self.q: asyncio.Queue = asyncio.Queue()  # bounded by credit, not maxsize
        self.outstanding = 0                       # body frames queued, unread
        self.consumed = 0                          # read since the last credit return
        self.headed = False                        # a head arrived (only one is allowed)
        self.terminal = False                      # end or error arrived; later frames are ignored
        self.done = False


def _valid_head(frame: dict) -> tuple[int, list]:
    """A head the transport can always turn into a response, else FrameError."""
    status, headers = frame.get("status"), frame.get("headers") or []
    if not isinstance(status, int) or isinstance(status, bool) or not 100 <= status <= 599:
        raise FrameError("head status out of range")
    if not isinstance(headers, list) or not all(
        isinstance(h, list) and len(h) == 2 and all(isinstance(x, str) for x in h) for h in headers
    ):
        raise FrameError("head headers must be [[name, value], ...] strings")
    return status, headers


class ControllerLink:
    def __init__(self, name: str, ws, settings: LinkSettings, conn_id: int):
        self.name, self._ws, self.settings, self.conn_id = name, ws, settings, conn_id
        self._streams: dict[int, _Stream] = {}
        self._ids = itertools.count(1)
        self._slots = asyncio.Semaphore(settings.max_streams)
        self._send_lock = asyncio.Lock()
        self.closed_reason: str | None = None

    # -- socket ------------------------------------------------------------
    async def _send(self, text: str | None = None, data: bytes | None = None) -> None:
        if self.closed_reason is not None:
            raise WorkerUnreachable(self.name, self.closed_reason)
        async with self._send_lock:
            try:
                if text is not None:
                    await self._ws.send_text(text)
                else:
                    await self._ws.send_bytes(data)
            except Exception as exc:  # noqa: BLE001 -- a dead socket is a dropped link
                self.fail_all("link send failed")
                raise WorkerUnreachable(self.name, "link send failed") from exc

    async def close(self, code: int) -> None:
        self.fail_all("link closed")
        try:
            await self._ws.close(code=code)
        except Exception:  # noqa: BLE001 -- already closed by the peer
            pass

    def fail_all(self, reason: str) -> None:
        """Fail every in-flight request at once (the link is gone)."""
        if self.closed_reason is None:
            self.closed_reason = reason
        for st in list(self._streams.values()):
            st.q.put_nowait(("closed", reason))

    # -- inbound frames (called by the route's reader loop) ------------------
    async def feed_text(self, text: str) -> None:
        frame = decode_control(text)
        st = self._streams.get(frame.get("stream", 0))
        kind = frame["type"]
        if kind not in ("head", "end", "error"):
            raise FrameError(f"unexpected {kind!r} frame from worker")
        if st is None or st.terminal:
            return  # a stream already finished (cancel raced its end); nothing queues
        if kind == "head":
            if st.headed:
                raise FrameError(f"second head on stream {st.sid}")
            st.headed = True
            st.q.put_nowait(("head", *_valid_head(frame)))
        else:
            st.terminal = True
            st.q.put_nowait((kind, frame.get("code")))

    async def feed_bytes(self, data: bytes) -> None:
        sid, payload = decode_data(data)
        st = self._streams.get(sid)
        if st is None or st.terminal:
            return
        if not st.headed:
            raise FrameError(f"body before head on stream {sid}")
        if st.outstanding >= self.settings.stream_queue:
            logger.warning("worker link %s: stream %s sent past its credit; failing it", self.name, sid)
            st.terminal = True
            st.q.put_nowait(("error", "flow_control"))
            await self.finish(st, cancel="flow control violated")
            return
        st.outstanding += 1
        st.q.put_nowait(("data", payload))

    # -- requests ----------------------------------------------------------
    async def open_stream(self, method: str, path: str, query: str, headers: list, body: bytes,
                          timeout_s: float | None, slot_timeout: float | None) -> _Stream:
        try:
            await asyncio.wait_for(self._slots.acquire(), slot_timeout)
        except asyncio.TimeoutError:
            raise httpx.PoolTimeout(f"worker link {self.name!r}: all streams busy") from None
        st = _Stream(next(self._ids))
        self._streams[st.sid] = st
        try:
            await self._send(encode_control("open", stream=st.sid, method=method, path=path, query=query,
                                            headers=headers, timeout_s=timeout_s))
            await self._send(encode_control("more", stream=st.sid, n=self.settings.stream_queue))
            for chunk in iter_chunks(body):
                await self._send(data=encode_data(st.sid, chunk))
            await self._send(encode_control("end", stream=st.sid))
        except BaseException:
            await self.finish(st, cancel="request aborted")
            raise
        return st

    async def next_item(self, st: _Stream, timeout: float | None):
        """The next queued item of a stream; returns credit for body frames."""
        try:
            item = await asyncio.wait_for(st.q.get(), timeout)
        except asyncio.TimeoutError:
            await self.finish(st, cancel="timeout")
            raise httpx.ReadTimeout(f"worker {self.name!r} timed out") from None
        except asyncio.CancelledError:
            await self.finish(st, cancel="caller cancelled")
            raise
        if item[0] == "data":
            st.outstanding -= 1
            st.consumed += 1
            if st.consumed >= max(1, self.settings.stream_queue // 2) and not st.done:
                n, st.consumed = st.consumed, 0
                try:
                    await self._send(encode_control("more", stream=st.sid, n=n))
                except WorkerUnreachable:
                    pass  # the closed marker is already queued behind this item
        elif item[0] == "closed":
            await self.finish(st)
            raise WorkerUnreachable(self.name, item[1])
        return item

    async def finish(self, st: _Stream, cancel: str | None = None) -> None:
        """Release a stream exactly once; ``cancel`` aborts the worker's upstream call."""
        if st.done:
            return
        st.done = True
        self._streams.pop(st.sid, None)
        self._slots.release()
        if cancel is not None and self.closed_reason is None:
            try:
                await self._send(encode_control("cancel", stream=st.sid, reason=cancel))
            except WorkerUnreachable:
                pass
