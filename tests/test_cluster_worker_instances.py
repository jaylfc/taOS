"""GET /api/cluster/workers/{name}/instances (tsk-kealrh).

Read-only listing of the incus containers already running on an enrolled
worker, marked managed (a taOS-deployed agent/app container) or not. The incus
CLI is stubbed through ``tinyagentos.containers._run``; nothing here runs a
write command.
"""
from __future__ import annotations

import asyncio
import json
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient

from tinyagentos.cluster.worker_protocol import WorkerInfo


def _instance(name: str, *, project: str = "default", status: str = "Running",
              instance_type: str = "container", agent: str | None = None) -> dict:
    config: dict = {}
    if agent is not None:
        config["user.taos.agent"] = agent
    return {
        "name": name,
        "status": status,
        "type": instance_type,
        "project": project,
        "created_at": "2026-12-21T00:00:00Z",
        "config": config,
    }


def _run_stub(table: dict):
    """Return an async _run that answers `incus list <remote>:` and `remote list`."""
    calls: list[list[str]] = []

    async def fake_run(cmd, timeout=120):
        calls.append(list(cmd))
        if cmd[:3] == ["incus", "remote", "list"]:
            remote = table.get("__remotes__", "")
            header = "NAME,URL,PROTOCOL,AUTH_TYPE,PUBLIC,STATIC,GLOBAL"
            if not remote:
                return (0, header)
            return (0, f"{header}\n{remote},https://w:8443,incus,tls,true,false,false\n")
        # incus list <remote>: --format=json
        for key, payload in table.items():
            if key == "__remotes__":
                continue
            if f"{key}:" in cmd[2]:
                return (0, json.dumps(payload))
        return (0, "[]")

    return fake_run, calls


@pytest.fixture
def worker(app):
    """Register one online worker on the cluster manager."""
    mgr = app.state.cluster_manager
    w = WorkerInfo(name="cw", url="http://10.0.0.5:6969", status="online")
    asyncio.get_event_loop().run_until_complete(mgr.register_worker(w))
    return w


async def _member_client(app) -> AsyncClient:
    """A cookie'd non-admin member session (403 on admin-only routes)."""
    auth_mgr = app.state.auth
    existing = auth_mgr.find_user("member")
    if not existing:
        code = auth_mgr.add_user_invite("member", "admin")
        auth_mgr.complete_invite("member", code, "Test Member", "", "memberauthzpass123")
        existing = auth_mgr.find_user("member")
    token = auth_mgr.create_session(user_id=existing["id"], long_lived=True)
    return AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        cookies={"taos_session": token},
    )


@pytest.mark.asyncio
async def test_instances_unknown_worker_404(client, app):
    resp = await client.get("/api/cluster/workers/nope/instances")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_instances_no_remote_409(client, app, worker):
    # Worker exists but has no enrolled incus remote.
    fake_run, _ = _run_stub({})
    with patch("tinyagentos.containers._run", side_effect=fake_run):
        resp = await client.get("/api/cluster/workers/cw/instances")
    assert resp.status_code == 409
    assert "remote" in resp.json()["error"].lower()


@pytest.mark.asyncio
async def test_instances_managed_flags(client, app, worker):
    # Register a live taOS agent named "alice"; its container is taos-agent-alice.
    app.state.config.agents.append({"name": "alice"})
    # Two instances on the worker remote: the known agent container, one not.
    table = {
        "__remotes__": "cw",
        "cw": [
            _instance("taos-agent-alice", project="user-999", agent="alice"),
            _instance("mystery-box", project="default"),
        ],
    }
    fake_run, _ = _run_stub(table)
    with patch("tinyagentos.containers._run", side_effect=fake_run):
        resp = await client.get("/api/cluster/workers/cw/instances")
    assert resp.status_code == 200
    body = resp.json()
    by_name = {i["name"]: i for i in body["instances"]}
    assert by_name["taos-agent-alice"]["managed"] is True
    assert by_name["mystery-box"]["managed"] is False
    # The listed fields arrive (flat: agent, not a nested config).
    alice = by_name["taos-agent-alice"]
    assert alice["status"] == "Running"
    assert alice["project"] == "user-999"
    assert alice["agent"] == "alice"


@pytest.mark.asyncio
async def test_instances_never_runs_a_write_command(client, app, worker):
    table = {"__remotes__": "cw", "cw": [_instance("taos-agent-alice", agent="alice")]}
    fake_run, calls = _run_stub(table)
    with patch("tinyagentos.containers._run", side_effect=fake_run):
        await client.get("/api/cluster/workers/cw/instances")
    # Every argv is a read: incus list or incus remote list.
    for argv in calls:
        assert argv[:2] in (["incus", "list"], ["incus", "remote"]), argv


