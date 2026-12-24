"""tsk-ogzjoe: the controller forwards a VERIFIED token on bus READS.

Today only the send path (POST /api/a2a/bus/send) forwards a credential; the
read proxies (channels, messages, stream, and the channel-exists probe) call the
bus with no Authorization header, so the bus read-gate enforce mode (tsk-rn6rjb)
has nothing to verify. These tests pin the wanted behaviour, mocked at the HTTP
layer with respx (the same shape tests/test_a2a_bus.py uses):

  1. an agent caller's own registry JWT is forwarded verbatim on all three reads;
  2. an admin session / host-local-token caller forwards the controller's OWN
     service identity token (never the user's session cookie);
  3. a token that failed our check is never forwarded (401, no upstream call);
  4. no credential -> 401 from taOS and no call to the bus;
  5. tokens never appear in logs;
  6. a non-loopback http bus withholds the credential (read continues as today);
  7. no service token available -> reads go on as today (no header, no crash).

Outbound bus calls are mocked with respx; the bus URL is pinned via
TAOS_A2A_BUS_URL so the mocked routes match deterministically.
"""
from __future__ import annotations

import logging

import pytest
import pytest_asyncio
import respx
from httpx import ASGITransport, AsyncClient, Response

import tinyagentos.a2a_bus_access as bus_access
from tinyagentos.agent_registry_store import mint_registry_token
from tinyagentos.controller_service_identity import controller_token_path
from taos_test_csrf import csrf_event_hooks

_BUS = "http://127.0.0.1:7900"  # loopback: the credential crosses (default bus)
_PRIVATE_BUS = "http://10.1.2.3:7900"  # non-loopback http: credential withheld


@pytest.fixture(autouse=True)
def _pin_bus_url(monkeypatch):
    monkeypatch.setenv("TAOS_A2A_BUS_URL", _BUS)


@pytest_asyncio.fixture
async def bus_app(app):
    """App with the registry + grants stores initialised and an admin session.

    Exposes the app so tests can register agents, mint tokens and write a
    controller service token file directly, then drive bare (cookieless) requests
    with a Bearer header or a session-cookie client.
    """
    for attr in ("agent_registry", "agent_grants"):
        store = getattr(app.state, attr)
        if store._db is None:
            await store.init()
    app.state.auth.setup_user("admin", "Test Admin", "", "testpass")
    record = app.state.auth.find_user("admin")
    uid = record["id"] if record else ""
    app.state._admin_uid = uid
    app.state._startup_complete = True
    yield app
    for attr in ("agent_registry", "agent_grants"):
        store = getattr(app.state, attr)
        if store._db is not None:
            await store.close()


@pytest_asyncio.fixture
async def admin_client(bus_app):
    """Session-cookie admin client (CSRF hook echoes the token on mutations)."""
    uid = bus_app.state._admin_uid
    token = bus_app.state.auth.create_session(user_id=uid, long_lived=True)
    async with AsyncClient(
        transport=ASGITransport(app=bus_app),
        base_url="http://test",
        cookies={"taos_session": token},
        event_hooks=csrf_event_hooks(),
    ) as c:
        yield c


@pytest_asyncio.fixture
async def bare(bus_app):
    """A cookieless client: requests carry only what the test puts on them."""
    async with AsyncClient(
        transport=ASGITransport(app=bus_app), base_url="http://test"
    ) as c:
        yield c


async def _make_agent_token(app, *, scopes=("a2a_receive",)):
    """Register an active agent with *scopes*; return (canonical_id, signed JWT)."""
    registry = app.state.agent_registry
    grants = app.state.agent_grants
    priv, _pub = app.state.agent_registry_keypair
    rec = await registry.register(
        framework="taosmd", display_name="Bus Reader", origin="taos-deployed",
        handle="@bus-reader",
    )
    cid = rec["canonical_id"]
    for scope in scopes:
        await grants.add_grant(cid, scope)
    return cid, mint_registry_token(cid, priv, user_id="u", framework="taosmd")


