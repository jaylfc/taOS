"""The fixtures around farm.py: real git, the real app, nothing real is touched."""
from __future__ import annotations

import json
from contextlib import asynccontextmanager

import pytest

from tinyagentos.worker.agent import WorkerAgent

from .farm import Farm, Repo


@pytest.fixture
def repo_at():
    return Repo


@pytest.fixture
def repo(tmp_path):
    return Repo(tmp_path / "git")


@pytest.fixture
def farm_factory(tmp_data_dir, tmp_path, repo, monkeypatch, worker_request_signer, pair_and_register_worker):
    monkeypatch.setenv("TAOS_DATA_DIR", str(tmp_data_dir))
    monkeypatch.setenv("TAOS_MDNS", "0")

    async def never(*_a, **_k):
        raise AssertionError("a test tried to restart this machine's service")

    async def nothing(*_a, **_k):
        return None

    monkeypatch.setattr("tinyagentos.routes.system._do_restart", never)
    # The start-up looks versions and stars up on the internet; not from a test.
    monkeypatch.setattr("tinyagentos.store_popularity.warm_popularity_cache", nothing)
    monkeypatch.setattr("tinyagentos.upstream_versions.warm_upstream_cache", nothing)
    monkeypatch.setattr("tinyagentos.worker.self_update._run_helper", never)

    @asynccontextmanager
    async def make(*, real: bool = False, current: bool = False):
        """``current``: the controller already runs the target, so a plan starts at the workers."""
        if current:
            repo.to(repo.target)
        farm = Farm(tmp_data_dir, repo, worker_request_signer, pair_and_register_worker, real)
        await farm.start()
        try:
            yield farm
        finally:
            await farm.stop()

    return make


class _Response:
    status_code = 200

    def __init__(self, body):
        self._body = body

    def json(self):
        return self._body


@pytest.fixture
def agent(tmp_path, monkeypatch):
    """The real agent; only the HTTP call to the controller is played."""
    from tinyagentos.worker import pairing

    monkeypatch.setattr(pairing, "load_signing_key", lambda _d: b"k" * 32)
    made = WorkerAgent("http://controller.invalid:1", name="one", state_dir=tmp_path)
    monkeypatch.setattr(made, "detect_backends", lambda: _nothing())
    made.sent, made.answer = [], {"generation": 1}

    class Client:
        def __init__(self, **_k): ...
        async def __aenter__(self): return self
        async def __aexit__(self, *_a): return False
        async def post(self, _url, content=None, headers=None):
            made.sent.append(json.loads(content))
            return _Response(made.answer)

    monkeypatch.setattr("tinyagentos.worker.agent.httpx.AsyncClient", Client)
    return made


async def _nothing():
    return []
