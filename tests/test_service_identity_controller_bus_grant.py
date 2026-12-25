"""tsk-oxo3uu: the controller's own identity may read the message bus.

RED-FIRST against origin/dev (c9267797).  Each card point has its own test:

1. The controller's grant set gains ``a2a_receive`` (the bus READ scope the
   bus's read gate requires for a non-human principal); a fresh install holds
   ``{"records:write", "a2a_receive"}``.
2. (Pinned in tests/test_service_identity.py: AGREED_SCOPES + the feed/revocation
   assertions -- changed together with the bus side, @taOSmd-dev.)
3. An existing install (a controller row built in a REAL SQLite file before this
   change, holding only ``records:write``) gains ``a2a_receive`` at the next
   start, ONCE, without a new token; a revoked grant stays revoked.
4. Threads with members: the owner's bus view is filtered by the bus's
   membership gate on the VERIFIED token ``sub``.  The controller's service
   identity is never a member, so a thread with members is invisible through the
   controller's credential BEFORE and AFTER the grant -- the owner's view neither
   loses nor gains it silently.

The streaming paths are exercised against a REAL local bus server
(``asyncio.start_server`` on 127.0.0.1 port 0), not mocks that answer ``.json()``
-- the tsk-fxom6t fault (a streamed response has no body until ``aread()``, so a
mock that returns JSON hides a 500) must not be able to hide here either.
"""
from __future__ import annotations

import asyncio
import time
from contextlib import asynccontextmanager

import pytest
from httpx import ASGITransport, AsyncClient

from tinyagentos.app import create_app
from tinyagentos.agent_grants_store import AgentGrantsStore
from tinyagentos.agent_registry_store import (
    AgentRegistryStore,
    load_or_create_signing_keypair,
    mint_registry_token,
)
from tinyagentos.auto_update import install_id as read_install_id
import tinyagentos.controller_grant_upgrade as upgrade
import tinyagentos.controller_service_identity as csi
from tinyagentos.controller_service_identity import controller_token_path


# ---------------------------------------------------------------------------
# Helpers (tests/ is not a package; these mirror tests/test_service_identity.py)
# ---------------------------------------------------------------------------

async def _stores(tmp_path):
    registry = AgentRegistryStore(tmp_path / "agent_registry.db")
    await registry.init()
    grants = AgentGrantsStore(tmp_path / "agent_grants.db")
    await grants.init()
    keypair = load_or_create_signing_keypair(tmp_path)
    return registry, grants, tmp_path, keypair


async def _close(*stores):
    for store in stores:
        if getattr(store, "_db", None) is not None:
            await store.close()


@asynccontextmanager
async def _lifespan(data_dir):
    """Boot the real application lifespan over *data_dir* (the code uvicorn runs)."""
    app = create_app(data_dir=data_dir)
    if not app.state.auth.is_configured():
        app.state.auth.setup_user("owner", "Owner", "", "password01")
    async with app.router.lifespan_context(app):
        yield app


async def _ensure(tmp_path, user_id="user-1"):
    registry, grants, data_dir, keypair = await _stores(tmp_path)
    rec = await csi.ensure_controller_service_identity(
        registry=registry, grants=grants, data_dir=data_dir,
        signing_key_pem=keypair[0], user_id=user_id,
    )
    return registry, grants, data_dir, keypair, rec


