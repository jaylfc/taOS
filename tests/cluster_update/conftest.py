"""A cluster in a box for the update plan.

The real app with its real start-up (create_app + lifespan) on one data folder,
real git repositories in a temporary folder, and workers that talk to the real
routes with signed requests. Faked are only the two edges that would touch this
machine: carrying out the controller's own update (with the process restart)
and the clock. A worker is played by the test: nothing is ever sent to one.

``farm_factory(real=True)`` goes through the whole start-up and shutdown of the
app. That takes many seconds, so only the tests about the restart itself use it;
the others start the same app with the stores they need and the plan's own loop.
"""
from __future__ import annotations

import asyncio
import json
import subprocess
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from taos_test_csrf import csrf_event_hooks

from tinyagentos.app import create_app


def _git(cwd: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *args],
        cwd=cwd, capture_output=True, text=True, check=True,
    )
    return done.stdout.strip()


class Repo:
    """A remote with a line of commits, one that split off, and a checkout."""

    def __init__(self, root: Path):
        self.remote = root / "remote"
        self.checkout = root / "checkout"
        self.remote.mkdir(parents=True)
        _git(self.remote, "init", "-q", "-b", "master")
        self.old = self.commit("old")
        self.running = self.commit("running")
        subprocess.run(["git", "clone", "-q", str(self.remote), str(self.checkout)],
                       check=True, capture_output=True)
        self.target = self.commit("target")

    def commit(self, text: str) -> str:
        (self.remote / "version.txt").write_text(text)
        _git(self.remote, "add", "version.txt")
        _git(self.remote, "commit", "-q", "-m", text)
        return _git(self.remote, "rev-parse", "HEAD")

    def commit_file(self, name: str, text: str) -> str:
        (self.remote / name).write_text(text)
        _git(self.remote, "add", name)
        _git(self.remote, "commit", "-q", "-m", name)
        return _git(self.remote, "rev-parse", "HEAD")

    def elsewhere(self) -> str:
        """A commit that shares the start but not the line of the target."""
        _git(self.remote, "checkout", "-q", "-b", "side", self.old)
        made = self.commit("side")
        _git(self.remote, "checkout", "-q", "master")
        return made

    def head(self) -> str:
        return _git(self.checkout, "rev-parse", "HEAD")

    def to(self, commit: str) -> None:
        _git(self.checkout, "fetch", "-q", "origin")
        _git(self.checkout, "merge", "-q", "--ff-only", commit)


class Clock:
    def __init__(self):
        self.ahead = 0.0

    def __call__(self) -> float:
        import time

        return time.time() + self.ahead


class Farm:
    def __init__(self, data_dir: Path, repo: Repo, sign, pair, real: bool):
        self.data_dir, self.repo, self._sign, self._pair = data_dir, repo, sign, pair
        self.real = real
        self.clock = Clock()
        self.applied: list[str] = []      # every commit the controller was told to install
        self.apply_error: str | None = None
        self.app = self.client = None
        self._ctx = None

    async def _apply(self, commit: str, taosmd_commit: str | None) -> dict:
        """Stands in for the settings update: it merges and asks for a restart."""
        self.applied.append(commit)
        if self.apply_error:
            return {"error": self.apply_error}
        self.repo.to(commit)
        return {"status": "restarting"}

    async def start(self) -> None:
        self.app = create_app(data_dir=self.data_dir)
        updates = getattr(self.app.state, "cluster_updates", None)
        if updates is not None:
            updates.project_dir = self.repo.checkout
            updates.interval = 0.02
            updates.now = self.clock
            updates.apply_controller = self._apply
        self._ctx = self.app.router.lifespan_context(self.app) if self.real else self._small_start()
        await self._ctx.__aenter__()
        self.client = self.as_admin()

    @asynccontextmanager
    async def _small_start(self):
        state = self.app.state
        stores = [state.cluster_pairing, state.notifications, state.agent_registry, state.desktop_settings,
                  state.agent_grants, state.cluster_manager._registry_store]
        updates = getattr(state, "cluster_updates", None)
        if updates is not None:
            stores.append(updates.store)
        for store in stores:
            await store.init()
        from tinyagentos.events import EventBus

        state.event_bus = EventBus()
        state._startup_complete = True
        if updates is not None:
            from tinyagentos.cluster_update.wiring import start_cluster_updates

            await start_cluster_updates(self.app)
        yield
        from tinyagentos.task_utils import cancel_and_wait

        await cancel_and_wait(set(state._background_tasks))
        for store in stores:
            await store.close()

    async def stop(self) -> None:
        if self.client is not None:
            await self.client.aclose()
        if self._ctx is not None:
            await self._ctx.__aexit__(None, None, None)
        self._ctx = self.client = None

    async def restart(self) -> None:
        """What a controller restart is: this process ends, a new one starts."""
        await self.stop()
        await self.start()

    def _session(self, name: str) -> AsyncClient:
        auth = self.app.state.auth
        token = auth.create_session(user_id=auth.find_user(name)["id"], long_lived=True)
        return AsyncClient(transport=ASGITransport(app=self.app), base_url="http://test",
                           cookies={"taos_session": token}, event_hooks=csrf_event_hooks())

    def as_admin(self) -> AsyncClient:
        auth = self.app.state.auth
        if auth.find_user("admin") is None:
            auth.setup_user("admin", "Test Admin", "", "testpass")
        return self._session("admin")

    def as_member(self) -> AsyncClient:
        auth = self.app.state.auth
        if auth.find_user("member") is None:
            code = auth.add_user_invite("member", "admin")
            auth.complete_invite("member", code, "Test Member", "", "memberpass12345")
        return self._session("member")

    def bearer(self, token: str) -> AsyncClient:
        return AsyncClient(transport=ASGITransport(app=self.app), base_url="http://test",
                           headers={"Authorization": f"Bearer {token}"})

    async def worker(self, name: str, *, commit: str | None = "", **more) -> "Worker":
        w = Worker(self, name, self.repo.old if commit == "" else commit, **more)
        await w.join()
        return w

    # -- what the person sees ------------------------------------------------
    async def press(self, **body):
        return await self.client.post("/api/updates/plan", json=body)

    async def plan(self) -> dict:
        got = await self.client.get("/api/updates/plan")
        assert got.status_code == 200, got.text
        return got.json()["plan"]

    async def row(self, name: str) -> dict:
        plan = await self.plan()
        for device in plan["devices"]:
            if device["name"] == name or (name == "controller" and device["kind"] == "controller"):
                return device
        raise AssertionError(f"no row for {name}: {plan}")

    async def until(self, name: str, *states: str) -> dict:
        row = None
        for _ in range(250):
            row = await self.row(name)
            if row["state"] in states:
                return row
            await asyncio.sleep(0.02)
        raise AssertionError(f"{name} never got to {states}: {row}")

    async def until_plan(self, *states: str) -> dict:
        plan = None
        for _ in range(250):
            plan = await self.plan()
            if plan and plan["status"] in states:
                return plan
            await asyncio.sleep(0.02)
        raise AssertionError(f"the plan never got to {states}: {plan}")

    async def quiet(self) -> None:
        """Long enough for the runner to have done anything it was going to do."""
        await asyncio.sleep(0.3)


