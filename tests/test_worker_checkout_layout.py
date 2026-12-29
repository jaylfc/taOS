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


def _as_root(tmp_path: Path, worker_dir: Path, command: list[str], stat: str) -> str:
    """Run the helper believing that it is root. *stat* is the body of a stat
    stub: who owns the folder is played, so the test is the same for any user."""
    stubs, called = tmp_path / "bin", tmp_path / "called"
    stubs.mkdir(exist_ok=True)
    called.write_text("")
    bodies = {
        "id": "echo 0",
        # A real git here would be git run by root: it must not be reached.
        "git": f"echo git-as-root >> {called}; exit 9",
        "stat": stat,
        "sudo": f'echo "$@" >> {called}\nwhile [ "$1" != "--" ]; do shift; done; shift\n'
                f'PATH={os.environ["PATH"]} exec "$@"',
    }
    for name, body in bodies.items():
        (stubs / name).write_text(f"#!/bin/sh\n{body}\n")
        (stubs / name).chmod(0o755)
    subprocess.run(["bash", str(HELPER), *command], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                   env=_env(tmp_path, TAOS_INSTALL_DIR=str(worker_dir),
                            PATH=f"{stubs}{os.pathsep}{os.environ['PATH']}"))
    return called.read_text()


@pytest.mark.parametrize("command", [["checkpoint"], ["checkpoint-files"], ["trigger-update", "origin/dev"]])
def test_root_never_touches_the_checkout_itself(tmp_path, command):
    """The owner of the folder can write its git config and its venv. A root
    that ran them would be root for every program of that user."""
    install = tmp_path / "install"
    _checkout(install)
    called = _as_root(tmp_path, install, command, "echo worker-user")
    assert "git-as-root" not in called
    assert called.startswith(f"-H -u worker-user -- env TAOS_INSTALL_DIR={install} ")


def test_the_owner_of_a_linked_folder_is_the_owner_of_what_it_points_to(tmp_path):
    install, link = tmp_path / "install", tmp_path / "link"
    _checkout(install)
    link.symlink_to(install)
    # A link made by root to a folder of the worker's user: only -L sees the user.
    called = _as_root(tmp_path, link, ["checkpoint"], 'case " $* " in *" -L "*) echo worker-user;; *) echo root;; esac')
    assert "git-as-root" not in called
    assert called.startswith("-H -u worker-user -- ")


def test_both_ways_to_install_the_helper_tell_it():
    source = INSTALLER.read_text()
    assert len(re.findall(r"^\s+tell_helper_worker_dir ", source, re.M)) == 2
    units = source.count("Environment=TAOS_WORKER_STATE_DIR=")
    assert units and source.count("Environment=TAOS_INSTALL_DIR=$INSTALL_DIR") == units