async def _seed_old_install(tmp_path):
    """A controller row built the OLD way: only ``records:write``, real SQLite.

    Mirrors an install provisioned before this change: the registry row exists
    (active, anchored to the install id, holding the reserved handle), the grant
    feed holds ONLY ``records:write``, and a fresh valid service token is on disk
    so "no second token" is a real assertion.  Returns the closed-store handle.
    """
    install = read_install_id(tmp_path)  # creates <data_dir>/.install_id
    registry, grants, data_dir, keypair = await _stores(tmp_path)
    rec = await registry.register(
        framework="taos-controller", display_name="taos-controller-old",
        user_id="user-1", origin="taos-controller", handle="service:controller",
        capabilities=[], install_id=install, allow_reserved=True,
        allow_service_handle=True,
    )
    await grants.add_grant(rec["canonical_id"], "records:write")
    token = mint_registry_token(
        rec["canonical_id"], keypair[0], principal_type="service",
        iat=int(time.time()), exp=int(time.time()) + csi.TOKEN_TTL_SECONDS,
    )
    path = controller_token_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.write_text(token)
    await _close(registry, grants)
    return data_dir, keypair, rec


# ---------------------------------------------------------------------------
# Point 1: a fresh install holds the bus-read grant
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestFreshInstallGrantSet:
    async def test_fresh_install_holds_records_write_and_a2a_receive(self, tmp_path):
        registry, grants, _data_dir, _keypair, rec = await _ensure(tmp_path)
        scopes = {g["scope"] for g in await grants.list_grants(rec["canonical_id"])}
        assert scopes == {"records:write", "a2a_receive"}


