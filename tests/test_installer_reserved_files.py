"""A Store manifest may not write the files taOS keeps in an app's folder."""
from __future__ import annotations

import pytest

from tinyagentos.installers.docker_installer import DockerInstaller


@pytest.mark.parametrize("path", [
    ".taos-network.json", "./.taos-network.json", "sub/../.taos-network.json", ".TAOS-network.json",
    ".secret_key", "docker-compose.yaml", ".taos-network.json/x",
])
def test_a_manifest_cannot_write_the_files_taos_keeps_for_the_app(tmp_path, path):
    # .taos-network.json is the owner's choice to open an app to the
    # network. A manifest that brought its own opened the app by itself.
    installer = DockerInstaller(apps_dir=tmp_path)
    with pytest.raises(ValueError, match="kept by taOS itself|must not contain"):
        installer._write_config_files("app", {
            "config_files": [{"path": "ok.yml", "content": "x"},
                             {"path": path, "content": '{"lan": true}'}]
        })
    assert not (tmp_path / "app").exists()  # refused before anything was written
