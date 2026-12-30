"""The controller installs the plan's exact commit through the settings update.

Real git in a temporary checkout: the settings module is told that it lives
there, so nothing here can touch the checkout the tests run from.
"""
from __future__ import annotations

import subprocess
from unittest.mock import AsyncMock, MagicMock

import pytest

from tinyagentos.cluster_update import apply

pytestmark = pytest.mark.asyncio


@pytest.fixture
def settings_in(repo, monkeypatch):
    import tinyagentos.routes.settings as settings
    import tinyagentos.routes.system as system

    monkeypatch.setattr(settings, "__file__", str(repo.checkout / "tinyagentos" / "routes" / "settings.py"))
    monkeypatch.setattr(settings, "resolve_tracked_branch", AsyncMock(return_value="master"))
    monkeypatch.setattr(settings, "_pip_rebuild_restart", AsyncMock(return_value=(0, "", "")))
    monkeypatch.setattr(settings, "_run_maintenance_after_update", AsyncMock(return_value={}))
    monkeypatch.setattr(settings, "_refresh_stop_artifacts_for_update", AsyncMock(
        return_value=MagicMock(problems=[], as_dict=lambda: {}, note=lambda: "")))
    monkeypatch.setattr("tinyagentos.update_preflight.check_preflight", lambda *_a, **_k: [])
    monkeypatch.setattr("tinyagentos.gpg_verify.resolve_gpg_prefs",
                        AsyncMock(return_value=MagicMock(enabled=False)))
    monkeypatch.setattr(system, "mark_restarting_for_update", lambda _state: None)
    restart = AsyncMock()
    monkeypatch.setattr(system, "_do_restart", restart)
    return restart


def _app(**config):
    app = MagicMock()
    app.state.config.taosmd_dir = config.get("taosmd_dir", "")
    app.state.config.taosmd_restart_cmd = config.get("taosmd_restart_cmd", "")
    app.state.config.memory_url = "http://127.0.0.1:30999"
    class _FakeResp:
        status_code = 200
        headers = {"content-type": "application/json"}
        def json(self):
            return {"status": "ok", "capabilities": sorted(__import__("tinyagentos.routes.settings", fromlist=["REQUIRED_TAOSMD_CAPABILITIES"]).REQUIRED_TAOSMD_CAPABILITIES), "commit": None}

    class _FakeClient:
        async def get(self, url, **kw):
            return _FakeResp()

    app.state.http_client = _FakeClient()
    return app


async def test_the_commit_of_the_plan_and_not_the_newest(repo, settings_in):
    newest = repo.commit("released after the plan was made")
    result = await apply.controller(_app(), repo.target, None)
    assert result.get("status") == "restarting", result
    assert repo.head() == repo.target != newest
    settings_in.assert_called_once()


async def test_the_button_in_settings_still_takes_the_newest(repo, settings_in):
    from types import SimpleNamespace

    from tinyagentos.routes.settings import run_update

    newest = repo.commit("newest")
    result = await run_update(SimpleNamespace(app=_app()))
    assert result.get("status") == "restarting", result
    assert repo.head() == newest


async def test_a_commit_from_another_line_is_an_error_and_no_restart(repo, settings_in):
    before = repo.head()
    side = repo.elsewhere()
    subprocess.run(["git", "fetch", "-q", "origin", "side"], cwd=repo.checkout, check=True)
    result = await apply.controller(_app(), side, None)
    assert "error" in result and "status" not in result
    assert repo.head() == before
    settings_in.assert_not_called()


async def test_taosmd_gets_its_exact_commit_too(repo_at, tmp_path, monkeypatch):
    from types import SimpleNamespace

    import tinyagentos.routes.settings as settings

    memory = repo_at(tmp_path / "memory")
    app = _app(taosmd_dir=str(memory.checkout), taosmd_restart_cmd="true")
    wanted = await apply.memory_target(app.state.config)
    assert wanted == memory.target
    memory.commit("newer taOSmd")
    monkeypatch.setattr("tinyagentos.memory_update._announce_restart", AsyncMock(return_value=True))
    real = settings._run_capture

    async def only_git(argv, **kw):
        return await real(argv, **kw) if argv[0] == "git" else (0, "")

    monkeypatch.setattr("tinyagentos.memory_update._run_capture", only_git)
    report = await settings._update_local_taosmd(SimpleNamespace(app=app), wanted)
    assert "error" not in report, report
    assert memory.head() == wanted
    assert not await apply.memory_is_behind(app.state.config, wanted)


@pytest.mark.parametrize("wrong", [True, False])
async def test_a_current_controller_says_that_the_memory_service_is_left_out(farm_factory, tmp_path, wrong):
    """Folder set, restart command forgotten: the plan goes on, and the owner is told why taOSmd stays behind."""
    (tmp_path / "memory" / ".git").mkdir(parents=True)
    async with farm_factory(current=True) as farm:
        config = farm.app.state.config
        config.memory_url = "http://127.0.0.1:30999" if wrong else "http://192.0.2.1:7900"
        config.taosmd_dir, config.taosmd_restart_cmd = str(tmp_path / "memory"), ""
        await farm.worker("one", commit=None)
        assert (await farm.press()).status_code in (200, 202)
        await farm.until("controller", "done")
        rows = (await farm.client.get("/api/notifications")).json()
        rows = rows if isinstance(rows, list) else rows.get("notifications", rows.get("items", []))
        told = [r["message"] for r in rows if r["source"] == "system.memory-update"]
        assert len(told) == wrong, told
        assert not wrong or "taosmd_restart_cmd" in told[0]