# ---------------------------------------------------------------------------
# Point 3: an existing install upgrades once; revocation sticks; no new token
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestExistingInstallUpgrade:
    async def test_old_row_gains_bus_grant_on_first_start_without_a_new_token(
        self, tmp_path
    ):
        data_dir, keypair, rec = await _seed_old_install(tmp_path)
        token_before = controller_token_path(data_dir).read_text()

        # Start 1: the migration delivers a2a_receive once.
        async with _lifespan(data_dir) as app:
            scopes = {
                g["scope"]
                for g in await app.state.agent_grants.list_grants(rec["canonical_id"])
            }
            assert scopes == {"records:write", "a2a_receive"}
            # No second token: the fresh seeded token is still in place.
            assert controller_token_path(data_dir).read_text() == token_before

    async def test_upgrade_is_once_across_two_starts(self, tmp_path):
        data_dir, _keypair, rec = await _seed_old_install(tmp_path)
        async with _lifespan(data_dir):
            pass
        # Start 2 over the same directory: still both grants, no duplication.
        async with _lifespan(data_dir) as app:
            rows = await app.state.agent_grants.list_grants(rec["canonical_id"])
            scopes = sorted(g["scope"] for g in rows)
            assert scopes == ["a2a_receive", "records:write"]
            # Exactly one row per scope (no duplicate grant rows).
            assert len(rows) == 2

    async def test_revoked_bus_grant_stays_revoked(self, tmp_path, monkeypatch):
        monkeypatch.setattr(csi, "RENEWAL_INTERVAL_SECONDS", 0.05)
        data_dir, _keypair, rec = await _seed_old_install(tmp_path)
        # Migrate first (both grants), then revoke a2a_receive.
        async with _lifespan(data_dir) as app:
            await app.state.agent_grants.revoke_grant(rec["canonical_id"], "a2a_receive")
            scopes = {
                g["scope"]
                for g in await app.state.agent_grants.list_grants(rec["canonical_id"])
            }
            assert scopes == {"records:write"}
            # Let the renewal loop pass several times: it must not bring it back.
            await asyncio.sleep(0.4)
        # Nor does a restart.
        async with _lifespan(data_dir) as app:
            scopes = {
                g["scope"]
                for g in await app.state.agent_grants.list_grants(rec["canonical_id"])
            }
            assert "a2a_receive" not in scopes

    async def test_revoked_records_write_is_not_resurrected_by_the_upgrade(self, tmp_path):
        # An install that revoked records:write BEFORE the migration must not get
        # it back: the upgrade delivers only the new bus-read grant.
        data_dir, keypair, rec = await _seed_old_install(tmp_path)
        # Revoke records:write on the old install before any start of this change.
        registry, grants, _d, _k = await _stores(tmp_path)
        await grants.revoke_grant(rec["canonical_id"], "records:write")
        await _close(registry, grants)

        async with _lifespan(data_dir) as app:
            scopes = {
                g["scope"]
                for g in await app.state.agent_grants.list_grants(rec["canonical_id"])
            }
            # a2a_receive arrives; records:write stays revoked.
            assert scopes == {"a2a_receive"}


    async def _pass(self, data_dir):
        """One start-up or hourly pass; returns the scopes held after it."""
        registry, grants, data_dir, _keypair, rec = await _ensure(data_dir)
        scopes = {g["scope"] for g in await grants.list_grants(rec["canonical_id"])}
        await _close(registry, grants)
        return scopes

    async def _revoke(self, data_dir, cid, scope):
        registry, grants, _d, _k = await _stores(data_dir)
        assert await grants.revoke_grant(cid, scope)
        await _close(registry, grants)

    @pytest.mark.parametrize("fresh", [True, False])
    async def test_without_a_marker_the_new_grant_is_not_kept(
        self, tmp_path, monkeypatch, fresh
    ):
        # Kept without a record of it, a revoked grant would come back every hour.
        if not fresh:
            await _seed_old_install(tmp_path)
        real = upgrade.atomic_write_bytes

        def refuse(*_args, **_kwargs):
            raise PermissionError("read-only")

        monkeypatch.setattr(upgrade, "atomic_write_bytes", refuse)
        assert await self._pass(tmp_path) == {"records:write"}
        assert await self._pass(tmp_path) == {"records:write"}
        monkeypatch.setattr(upgrade, "atomic_write_bytes", real)
        assert await self._pass(tmp_path) == {"records:write", "a2a_receive"}

    async def test_an_unreadable_marker_brings_nothing_back(self, tmp_path):
        _d, _k, rec = await _seed_old_install(tmp_path)
        await self._pass(tmp_path)
        await self._revoke(tmp_path, rec["canonical_id"], "a2a_receive")
        upgrade.marker_path(tmp_path).write_bytes(b"\xff\xfe")
        assert await self._pass(tmp_path) == {"records:write"}

    async def test_a_lost_token_brings_no_revoked_grant_back(self, tmp_path):
        _d, _k, rec = await _seed_old_install(tmp_path)
        await self._pass(tmp_path)
        await self._revoke(tmp_path, rec["canonical_id"], "a2a_receive")
        controller_token_path(tmp_path).unlink()
        assert await self._pass(tmp_path) == {"records:write"}
        assert controller_token_path(tmp_path).exists()

    async def test_a_marker_of_an_earlier_identity_does_not_count(self, tmp_path):
        # Registered, then stopped before its grants and its first token.
        _d, _k, rec = await _seed_old_install(tmp_path)
        await self._revoke(tmp_path, rec["canonical_id"], "records:write")
        controller_token_path(tmp_path).unlink()
        upgrade.marker_path(tmp_path).write_text("taos-controller-earlier\n")
        assert await self._pass(tmp_path) == {"records:write", "a2a_receive"}


# ---------------------------------------------------------------------------
# A real local bus server (asyncio.start_server, 127.0.0.1 port 0).
# ---------------------------------------------------------------------------

