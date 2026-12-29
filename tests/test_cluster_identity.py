"""Every machine row carries a fixed id and its real name (tsk-cpy76b).

Every test drives the real route through the real app, middleware and stores.
"""
from __future__ import annotations

import io
import tarfile
from types import SimpleNamespace

import pytest
import pytest_asyncio

from helpers.device_link_harness import admin_client, bearer_client, init_node_full
from helpers.two_nodes import close_node
from test_cluster_sso_node import NODE_UA, _approved, _client, _pair
from tinyagentos.cluster import identity
from tinyagentos.cluster.worker_protocol import WorkerInfo
from tinyagentos.desktop_sso import DESKTOP_USER_AGENT, DesktopSessionService

WHO = "/api/cluster/this-computer"
NAME = "deskbox"


@pytest_asyncio.fixture
async def hub(tmp_path):
    node = await init_node_full("hub", tmp_path / "hub")
    if getattr(node.app.state.cluster_pairing, "_db", None) is None:
        await node.app.state.cluster_pairing.init()
    node.app.state.config.server["name"] = "hearth"
    try:
        yield node
    finally:
        await close_node(node)


async def _controller_row(hub) -> None:
    await hub.app.state.cluster_manager.register_worker(
        WorkerInfo(name="local", url="http://127.0.0.1:6969", platform="local"))


async def _worker_row(hub, name: str = NAME, key: bytes = b"") -> bytes:
    key = key or await _pair(hub, name)
    await hub.app.state.cluster_manager.register_worker(
        WorkerInfo(name=name, url=f"http://{name}.ts.net:6970", platform="linux", signing_key=key))
    return key


async def _get(hub, path: str, **kw):
    async with admin_client(hub) as c:
        r = await c.get(path, **kw)
    assert r.status_code == 200, f"{path}: {r.status_code} {r.text}"
    return r.json()


async def _rows(hub) -> dict[str, dict]:
    return {w["name"]: w for w in await _get(hub, "/api/cluster/workers")}


async def _who(hub, token: str, ua: str, **kw) -> dict:
    async with _client(hub) as c:
        r = await c.get(WHO, cookies={"taos_session": token}, headers={"User-Agent": ua, **kw.pop("headers", {})}, **kw)
    assert r.status_code == 200, r.text
    return r.json()


def _unknown(who: dict) -> bool:
    return (who["device_id"], who["device_name"], who["is_controller"]) == (None, None, None)


# -- rows ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_controller_row_has_its_real_name_and_keeps_local_as_the_routing_key(hub):
    await _controller_row(hub)
    row = (await _rows(hub))["local"]
    assert row["device_name"] == "hearth"
    assert row["is_controller"] is True
    assert row["device_id"].startswith("dl-")


@pytest.mark.asyncio
async def test_a_worker_named_like_the_controller_is_not_the_controller(hub):
    hub.app.state.config.server["name"] = NAME
    await _controller_row(hub)
    await _worker_row(hub)
    rows = await _rows(hub)
    assert rows[NAME]["device_name"] == rows["local"]["device_name"] == NAME
    assert rows[NAME]["is_controller"] is False
    assert rows[NAME]["device_id"].startswith(f"worker:{NAME}:")
    assert rows[NAME]["device_id"] != rows["local"]["device_id"]


@pytest.mark.asyncio
async def test_a_paired_remote_that_calls_itself_local_is_a_worker(hub):
    await _worker_row(hub, "local")
    row = (await _rows(hub))["local"]
    assert row["is_controller"] is False
    assert row["device_id"].startswith("worker:local:")


@pytest.mark.asyncio
async def test_a_rename_keeps_the_controllers_id(hub):
    await _controller_row(hub)
    before = (await _rows(hub))["local"]
    hub.app.state.config.server["name"] = "kitchen"
    after = (await _rows(hub))["local"]
    assert after["device_name"] == "kitchen"
    assert after["device_id"] == before["device_id"]


@pytest.mark.asyncio
async def test_ids_are_the_same_after_a_restart_and_exist_before_any_device_link(hub):
    from tinyagentos.cluster import identity

    data_dir = hub.app.state.data_dir
    (data_dir / "device_link_key.pem").unlink(missing_ok=True)
    (data_dir / "controller-id").unlink(missing_ok=True)
    first = identity.controller_device_id(data_dir)
    assert first and first.startswith("dl-")
    # a second process on the same folder knows nothing but what is on disk
    assert identity.controller_device_id(data_dir) == first
    await _worker_row(hub)
    before = (await _rows(hub))[NAME]["device_id"]
    hub.app.state.cluster_manager._workers.clear()
    await _worker_row(hub, key=await hub.app.state.cluster_pairing.get_signing_key(NAME))
    assert (await _rows(hub))[NAME]["device_id"] == before


