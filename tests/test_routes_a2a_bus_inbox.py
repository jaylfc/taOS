"""Inbox link routes for the A2A bus proxy: claim, heartbeat, inbox stream,
state and ack (tsk-fxom6t).

The agent identity comes ONLY from the caller's registry token, forwarded
verbatim to taOSmd. A signed-in person or the host local token gets 403 on
every one of these routes. taOSmd's status and body come back unchanged
(409 above all); a 404 (older bus) and a shared-token 401 are said plainly.
"""
from __future__ import annotations

import asyncio
import json
import logging
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from tinyagentos.agent_registry_store import mint_registry_token

from taos_test_csrf import csrf_event_hooks

# The proxy module that carries the inbox routes. Patched everywhere so no
# test ever reaches a real bus.
_INBOX_PATCH = "tinyagentos.routes.a2a_bus_inbox.httpx.AsyncClient"


def _mock_bus_post(json_payload: dict, *, status: int = 200):
    """A mock httpx.AsyncClient whose .post() returns *json_payload*."""
    mock_resp = MagicMock()
    mock_resp.status_code = status
    mock_resp.json.return_value = json_payload

    mock_client = AsyncMock()
    mock_client.post.return_value = mock_resp

    mock_ctx = AsyncMock()
    mock_ctx.__aenter__ = AsyncMock(return_value=mock_client)
    mock_ctx.__aexit__ = AsyncMock(return_value=False)
    return mock_ctx, mock_client


def _stream_ctx(gen):
    """An httpx mock whose .send() opens a 200 stream running *gen*.

    The reworked relay opens the upstream with client.send(req, stream=True)
    and reads the returned response's aiter_lines(), so the mock returns a
    200 response whose aiter_lines() runs *gen*.
    """
    upstream_resp = MagicMock()
    upstream_resp.status_code = 200
    upstream_resp.aiter_lines = MagicMock(return_value=gen())
    upstream_resp.aclose = AsyncMock()
    client_ctx = AsyncMock()
    client_ctx.build_request = MagicMock(return_value=MagicMock())
    client_ctx.send = AsyncMock(return_value=upstream_resp)
    client_ctx.aclose = AsyncMock()
    client_ctx.__aenter__ = AsyncMock(return_value=client_ctx)
    client_ctx.__aexit__ = AsyncMock(return_value=False)
    return client_ctx


def _mock_bus_stream(sse_lines):
    """A mock httpx.AsyncClient whose .stream() yields *sse_lines*."""
    async def _gen():
        for ln in sse_lines:
            yield ln
    return _stream_ctx(_gen)


def _mock_bus_stream_blocking():
    """An upstream stream that never yields (blocks until cancelled)."""
    async def _gen():
        await asyncio.Event().wait()
        yield  # pragma: no cover
    return _stream_ctx(_gen)


@pytest_asyncio.fixture
async def bus_client(app, tmp_data_dir):
    """Admin client with the registry + grants stores initialised."""
    for attr in ("agent_registry", "agent_grants", "metrics"):
        store = getattr(app.state, attr)
        if store._db is None:
            await store.init()
    app.state.auth.setup_user("admin", "Test Admin", "", "testpass")
    record = app.state.auth.find_user("admin")
    uid = record["id"] if record else ""
    token = app.state.auth.create_session(user_id=uid, long_lived=True)
    app.state._startup_complete = True
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        cookies={"taos_session": token},
        event_hooks=csrf_event_hooks(),
    ) as c:
        c._app = app
        c._test_admin_uid = uid
        yield c
    for attr in ("agent_registry", "agent_grants", "metrics"):
        store = getattr(app.state, attr)
        if store._db is not None:
            await store.close()


async def _make_agent(app, *, scopes=("a2a_receive",), handle="@inbox-agent", origin="taos-deployed", owner=None):
    """Register an active agent with *scopes*, return (canonical_id, jwt)."""
    registry = app.state.agent_registry
    grants = app.state.agent_grants
    priv, _pub = app.state.agent_registry_keypair
    rec = await registry.register(
        framework="taosmd", display_name="Inbox Agent", origin=origin, handle=handle,
        **({"user_id": owner} if owner else {}),
    )
    cid = rec["canonical_id"]
    if rec.get("status") != "active":
        await registry.set_status(cid, "active")
    for scope in scopes:
        await grants.add_grant(cid, scope)
    token = mint_registry_token(cid, priv, user_id="u", framework="taosmd")
    return cid, token


