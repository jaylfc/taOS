"""GPU grant -> docker device requests (compose + docker run). No real GPU."""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
import yaml

from tinyagentos.containers.docker import DockerBackend
from tinyagentos.containers.gpu_request import (
    GpuRequestError,
    compose_gpu_reservation,
    docker_gpus_arg,
    resolve_gpu_device,
)
from tinyagentos.installers.docker_installer import DockerInstaller

UUID = "GPU-3f2a9c1e-0b7d-4c55-9a10-aa11bb22cc33"


class TestHelpers:
    def test_index_and_uuid_are_accepted(self):
        assert resolve_gpu_device("0") == "0"
        assert resolve_gpu_device(1) == "1"
        assert resolve_gpu_device(UUID) == UUID

    def test_any_is_the_default(self):
        assert resolve_gpu_device(None) == "any"
        assert resolve_gpu_device("") == "any"
        assert resolve_gpu_device("ANY") == "any"

    @pytest.mark.parametrize("bad", ["0,1", "all", "0;rm", "device=0", "-1", "GPU-"])
    def test_injection_shaped_values_rejected(self, bad):
        with pytest.raises(GpuRequestError):
            resolve_gpu_device(bad)

    def test_specific_device_reservation_names_exactly_it(self):
        r = compose_gpu_reservation("0")
        dev = r["deploy"]["resources"]["reservations"]["devices"][0]
        assert dev == {"driver": "nvidia", "device_ids": ["0"], "capabilities": ["gpu"]}
        assert "count" not in dev

    def test_any_reservation_asks_for_one_card(self):
        dev = compose_gpu_reservation("any")["deploy"]["resources"]["reservations"]["devices"][0]
        assert dev["count"] == 1 and "device_ids" not in dev

    def test_gpus_arg(self):
        assert docker_gpus_arg("0") == '"device=0"'
        assert docker_gpus_arg(UUID) == f'"device={UUID}"'
        assert docker_gpus_arg("any") == "1"


class TestComposeGeneration:
    def _compose(self, tmp_path, cfg):
        inst = DockerInstaller(apps_dir=tmp_path)
        compose, _ = inst._generate_compose("comfyui", {"image": "img:1", "ports": [8188], **cfg})
        return compose["services"]["comfyui"]

    def test_no_grant_means_no_gpu(self, tmp_path):
        svc = self._compose(tmp_path, {})
        assert "deploy" not in svc
        assert "gpu" not in yaml.dump(svc).lower()

    def test_granted_device_is_exactly_that_device(self, tmp_path):
        svc = self._compose(tmp_path, {"gpu": {"device": "0"}})
        dev = svc["deploy"]["resources"]["reservations"]["devices"]
        assert [d["device_ids"] for d in dev] == [["0"]]

    def test_grant_defaults_to_any(self, tmp_path):
        svc = self._compose(tmp_path, {"gpu": {}})
        dev = svc["deploy"]["resources"]["reservations"]["devices"][0]
        assert dev["count"] == 1

    def test_env_setting_overrides_manifest_card(self, tmp_path, monkeypatch):
        monkeypatch.setenv("TAOS_GPU_DEVICE_COMFYUI", "1")
        svc = self._compose(tmp_path, {"gpu": {"device": "any"}})
        dev = svc["deploy"]["resources"]["reservations"]["devices"][0]
        assert dev["device_ids"] == ["1"]


class TestDockerRun:
    async def _args(self, devices):
        b = DockerBackend()
        with patch.object(b, "_run", new_callable=AsyncMock) as m:
            m.return_value = (0, "id")
            await b.create_container("c", "img", devices=devices)
            return m.call_args[0][0]

    @pytest.mark.asyncio
    async def test_no_devices_no_gpus_flag(self):
        assert "--gpus" not in await self._args(None)

    @pytest.mark.asyncio
    async def test_granted_device_emits_exactly_it(self):
        args = await self._args([{"type": "gpu", "device": "0"}])
        i = args.index("--gpus")
        assert args[i + 1] == '"device=0"'
        assert args.count("--gpus") == 1
        assert args.index("img") > i  # flag precedes the image

    @pytest.mark.asyncio
    async def test_non_gpu_devices_ignored(self):
        assert "--gpus" not in await self._args([{"type": "disk"}])


def test_catalog_comfyui_image_is_a_pinned_tag_that_exists_upstream():
    """0.3.0 returned 404 on ghcr, so every install failed at pull."""
    from pathlib import Path
    m = yaml.safe_load((Path(__file__).parents[1] / "app-catalog/services/comfyui/manifest.yaml").read_text())
    assert m["install"]["image"] == "ghcr.io/ai-dock/comfyui:v2-cuda-12.1.1-base-22.04-v0.2.7"
