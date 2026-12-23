# tests/test_routes_agent_permissions.py
"""Declared per-agent permissions: recorded, not enforced (tsk-yfoaf3, #133).

PUT /api/agents/{name}/declared-permissions validates a raw permissions
mapping against the tinyagentos.agent_permissions schema and records the
grants on the agent record. The card's scope is RECORDING ONLY: nothing here
gates any agent action, and the guard test pins that the module exposes no
enforcement decision function.

RED note: before the route module exists these tests fail with 404 (route
not registered); after, valid grants record and invalid ones 400.
"""
from __future__ import annotations

import asyncio
import threading
from pathlib import Path

import pytest
import yaml
from httpx import ASGITransport, AsyncClient

from tinyagentos import atomic_io
from tinyagentos import config as config_mod
from tinyagentos.config import load_config, save_config_locked


@pytest.mark.asyncio
class TestDeclaredPermissionsRoute:
    async def test_valid_permissions_recorded_on_agent(self, client, tmp_data_dir):
        resp = await client.put(
            "/api/agents/test-agent/declared-permissions",
            json={
                "filesystem": "read",
                "network": "allowlist",
                "network_allowlist": ["example.com"],
                "clipboard": "no",
                "camera": "no",
                "audio": "yes",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "updated"
        assert data["name"] == "test-agent"
        # The grants are recorded on the agent record and persisted.
        config = load_config(tmp_data_dir / "config.yaml")
        agent = next(a for a in config.agents if a["name"] == "test-agent")
        assert agent["permissions"]["filesystem"] == "read"
        assert agent["permissions"]["network"] == "allowlist"
        assert agent["permissions"]["network_allowlist"] == ["example.com"]
        assert agent["permissions"]["clipboard"] == "no"
        assert agent["permissions"]["camera"] == "no"
        assert agent["permissions"]["audio"] == "yes"

    async def test_invalid_permission_value_rejected_400(self, client, tmp_data_dir):
        resp = await client.put(
            "/api/agents/test-agent/declared-permissions",
            json={"filesystem": "yeet"},
        )
        assert resp.status_code == 400
        # The record is untouched by a rejected declaration.
        config = load_config(tmp_data_dir / "config.yaml")
        agent = next(a for a in config.agents if a["name"] == "test-agent")
        assert "permissions" not in agent or not agent.get("permissions")

    async def test_unknown_key_rejected_400(self, client):
        resp = await client.put(
            "/api/agents/test-agent/declared-permissions",
            json={"superuser": "yes"},
        )
        assert resp.status_code == 400

    async def test_unknown_agent_404(self, client):
        resp = await client.put(
            "/api/agents/no-such-agent/declared-permissions",
            json={"filesystem": "read"},
        )
        assert resp.status_code == 404

    async def test_list_agents_exposes_recorded_permissions(self, client):
        await client.put(
            "/api/agents/test-agent/declared-permissions",
            json={"filesystem": "none", "network": "deny"},
        )
        resp = await client.get("/api/agents")
        assert resp.status_code == 200
        agents = {a["name"]: a for a in resp.json()}
        perms = agents["test-agent"].get("permissions")
        assert perms is not None
        assert perms["filesystem"] == "none"
        assert perms["network"] == "deny"

    async def test_route_module_exposes_no_enforcement_function(self):
        """Recording-only guard: the route module must not grow a function
        that decides whether an agent may do something (Jay, 2026-12-09)."""
        from tinyagentos.routes import agent_permissions as route_mod

        for name in dir(route_mod):
            assert not name.startswith("enforce"), (
                f"routes/agent_permissions.py grew an enforcement symbol {name!r}"
            )




_URL = "/api/agents/test-agent/declared-permissions"
_OLD = {"filesystem": "read", "network": "deny"}
_NEW = {"filesystem": "write", "network": "allow"}


def _record(config):
    return next(a for a in config.agents if a["name"] == "test-agent")


async def _seed(app, permissions):
    config = app.state.config
    if permissions is None:
        _record(config).pop("permissions", None)
    else:
        _record(config)["permissions"] = dict(permissions)
    await save_config_locked(config, config.config_path)
    return config


def _on_config_write(monkeypatch, config, act):
    """Route config.yaml writes through *act(write)*. A request writes other
    files too (session state), and those are left alone."""
    real = atomic_io.atomic_write_bytes

    def intercept(path, data, **kwargs):
        if Path(path) != Path(config.config_path):
            return real(path, data, **kwargs)
        return act(lambda: real(path, data, **kwargs))

    monkeypatch.setattr(atomic_io, "atomic_write_bytes", intercept)


async def _until_waiting(lock, count):
    """Return once *count* tasks wait for *lock*."""
    async with asyncio.timeout(5):
        while len(lock._waiters or ()) < count:
            await asyncio.sleep(0.01)


async def _put_failing(client):
    """PUT the new declaration when the save raises: the error surfaces,
    either as a 500 or as the exception itself."""
    try:
        resp = await client.put(_URL, json=_NEW)
    except OSError:
        return
    assert resp.status_code == 500, resp.text


@pytest.mark.asyncio
class TestDeclarationSave:
    """Memory and disk agree after every save, and the write leaves the loop."""

    @pytest.mark.parametrize("before", [_OLD, None], ids=["declared", "no-key"])
    async def test_failed_write_restores_the_old_declaration(
        self, app, client, monkeypatch, before
    ):
        config = await _seed(app, before)

        def fail(write):
            raise OSError("disk full")

        _on_config_write(monkeypatch, config, fail)
        await _put_failing(client)
        for record in (_record(config), _record(load_config(config.config_path))):
            if before is None:
                assert "permissions" not in record
            else:
                assert record["permissions"] == before

    async def test_failure_after_the_replace_keeps_the_new_declaration(
        self, app, client, monkeypatch
    ):
        """The directory fsync runs after os.replace: the file already holds
        the new declaration, so memory must not go back to the old one."""
        config = await _seed(app, _OLD)

        def write_then_fail(write):
            write()
            raise OSError("directory fsync failed")

        _on_config_write(monkeypatch, config, write_then_fail)
        await _put_failing(client)
        assert _record(load_config(config.config_path))["permissions"] == _NEW
        assert _record(config)["permissions"] == _NEW

    async def test_write_runs_off_the_event_loop(self, app, client, monkeypatch):
        threads = []

        def record_thread(write):
            threads.append(threading.get_ident())
            write()

        _on_config_write(monkeypatch, app.state.config, record_thread)
        resp = await client.put(_URL, json=_NEW)
        assert resp.status_code == 200
        assert threads and threading.get_ident() not in threads

    async def test_record_is_not_changed_before_the_config_lock_is_held(
        self, app, client, monkeypatch
    ):
        config = await _seed(app, _OLD)
        lock = asyncio.Lock()
        monkeypatch.setattr(config_mod, "_config_lock", lock)
        async with lock:
            put = asyncio.create_task(client.put(_URL, json=_NEW))
            await asyncio.wait({put}, timeout=0.5)
            assert not put.done()
            assert _record(config)["permissions"] == _OLD
        assert (await put).status_code == 200
        assert _record(config)["permissions"] == _NEW

    async def test_config_replaced_while_waiting_for_the_lock_is_the_one_saved(
        self, app, client, monkeypatch
    ):
        """PUT /api/config queued ahead puts a new config object in place. The
        declaration goes into that one and its other changes survive."""
        config = await _seed(app, _OLD)
        lock = asyncio.Lock()
        monkeypatch.setattr(config_mod, "_config_lock", lock)
        replacement = config.to_dict()
        replacement["memory_url"] = "http://localhost:7999"
        async with lock:
            replace = asyncio.create_task(
                client.put("/api/config", json={"yaml": yaml.safe_dump(replacement)})
            )
            await _until_waiting(lock, 1)
            put = asyncio.create_task(client.put(_URL, json=_NEW))
            await _until_waiting(lock, 2)
        assert (await replace).status_code == 200
        assert (await put).status_code == 200
        live, saved = app.state.config, load_config(config.config_path)
        assert live is not config
        for found in (live, saved):
            assert found.memory_url == "http://localhost:7999"
            assert _record(found)["permissions"] == _NEW

    async def test_readers_see_the_old_declaration_until_the_file_is_written(
        self, app, client, monkeypatch
    ):
        config = await _seed(app, _OLD)
        entered, release = threading.Event(), threading.Event()

        def slow(write):
            entered.set()
            release.wait(5)
            write()

        _on_config_write(monkeypatch, config, slow)
        put = asyncio.create_task(client.put(_URL, json=_NEW))
        try:
            assert await asyncio.to_thread(entered.wait, 5)
            assert _record(config)["permissions"] == _OLD
        finally:
            release.set()
        assert (await put).status_code == 200
        assert _record(config)["permissions"] == _NEW

    async def test_cancelled_request_holds_the_lock_until_the_write_ends(
        self, app, client, monkeypatch
    ):
        config = await _seed(app, _OLD)
        lock = asyncio.Lock()
        monkeypatch.setattr(config_mod, "_config_lock", lock)
        entered, release = threading.Event(), threading.Event()

        def slow(write):
            entered.set()
            release.wait(2)
            write()

        _on_config_write(monkeypatch, config, slow)
        try:
            put = asyncio.create_task(client.put(_URL, json=_NEW))
            assert await asyncio.to_thread(entered.wait, 5)
            put.cancel()
            await asyncio.wait({put}, timeout=0.2)
            assert lock.locked(), "the lock was released while the write still ran"
            release.set()
            with pytest.raises(asyncio.CancelledError):
                await put
        finally:
            release.set()
        assert not lock.locked()
        assert _record(load_config(config.config_path))["permissions"] == _NEW
        assert _record(config)["permissions"] == _NEW


async def _deployed_registry_token(app, tmp_path):
    """A real registry JWT for a deployed agent bound to test-agent."""
    from tinyagentos.agent_registry_store import (
        AgentRegistryStore,
        load_or_create_signing_keypair,
        mint_registry_token,
    )

    registry = AgentRegistryStore(tmp_path / "reg.db")
    await registry.init()
    private, public = load_or_create_signing_keypair(tmp_path / "keys")
    app.state.agent_registry = registry
    app.state.agent_registry_keypair = (private, public)
    owner = app.state.auth.find_user("admin")["id"]
    row = await registry.register(
        framework="hermes", display_name="test-agent", user_id=owner,
        origin="taos-deployed",
    )
    _record(app.state.config)["registry_canonical_id"] = row["canonical_id"]
    return registry, mint_registry_token(row["canonical_id"], private, user_id=owner)


@pytest.mark.asyncio
class TestAgentCredentialStatus:
    """What each kind of agent credential gets, on a client with no session."""

    async def _put(self, app, token, url=_URL):
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            headers={"Authorization": f"Bearer {token}"},
        ) as bare:
            return await bare.put(url, json=_NEW)

    async def test_bound_local_token_is_403_from_the_route(self, app, client):
        config = await _seed(app, _OLD)
        token = app.state.auth.mint_agent_local_token("test-agent")
        resp = await self._put(app, token)
        assert resp.status_code == 403
        assert resp.json() == {"detail": "forbidden"}
        assert _record(config)["permissions"] == _OLD

    async def test_registry_token_is_401_from_the_auth_middleware(
        self, app, client, tmp_path
    ):
        config = await _seed(app, _OLD)
        registry, token = await _deployed_registry_token(app, tmp_path)
        try:
            # Control: the token is a live one (a valid JWT on an unknown
            # route earns 404, a dead one 401).
            unknown = await self._put(app, token, "/api/no-such-route")
            assert unknown.status_code == 404
            resp = await self._put(app, token)
            assert resp.status_code == 401
            assert resp.json() == {"error": "Authentication required"}
            assert _record(config)["permissions"] == _OLD
        finally:
            await registry.close()