@pytest.mark.asyncio
async def test_the_controllers_id_survives_a_backup_restored_after_a_reinstall(hub):
    await _controller_row(hub)
    before = (await _rows(hub))["local"]["device_id"]
    async with admin_client(hub) as c:
        backup = await c.post("/api/backup")
        assert backup.status_code == 200, backup.text
        with tarfile.open(fileobj=io.BytesIO(backup.content), mode="r:gz") as tar:
            names = tar.getnames()
        assert "backup/controller-id" in names
        assert not [n for n in names if n.endswith(".pem")]  # no private key leaves with a backup
        data_dir = hub.app.state.data_dir
        (data_dir / "device_link_key.pem").unlink()
        (data_dir / "controller-id").unlink()
        assert (await _rows(hub))["local"]["device_id"] != before
        r = await c.post("/api/restore", files={"file": ("b.tar.gz", backup.content, "application/gzip")})
        assert r.status_code == 200, r.text
    assert (await _rows(hub))["local"]["device_id"] == before


@pytest.mark.asyncio
async def test_resources_say_whose_they_are(hub):
    await _controller_row(hub)
    hub.app.state.config.agents.append({"name": "scout", "host": ""})
    res = (await _get(hub, "/api/cluster/resources"))["resources"]
    for row in (r for r in res if r["type"] in ("controller", "agent")):
        assert (row["worker"], row["device_name"], row["is_controller"]) == ("local", "hearth", True), row


@pytest.mark.asyncio
async def test_install_targets_show_the_real_name_and_still_send_local(hub):
    first = (await _get(hub, "/api/cluster/install-targets"))[0]
    assert first["name"] == "local" and first["type"] == "local"
    assert first["friendly_name"] == first["label"] == first["device_name"] == "hearth"
    assert first["is_controller"] is True and first["device_id"].startswith("dl-")


@pytest.mark.asyncio
async def test_activity_says_whose_numbers_these_are(hub):
    body = await _get(hub, "/api/activity")
    assert (body["device_name"], body["is_controller"]) == ("hearth", True)
    assert body["device_id"].startswith("dl-")


@pytest.mark.asyncio
async def test_loaded_models_name_a_machine_only_when_it_is_known(hub, monkeypatch):
    class Http:
        async def get(self, url, timeout=5):
            return SimpleNamespace(status_code=200, json=lambda: {"models": [{"name": "m1"}]})

    hub.app.state.config.backends[:] = [
        {"name": "here", "type": "ollama", "url": "http://localhost:11434"},
        {"name": "away", "type": "ollama", "url": "http://models.example:11434"},
    ]
    hub.app.state.http_client = Http()
    loaded = {m["backend"]: m for m in (await _get(hub, "/api/models/loaded"))["loaded"]}
    assert (loaded["here"]["device_name"], loaded["here"]["is_controller"]) == ("hearth", True)
    assert (loaded["away"]["device_id"], loaded["away"]["device_name"], loaded["away"]["is_controller"]) == (None, None, None)


@pytest.mark.asyncio
async def test_scheduler_resources_are_the_controllers(hub):
    stats = {"submitted": 0, "completed": 0, "errors": 0, "rejected": 0, "active": 0,
             "resources": [{"name": "cpu-inference", "tier": 2}]}
    hub.app.state.resource_scheduler = SimpleNamespace(stats=lambda: stats)
    row = (await _get(hub, "/api/scheduler/stats"))["resources"][0]
    assert (row["device_name"], row["is_controller"]) == ("hearth", True)


@pytest.mark.asyncio
async def test_agents_say_which_machine_they_run_on(hub):
    await _worker_row(hub)
    hub.app.state.config.agents[:] = [{"name": "here", "host": ""}, {"name": "there", "host": "", "remote": NAME}]
    agents = {a["name"]: a for a in await _get(hub, "/api/agents")}
    assert (agents["here"]["device_name"], agents["here"]["is_controller"]) == ("hearth", True)
    assert (agents["there"]["device_name"], agents["there"]["is_controller"]) == (NAME, False)
    assert agents["there"]["device_id"].startswith(f"worker:{NAME}:")
    assert "device_name" not in hub.app.state.config.agents[0]  # never written back


