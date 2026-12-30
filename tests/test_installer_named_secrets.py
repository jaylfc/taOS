"""``{secret_key:<name>:<length>}``: several stable keys for one Store app."""
from pathlib import Path

import pytest
import yaml

from tinyagentos.installers.docker_installer import DockerInstaller

CATALOG = Path(__file__).resolve().parents[1] / "app-catalog" / "services"


def _env(tmp_path, env):
    compose, _ = DockerInstaller(tmp_path)._generate_compose("app", {"image": "x:1", "env": env})
    return compose["services"]["app"]["environment"]


def test_named_keys_differ_have_their_length_and_stay_the_same(tmp_path):
    env = {"A": "{secret_key:a:64}", "B": "{secret_key:b:64}", "IV": "{secret_key:iv:32}", "PLAIN": "{secret_key}"}
    first = _env(tmp_path, env)
    assert [len(first[k]) for k in env] == [64, 64, 32, 64]
    assert all(set(v) <= set("0123456789abcdef") for v in first.values())
    assert len({v[:32] for v in first.values()}) == 4
    assert first["PLAIN"] == (tmp_path / "app" / ".secret_key").read_text()
    assert _env(tmp_path, env) == first  # a re-install keeps them


def test_another_app_folder_gets_other_keys(tmp_path):
    env = {"A": "{secret_key:a:64}"}
    assert _env(tmp_path / "one", env) != _env(tmp_path / "two", env)


@pytest.mark.parametrize("length", ["0", "65"])
def test_an_impossible_length_is_refused(tmp_path, length):
    with pytest.raises(ValueError, match="1 to 64"):
        _env(tmp_path, {"A": "{secret_key:a:%s}" % length})


def test_named_key_in_a_config_file_and_a_companion(tmp_path):
    installer = DockerInstaller(tmp_path)
    config = {
        "image": "x:1",
        "config_files": [{"path": "a.yml", "content": "k: {secret_key:a:32}"}],
        "companions": [{"name": "db", "image": "y:1", "env": {"K": "{secret_key:a:32}"}}],
    }
    installer._write_config_files("app", config)
    compose, _ = installer._generate_compose("app", config)
    written = (tmp_path / "app" / "a.yml").read_text().removeprefix("k: ")
    assert len(written) == 32
    assert compose["services"]["db"]["environment"]["K"] == written


def test_librechat_gets_the_keys_it_cannot_start_without(tmp_path):
    install = yaml.safe_load((CATALOG / "librechat" / "manifest.yaml").read_text())["install"]
    env = _env(tmp_path, install["env"])
    assert len(env["CREDS_KEY"]) == 64  # 32 bytes, AES-256
    assert len(env["CREDS_IV"]) == 32  # 16 bytes
    assert env["JWT_SECRET"] != env["JWT_REFRESH_SECRET"]
