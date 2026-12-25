"""Stream rework for the inbox link routes (tsk-fxom6t, round 2).

These fail on 3e1d2c2b first: the stream never looks at taOSmd's status (a
401/403/400/404/409 refusal becomes a 200 text/event-stream with the JSON as
a "frame"), an unfinished frame is sent as a whole one, the upstream client
has no connect/read limit, the disconnect poll wakes 20x a second, and the
generation check accepts non-ASCII digits and any length.
"""
from __future__ import annotations

import asyncio
import json
import time
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from starlette.requests import Request

import tinyagentos.routes.a2a_bus_inbox as mod
from test_routes_a2a_bus_inbox import (  # noqa: F401
    _INBOX_PATCH,
    _bare,
    _make_agent,
    _mock_bus_stream,
    _route_request,
    bus_client,
)


def _open_ctx(status: int, json_body: dict, sse_lines: list[str] | None = None):
    """A mock httpx.AsyncClient for the OPEN path: client.send() answers with
    *status* and *json_body*; on 200 the returned response streams *sse_lines*
    via aiter_lines() (the shape the reworked relay reads)."""
    resp = MagicMock()
    resp.status_code = status
    resp.headers = {"content-type": "application/json"}
    resp.json.return_value = json_body
    resp.text = json.dumps(json_body)
    resp.aread = AsyncMock()
    resp.aclose = AsyncMock()

    client = AsyncMock()
    client.build_request = MagicMock(return_value=MagicMock())
    client.send = AsyncMock(return_value=resp)

    if sse_lines is not None:
        async def _gen():
            for ln in sse_lines:
                yield ln
        resp.aiter_lines = MagicMock(return_value=_gen())
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    return client, resp


@pytest.mark.asyncio
class TestStreamOpeningStatus:
    async def test_stream_409_comes_through_with_status_and_body(self, bus_client):  # noqa: F811
        """A 409 old_generation on the OPEN must come back as 409 + JSON body,
        not a 200 text/event-stream with the JSON as a frame."""
        cid, token = await _make_agent(bus_client._app)
        client, _resp = _open_ctx(409, {"error": "old_generation", "generation": 3})
        with patch(_INBOX_PATCH, return_value=client):
            async with _bare(bus_client._app) as bare:
                resp = await bare.get(
                    "/api/a2a/bus/inbox/stream",
                    params={"generation": 7},
                    headers={"Authorization": f"Bearer {token}"},
                )
        assert resp.status_code == 409
        assert not resp.headers.get("content-type", "").startswith("text/event-stream")
        assert resp.json() == {"error": "old_generation", "generation": 3}

    async def test_stream_404_from_older_bus_comes_through(self, bus_client):  # noqa: F811
        """A 404 on an older bus (route missing) must come back as 404, plainly."""
        cid, token = await _make_agent(bus_client._app)
        client, _resp = _open_ctx(404, {"error": "not_found"})
        with patch(_INBOX_PATCH, return_value=client):
            async with _bare(bus_client._app) as bare:
                resp = await bare.get(
                    "/api/a2a/bus/inbox/stream",
                    params={"generation": 7},
                    headers={"Authorization": f"Bearer {token}"},
                )
        assert resp.status_code == 404
        assert not resp.headers.get("content-type", "").startswith("text/event-stream")

    async def test_stream_401_shared_service_token_comes_through(self, bus_client):  # noqa: F811
        """A 401 because of a shared service token must come back as 401, plainly,
        not retried and not turned into a stream."""
        cid, token = await _make_agent(bus_client._app)
        client, _resp = _open_ctx(401, {"error": "registry auth required"})
        with patch(_INBOX_PATCH, return_value=client):
            async with _bare(bus_client._app) as bare:
                resp = await bare.get(
                    "/api/a2a/bus/inbox/stream",
                    params={"generation": 7},
                    headers={"Authorization": f"Bearer {token}"},
                )
        assert resp.status_code == 401
        assert not resp.headers.get("content-type", "").startswith("text/event-stream")

    async def test_stream_bus_not_reachable_at_open_is_502(self, bus_client):  # noqa: F811
        """The bus not reachable while OPENING is a 502, not a 200 stream."""
        cid, token = await _make_agent(bus_client._app)
        client = AsyncMock()
        client.send = AsyncMock(side_effect=ConnectionError("refused"))
        client.__aenter__ = AsyncMock(return_value=client)
        client.__aexit__ = AsyncMock(return_value=False)
        with patch(_INBOX_PATCH, return_value=client):
            async with _bare(bus_client._app) as bare:
                resp = await bare.get(
                    "/api/a2a/bus/inbox/stream",
                    params={"generation": 7},
                    headers={"Authorization": f"Bearer {token}"},
                )
        assert resp.status_code == 502