class Worker:
    """A paired worker as the controller sees it: only what it sends."""

    def __init__(self, farm: Farm, name: str, commit: str | None, *, load: float = 0.1,
                 backends: tuple = ("chat:1",), machine: str | None = None):
        self.farm, self.name, self.commit, self.load = farm, name, commit, load
        self.backends = list(backends)
        self.machine = machine
        self.boot = uuid.uuid4().hex
        self.key: bytes | None = None
        self.request: dict | None = None  # what the worker says about the order it took
        self.orders: list[dict] = []      # every distinct order it was handed

    def _payload(self) -> dict:
        return {"name": self.name, "url": f"http://{self.name}.invalid:9000", "platform": "linux",
                "resources": ["gpu-cuda-0"]}

    async def join(self) -> None:
        got = await self.farm._pair(self.farm.client, self.farm.app, self._payload())
        assert got.status_code == 200, got.text
        self.key = await self.farm.app.state.cluster_pairing.get_signing_key(self.name)
        await self.beat()

    async def _send(self, path: str, payload: dict):
        body = json.dumps(payload).encode()
        headers = self.farm._sign(self.key, self.name, "POST", path, body)
        return await self.farm.client.post(path, content=body,
                                           headers={**headers, "content-type": "application/json"})

    async def beat(self, status: str | None = None) -> dict | None:
        """One heartbeat. Gives back the order the answer carried, if any."""
        state: dict = {"update_available": False}
        if self.commit is not None:
            state |= {"commit": self.commit, "boot": self.boot, "machine": self.machine,
                      "request": self.request}
        got = await self._send("/api/cluster/heartbeat", {
            "name": self.name, "load": self.load, "status": status, "update_state": state,
            "resources": ["gpu-cuda-0"],
            "backends": [{"name": b, "type": "x", "status": "ok"} for b in self.backends],
        })
        if got.status_code == 404:
            got = await self._send("/api/cluster/workers", self._payload())
            assert got.status_code == 200, got.text
            return await self.beat(status)
        assert got.status_code == 200, got.text
        order = got.json().get("update_request")
        if order and order not in self.orders:
            self.orders.append(order)
        return order

    async def order(self) -> dict:
        """Keep sending heartbeats until the controller hands over an order."""
        for _ in range(250):
            order = await self.beat()
            if order:
                return order
            await asyncio.sleep(0.02)
        raise AssertionError(f"{self.name} was never told to update: {await self.farm.plan()}")

    async def take(self, order: dict) -> None:
        self.request = {"id": order["id"], "state": "accepted", "reason": ""}
        await self.beat("draining")

    async def come_back(self, commit: str, outcome: str | None = "success", reason: str = "") -> None:
        """The worker's service started again, on *commit*."""
        self.commit, self.boot = commit, uuid.uuid4().hex
        if outcome and self.request:
            self.request = {**self.request, "state": outcome, "reason": reason}
        got = await self._send("/api/cluster/workers", self._payload())
        assert got.status_code == 200, got.text
        await self.beat()

    async def update_well(self) -> None:
        order = await self.order()
        await self.take(order)
        await self.come_back(order["commit"])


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
