"""Remote deploy of a framework with its own model sign-in, through the real
``POST /api/agents/deploy`` route.

Incus is a stand-in at ``asyncio.create_subprocess_exec``: every argv is
recorded and no real incus (or tailscale) can run from these tests.
"""
from __future__ import annotations

import asyncio
import json

import pytest
from httpx import ASGITransport, AsyncClient

from tinyagentos.cluster.worker_protocol import WorkerInfo

WORKER = "bigbox"
CALLBACK = "192.0.2.10"  # RFC 5737: the controller as the worker sees it
NO_GATEWAY_ENV = (
    "LITELLM_API_KEY", "OPENAI_API_KEY", "OPENAI_BASE_URL", "TAOS_EMBEDDING_URL",
)
_REAL_SLEEP = asyncio.sleep  # the fixture makes the deployer's waits instant


class FakeIncus:
    """Records incus argv and answers like a healthy worker."""

    def __init__(self):
        self.calls: list[list[str]] = []
        self.version_answers = True
        self.bus_answers = True
        self.delete_fails = False

    async def spawn(self, *argv, **_kwargs):
        if argv[0] != "incus":
            raise FileNotFoundError(argv[0])
        self.calls.append(list(argv[1:]))
        code, out = self._answer(list(argv[1:]))

        class _Proc:
            returncode = code

            async def communicate(self):
                return out.encode(), b""

            def kill(self):
                pass

            async def wait(self):
                return code

        return _Proc()

    def _answer(self, args: list[str]) -> tuple[int, str]:
        joined = " ".join(args)
        if args[0] == "list":
            if f"{WORKER}:" in args:
                return 0, json.dumps([{"name": "taos-agent-remy", "project": "default"}])
            return 0, "[]"
        if args[0] == "query":
            return 0, json.dumps({"memory": {"total": 16 * 2**30, "used": 6 * 2**30}})
        if args[0] == "delete" and self.delete_fails:
            return 1, "worker unreachable"
        if args[0] == "exec":
            if "/api/version" in joined:
                if not self.version_answers:
                    return 7, "curl: (7) Failed to connect"
                return 0, json.dumps({"version": "1.0.0"})
            if "/a2a/channels" in joined:
                return (0, "200") if self.bus_answers else (7, "000")
            if "hostname -I" in joined:
                return 0, "192.0.2.50 "
            return 0, ""
        return 0, ""

    # -- what the assertions read ------------------------------------------
    def env_set(self) -> dict[str, str]:
        out = {}
        for call in self.calls:
            if call[:2] == ["config", "set"]:
                for arg in call:
                    if arg.startswith("environment."):
                        key, _, value = arg[len("environment."):].partition("=")
                        out[key] = value
        return out

    def devices(self) -> dict[str, dict[str, str]]:
        out = {}
        for call in self.calls:
            if call[:3] == ["config", "device", "add"] and "proxy" in call:
                out[call[4]] = dict(a.split("=", 1) for a in call[6:])
        return out

    def unqualified(self) -> list[list[str]]:
        """Calls that do not name the worker."""
        return [
            c for c in self.calls
            if not any(a.startswith(f"{WORKER}:") for a in c)
        ]


@pytest.fixture
def incus(monkeypatch):
    fake = FakeIncus()
    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake.spawn)
    async def _quick(_delay, *a, **k):
        await _REAL_SLEEP(0)

    monkeypatch.setattr(asyncio, "sleep", _quick)
    monkeypatch.setenv("TAOS_CONTROLLER_CALLBACK_HOST", CALLBACK)
    monkeypatch.delenv("TAOS_A2A_BUS_URL", raising=False)
    return fake


@pytest.fixture
def cluster(app):
    app.state.cluster_manager._workers[WORKER] = WorkerInfo(
        name=WORKER, url="http://192.0.2.20:6970", status="online",
        hardware={"ram_mb": 16384, "arch": "x86_64"},
    )
    return app


async def _deploy(client, app, **body):
    payload = {"name": "remy", "framework": "grok-build", "target_worker": WORKER}
    payload.update(body)
    resp = await client.post("/api/agents/deploy", json=payload)
    assert resp.status_code == 200, resp.text
    for _ in range(2000):
        task = app.state.deploy_tasks.get(payload["name"], {})
        if task.get("status") in ("success", "failed"):
            return task
        await _REAL_SLEEP(0.01)
    raise AssertionError("deploy task never finished")