@pytest.mark.asyncio
async def test_instances_member_refused(client, app, worker):
    # A non-admin member session must not read another worker's containers.
    member = await _member_client(app)
    try:
        fake_run, _ = _run_stub({"__remotes__": "cw", "cw": []})
        with patch("tinyagentos.containers._run", side_effect=fake_run):
            resp = await member.get("/api/cluster/workers/cw/instances")
        assert resp.status_code == 403
    finally:
        await member.aclose()


# --- tsk-kealrh fix round (lead 13120) -------------------------------------


@pytest.mark.asyncio
async def test_instances_failed_incus_list_is_502_not_empty(client, app, worker):
    """A failed `incus list` must surface as 502 with an error, not 200 [].

    RED on 3a7d58245: `remote_list_instances` returned `[]` on a nonzero exit,
    so the route answered 200 with an empty list, a failure that looks like
    "no instances" (lead 13120 item 2).
    """
    async def fake_run(cmd, timeout=120):
        if cmd[:3] == ["incus", "remote", "list"]:
            header = "NAME,URL,PROTOCOL,AUTH_TYPE,PUBLIC,STATIC,GLOBAL"
            return (0, f"{header}\ncw,https://w:8443,incus,tls,true,false,false\n")
        # incus list <remote>: fails (nonzero exit)
        return (1, "incus list: error: remote not found")

    with patch("tinyagentos.containers._run", side_effect=fake_run):
        resp = await client.get("/api/cluster/workers/cw/instances")
    assert resp.status_code == 502, resp.text
    assert resp.json()["error"], "a 502 must carry an error string"


@pytest.mark.asyncio
async def test_instances_unparseable_incus_list_is_502_not_empty(client, app, worker):
    """Unparseable `incus list` output must surface as 502, not 200 [].

    RED on 3a7d58245: a JSONDecodeError was swallowed into `[]`.
    """
    async def fake_run(cmd, timeout=120):
        if cmd[:3] == ["incus", "remote", "list"]:
            header = "NAME,URL,PROTOCOL,AUTH_TYPE,PUBLIC,STATIC,GLOBAL"
            return (0, f"{header}\ncw,https://w:8443,incus,tls,true,false,false\n")
        return (0, "not json at all {")

    with patch("tinyagentos.containers._run", side_effect=fake_run):
        resp = await client.get("/api/cluster/workers/cw/instances")
    assert resp.status_code == 502, resp.text
    assert resp.json()["error"]


@pytest.mark.asyncio
async def test_instances_failed_remote_list_is_502_not_409(client, app, worker):
    """A failed `incus remote list` must be 502, not the "no remote" 409.

    RED on 3a7d58245: `list_worker_instances` used `containers.remote_list()`,
    which swallows a nonzero exit into `[]`, so a FAILED remote list looked
    exactly like "no enrolled remote" and answered 409 (lead 13120 item 2).
    The remote list must run through `containers._run` so the exit code is seen.
    """
    async def fake_run(cmd, timeout=120):
        if cmd[:3] == ["incus", "remote", "list"]:
            return (1, "incus remote list: error: cannot connect")
        return (0, "[]")

    with patch("tinyagentos.containers._run", side_effect=fake_run):
        resp = await client.get("/api/cluster/workers/cw/instances")
    assert resp.status_code == 502, resp.text
    assert "remote" not in resp.json()["error"].lower() or "fail" in resp.json()["error"].lower()


@pytest.mark.asyncio
async def test_instances_list_argv_has_all_projects(client, app, worker):
    """`incus list` must carry --all-projects (lead 13120 item 3).

    Measured on the Pi controller: incus 7.7, `incus list local: --all-projects`
    exits 0, and taOS agents live in project user-999, so without it they are
    missed. RED on 3a7d58245: the argv lacked --all-projects.
    """
    table = {"__remotes__": "cw", "cw": [_instance("taos-agent-alice", project="user-999", agent="alice")]}
    fake_run, calls = _run_stub(table)
    with patch("tinyagentos.containers._run", side_effect=fake_run):
        resp = await client.get("/api/cluster/workers/cw/instances")
    assert resp.status_code == 200
    list_cmds = [c for c in calls if c[:2] == ["incus", "list"]]
    assert list_cmds, "incus list must have been called"
    for argv in list_cmds:
        assert "--all-projects" in argv, f"incus list argv must carry --all-projects: {argv}"


# --- tsk-kealrh fix round 2 (lead 13175) ------------------------------------
# Each of these breaks the route's own 502 promise; all must surface as 502.


def _remotes_ok(cmd, timeout=120):
    """Shared remote-list answer for the round-2 stubs (cw is enrolled)."""
    header = "NAME,URL,PROTOCOL,AUTH_TYPE,PUBLIC,STATIC,GLOBAL"
    return (0, f"{header}\ncw,https://w:8443,incus,tls,true,false,false\n")