def _bare(app):
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def _route_request(app, token: str, *, query: str = "generation=7"):
    """A starlette Request for a direct call to a route function.

    ``scope["app"]`` is set so ``check_agent_scope`` (which reads the registry
    and grants stores off ``request.app.state``) resolves against *app*.
    """
    from starlette.requests import Request

    scope = {
        "type": "http", "method": "GET", "path": "/api/a2a/bus/inbox/stream",
        "root_path": "", "scheme": "http", "http_version": "1.1",
        "headers": [(b"authorization", f"Bearer {token}".encode())],
        "query_string": query.encode(), "server": ("test", 80),
        "client": ("127.0.0.1", 12345), "app": app,
    }

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    return Request(scope, receive=receive)


# Every link route the controller exposes, with a body/query that is valid.
_LINK_ROUTES = [
    ("POST", "/api/a2a/bus/link/claim", {"placement": "worker-1"}, None),
    ("POST", "/api/a2a/bus/link/heartbeat", {"generation": 1}, None),
    ("POST", "/api/a2a/bus/inbox/123/state", {"generation": 1, "attempt": 1, "state": "handled"}, None),
    ("POST", "/api/a2a/bus/ack", {"message_id": 123}, None),
    ("GET", "/api/a2a/bus/inbox/stream", None, {"generation": 1}),
]