@pytest.mark.asyncio
async def test_cluster_map_nodes_carry_identity(hub):
    await _controller_row(hub)
    node = (await _get(hub, "/api/cluster/map"))["nodes"][0]
    assert (node["name"], node["device_name"], node["is_controller"]) == ("local", "hearth", True)


@pytest.mark.asyncio
async def test_browser_profiles_providers_and_model_events_carry_identity(hub):
    from tinyagentos.model_activity import ModelActivityFeed

    await _worker_row(hub)
    hub.app.state.cluster_manager.get_worker(NAME).backends = [
        {"name": "ollama", "type": "ollama", "url": "http://localhost:11434", "models": []}]

    class Browsers:
        async def list_profiles(self, agent_name=None):
            return [{"id": "p1", "node": "local"}, {"id": "p2", "node": NAME}]

    hub.app.state.agent_browsers = Browsers()
    body = await _get(hub, "/api/agent-browsers/profiles")
    profiles = {p["id"]: p for p in body["profiles"]}
    assert profiles["p1"]["device_name"] == "hearth" and profiles["p2"]["device_name"] == NAME

    providers = [p for p in await _get(hub, "/api/providers") if p.get("worker_name") == NAME]
    assert providers and providers[0]["device_id"].startswith(f"worker:{NAME}:")

    feed = ModelActivityFeed()
    feed.record("loaded", model="m1")
    hub.app.state.model_activity = feed
    event = (await _get(hub, "/api/activity/models"))["events"][0]
    assert (event["worker"], event["device_name"], event["is_controller"]) == ("controller", "hearth", True)


@pytest.mark.asyncio
async def test_every_tier_of_the_workers_list_carries_identity(hub):
    await _worker_row(hub)
    auth = hub.app.state.auth
    from tinyagentos.auth import hash_password
    data = auth._read_users()
    data["users"].append({"id": "usr_bob", "username": "bob", "full_name": "Bob", "email": "",
                          "password_hash": hash_password("pw-bob-12345"), "created_at": 0, "is_admin": False})
    auth._write_users(data)
    member = SimpleNamespace(asgi=hub.asgi, name="hub", session_cookie=auth.create_session(user_id="usr_bob"))
    row = (await _get(member, "/api/cluster/workers"))[0]
    assert "url" not in row
    assert row["device_name"] == NAME and row["device_id"].startswith(f"worker:{NAME}:")
    assert row["is_controller"] is False


# -- which computer is this session ----------------------------------------


@pytest.mark.asyncio
async def test_a_browser_is_told_no_computer_but_knows_the_controller(hub):
    async with admin_client(hub) as c:
        r = await c.get(WHO)
    assert r.status_code == 200, r.text
    assert _unknown(r.json())
    assert r.json()["controller"]["device_name"] == "hearth"
    assert r.json()["controller"]["is_controller"] is True


@pytest.mark.asyncio
async def test_a_signed_out_caller_and_a_local_token_get_nothing(hub):
    async with _client(hub) as c:
        assert (await c.get(WHO)).status_code == 401
    async with bearer_client(hub, hub.app.state.auth.get_local_token()) as c:
        r = await c.get(WHO)
    assert r.status_code == 200, r.text
    assert _unknown(r.json())


@pytest.mark.asyncio
async def test_node_sign_in_is_answered_with_that_computer_and_one_address_is_not_mixed_up(hub):
    key = await _worker_row(hub)
    node = await _approved(hub, key, name=NAME)
    browser = hub.app.state.auth.create_session(user_id=hub.owner_user_id, user_agent="Mozilla/5.0")
    who = await _who(hub, node["session"], NODE_UA)
    assert (who["device_id"], who["device_name"], who["is_controller"]) == (
        (await _rows(hub))[NAME]["device_id"], NAME, False)
    assert _unknown(await _who(hub, browser, "Mozilla/5.0"))


@pytest.mark.asyncio
async def test_nothing_the_client_sends_decides_which_computer_it_is(hub):
    await _worker_row(hub)
    did = (await _rows(hub))[NAME]["device_id"]
    browser = hub.app.state.auth.create_session(user_id=hub.owner_user_id, user_agent="Mozilla/5.0")
    who = await _who(hub, browser, "Mozilla/5.0", params={"device_id": did, "name": NAME},
                     headers={"X-Device-Id": did, "X-TAOS-Worker-Name": NAME, "Host": NAME,
                              "X-Forwarded-For": "127.0.0.1"})
    assert _unknown(who)