@pytest.mark.asyncio
async def test_instances_non_list_json_is_502_not_empty(client, app, worker):
    """Valid JSON that is not a list must surface as 502, not 200 [].

    RED on b38b4df96: `remote_list_instances` did `rows if isinstance(rows,
    list) else []`, so a JSON object (e.g. an incus error body) was silently
    treated as "no instances" and the route answered 200 [] (lead 13175 item 1).
    """
    async def fake_run(cmd, timeout=120):
        if cmd[:3] == ["incus", "remote", "list"]:
            return _remotes_ok(cmd, timeout)
        return (0, json.dumps({"type": "error", "code": 404, "message": "no such remote"}))

    with patch("tinyagentos.containers._run", side_effect=fake_run):
        resp = await client.get("/api/cluster/workers/cw/instances")
    assert resp.status_code == 502, resp.text
    assert resp.json()["error"], "a 502 must carry an error string"


@pytest.mark.asyncio
async def test_instances_remote_list_timeout_is_502_not_500(client, app, worker):
    """A timeout on `incus remote list` must surface as 502, not escape as 500.

    RED on b38b4df96: `containers._run` re-raises ``asyncio.TimeoutError`` after
    killing the child, and `list_worker_instances` only caught
    ``RemoteInstancesError``, so the timeout escaped the handler as a 500 (lead
    13175 item 2). It must be converted to a 502.
    """
    async def fake_run(cmd, timeout=120):
        if cmd[:3] == ["incus", "remote", "list"]:
            raise asyncio.TimeoutError()
        return (0, "[]")

    with patch("tinyagentos.containers._run", side_effect=fake_run):
        resp = await client.get("/api/cluster/workers/cw/instances")
    assert resp.status_code == 502, resp.text
    assert resp.json()["error"], "a 502 must carry an error string"


@pytest.mark.asyncio
async def test_instances_incus_list_timeout_is_502_not_500(client, app, worker):
    """A timeout on `incus list` must surface as 502, not escape as 500.

    RED on b38b4df96: same escape as the remote-list timeout, on the second
    `_run` call (lead 13175 item 2). Both calls must convert TimeoutError.
    """
    async def fake_run(cmd, timeout=120):
        if cmd[:3] == ["incus", "remote", "list"]:
            return _remotes_ok(cmd, timeout)
        raise asyncio.TimeoutError()

    with patch("tinyagentos.containers._run", side_effect=fake_run):
        resp = await client.get("/api/cluster/workers/cw/instances")
    assert resp.status_code == 502, resp.text
    assert resp.json()["error"], "a 502 must carry an error string"


@pytest.mark.asyncio
async def test_instances_non_dict_config_row_is_502_not_500(client, app, worker):
    """A row whose `config` is a truthy non-dict must surface as 502, not 500.

    RED on b38b4df96: `config = row.get("config") or {}` keeps a truthy non-dict
    (a string or list), then `config.get("user.taos.agent")` raises AttributeError
    -> a 500 (lead 13175 item 3). Such a row must be rejected with a 502; a falsy
    config (None/{}) still defaults to {}.
    """
    async def fake_run(cmd, timeout=120):
        if cmd[:3] == ["incus", "remote", "list"]:
            return _remotes_ok(cmd, timeout)
        return (0, json.dumps([{"name": "bad", "status": "Running", "type": "container",
                                "project": "default", "created_at": "2026-12-21T00:00:00Z",
                                "config": "not-a-dict"}]))

    with patch("tinyagentos.containers._run", side_effect=fake_run):
        resp = await client.get("/api/cluster/workers/cw/instances")
    assert resp.status_code == 502, resp.text
    assert resp.json()["error"], "a 502 must carry an error string"


@pytest.mark.asyncio
async def test_instances_falsy_config_row_still_lists(client, app, worker):
    """A falsy config (None) is not an error: the row still lists with agent None.

    Guards the round-2 fix from over-reaching: only a TRUTHY non-dict config is
    rejected; `None` / `{}` keeps the `or {}` default (lead 13175 item 3).
    """
    async def fake_run(cmd, timeout=120):
        if cmd[:3] == ["incus", "remote", "list"]:
            return _remotes_ok(cmd, timeout)
        return (0, json.dumps([{"name": "ok", "status": "Running", "type": "container",
                                "project": "default", "created_at": "2026-12-21T00:00:00Z",
                                "config": None}]))

    with patch("tinyagentos.containers._run", side_effect=fake_run):
        resp = await client.get("/api/cluster/workers/cw/instances")
    assert resp.status_code == 200, resp.text
    assert resp.json()["instances"][0]["agent"] is None