def _write_service_token(app, sub="taos-controller-test"):
    """Write a controller service token file the route can read and verify."""
    priv, _pub = app.state.agent_registry_keypair
    token = mint_registry_token(sub, priv, principal_type="service")
    path = controller_token_path(app.state.data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(token, encoding="utf-8")
    return token


def _channels_body():
    return Response(200, json={"channels": [
        {"channel": "build", "members": ["a"], "message_count": 1,
         "created_ts": 1.0, "last_ts": 100.0}]})


def _messages_body():
    return Response(200, json={"messages": [
        {"id": 1, "ts": 1.0, "from": "a", "body": "hi", "thread": "build",
         "reply_to": None}]})


def _sse_body():
    return Response(
        200,
        content=b"event: message\ndata: {\"id\":1,\"ts\":1,\"from\":\"a\"}\n\n",
        headers={"content-type": "text/event-stream"},
    )


def _auth_header(request) -> str | None:
    """The Authorization header the proxy sent upstream, or None."""
    return request.headers.get("Authorization")


# --- 1. agent JWT forwarded verbatim on all three reads ---------------------

@pytest.mark.asyncio
@respx.mock
async def test_agent_jwt_forwarded_on_channels(bus_app, bare):
    _cid, token = await _make_agent_token(bus_app)
    route = respx.get(f"{_BUS}/a2a/channels").mock(return_value=_channels_body())
    resp = await bare.get(
        "/api/a2a/bus/channels", headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 200
    assert _auth_header(route.calls.last.request) == f"Bearer {token}"


@pytest.mark.asyncio
@respx.mock
async def test_agent_jwt_forwarded_on_messages(bus_app, bare):
    _cid, token = await _make_agent_token(bus_app)
    route = respx.get(f"{_BUS}/a2a/messages").mock(return_value=_messages_body())
    resp = await bare.get(
        "/api/a2a/bus/messages", params={"channel": "build"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert _auth_header(route.calls.last.request) == f"Bearer {token}"


@pytest.mark.asyncio
@respx.mock
async def test_agent_jwt_forwarded_on_stream(bus_app, bare):
    _cid, token = await _make_agent_token(bus_app)
    route = respx.get(f"{_BUS}/a2a/stream").mock(return_value=_sse_body())
    resp = await bare.get(
        "/api/a2a/bus/stream", params={"channel": "build"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert _auth_header(route.calls.last.request) == f"Bearer {token}"


# --- 2. admin session / host-local token -> controller SERVICE token --------

@pytest.mark.asyncio
@respx.mock
async def test_admin_session_forwards_service_token(bus_app, admin_client):
    service_token = _write_service_token(bus_app)
    route = respx.get(f"{_BUS}/a2a/channels").mock(return_value=_channels_body())
    resp = await admin_client.get("/api/a2a/bus/channels")
    assert resp.status_code == 200
    assert _auth_header(route.calls.last.request) == f"Bearer {service_token}"


@pytest.mark.asyncio
@respx.mock
async def test_host_local_token_forwards_service_token(bus_app, bare):
    service_token = _write_service_token(bus_app)
    local_token = bus_app.state.auth.get_local_token()
    route = respx.get(f"{_BUS}/a2a/channels").mock(return_value=_channels_body())
    resp = await bare.get(
        "/api/a2a/bus/channels",
        headers={"Authorization": f"Bearer {local_token}"},
    )
    assert resp.status_code == 200
    assert _auth_header(route.calls.last.request) == f"Bearer {service_token}"


# --- 3. a token that failed our check is never forwarded ---------------------

@pytest.mark.asyncio
@respx.mock
async def test_invalid_token_is_401_and_bus_never_called(bus_app, bare):
    route = respx.get(f"{_BUS}/a2a/channels").mock(return_value=_channels_body())
    resp = await bare.get(
        "/api/a2a/bus/channels", headers={"Authorization": "Bearer not-a-token"}
    )
    assert resp.status_code == 401
    assert route.call_count == 0


@pytest.mark.asyncio
@respx.mock
async def test_agent_without_receive_scope_is_403_and_bus_never_called(
    bus_app, bare
):
    _cid, token = await _make_agent_token(bus_app, scopes=("a2a_send",))
    route = respx.get(f"{_BUS}/a2a/channels").mock(return_value=_channels_body())
    resp = await bare.get(
        "/api/a2a/bus/channels", headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 403
    assert route.call_count == 0


# --- 4. no credential -> 401 from taOS, no call to the bus -------------------

@pytest.mark.asyncio
@respx.mock
async def test_no_credential_is_401_and_bus_never_called(bus_app, bare):
    route = respx.get(f"{_BUS}/a2a/channels").mock(return_value=_channels_body())
    resp = await bare.get("/api/a2a/bus/channels")
    assert resp.status_code == 401
    assert route.call_count == 0


# --- 5. tokens never appear in logs ------------------------------------------

@pytest.mark.asyncio
@respx.mock
async def test_token_never_logged_on_read(bus_app, bare, caplog):
    _cid, token = await _make_agent_token(bus_app)
    respx.get(f"{_BUS}/a2a/channels").mock(return_value=_channels_body())
    with caplog.at_level(logging.DEBUG):
        await bare.get(
            "/api/a2a/bus/channels", headers={"Authorization": f"Bearer {token}"}
        )
    assert token not in caplog.text


# --- 6. non-loopback http bus withholds the credential -----------------------

@pytest.mark.asyncio
@respx.mock
async def test_non_loopback_http_bus_withholds_credential(bus_app, bare, monkeypatch):
    monkeypatch.setenv("TAOS_A2A_BUS_URL", _PRIVATE_BUS)
    _cid, token = await _make_agent_token(bus_app)
    route = respx.get(f"{_PRIVATE_BUS}/a2a/channels").mock(
        return_value=_channels_body()
    )
    resp = await bare.get(
        "/api/a2a/bus/channels", headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 200
    assert _auth_header(route.calls.last.request) is None


# --- 7. no service token -> reads go on as today -----------------------------

@pytest.mark.asyncio
@respx.mock
async def test_admin_read_without_service_token_still_works(bus_app, admin_client):
    route = respx.get(f"{_BUS}/a2a/channels").mock(return_value=_channels_body())
    resp = await admin_client.get("/api/a2a/bus/channels")
    assert resp.status_code == 200
    assert resp.json()["available"] is True
    assert _auth_header(route.calls.last.request) is None


@pytest.mark.asyncio
@respx.mock
async def test_channel_probe_carries_the_same_credential(bus_app, bare):
    """The channel-exists probe (bus_messages -> _channel_exists) is a bus READ
    too; it must carry the same credential as the messages read."""
    _cid, token = await _make_agent_token(bus_app)
    respx.get(f"{_BUS}/a2a/messages").mock(
        return_value=Response(200, json={"messages": []})
    )
    probe = respx.get(f"{_BUS}/a2a/channels").mock(return_value=_channels_body())
    resp = await bare.get(
        "/api/a2a/bus/messages", params={"channel": "ghost"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert _auth_header(probe.calls.last.request) == f"Bearer {token}"


# --- 8. the withheld warning fires once per destination, never per read -----

@pytest.mark.asyncio
@respx.mock
async def test_withheld_warning_fires_once_per_destination(bus_app, bare, monkeypatch, caplog):
    """A non-loopback http bus withholds the credential; the warning about it
    is logged ONCE per destination, not on every read (lead 15434 item 3)."""
    monkeypatch.setenv("TAOS_A2A_BUS_URL", _PRIVATE_BUS)
    bus_access._withheld_warned.clear()
    _cid, token = await _make_agent_token(bus_app)
    respx.get(f"{_PRIVATE_BUS}/a2a/channels").mock(return_value=_channels_body())
    with caplog.at_level(logging.WARNING, logger="tinyagentos.a2a_bus_access"):
        for _ in range(3):
            resp = await bare.get(
                "/api/a2a/bus/channels", headers={"Authorization": f"Bearer {token}"}
            )
            assert resp.status_code == 200
    warnings = [r for r in caplog.records if "withheld" in r.getMessage()]
    assert len(warnings) == 1, f"expected one withheld warning, got {len(warnings)}"


@pytest.mark.asyncio
@respx.mock
async def test_service_token_and_withheld_warning_never_print_a_token(
    bus_app, admin_client, bare, monkeypatch, caplog
):
    """Lead 15434 item 5: neither the service-token read path nor the
    withheld-credential warning ever prints the token."""
    service_token = _write_service_token(bus_app)
    respx.get(f"{_BUS}/a2a/channels").mock(return_value=_channels_body())
    with caplog.at_level(logging.DEBUG):
        await admin_client.get("/api/a2a/bus/channels")
    assert service_token not in caplog.text

    monkeypatch.setenv("TAOS_A2A_BUS_URL", _PRIVATE_BUS)
    bus_access._withheld_warned.clear()
    _cid, agent_token = await _make_agent_token(bus_app)
    respx.get(f"{_PRIVATE_BUS}/a2a/channels").mock(return_value=_channels_body())
    with caplog.at_level(logging.DEBUG):
        await bare.get(
            "/api/a2a/bus/channels", headers={"Authorization": f"Bearer {agent_token}"}
        )
    assert agent_token not in caplog.text
    assert service_token not in caplog.text