@pytest.mark.asyncio
async def test_after_a_re_pair_the_old_session_is_no_longer_this_computer(hub):
    key = await _worker_row(hub)
    node = await _approved(hub, key, name=NAME)
    old = (await _rows(hub))[NAME]["device_id"]
    new_key = await _pair(hub, NAME)  # paired again: a new key, so a new computer
    assert new_key != key
    await _worker_row(hub, key=new_key)
    assert (await _rows(hub))[NAME]["device_id"] != old
    assert _unknown(await _who(hub, node["session"], NODE_UA))


@pytest.mark.asyncio
async def test_a_revoked_computer_has_no_id(hub):
    await _worker_row(hub)
    async with admin_client(hub) as c:
        assert (await c.post(f"/api/cluster/workers/{NAME}/revoke")).status_code == 200
    row = (await _rows(hub))[NAME]
    assert (row["device_id"], row["device_name"]) == (None, NAME)


@pytest.mark.asyncio
async def test_a_peer_vouched_session_is_not_a_computer_in_this_cluster(hub):
    auth = hub.app.state.auth
    token = auth.create_session(user_id=hub.owner_user_id, user_agent="taOS-cluster-sso/1")
    await hub.app.state.sso.record_issue(token=token, node_did="dl-0123456789abcdef",
                                         user_id=hub.owner_user_id, username="admin")
    assert _unknown(await _who(hub, token, "taOS-cluster-sso/1"))


@pytest.mark.asyncio
async def test_the_controllers_own_screen_is_answered_with_the_controller(hub):
    auth = hub.app.state.auth
    token = auth.create_session(user_id=hub.owner_user_id, user_agent="kiosk", console=True)
    who = await _who(hub, token, "kiosk")
    assert (who["device_name"], who["is_controller"]) == ("hearth", True)


@pytest.mark.asyncio
async def test_the_desktop_sign_in_socket_marks_the_controller_across_a_restart(hub):
    from tinyagentos.auth import AuthManager

    auth = hub.app.state.auth
    svc = DesktopSessionService(auth, hub.app.state.data_dir / "none", hub.app.state.data_dir / "s.sock")
    svc._username_for = lambda uid: "admin"
    out = await svc._reply_for(1000, {"op": "session"})
    who = await _who(hub, out["session"], DESKTOP_USER_AGENT)
    assert (who["device_name"], who["is_controller"]) == ("hearth", True)
    assert AuthManager(hub.app.state.data_dir).session_on_controller(out["session"], DESKTOP_USER_AGENT)