@pytest.mark.asyncio
class TestStreamFrameIntegrity:
    async def test_upstream_cut_mid_frame_drops_that_frame(self, bus_client):  # noqa: F811
        """When the upstream ends in the middle of a frame, the unfinished frame
        is DROPPED (a cut data line would be read as a mail), not sent whole."""
        cid, token = await _make_agent(bus_client._app)
        # One complete frame, then a half frame with no blank-line terminator.
        frame = json.dumps({"id": 1, "body": "hi"})
        lines = ["id: 1", f"data: {frame}", "", "id: 2", "data: {\"id\": 2, \"bo"]
        client, _resp = _open_ctx(200, {}, sse_lines=lines)
        with patch(_INBOX_PATCH, return_value=client):
            async with _bare(bus_client._app) as bare:
                resp = await bare.get(
                    "/api/a2a/bus/inbox/stream",
                    params={"generation": 7},
                    headers={"Authorization": f"Bearer {token}"},
                )
        assert resp.status_code == 200
        body = resp.text
        assert '"id": 1' in body or '"id":1' in body, "the complete frame must arrive"
        assert '"id": 2' not in body and '"id":2' not in body, (
            "the unfinished frame must be dropped, not sent as a whole one"
        )


@pytest.mark.asyncio
class TestStreamLimitsAndGeneration:
    async def test_upstream_client_has_connect_and_read_limits(self, bus_client):  # noqa: F811
        """timeout=None also means no limit for connecting and a dead connection.
        The open client must set connect 10 s and read 30 s."""
        cid, token = await _make_agent(bus_client._app)
        seen = {}

        def _factory(*args, **kwargs):
            seen.update(kwargs)
            client, _resp = _open_ctx(200, {}, sse_lines=[])
            return client

        with patch(_INBOX_PATCH, side_effect=_factory):
            async with _bare(bus_client._app) as bare:
                await bare.get(
                    "/api/a2a/bus/inbox/stream",
                    params={"generation": 7},
                    headers={"Authorization": f"Bearer {token}"},
                )
        timeout = seen.get("timeout")
        assert timeout is not None, "the stream client must not use timeout=None"
        connect = getattr(timeout, "connect", None)
        read = getattr(timeout, "read", None)
        assert connect == 10.0, f"connect must be 10 s, got {connect}"
        assert read == 30.0, f"read must be 30 s, got {read}"

    async def test_generation_must_be_1_to_18_ascii_digits(self, bus_client):  # noqa: F811
        """generation.isdigit() takes non-ASCII digits and any length; the rule
        must match the message id: 1 to 18 ASCII digits."""
        cid, token = await _make_agent(bus_client._app)
        for bad in ["\u0667", "1" * 19, "07x", ""]:
            async with _bare(bus_client._app) as bare:
                resp = await bare.get(
                    "/api/a2a/bus/inbox/stream",
                    params={"generation": bad},
                    headers={"Authorization": f"Bearer {token}"},
                )
            assert resp.status_code == 400, f"generation {bad!r} must be a 400"

    async def test_disconnect_poll_is_one_second(self, bus_client):  # noqa: F811
        """Looking for a departed client every 0.05 s is 20 wake-ups a second per
        agent for ever; the poll interval must be 1 s."""
        assert mod._DISCONNECT_POLL_SECONDS == 1.0, (
            f"disconnect poll must be 1 s, got {mod._DISCONNECT_POLL_SECONDS}"
        )


