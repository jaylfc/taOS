"""The worker's update finds the checkout where install-worker.sh puts it.

The installer clones into the install dir itself. The update looked one folder
below it, and under sudo in root's home, so no worker could update itself.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

import pytest

import tinyagentos.worker.self_update as su

SCRIPTS = Path(__file__).parent.parent / "scripts"
HELPER = SCRIPTS / "taos-deploy-helper.sh"
INSTALLER = SCRIPTS / "install-worker.sh"


def _checkout(where: Path) -> str:
    where.mkdir(parents=True, exist_ok=True)
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
    subprocess.run([*git, "init", "-q"], cwd=where, check=True)
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "a"], cwd=where, check=True)
    return subprocess.run([*git, "rev-parse", "HEAD"], cwd=where, check=True,
                          capture_output=True, text=True).stdout.strip()


def _env(home: Path, **more) -> dict:
    return {"PATH": os.environ["PATH"], "HOME": str(home)} | more


@pytest.mark.parametrize("below", ["", "tinyagentos"], ids=["as installed", "older layout"])
def test_worker_and_helper_agree_on_the_checkout(tmp_path, monkeypatch, below):
    install = tmp_path / "install"
    head = _checkout(install / below)
    (install / "tinyagentos").mkdir(exist_ok=True)   # the package folder inside a checkout
    monkeypatch.setenv("TAOS_INSTALL_DIR", str(install))
    assert su._repo_dir() == install / below

    done = subprocess.run(["bash", str(HELPER), "checkpoint"], capture_output=True, text=True,
                          env=_env(tmp_path, TAOS_INSTALL_DIR=str(install)), stdin=subprocess.DEVNULL)
    assert done.returncode == 0, done.stderr + done.stdout
    assert json.loads((install / "rollback-manifest.json").read_text())["git_sha"] == head


def _tell(tmp_path: Path, install: str) -> tuple[Path, str]:
    source = INSTALLER.read_text()
    function = re.search(r"^tell_helper_worker_dir\(\) \{\n.*?^\}\n", source, re.S | re.M)
    assert function, "the installer does not tell the helper where the worker is"
    copy = tmp_path / "helper"
    copy.write_text(HELPER.read_text())
    script = f'warn() {{ echo "WARN $*"; }}\nINSTALL_DIR="$1"\n{function.group(0)}\ntell_helper_worker_dir "$2"\n'
    done = subprocess.run(["bash", "-c", script, "x", install, str(copy)], capture_output=True, text=True,
                          env=_env(tmp_path), check=True)
    return copy, done.stdout


def test_the_installed_helper_knows_the_worker_without_its_environment(tmp_path):
    """sudo hands over neither TAOS_INSTALL_DIR nor the user's home."""
    install = tmp_path / "install"
    _checkout(install)
    copy, _ = _tell(tmp_path, str(install))
    done = subprocess.run(["bash", str(copy), "checkpoint"], capture_output=True, text=True,
                          env=_env(tmp_path / "root"), stdin=subprocess.DEVNULL)
    assert done.returncode == 0, done.stderr + done.stdout
    assert (install / "rollback-manifest.json").exists()


def test_a_path_that_is_shell_text_is_never_written_into_the_helper(tmp_path):
    copy, said = _tell(tmp_path, '/srv/$(touch pwned)"')
    assert "WARN" in said
    assert copy.read_text() == HELPER.read_text()


def test_root_never_touches_the_checkout_itself(tmp_path):
    """The owner of the folder can write its git config and its venv. A root
    that ran them would be root for every program of that user."""
    install, stubs = tmp_path / "install", tmp_path / "bin"
    _checkout(install)
    stubs.mkdir()
    called = tmp_path / "called"
    (stubs / "id").write_text("#!/bin/sh\necho 0\n")
    # A real git here would be git run by root: it must not be reached.
    (stubs / "git").write_text(f"#!/bin/sh\necho git-as-root >> {called}\nexit 9\n")
    (stubs / "sudo").write_text(
        f'#!/bin/sh\necho "$@" >> {called}\nwhile [ "$1" != "--" ]; do shift; done; shift\n'
        f'PATH={os.environ["PATH"]} exec "$@"\n')
    for stub in stubs.iterdir():
        stub.chmod(0o755)
    owner = subprocess.run(["id", "-un"], capture_output=True, text=True, check=True).stdout.strip()
    for command in (["checkpoint"], ["checkpoint-files"], ["trigger-update", "origin/dev"]):
        called.write_text("")
        done = subprocess.run(["bash", str(HELPER), *command], capture_output=True, text=True,
                              stdin=subprocess.DEVNULL,
                              env=_env(tmp_path, TAOS_INSTALL_DIR=str(install),
                                       PATH=f"{stubs}{os.pathsep}{os.environ['PATH']}"))
        assert done.returncode == 0, done.stderr + done.stdout
        assert "git-as-root" not in called.read_text()
        assert called.read_text().startswith(f"-H -u {owner} -- env TAOS_INSTALL_DIR={install} ")


def test_both_ways_to_install_the_helper_tell_it():
    source = INSTALLER.read_text()
    assert len(re.findall(r"^\s+tell_helper_worker_dir ", source, re.M)) == 2
    units = source.count("Environment=TAOS_WORKER_STATE_DIR=")
    assert units and source.count("Environment=TAOS_INSTALL_DIR=$INSTALL_DIR") == units
