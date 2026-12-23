"""What a remote own-sign-in agent is never given, and what a deploy to another
machine refuses to do: the real routes, with incus as a stand-in."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from tests.test_deploy_remote_own_signin import (  # noqa: F401 - fixtures
    WORKER,
    _deploy,
    _record,
    cluster,
    incus,
)

FORBIDDEN = 'Error: Proxy devices are forbidden in project "user-999"'


@pytest.mark.asyncio
@pytest.mark.parametrize("method,path,body", [
    ("post", "/api/agents/remy/model", {"model": "some-model"}),
    ("put", "/api/agents/remy/permitted-models", {"models": ["some-model"]}),
])
async def test_changing_the_model_mints_no_gateway_key(
    client, cluster, incus, monkeypatch, method, path, body
):
    await _deploy(client, cluster)
    minted = []

    async def _create_key(*a, **k):
        minted.append(a)
        return "sk-should-not-exist"

    cluster.state.llm_proxy.create_agent_key = _create_key
    monkeypatch.setattr(
        "tinyagentos.cluster.model_resolver.resolve_model_location",
        lambda request, model: SimpleNamespace(kind="controller", backend_id=None),
    )

    resp = await getattr(client, method)(path, json=body)

    assert resp.status_code == 200, resp.text
    assert minted == []
    assert not _record(cluster).get("llm_key")


@pytest.mark.asyncio
async def test_a_worker_that_forbids_the_route_is_refused_and_not_reconfigured(
    client, cluster, incus
):
    answer = incus._answer

    def _forbidding(args):
        if args[:3] == ["config", "device", "add"] and "proxy" in args:
            return 1, FORBIDDEN
        return answer(args)

    incus._answer = _forbidding
    task = await _deploy(client, cluster)

    assert task["status"] == "failed", task
    assert WORKER in task["error"] and "proxy devices" in task["error"]
    assert "Nothing was changed on" in task["error"]
    assert not any(c[:2] == ["project", "set"] for c in incus.calls), incus.calls
    assert any(c[0] == "delete" and f"{WORKER}:taos-agent-remy" in c for c in incus.calls)
    token = incus.env_set()["TAOS_LOCAL_TOKEN"]
    assert cluster.state.auth.get_local_token_agent(token) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("host", ["8.8.8.8", "2606:4700:4700::1111", "controller.example.com"])
async def test_a_public_or_named_controller_address_is_refused(
    client, cluster, incus, monkeypatch, host
):
    monkeypatch.setenv("TAOS_CONTROLLER_CALLBACK_HOST", host)
    task = await _deploy(client, cluster)

    assert task["status"] == "failed", task
    assert "TAOS_CONTROLLER_CALLBACK_HOST" in task["error"]
    assert not any(c[0] == "launch" for c in incus.calls)


@pytest.mark.asyncio
@pytest.mark.parametrize("host,said", [
    ("100.64.1.2", "tailnet"),
    ("fd7a:115c:a1e0::12", "tailnet"),
    ("192.0.2.10", "not encrypted"),
])
async def test_the_deploy_says_which_address_and_whether_it_is_encrypted(
    client, cluster, incus, monkeypatch, host, said
):
    monkeypatch.setenv("TAOS_CONTROLLER_CALLBACK_HOST", host)
    task = await _deploy(client, cluster)

    assert task["status"] == "success", task
    (step,) = [s for s in task["result"]["steps"] if s.startswith("controller_address:")]
    assert host in step and said in step, step


@pytest.mark.asyncio
async def test_a_worker_that_cannot_take_a_container_is_listed_with_the_reason(
    client, cluster, incus
):
    answer = incus._answer

    def _listing(args):
        if args[:2] == ["remote", "list"]:
            return 0, "local,unix://,incus,file access,NO,YES,NO\n"
        return answer(args)

    incus._answer = _listing
    targets = (await client.get("/api/agents/deploy/targets")).json()["targets"]
    by_id = {t["id"]: t for t in targets}

    assert by_id[WORKER]["unavailable"] == "not set up for containers"
    assert by_id[""]["unavailable"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("code,reason", [(0, None), (1, "not answering")])
async def test_an_enrolled_worker_is_offered_only_when_it_answers(
    client, cluster, incus, code, reason
):
    answer = incus._answer

    def _listing(args):
        if args[:2] == ["remote", "list"]:
            return 0, f"{WORKER},https://192.0.2.20:8443,incus,tls,NO,NO,NO\n"
        if args[0] == "query" and code:
            return code, "connection refused"
        return answer(args)

    incus._answer = _listing
    targets = (await client.get("/api/agents/deploy/targets")).json()["targets"]

    assert {t["id"]: t["unavailable"] for t in targets}[WORKER] == reason
