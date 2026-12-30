"""An app is reported as moved only when it is, and the owner hears when not."""
from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest
import pytest_asyncio
import yaml

from tinyagentos.installers import exposure_migration
from tinyagentos.installers.port_exposure import apply_network_exposure
from tinyagentos.notifications import NotificationStore


def _install(apps_dir, port="36130:8080"):
    app_dir = apps_dir / "searxng"
    app_dir.mkdir(parents=True)
    (app_dir / "docker-compose.yaml").write_text(yaml.dump({"services": {
        "searxng": {"image": "searxng", "ports": [port]}, "db": {"image": "postgres"}}}))


class _Docker:
    """The docker CLI: the app in *state*, a companion that always runs."""

    def __init__(self, state, url="0.0.0.0", up_moves=True, up=0):
        self.state, self.url, self.up_moves, self.up_code, self.ups = state, url, up_moves, up, 0

    async def __call__(self, cmd, cwd=None, **_):
        if "ps" in cmd:
            pubs = [{"URL": self.url, "TargetPort": 8080, "PublishedPort": 36130}]
            rows = [{"Service": "searxng", "State": self.state,
                     "Publishers": [] if self.state in ("restarting", "exited") else pubs}]
            if self.state != "exited":
                rows.append({"Service": "db", "State": "running",
                             "Publishers": [{"URL": "", "TargetPort": 5432, "PublishedPort": 0}]})
            return 0, "\n".join(json.dumps(r) for r in rows)
        self.ups += 1
        if self.up_code == 0:
            self.state = "running"
            if self.up_moves:
                self.url = "127.0.0.1"
        return self.up_code, "docker says no" if self.up_code else ""


def _docker(cli):
    return patch("tinyagentos.installers.port_exposure.run_cmd", new=cli)


@pytest.mark.asyncio
@pytest.mark.parametrize("rewritten", [False, True])
async def test_a_paused_public_app_is_not_reported_as_moved(tmp_path, rewritten):
    _install(tmp_path, "127.0.0.1:36130:8080" if rewritten else "36130:8080")
    cli = _Docker("paused")
    with _docker(cli):
        res = await apply_network_exposure(tmp_path, "searxng")
    assert res["success"] is False and not res.get("pending")
    assert "paused" in res["error"]
    assert cli.ups == 0, "a paused app must not be started"


@pytest.mark.asyncio
async def test_a_restarting_app_is_recreated_even_when_the_file_is_already_new(tmp_path):
    # An earlier attempt rewrote the file and then failed; between two
    # restarts the container shows no address at all.
    _install(tmp_path, "127.0.0.1:36130:8080")
    cli = _Docker("restarting")
    with _docker(cli):
        res = await apply_network_exposure(tmp_path, "searxng")
    assert cli.ups == 1 and cli.url == "127.0.0.1"
    assert res["success"] is True


@pytest.mark.asyncio
async def test_a_recreate_that_leaves_the_port_public_is_a_failure(tmp_path):
    _install(tmp_path)
    with _docker(_Docker("running", up_moves=False)):
        res = await apply_network_exposure(tmp_path, "searxng")
    assert res["success"] is False


@pytest_asyncio.fixture
async def state(tmp_path):
    store = NotificationStore(tmp_path / "n.db")
    await store.init()

    class _Apps:
        async def list_installed(self):
            return [{"app_id": "gitea"}]

        async def get_runtime_location(self, app_id):
            return {"backend": "lxc", "runtime_host": "127.0.0.1", "runtime_port": 31500}

    yield SimpleNamespace(
        apps_dir=tmp_path / "apps", installed_apps=_Apps(), notifications=store,
        auth=SimpleNamespace(get_primary_user=lambda: {"id": "owner"}))
    await store.close()


class _Incus:
    def __init__(self, down):
        self.down, self.listen = down, "tcp:0.0.0.0:31500"

    async def __call__(self, cmd, timeout=120):
        if self.down:
            self.down -= 1
            return 1, "cannot connect to incus"
        if cmd[1] == "list":
            return 0, json.dumps([{"name": "taos-svc-gitea", "config": {}, "devices": {
                "http": {"type": "proxy", "listen": self.listen}}}])
        self.listen = next(c for c in cmd if c.startswith("listen="))[7:]
        return 0, ""


async def _run(state, docker, incus, retries=2):
    with _docker(docker), \
            patch("tinyagentos.installers.lxc_exposure.containers._run", new=incus), \
            patch("tinyagentos.installers.lxc_exposure.shutil.which", return_value="/x"), \
            patch("tinyagentos.installers.exposure_migration.shutil.which", return_value="/x"), \
            patch("tinyagentos.installers.exposure_migration.DOCKER_RETRY_DELAYS", (0,) * retries):
        return await exposure_migration.run_port_exposure_migration(state)


@pytest.mark.asyncio
async def test_lxc_apps_are_retried_when_incus_was_down(state):
    incus = _Incus(down=2)
    report = await _run(state, _Docker("running"), incus)
    assert incus.listen == "tcp:127.0.0.1:31500"
    assert all(r["success"] for r in report["lxc"])
    assert await state.notifications.list(user_id="owner") == []


@pytest.mark.asyncio
async def test_lxc_apps_are_retried_when_the_app_list_could_not_be_read(state):
    incus, real, calls = _Incus(down=0), state.installed_apps.list_installed, []

    async def _once_broken():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("database is locked")
        return await real()

    state.installed_apps.list_installed = _once_broken
    await _run(state, _Docker("running"), incus)
    assert incus.listen == "tcp:127.0.0.1:31500"


@pytest.mark.asyncio
async def test_the_owner_is_told_what_stayed_open_and_the_notice_goes_away(state):
    _install(state.apps_dir)
    docker, incus = _Docker("running", up=1), _Incus(down=99)
    await _run(state, docker, incus)
    await _run(state, docker, incus)  # a second start must not pile up notices
    notes = await state.notifications.list(user_id="owner")
    assert len(notes) == 1 and notes[0]["user_id"] == "owner"
    assert notes[0]["level"] == "warning"
    assert "searxng" in notes[0]["message"] and "LXC" in notes[0]["message"]

    docker.up_code, incus.down = 0, 0
    await _run(state, docker, incus)
    assert await state.notifications.list(user_id="owner") == []


@pytest.mark.asyncio
async def test_a_stopped_app_is_no_reason_for_a_notice(state):
    _install(state.apps_dir)
    await _run(state, _Docker("exited"), _Incus(down=0))
    assert await state.notifications.list(user_id="owner") == []