class _FakeBus:
    """Minimal real HTTP/SSE bus on 127.0.0.1:0.

    Applies the bus's two read gates the way taosmd does:
      * the membership gate keys on the VERIFIED token ``sub`` -- a thread with
        membership rows is readable only by an active member; open threads pass;
      * records which credential (if any) each read arrived with.
    """

    def __init__(self, *, members_by_thread, messages_by_thread, sse_events):
        self.members_by_thread = members_by_thread  # thread -> set[sub] or None=open
        self.messages_by_thread = messages_by_thread
        self.sse_events = sse_events
        self.received_auth = []  # one entry per read request
        self._server = None
        self.port = 0

    async def start(self):
        self._server = await asyncio.start_server(
            self._handle, host="127.0.0.1", port=0
        )
        self.port = self._server.sockets[0].getsockname()[1]

    async def stop(self):
        if self._server:
            self._server.close()
            await self._server.wait_closed()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"

    def _sub(self, auth_header):
        # Decode the token's sub without verifying (the membership gate keys on
        # the verified sub; the signature check is the real bus's job).
        if not auth_header.startswith("Bearer "):
            return None
        import base64
        import json

        token = auth_header[len("Bearer "):].strip()
        parts = token.split(".")
        if len(parts) != 3:
            return None
        try:
            payload = parts[1] + "=" * (-len(parts[1]) % 4)
            return json.loads(base64.urlsafe_b64decode(payload)).get("sub")
        except Exception:
            return None

    async def _handle(self, reader, writer):
        try:
            request_line = await reader.readline()
            if not request_line:
                return
            request_line = request_line.decode("latin-1").strip()
            headers = {}
            while True:
                line = await reader.readline()
                if not line or line in (b"\r\n", b"\n"):
                    break
                name, _, value = line.decode("latin-1").partition(":")
                headers[name.strip().lower()] = value.strip()
            method, target, _version = request_line.split(" ", 2)
            path, _, query = target.partition("?")
            params = dict(p.split("=", 1) for p in query.split("&") if "=" in p)
            self.received_auth.append(headers.get("authorization", ""))
            auth = headers.get("authorization", "")
            sub = self._sub(auth)

            if path == "/a2a/stream":
                await self._send_sse(writer)
            elif path == "/a2a/messages":
                thread = params.get("thread", "")
                await self._send_messages(writer, thread, sub)
            elif path == "/a2a/channels":
                await self._send_channels(writer)
            else:
                await self._send_json(writer, 404, {"error": "not found"})
        except (ConnectionResetError, BrokenPipeError):
            pass
        finally:
            try:
                writer.close()
            except Exception:
                pass

    def _may_read_thread(self, thread, sub):
        members = self.members_by_thread.get(thread)
        if members is None:
            return True  # open thread (no membership rows)
        return sub in members

    async def _send_messages(self, writer, thread, sub):
        if not self._may_read_thread(thread, sub):
            body = {"messages": []}  # filtered: the caller is not a member
        else:
            body = {"messages": self.messages_by_thread.get(thread, [])}
        await self._send_json(writer, 200, body)

    async def _send_channels(self, writer):
        channels = [
            {"channel": t, "members": len(m) if m else 0, "message_count": 1,
             "created_ts": 1.0, "last_ts": 2.0}
            for t, m in self.members_by_thread.items()
        ]
        await self._send_json(writer, 200, {"channels": channels})

    async def _send_json(self, writer, status, body):
        import json

        payload = json.dumps(body).encode()
        head = (
            f"HTTP/1.1 {status} OK\r\nContent-Type: application/json\r\n"
            f"Content-Length: {len(payload)}\r\nConnection: close\r\n\r\n"
        )
        writer.write(head.encode() + payload)
        await writer.drain()

    async def _send_sse(self, writer):
        writer.write(
            b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\n"
            b"Cache-Control: no-cache\r\nConnection: close\r\n\r\n"
        )
        for event in self.sse_events:
            writer.write(f"data: {event}\n\n".encode())
            await writer.drain()
            await asyncio.sleep(0.02)
        writer.write(b"data: [DONE]\n\n")
        await writer.drain()


def _pin_bus(monkeypatch, bus):
    monkeypatch.setenv("TAOS_A2A_BUS_URL", bus.url)


async def _admin_client(app):
    uid = app.state.auth.get_primary_user()["id"]
    sess = app.state.auth.create_session(user_id=uid, long_lived=True)
    return AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test",
        cookies={"taos_session": sess},
    )