@pytest.mark.asyncio
async def test_an_old_client_that_sends_local_still_installs_on_the_controller(client):
    """The LXC path is one where the target decides where the app is put."""
    from unittest.mock import AsyncMock, MagicMock, patch

    from test_routes_store_install import _make_installed_apps, _make_registry, _make_service_manifest

    state = client._transport.app.state
    state.registry = _make_registry(_make_service_manifest("old-app", method="lxc"))
    state.installed_apps = _make_installed_apps()
    lxc = MagicMock()
    lxc.install = AsyncMock(return_value={"success": True, "host_port": 31000, "container": "taos-svc-old-app"})
    with patch("tinyagentos.routes.store_install.LXCInstaller", return_value=lxc):
        resp = await client.post("/api/store/install-v2", json={
            "app_id": "old-app", "admin_password": "pw", "target_remote": "local"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["target_remote"] == "local"
    assert lxc.install.await_args.kwargs["target_remote"] is None


@pytest.mark.asyncio
async def test_a_caller_with_no_sign_in_is_told_no_ids_and_no_controller_name(hub):
    await _controller_row(hub)
    await _worker_row(hub)
    async with _client(hub) as nobody:
        r = await nobody.get("/api/cluster/workers")
    assert r.status_code == 200 and len(r.json()) == 2
    for row in r.json():
        assert not {"device_id", "device_name", "is_controller"} & set(row)


@pytest.mark.asyncio
async def test_a_failed_controller_id_is_null_and_the_route_still_answers(hub, monkeypatch):
    from tinyagentos import device_link

    def broken(_path):
        raise RuntimeError("no key")

    (hub.app.state.data_dir / "controller-id").unlink(missing_ok=True)
    monkeypatch.setattr(device_link, "load_or_create_keypair", broken)
    assert (await _get(hub, "/api/activity"))["device_id"] is None


@pytest.mark.asyncio
async def test_a_lookup_that_fails_is_unknown_and_stops_nothing(hub, monkeypatch):
    from tinyagentos.cluster import identity

    async def broken(_name):
        raise RuntimeError("pairing store gone")

    await _worker_row(hub)
    monkeypatch.setattr(hub.app.state.cluster_pairing, "get_signing_key", broken)
    who = await identity.name_identity(hub.app.state, NAME)
    assert (who["device_id"], who["device_name"], who["is_controller"]) == (None, None, None)
    assert NAME in await _rows(hub)


# -- a paired worker may itself be called "local" or "controller" -------------


@pytest.mark.asyncio
async def test_a_controller_event_is_not_taken_by_a_worker_called_controller(hub):
    from tinyagentos.model_activity import ModelActivityFeed

    await _worker_row(hub, "controller")
    feed = ModelActivityFeed()
    feed.record("loaded", model="m1")
    hub.app.state.model_activity = feed
    event = (await _get(hub, "/api/activity/models"))["events"][0]
    assert (event["device_name"], event["is_controller"]) == ("hearth", True)


@pytest.mark.asyncio
async def test_a_local_placement_is_the_controller_beside_a_worker_called_local(hub):
    await _worker_row(hub, "local")
    hub.app.state.config.agents.append({"name": "scout", "host": ""})
    res = (await _get(hub, "/api/cluster/resources"))["resources"]
    for row in (r for r in res if r["type"] in ("agent", "controller")):
        assert (row["device_name"], row["is_controller"]) == ("hearth", True), row


@pytest.mark.asyncio
async def test_an_agent_deployed_to_a_worker_is_listed_on_that_worker(hub):
    await _worker_row(hub)
    hub.app.state.config.agents.append({"name": "scout", "host": "", "remote": NAME})
    res = (await _get(hub, "/api/cluster/resources"))["resources"]
    row = next(r for r in res if r["type"] == "agent")
    assert (row["worker"], row["device_name"], row["is_controller"]) == (NAME, NAME, False)


@pytest.mark.asyncio
async def test_an_install_target_matched_by_address_has_the_workers_identity(hub, monkeypatch):
    import tinyagentos.containers as containers

    await _worker_row(hub)

    async def remotes():
        return [{"name": "deskbox-incus", "protocol": "incus", "addr": f"https://{NAME}.ts.net:8443"}]

    monkeypatch.setattr(containers, "remote_list", remotes)
    target = (await _get(hub, "/api/cluster/install-targets"))[1]
    assert target["name"] == "deskbox-incus"
    assert target["device_name"] == NAME and target["device_id"].startswith(f"worker:{NAME}:")


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["controller", "host"])
async def test_an_agent_on_a_worker_with_a_reserved_word_for_a_name_is_on_that_worker(hub, name):
    await _worker_row(hub, name)
    hub.app.state.config.agents.append({"name": "scout", "host": "", "remote": name})
    agent = next(a for a in await _get(hub, "/api/agents") if a["name"] == "scout")
    assert (agent["device_name"], agent["is_controller"]) == (name, False)
    assert agent["device_id"].startswith(f"worker:{name}:")


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["", "local", "controller", "host"])
async def test_the_words_for_the_controller_still_mean_it_when_no_worker_has_them(hub, name):
    who = await identity.target_identity(hub.app.state, name)
    assert (who["device_name"], who["is_controller"]) == ("hearth", True)


@pytest.mark.asyncio
async def test_two_backends_without_a_name_keep_their_own_state(hub):
    key = await _pair(hub, NAME)
    await hub.app.state.cluster_manager.register_worker(WorkerInfo(
        name=NAME, url="http://deskbox.ts.net:6970", platform="linux", signing_key=key,
        backends=[{"type": "ollama", "status": "ok"}, {"type": "ollama", "status": "error"}]))
    rows = [r for r in (await _get(hub, "/api/cluster/resources"))["resources"] if r["type"] == "backend"]
    assert sorted(r["state"] for r in rows) == ["running", "stopped"], rows
    assert {r["device_name"] for r in rows} == {NAME}
