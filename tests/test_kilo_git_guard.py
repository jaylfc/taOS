"""The model cannot set its own git author (card tsk-phh4no)."""
from __future__ import annotations

import os
import subprocess

import pytest

from tinyagentos.kilo_agent.git_guard import hook_files

# Test constants for the maintainer identity (used to verify backward compatibility)
OWNER_NAME = "jaylfc"
OWNER_EMAIL = "jaylfc25@gmail.com"
OWNER_IDENT = f"{OWNER_NAME} <{OWNER_EMAIL}>"

GOOD = {"GIT_AUTHOR_NAME": OWNER_NAME, "GIT_AUTHOR_EMAIL": OWNER_EMAIL,
        "GIT_COMMITTER_NAME": OWNER_NAME, "GIT_COMMITTER_EMAIL": OWNER_EMAIL}


def _git(cwd, *args, env=None, check=True):
    e = {"PATH": os.environ["PATH"], "HOME": str(cwd), "GIT_CONFIG_NOSYSTEM": "1",
         "GIT_CONFIG_GLOBAL": "/dev/null", **(env or {})}
    r = subprocess.run(["git", *args], cwd=cwd, env=e, capture_output=True, text=True)
    if check:
        assert r.returncode == 0, r.stderr
    return r


@pytest.fixture
def repo(tmp_path):
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    for name, text in hook_files(OWNER_NAME, OWNER_EMAIL).items():
        p = hooks / name
        p.write_text(text)
        p.chmod(0o755)
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    _git(work, "config", "core.hooksPath", str(hooks))
    (work / "f").write_text("x")
    _git(work, "add", "f")
    return work


def test_owner_ident_is_jaylfc():
    assert OWNER_IDENT == "jaylfc <jaylfc25@gmail.com>"


def test_commit_as_jaylfc_is_allowed(repo):
    assert _git(repo, "commit", "-qm", "ok", env=GOOD, check=False).returncode == 0


@pytest.mark.parametrize("env", [
    {**GOOD, "GIT_AUTHOR_NAME": "model"},
    {**GOOD, "GIT_AUTHOR_EMAIL": "model@example.com"},
])
def test_env_override_of_author_is_rejected(repo, env):
    r = _git(repo, "commit", "-qm", "x", env=env, check=False)
    assert r.returncode != 0 and "author" in r.stderr.lower()


def test_author_flag_is_rejected(repo):
    r = _git(repo, "commit", "-qm", "x", "--author=model <m@example.com>", env=GOOD, check=False)
    assert r.returncode != 0 and "author" in r.stderr.lower()


def test_local_config_author_is_rejected(repo):
    _git(repo, "config", "user.name", "model")
    _git(repo, "config", "user.email", "m@example.com")
    env = {k: v for k, v in GOOD.items() if "AUTHOR" not in k}
    r = _git(repo, "commit", "-qm", "x", env=env, check=False)
    assert r.returncode != 0


def test_no_verify_commit_is_caught_at_push(repo, tmp_path):
    bare = tmp_path / "remote.git"
    _git(tmp_path, "init", "-q", "--bare", str(bare))
    _git(repo, "remote", "add", "origin", str(bare))
    bad = {**GOOD, "GIT_AUTHOR_NAME": "model"}
    assert _git(repo, "commit", "-qm", "x", "--no-verify", env=bad, check=False).returncode == 0
    r = _git(repo, "push", "origin", "main", env=GOOD, check=False)
    assert r.returncode != 0 and "author" in r.stderr.lower()


def test_push_of_owner_commits_is_allowed(repo, tmp_path):
    bare = tmp_path / "remote.git"
    _git(tmp_path, "init", "-q", "--bare", str(bare))
    _git(repo, "remote", "add", "origin", str(bare))
    _git(repo, "commit", "-qm", "ok", env=GOOD)
    assert _git(repo, "push", "origin", "main", env=GOOD, check=False).returncode == 0


@pytest.mark.parametrize("key,val", [
    ("GIT_COMMITTER_NAME", "model"), ("GIT_COMMITTER_EMAIL", "m@example.com")])
def test_committer_override_is_rejected(repo, key, val):
    r = _git(repo, "commit", "-qm", "x", env={**GOOD, key: val}, check=False)
    assert r.returncode != 0 and "committer" in r.stderr.lower()


def test_no_verify_commit_with_bad_committer_is_caught_at_push(repo, tmp_path):
    bare = tmp_path / "remote.git"
    _git(tmp_path, "init", "-q", "--bare", str(bare))
    _git(repo, "remote", "add", "origin", str(bare))
    bad = {**GOOD, "GIT_COMMITTER_NAME": "model"}
    assert _git(repo, "commit", "-qm", "x", "--no-verify", env=bad, check=False).returncode == 0
    r = _git(repo, "push", "origin", "main", env=GOOD, check=False)
    assert r.returncode != 0 and "committer" in r.stderr.lower()