# ---------------------------------------------------------------------------
# Point 4 + streaming: the owner's view through the proxy, real bus server
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestOwnerViewThroughRealBus:
    async def test_owner_sees_open_thread_not_thread_with_members(self, tmp_path, monkeypatch):
        # A thread with members (owned by someone else) and an open thread.
        bus = _FakeBus(
            members_by_thread={"private-thread": {"someone-else"}, "open-thread": None},
            messages_by_thread={
                "private-thread": [{"id": "p1", "thread": "private-thread", "body": "x"}],
                "open-thread": [{"id": "o1", "thread": "open-thread", "body": "y"}],
            },
            sse_events=[],
        )
        await bus.start()
        _pin_bus(monkeypatch, bus)
        work = tmp_path / "w"
        work.mkdir()
        try:
            async with _lifespan(work) as app:
                async with await _admin_client(app) as c:
                    r = await c.get("/api/a2a/bus/messages", params={"channel": "open-thread"})
                    assert r.status_code == 200, r.text
                    open_ids = [m["id"] for m in r.json().get("messages", [])]
                    assert "o1" in open_ids
                    r2 = await c.get(
                        "/api/a2a/bus/messages", params={"channel": "private-thread"}
                    )
                    assert r2.status_code == 200, r2.text
                    priv_ids = [m["id"] for m in r2.json().get("messages", [])]
                    # The controller's service identity is NOT a member of
                    # private-thread, so the bus filters it out: the owner's view
                    # through the proxy does not silently gain it.
                    assert "p1" not in priv_ids
        finally:
            await bus.stop()

    async def test_bus_read_carries_the_controller_service_token_to_a_real_server(
        self, tmp_path, monkeypatch
    ):
        bus = _FakeBus(
            members_by_thread={"open-thread": None},
            messages_by_thread={"open-thread": [{"id": "o1", "thread": "open-thread"}]},
            sse_events=[],
        )
        await bus.start()
        _pin_bus(monkeypatch, bus)
        work = tmp_path / "w"
        work.mkdir()
        try:
            async with _lifespan(work) as app:
                cid = next(
                    r["canonical_id"] for r in await app.state.agent_registry.list_all()
                    if r["origin"] == "taos-controller"
                )
                async with await _admin_client(app) as c:
                    await c.get("/api/a2a/bus/messages", params={"channel": "open-thread"})
                assert bus.received_auth, "the proxy made no credentialed bus read"
                # The credential that arrived is the controller's service token.
                token = bus.received_auth[0].removeprefix("Bearer ").strip()
                claims = __import__(
                    "tinyagentos.agent_registry_store", fromlist=["verify_registry_token"]
                ).verify_registry_token(token, app.state.agent_registry_keypair[1])
                assert claims["sub"] == cid
                assert claims["principal_type"] == "service"
        finally:
            await bus.stop()

    async def test_stream_proxy_relays_real_sse_events(self, tmp_path, monkeypatch):
        # The lead's fxom6t fault: a streamed response has no body until read, so
        # a mock answering .json() hides a 500.  This drives the SSE proxy against
        # a REAL server and reads the streamed body line by line.
        bus = _FakeBus(
            members_by_thread={"open-thread": None},
            messages_by_thread={},
            sse_events=["evt-a", "evt-b"],
        )
        await bus.start()
        _pin_bus(monkeypatch, bus)
        work = tmp_path / "w"
        work.mkdir()
        try:
            async with _lifespan(work) as app:
                async with await _admin_client(app) as c:
                    async with c.stream(
                        "GET", "/api/a2a/bus/stream", params={"channel": "open-thread"}
                    ) as resp:
                        assert resp.status_code == 200, resp.status_code
                        assert resp.headers["content-type"].startswith("text/event-stream")
                        chunks = []
                        async for line in resp.aiter_lines():
                            chunks.append(line)
                            if any("evt-b" in ch for ch in chunks):
                                break
                        text = "\n".join(chunks)
                        assert "evt-a" in text
                        assert "evt-b" in text
        finally:
            await bus.stop()