@asynccontextmanager
async def _real_bus(status_line: str, headers: str, body: bytes, *, hold: bool = False):
    """A real HTTP server on a free local port, so the relay runs against real
    httpx: a mocked response answers .json() even when nobody read the body.
    Yields (url, gone); *gone* is set when the relay closes its connection."""
    gone = asyncio.Event()

    async def _serve(reader, writer):
        try:
            await reader.readuntil(b"\r\n\r\n")
            writer.write(f"HTTP/1.1 {status_line}\r\n{headers}\r\n".encode() + body)
            await writer.drain()
            if hold:
                await reader.read()
                gone.set()
        except (ConnectionError, asyncio.IncompleteReadError):
            gone.set()
        finally:
            writer.close()

    server = await asyncio.start_server(_serve, "127.0.0.1", 0)
    try:
        yield f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}", gone
    finally:
        server.close()


@pytest.mark.asyncio
class TestStreamAgainstRealHttp:
    @pytest.mark.parametrize("status_line, payload", [
        ("409 Conflict", {"error": "old_generation"}),
        ("401 Unauthorized", {"error": "registry auth required"}),
        ("404 Not Found", {"error": "not_found"}),
    ], ids=["409", "401", "404"])
    async def test_refusal_body_is_read_and_passed_on(self, bus_client, status_line, payload):  # noqa: F811
        _cid, token = await _make_agent(bus_client._app)
        raw = json.dumps(payload).encode()
        headers = f"Content-Type: application/json\r\nContent-Length: {len(raw)}\r\n"
        async with _real_bus(status_line, headers, raw) as (url, _gone):
            with patch.object(mod, "_bus_url", return_value=url):
                async with _bare(bus_client._app) as bare:
                    resp = await bare.get(
                        "/api/a2a/bus/inbox/stream", params={"generation": 7},
                        headers={"Authorization": f"Bearer {token}"},
                    )
        assert resp.status_code == int(status_line[:3])
        assert resp.json() == payload

    async def test_refusal_that_is_not_json_keeps_its_status(self, bus_client):  # noqa: F811
        _cid, token = await _make_agent(bus_client._app)
        async with _real_bus("503 Service Unavailable", "Content-Length: 4\r\n", b"busy") as (url, _gone):
            with patch.object(mod, "_bus_url", return_value=url):
                async with _bare(bus_client._app) as bare:
                    resp = await bare.get(
                        "/api/a2a/bus/inbox/stream", params={"generation": 7},
                        headers={"Authorization": f"Bearer {token}"},
                    )
        assert resp.status_code == 503
        assert resp.json() == {"error": "busy"}

    async def test_whole_frames_arrive_and_the_cut_one_does_not(self, bus_client):  # noqa: F811
        _cid, token = await _make_agent(bus_client._app)
        body = b': keepalive\n\nid: 1\ndata: {"id": 1}\n\nid: 2\ndata: {"id": 2, "bo'
        async with _real_bus("200 OK", "Content-Type: text/event-stream\r\n", body) as (url, _gone):
            with patch.object(mod, "_bus_url", return_value=url):
                async with _bare(bus_client._app) as bare:
                    resp = await bare.get(
                        "/api/a2a/bus/inbox/stream", params={"generation": 7},
                        headers={"Authorization": f"Bearer {token}"},
                    )
        assert resp.status_code == 200
        assert resp.text == ': keepalive\n\nid: 1\ndata: {"id": 1}\n\n'

    async def test_a_lost_right_closes_the_connection_to_the_bus(self, bus_client, monkeypatch):  # noqa: F811
        """The relay is waiting for the next line when the right goes: it must
        end, close the connection to the bus and leave no task behind."""
        _cid, token = await _make_agent(bus_client._app)
        monkeypatch.setattr(mod, "_RIGHT_CHECK_SECONDS", 0.05)
        monkeypatch.setattr(mod, "_right_still_holds", AsyncMock(return_value=False))
        faults: list[dict] = []
        asyncio.get_running_loop().set_exception_handler(lambda _loop, ctx: faults.append(ctx))
        head = "Content-Type: text/event-stream\r\n"
        async with _real_bus("200 OK", head, b": keepalive\n\n", hold=True) as (url, gone):
            with patch.object(mod, "_bus_url", return_value=url):
                resp = await mod.inbox_stream(_route_request(bus_client._app, token))
                before = asyncio.all_tasks()
                chunks = [chunk async for chunk in resp.body_iterator]
                assert asyncio.all_tasks() <= before, "the relay left a task running"
            await asyncio.wait_for(gone.wait(), 5)
        assert chunks == [": keepalive\n\n"]
        assert faults == []

    async def test_the_client_poll_stops_when_the_stream_ends(self, bus_client):  # noqa: F811
        """Through the whole app, where the end of the stream can meet the poll
        inside is_disconnected(), which swallows a cancel: the stream must end
        anyway and leave no poll behind."""
        _cid, token = await _make_agent(bus_client._app)
        body = b'id: 1\ndata: {"id": 1}\n\n'
        async with _real_bus("200 OK", "Content-Type: text/event-stream\r\n", body) as (url, _gone):
            with patch.object(mod, "_bus_url", return_value=url):
                async with _bare(bus_client._app) as bare:
                    await asyncio.wait_for(bare.get(
                        "/api/a2a/bus/inbox/stream", params={"generation": 7},
                        headers={"Authorization": f"Bearer {token}"},
                    ), 20)
        left = [t for t in asyncio.all_tasks() if "_wait_disconnect" in repr(t.get_coro())]
        assert left == []

    async def test_a_client_that_leaves_closes_the_connection_to_the_bus(self, bus_client, monkeypatch):  # noqa: F811
        """The bus is quiet and never ends the stream itself: only the client
        leaving can close the connection."""
        _cid, token = await _make_agent(bus_client._app)
        monkeypatch.setattr(mod, "_DISCONNECT_POLL_SECONDS", 0.02)
        left = asyncio.Event()

        async def _receive():
            await left.wait()
            return {"type": "http.disconnect"}

        request = Request(_route_request(bus_client._app, token).scope, receive=_receive)
        head = "Content-Type: text/event-stream\r\n"
        async with _real_bus("200 OK", head, b": keepalive\n\n", hold=True) as (url, gone):
            with patch.object(mod, "_bus_url", return_value=url):
                resp = await mod.inbox_stream(request)
                frames = resp.body_iterator.__aiter__()
                assert await asyncio.wait_for(frames.__anext__(), 5) == ": keepalive\n\n"
                rest = asyncio.ensure_future(frames.__anext__())
                await asyncio.sleep(0.1)
                assert not rest.done() and not gone.is_set()
                left.set()
                with pytest.raises(StopAsyncIteration):
                    await asyncio.wait_for(rest, 5)
            await asyncio.wait_for(gone.wait(), 5)

    async def test_a_frame_is_passed_on_within_50_ms(self, bus_client):  # noqa: F811
        """The delay the relay adds, per frame: 19 of 20 stay under 50 ms."""
        _cid, token = await _make_agent(bus_client._app)

        async def _serve(reader, writer):
            await reader.readuntil(b"\r\n\r\n")
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\n\r\n")
            for _ in range(40):
                writer.write(f"data: {time.monotonic()}\n\n".encode())
                await writer.drain()
                await asyncio.sleep(0.01)
            writer.close()

        server = await asyncio.start_server(_serve, "127.0.0.1", 0)
        url = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}"
        try:
            with patch.object(mod, "_bus_url", return_value=url):
                resp = await mod.inbox_stream(_route_request(bus_client._app, token))
                delays = [time.monotonic() - float(f[6:]) async for f in resp.body_iterator]
        finally:
            server.close()
        assert len(delays) == 40
        assert sorted(delays)[37] < 0.05