def _record(app):
    return next(a for a in app.state.config.agents if a["name"] == "remy")


@pytest.mark.asyncio
async def test_remote_deploy_succeeds_and_every_incus_call_names_the_worker(client, cluster, incus):
    task = await _deploy(client, cluster)

    assert task["status"] == "success", task
    assert incus.calls
    assert incus.unqualified() == []
    assert any(c[0] == "launch" and c[-1] == f"{WORKER}:taos-agent-remy" for c in incus.calls)
    record = _record(cluster)
    assert record["status"] == "running"
    assert record["remote"] == WORKER
    assert record["incus_project"] == "default"
    assert not record.get("llm_key")


@pytest.mark.asyncio
async def test_no_gateway_key_and_no_openai_variable(client, cluster, incus):
    minted = []

    async def _create_key(*a, **k):
        minted.append(a)
        return "sk-should-not-exist"

    cluster.state.llm_proxy.create_agent_key = _create_key
    await _deploy(client, cluster)

    env = incus.env_set()
    assert env, "no env was set, so this test would prove nothing"
    assert [k for k in NO_GATEWAY_ENV if k in env] == []
    assert minted == []


@pytest.mark.asyncio
async def test_route_to_controller_and_bus_is_two_devices_and_loopback_urls(client, cluster, incus):
    task = await _deploy(client, cluster)

    devices = incus.devices()
    assert devices["taos-proxy-taos"] == {
        "listen": "tcp:127.0.0.1:6969", "connect": f"tcp:{CALLBACK}:6969", "bind": "instance",
    }
    assert devices["taos-proxy-bus"] == {
        "listen": "tcp:127.0.0.1:7900", "connect": f"tcp:{CALLBACK}:7900", "bind": "instance",
    }
    assert "taos-proxy-litellm" not in devices
    env = incus.env_set()
    urls = {k: v for k, v in env.items() if k.startswith("TAOS_") and "://" in v}
    assert "TAOS_BRIDGE_URL" in urls and "TAOS_A2A_BUS_URL" in urls
    assert all(v.startswith("http://127.0.0.1:") for v in urls.values()), urls
    assert task["status"] == "success"


@pytest.mark.asyncio
async def test_bus_on_its_own_host_is_connected_to_as_the_controller_does(
    client, cluster, incus, monkeypatch
):
    monkeypatch.setenv("TAOS_A2A_BUS_URL", "http://192.0.2.30:7911/")
    await _deploy(client, cluster)

    assert incus.devices()["taos-proxy-bus"]["connect"] == "tcp:192.0.2.30:7911"


@pytest.mark.asyncio
async def test_silent_bus_is_reported_not_hidden(client, cluster, incus):
    incus.bus_answers = False
    task = await _deploy(client, cluster)

    assert task["status"] == "success"
    assert any("bus" in s and "warning" in s for s in task["result"]["steps"])


@pytest.mark.asyncio
async def test_no_answer_from_version_fails_and_removes_the_container(client, cluster, incus):
    incus.version_answers = False
    task = await _deploy(client, cluster)

    assert task["status"] == "failed"
    assert "could not reach the controller" in task["error"]
    assert any(c[0] == "delete" and f"{WORKER}:taos-agent-remy" in c for c in incus.calls)
    assert incus.unqualified() == []
    assert not any("install_grok-build.sh" in " ".join(c) for c in incus.calls)
    assert _record(cluster)["status"] == "failed"


@pytest.mark.asyncio
async def test_failed_removal_is_said_out_loud(client, cluster, incus):
    incus.version_answers = False
    incus.delete_fails = True
    task = await _deploy(client, cluster)

    assert task["status"] == "failed"
    assert "could not be removed" in task["error"]


@pytest.mark.asyncio
@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "::1", "0.0.0.0"])
async def test_loopback_controller_address_is_refused_before_anything_is_created(
    client, cluster, incus, monkeypatch, host
):
    monkeypatch.setenv("TAOS_CONTROLLER_CALLBACK_HOST", host)
    task = await _deploy(client, cluster)

    assert task["status"] == "failed"
    assert "TAOS_CONTROLLER_CALLBACK_HOST" in task["error"]
    assert not any(c[0] == "launch" for c in incus.calls)


