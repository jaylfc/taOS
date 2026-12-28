"""GET /api/gpu/subjects: where an app lives, and model folders that cannot all be read.

- An app with no recorded runtime location has an unknown host (never guessed as this
  controller); a recorded local one is this controller; a remote one is unknown.
- One unreadable model folder is reported in ``unknown["model"]`` without hiding the
  models of the folders that could be read.
"""
from __future__ import annotations

import pytest

from test_gpu_subjects import MEMBER, _app, _by, _client, _Installed

CONTROLLER = {"kind": "controller", "name": None, "host_id": None}


@pytest.fixture(autouse=True)
def _queue_on(monkeypatch):
    monkeypatch.setenv("TAOS_GPU_QUEUE", "on")


class _Located(_Installed):
    def __init__(self, apps, locations):
        super().__init__(apps)
        self._loc = locations

    async def get_runtime_location(self, app_id):
        return self._loc.get(app_id)


@pytest.mark.asyncio
async def test_an_app_host_is_this_controller_only_when_its_recorded_runtime_is_local(tmp_path):
    app = await _app(tmp_path)
    app.state.installed_apps = _Located(["studio", "render"], {
        "studio": {"runtime_host": "127.0.0.1"},  # "render": no app_runtime row at all
    })
    async with _client(app) as c:
        subjects = (await c.get("/api/gpu/subjects?kind=app", headers=MEMBER)).json()["subjects"]
    assert _by(subjects, "app", "studio")["host"] == CONTROLLER
    assert _by(subjects, "app", "render")["host"] is None  # unrecorded: unknown, not this controller


@pytest.mark.asyncio
async def test_an_app_on_a_remote_runtime_has_an_unknown_host(tmp_path):
    app = await _app(tmp_path)
    app.state.installed_apps = _Located(["studio"], {"studio": {"runtime_host": "10.9.9.9"}})
    async with _client(app) as c:
        subjects = (await c.get("/api/gpu/subjects?kind=app", headers=MEMBER)).json()["subjects"]
    assert _by(subjects, "app", "studio")["host"] is None


@pytest.mark.asyncio
async def test_one_unreadable_model_folder_keeps_the_models_of_the_readable_one(tmp_path, monkeypatch):
    import tinyagentos.routes.models as models_routes

    app = await _app(tmp_path)
    readable = tmp_path / "models"
    (readable / "image").mkdir(parents=True)
    (readable / "image" / "kept.safetensors").write_bytes(b"x")
    real = models_routes.get_downloaded_models

    def scan(root):
        if root == app.state.models_root:
            raise PermissionError(f"cannot read {root}")
        return real(root)
    monkeypatch.setattr(models_routes, "get_downloaded_models", scan)
    async with _client(app) as c:
        body = (await c.get("/api/gpu/subjects?kind=model", headers=MEMBER)).json()
    assert _by(body["subjects"], "model", "kept.safetensors")["host"] == CONTROLLER
    assert body["unknown"]["model"]