@pytest.mark.asyncio
class TestIdentityFromTokenOnly:
    async def test_person_session_is_403_on_every_route(self, bus_client):
        """A signed-in person may not read or move an agent's inbox (403)."""
        for method, path, body, params in _LINK_ROUTES:
            if method == "POST":
                resp = await bus_client.post(path, json=body)
            else:
                resp = await bus_client.get(path, params=params)
            assert resp.status_code == 403, f"{method} {path} gave {resp.status_code}"

    async def test_ordinary_person_session_is_403_on_every_route(self, bus_client):
        """A signed-in person who is not an admin gets the same 403, not a 401."""
        auth = bus_client._app.state.auth
        code = auth.add_user_invite("sam", "admin")
        auth.complete_invite("sam", code, "Sam", "", "testpass2")
        session = auth.create_session(user_id=auth.find_user("sam")["id"], long_lived=True)
        async with AsyncClient(
            transport=ASGITransport(app=bus_client._app), base_url="http://test",
            cookies={"taos_session": session}, event_hooks=csrf_event_hooks(),
        ) as person:
            for method, path, body, params in _LINK_ROUTES:
                resp = await person.request(method, path, json=body, params=params)
                assert resp.status_code == 403, f"{method} {path} gave {resp.status_code}"

    async def test_a_native_agent_with_an_owner_gets_through(self, bus_client):
        """Its own token puts the owner's id on the request: still an agent."""
        from tinyagentos.native_agent_identity import NATIVE_AGENT_ORIGIN

        _cid, token = await _make_agent(
            bus_client._app, origin=NATIVE_AGENT_ORIGIN, owner=bus_client._test_admin_uid)
        ctx, client = _mock_bus_post({"ok": True})
        with patch(_INBOX_PATCH, return_value=ctx):
            async with _bare(bus_client._app) as bare:
                resp = await bare.post("/api/a2a/bus/link/heartbeat", json={"generation": 1},
                                       headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200, resp.text
        assert client.post.called

    async def test_host_local_token_is_403_on_every_route(self, bus_client):
        """The host local token is admin-equivalent on the controller but is
        never an agent identity: 403 on every link route."""
        local_token = bus_client._app.state.auth.get_local_token()
        async with _bare(bus_client._app) as bare:
            for method, path, body, params in _LINK_ROUTES:
                headers = {"Authorization": f"Bearer {local_token}"}
                if method == "POST":
                    resp = await bare.post(path, json=body, headers=headers)
                else:
                    resp = await bare.get(path, params=params, headers=headers)
                assert resp.status_code == 403, f"{method} {path} gave {resp.status_code}"

    async def test_agent_identity_is_the_token_sub_not_the_body(self, bus_client):
        """The agent comes from the token, never from a body or query field:
        an identity field in the body is refused with 400, and a clean claim
        forwards the caller's OWN credential and nothing else."""
        cid, token = await _make_agent(bus_client._app)
        # An identity field in the body is not an identity source: 400.
        ctx, _client = _mock_bus_post({"ok": True})
        with patch(_INBOX_PATCH, return_value=ctx):
            async with _bare(bus_client._app) as bare:
                resp = await bare.post(
                    "/api/a2a/bus/link/claim",
                    json={"placement": "w1", "agent": "somebody-else", "agent_id": "nope"},
                    headers={"Authorization": f"Bearer {token}"},
                )
        assert resp.status_code == 400
        # A clean claim: the credential that proves the identity travels with it.
        ctx, client = _mock_bus_post({"generation": 9, "unfinished": 0, "heartbeat_s": 15, "confirm_s": 30})
        with patch(_INBOX_PATCH, return_value=ctx):
            async with _bare(bus_client._app) as bare:
                resp = await bare.post(
                    "/api/a2a/bus/link/claim",
                    json={"placement": "w1"},
                    headers={"Authorization": f"Bearer {token}"},
                )
        assert resp.status_code == 200
        sent = client.post.call_args.kwargs["json"]
        assert set(sent) <= {"placement", "takeover", "start_after", "allow_many"}
        headers = client.post.call_args.kwargs.get("headers") or {}
        assert headers.get("Authorization") == f"Bearer {token}"

    async def test_no_token_is_401_without_calling_taOSmd(self, bus_client):
        """No token: 401, and NO request is made to taOSmd at all."""
        ctx, client = _mock_bus_post({"ok": True})
        with patch(_INBOX_PATCH, return_value=ctx):
            async with _bare(bus_client._app) as bare:
                for method, path, body, params in _LINK_ROUTES:
                    if method == "POST":
                        resp = await bare.post(path, json=body)
                    else:
                        resp = await bare.get(path, params=params)
                    assert resp.status_code == 401, f"{method} {path} gave {resp.status_code}"
        # The upstream client was never entered: nothing was sent to taOSmd.
        assert not client.post.called
        assert not client.stream.called


@pytest.mark.asyncio
class TestPassthrough:
    async def test_409_comes_through_with_its_body(self, bus_client):
        """A 409 from taOSmd is returned unchanged, body included."""
        cid, token = await _make_agent(bus_client._app)
        ctx, _client = _mock_bus_post({"error": "not_in_list"}, status=409)
        with patch(_INBOX_PATCH, return_value=ctx):
            async with _bare(bus_client._app) as bare:
                resp = await bare.post(
                    "/api/a2a/bus/link/claim",
                    json={"placement": "w1"},
                    headers={"Authorization": f"Bearer {token}"},
                )
        assert resp.status_code == 409
        assert resp.json() == {"error": "not_in_list"}

    async def test_404_from_older_bus_is_plain_not_retried(self, bus_client):
        """An older taOSmd without the route answers 404: said plainly, once,
        never retried in a loop."""
        cid, token = await _make_agent(bus_client._app)
        ctx, client = _mock_bus_post({"error": "not found"}, status=404)
        with patch(_INBOX_PATCH, return_value=ctx):
            async with _bare(bus_client._app) as bare:
                resp = await bare.post(
                    "/api/a2a/bus/link/claim",
                    json={"placement": "w1"},
                    headers={"Authorization": f"Bearer {token}"},
                )
        assert resp.status_code == 404
        # Exactly ONE upstream call: no retry storm.
        assert client.post.call_count == 1

    async def test_401_shared_service_token_is_plain_not_retried(self, bus_client):
        """A bus configured with a shared server token answers 401 to the
        agent's registry token. Said plainly, never retried for ever."""
        cid, token = await _make_agent(bus_client._app)
        ctx, client = _mock_bus_post(
            {"error": "registry auth: Bearer token with sub claim required"}, status=401
        )
        with patch(_INBOX_PATCH, return_value=ctx):
            async with _bare(bus_client._app) as bare:
                resp = await bare.post(
                    "/api/a2a/bus/link/heartbeat",
                    json={"generation": 5},
                    headers={"Authorization": f"Bearer {token}"},
                )
        assert resp.status_code == 401
        assert client.post.call_count == 1

    async def test_unknown_body_field_is_400(self, bus_client):
        """A body field outside the allow list is refused with 400, not passed
        on (the agent is only the token's sub)."""
        cid, token = await _make_agent(bus_client._app)
        ctx, _client = _mock_bus_post({"ok": True})
        with patch(_INBOX_PATCH, return_value=ctx):
            async with _bare(bus_client._app) as bare:
                resp = await bare.post(
                    "/api/a2a/bus/link/heartbeat",
                    json={"generation": 5, "evil": "x"},
                    headers={"Authorization": f"Bearer {token}"},
                )
        assert resp.status_code == 400

    async def test_claim_passes_allowed_fields_only(self, bus_client):
        """claim forwards placement/takeover/start_after/allow_many, nothing else."""
        cid, token = await _make_agent(bus_client._app)
        ctx, client = _mock_bus_post({"generation": 1, "unfinished": 0, "heartbeat_s": 15, "confirm_s": 30})
        with patch(_INBOX_PATCH, return_value=ctx):
            async with _bare(bus_client._app) as bare:
                resp = await bare.post(
                    "/api/a2a/bus/link/claim",
                    json={"placement": "w1", "takeover": True, "start_after": 3, "junk": "x"},
                    headers={"Authorization": f"Bearer {token}"},
                )
        assert resp.status_code == 400  # junk is not on the allow list
        sent = client.post.call_args.kwargs["json"] if client.post.called else None
        assert sent is None or set(sent) <= {"placement", "takeover", "start_after", "allow_many"}


@pytest.mark.asyncio
class TestStreamLifecycle:
    async def test_ids_survive_the_proxy(self, bus_client):
        """The message id on the id: line and the data: envelope pass through."""
        cid, token = await _make_agent(bus_client._app)
        frame = json.dumps({"id": 42, "from": "x", "body": "hi", "attempt": 1, "possible_repeat": False, "generation": 7})
        ctx = _mock_bus_stream(["id: 42", f"data: {frame}", ""])
        with patch(_INBOX_PATCH, return_value=ctx):
            async with _bare(bus_client._app) as bare:
                resp = await bare.get(
                    "/api/a2a/bus/inbox/stream",
                    params={"generation": 7},
                    headers={"Authorization": f"Bearer {token}"},
                )
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/event-stream")
        assert "id: 42" in resp.text
        assert '"id": 42' in resp.text or '"id":42' in resp.text

    async def test_last_event_id_forwarded_unchanged(self, bus_client):
        """Last-Event-ID goes through unchanged in both directions."""
        cid, token = await _make_agent(bus_client._app)
        ctx = _mock_bus_stream([])
        with patch(_INBOX_PATCH, return_value=ctx):
            async with _bare(bus_client._app) as bare:
                resp = await bare.get(
                    "/api/a2a/bus/inbox/stream",
                    params={"generation": 7},
                    headers={"Authorization": f"Bearer {token}", "Last-Event-ID": "99"},
                )
        assert resp.status_code == 200
        # The request built for the upstream open carries the headers.
        built = ctx.build_request.call_args
        headers = built.args[3] if len(built.args) > 3 else (built.kwargs.get("headers") or {})
        assert headers.get("Last-Event-ID") == "99" or headers.get("last-event-id") == "99"

    async def test_right_taken_away_ends_stream_within_15s(self, bus_client, monkeypatch):
        """When the a2a_receive grant is taken away mid-stream, the open stream
        ends at the next re-check (<= 15 s), it does not run for ever."""
        import tinyagentos.routes.a2a_bus_inbox as mod

        monkeypatch.setattr(mod, "_RIGHT_CHECK_SECONDS", 0.05, raising=False)
        cid, token = await _make_agent(bus_client._app)
        ctx = _mock_bus_stream_blocking()
        request = _route_request(bus_client._app, token)
        with patch(_INBOX_PATCH, return_value=ctx):
            resp = await mod.inbox_stream(request)
            assert resp.status_code == 200
            # Let the relay open, then take the right away while it is running.
            await asyncio.sleep(0.02)
            await bus_client._app.state.agent_grants.revoke_grant(cid, "a2a_receive")
            # Draining must END within the re-check window, not block for ever.
            try:
                async for _chunk in resp.body_iterator:
                    pass
            except Exception:
                pass

    async def test_no_waiting_between_events(self, bus_client):
        """Frames that arrive back to back are relayed with no artificial wait:
        20 frames relay in well under a second (a per-frame sleep would blow it)."""
        cid, token = await _make_agent(bus_client._app)
        lines = []
        for i in range(20):
            lines.append(f"id: {i}")
            lines.append(f'data: {{"id": {i}}}')
            lines.append("")
        ctx = _mock_bus_stream(lines)
        with patch(_INBOX_PATCH, return_value=ctx):
            async with _bare(bus_client._app) as bare:
                t0 = asyncio.get_event_loop().time()
                resp = await bare.get(
                    "/api/a2a/bus/inbox/stream",
                    params={"generation": 7},
                    headers={"Authorization": f"Bearer {token}"},
                )
                body = resp.text
                elapsed = asyncio.get_event_loop().time() - t0
        assert body.count("id: ") == 20
        # A per-frame wait (e.g. the old 0.05 s poll) would make 20 frames take >= 1 s.
        assert elapsed < 1.0, f"relay added {elapsed:.3f}s for 20 frames, over budget"

    async def test_one_pass_raising_does_not_kill_the_loop(self, bus_client):
        """A loop that runs for ever needs a test in which one pass raises.
        A mid-stream fault ends the relay quietly (a trailing ': stream error'
        comment frame) instead of crashing the connection or hanging it."""
        import tinyagentos.routes.a2a_bus_inbox as mod

        cid, token = await _make_agent(bus_client._app)

        async def _gen():
            yield "id: 1"
            yield 'data: {"id": 1}'
            yield ""
            raise RuntimeError("upstream blew up mid-stream")

        client_ctx = _stream_ctx(_gen)

        request = _route_request(bus_client._app, token)
        with patch(_INBOX_PATCH, return_value=client_ctx):
            resp = await mod.inbox_stream(request)
            assert resp.status_code == 200
            chunks = []
            async for chunk in resp.body_iterator:
                chunks.append(chunk)
        joined = "".join(chunks)
        assert "id: 1" in joined, "the good frames before the fault must still arrive"
        assert "stream error" in joined, "the fault must be signalled, not silent"


@pytest.mark.asyncio
class TestNoSecretsInLogs:
    async def test_no_message_text_or_token_in_logs(self, bus_client, caplog):
        """A message body and the caller's token must never reach a log line,
        on any of the five routes (caplog at DEBUG)."""
        cid, token = await _make_agent(bus_client._app)
        secret_body = "TOPSECRET-MESSAGE-TEXT-xyz"
        ctx, _client = _mock_bus_post({"id": 1, "ok": True})
        with caplog.at_level(logging.DEBUG), patch(_INBOX_PATCH, return_value=ctx):
            async with _bare(bus_client._app) as bare:
                await bare.post(
                    "/api/a2a/bus/link/claim",
                    json={"placement": "w1"},
                    headers={"Authorization": f"Bearer {token}"},
                )
                await bare.post(
                    "/api/a2a/bus/ack",
                    json={"message_id": 1},
                    headers={"Authorization": f"Bearer {token}"},
                )
                await bare.post(
                    "/api/a2a/bus/inbox/9/state",
                    json={"generation": 1, "attempt": 1, "state": "handled", "error": secret_body},
                    headers={"Authorization": f"Bearer {token}"},
                )
        everything = caplog.text
        assert secret_body not in everything
        assert token not in everything
        # The raw JWT fragment must not appear either.
        assert token.split(".")[1][:10] not in everything if "." in token else True


@pytest.mark.asyncio
class TestSendKeepsIntentAndKind:
    async def test_send_passes_intent_and_kind(self, bus_client):
        """intent and kind are passed on at send; today intent is dropped."""
        cid, token = await _make_agent(bus_client._app, scopes=("a2a_send",))
        ctx, client = _mock_bus_post({"id": 1, "from": cid, "thread": "build", "kind": "chat"})
        with patch("tinyagentos.routes.a2a_bus.httpx.AsyncClient", return_value=ctx):
            async with _bare(bus_client._app) as bare:
                resp = await bare.post(
                    "/api/a2a/bus/send",
                    json={"thread": "build", "body": "hi", "intent": "request", "kind": "chat"},
                    headers={"Authorization": f"Bearer {token}"},
                )
        assert resp.status_code == 200
        sent = client.post.call_args.kwargs["json"]
        assert sent.get("intent") == "request", "intent was dropped at send"
        assert sent.get("kind") == "chat"