@pytest.mark.asyncio
async def test_gateway_framework_is_still_refused(client, cluster, incus):
    from tinyagentos.llm_gateway.cutover import REMOTE_NO_GATEWAY_REASON

    task = await _deploy(client, cluster, framework="hermes")

    assert task["status"] == "failed"
    assert REMOTE_NO_GATEWAY_REASON in task["error"]
    assert not any(c[0] == "launch" for c in incus.calls)


@pytest.mark.asyncio
async def test_a_model_the_cluster_does_not_hold_is_the_frameworks_business(client, cluster, incus):
    task = await _deploy(client, cluster, model="grok-only-model")

    assert task["status"] == "success", task


@pytest.mark.asyncio
async def test_small_controller_does_not_block_a_remote_deploy(client, cluster, incus):
    class _Small:
        ram_mb = 1024

    cluster.state.hardware_profile = _Small()
    task = await _deploy(client, cluster)

    assert task["status"] == "success", task


@pytest.mark.asyncio
async def test_the_bridge_can_start_from_the_workers_address(client, cluster, incus):
    """The calls grok_build_bridge/taos_client.py makes, with the agent's own
    token, from a non-loopback address."""
    minted = []

    async def _create_key(*a, **k):
        minted.append(a)
        return "sk-should-not-exist"

    cluster.state.llm_proxy.create_agent_key = _create_key
    await _deploy(client, cluster)
    token = incus.env_set()["TAOS_LOCAL_TOKEN"]
    auth = {"Authorization": f"Bearer {token}"}

    transport = ASGITransport(app=cluster, client=("192.0.2.20", 40000))
    async with AsyncClient(transport=transport, base_url="http://127.0.0.1:6969") as remote:
        boot = await remote.get("/api/openclaw/bootstrap?agent=remy", headers=auth)
        anonymous = await remote.get("/api/openclaw/bootstrap?agent=remy")
        assert boot.status_code == 200, boot.text
        reply = await remote.post(
            boot.json()["channel"]["reply_url"], headers=auth,
            json={"kind": "final", "id": "m1", "trace_id": "t1", "content": "hello"},
        )

    assert anonymous.status_code == 401
    assert reply.status_code == 202, reply.text
    assert minted == []
    assert not _record(cluster).get("llm_key")


@pytest.mark.asyncio
async def test_the_record_names_the_worker_while_the_framework_installs(client, cluster, incus):
    """The bridge starts inside the install, before the deploy reports success."""
    seen = []
    answer = incus._answer

    def _spy(args):
        if args[0] == "exec" and "install_grok-build.sh" in " ".join(args):
            seen.append(_record(cluster).get("remote"))
        return answer(args)

    incus._answer = _spy
    await _deploy(client, cluster)

    assert seen == [WORKER]


@pytest.mark.asyncio
async def test_deploy_targets_show_free_memory_per_machine(client, cluster, incus):
    resp = await client.get("/api/agents/deploy/targets")

    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert "grok-build" in data["own_sign_in_frameworks"]
    assert "hermes" not in data["own_sign_in_frameworks"]
    by_id = {t["id"]: t for t in data["targets"]}
    assert by_id[""]["free_mb"] > 0
    assert by_id[WORKER]["free_mb"] == 10 * 1024
    assert by_id[WORKER]["total_mb"] == 16 * 1024


@pytest.mark.asyncio
async def test_deploy_targets_report_unknown_memory_as_null(client, cluster, incus):
    incus._answer = lambda args: (1, "no such remote")
    data = (await client.get("/api/agents/deploy/targets")).json()

    worker = next(t for t in data["targets"] if t["id"] == WORKER)
    assert worker["free_mb"] is None
    assert worker["total_mb"] is None


def test_taosctl_deploy_and_targets_call_the_same_api():
    from tinyagentos.cli.taosctl.__main__ import build_parser

    seen = []

    class _Client:
        def post(self, path, body=None):
            seen.append(("post", path, body))

        def get(self, path):
            seen.append(("get", path))

    parser = build_parser()
    args = parser.parse_args(
        ["agents", "deploy", "remy", "--framework", "grok-build", "--on", WORKER])
    args.func(args, _Client())
    args = parser.parse_args(["agents", "targets"])
    args.func(args, _Client())

    assert seen == [
        ("post", "/api/agents/deploy",
         {"name": "remy", "framework": "grok-build", "target_worker": WORKER}),
        ("get", "/api/agents/deploy/targets"),
    ]
