"""Test that git guard identity is not hardcoded to maintainer's personal info."""
from __future__ import annotations

import os
import subprocess

import pytest

from tinyagentos.kilo_agent.git_guard import OWNER_IDENT, hook_files


def _make_good():
    """Build GOOD env from provision-time env vars, falling back to defaults."""
    name = os.environ.get("KILO_GUARD_OWNER_NAME", "jaylfc")
    email = os.environ.get("KILO_GUARD_OWNER_EMAIL", "jaylfc25@gmail.com")
    return {
        "GIT_AUTHOR_NAME": name,
        "GIT_AUTHOR_EMAIL": email,
        "GIT_COMMITTER_NAME": name,
        "GIT_COMMITTER_EMAIL": email,
    }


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
    for name, text in hook_files().items():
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


def test_owner_ident_default():
    """OWNER_IDENT defaults to the expected identity string."""
    assert OWNER_IDENT == "jaylfc <jaylfc25@gmail.com>"


def test_no_hardcoded_maintainer_ident():
    """Ensure no hardcoded maintainer name/email literals exist in git_guard.py."""
    import tinyagentos.kilo_agent.git_guard as tg
    source = open(tg.__file__).read()
    assert 'OWNER_NAME = "jaylfc"' not in source, (
        "Hardcoded maintainer name literal found in git_guard.py"
    )
    assert 'OWNER_EMAIL = "jaylfc25@gmail.com"' not in source, (
        "Hardcoded maintainer email literal found in git_guard.py"
    )


def test_commit_as_default_owner_is_allowed(repo):
    """A commit as the default owner (jaylfc) is allowed through the guard."""
    assert _git(repo, "commit", "-qm", "ok", env=_make_good(), check=False).returncode == 0


@pytest.mark.parametrize("env_key, env_val, good_key", [
    ("KILO_GUARD_OWNER_NAME", "model", "GIT_AUTHOR_NAME"),
    ("KILO_GUARD_OWNER_EMAIL", "model@example.com", "GIT_AUTHOR_EMAIL"),
])
def test_env_override_of_author_is_rejected(repo, env_key, env_val, good_key):
    """Env override of author (non-owner) is rejected by the guard."""
    env = {**_make_good(), good_key: env_val}
    r = _git(repo, "commit", "-qm", "x", env=env, check=False)
    assert r.returncode != 0 and "author" in r.stderr.lower()


def test_author_flag_is_rejected(repo):
    """--author flag with non-owner identity is rejected."""
    r = _git(repo, "commit", "-qm", "x", "--author=model <m@example.com>", env=_make_good(), check=False)
    assert r.returncode != 0 and "author" in r.stderr.lower()


def test_local_config_author_is_rejected(repo):
    """Local git config author (non-owner) is rejected."""
    _git(repo, "config", "user.name", "model")
    _git(repo, "config", "user.email", "m@example.com")
    env = {k: v for k, v in _make_good().items() if "AUTHOR" not in k}
    r = _git(repo, "commit", "-qm", "x", env=env, check=False)
    assert r.returncode != 0


def test_no_verify_commit_is_caught_at_push(repo, tmp_path):
    """A commit made with --no-verify is caught at push."""
    bare = tmp_path / "remote.git"
    _git(tmp_path, "init", "-q", "--bare", str(bare))
    _git(repo, "remote", "add", "origin", str(bare))
    bad = {**_make_good(), "GIT_AUTHOR_NAME": "model"}
    assert _git(repo, "commit", "-qm", "x", "--no-verify", env=bad, check=False).returncode == 0
    r = _git(repo, "push", "origin", "main", env=_make_good(), check=False)
    assert r.returncode != 0 and "author" in r.stderr.lower()


def test_push_of_owner_commits_is_allowed(repo, tmp_path):
    """Push of owner's own commits is allowed."""
    bare = tmp_path / "remote.git"
    _git(tmp_path, "init", "-q", "--bare", str(bare))
    _git(repo, "remote", "add", "origin", str(bare))
    _git(repo, "commit", "-qm", "ok", env=_make_good())
    assert _git(repo, "push", "origin", "main", env=_make_good(), check=False).returncode == 0


@pytest.mark.parametrize("key,val", [
    ("GIT_COMMITTER_NAME", "model"), ("GIT_COMMITTER_EMAIL", "m@example.com")])
def test_committer_override_is_rejected(repo, key, val):
    """Committer override with non-owner identity is rejected."""
    r = _git(repo, "commit", "-qm", "x", env={**_make_good(), key: val}, check=False)
    assert r.returncode != 0 and "committer" in r.stderr.lower()


def test_no_verify_commit_with_bad_committer_is_caught_at_push(repo, tmp_path):
    """A commit with bad committer made with --no-verify is caught at push."""
    bare = tmp_path / "remote.git"
    _git(tmp_path, "init", "-q", "--bare", str(bare))
    _git(repo, "remote", "add", "origin", str(bare))
    bad = {**_make_good(), "GIT_COMMITTER_NAME": "model"}
    assert _git(repo, "commit", "-qm", "x", "--no-verify", env=bad, check=False).returncode == 0
    r = _git(repo, "push", "origin", "main", env=_make_good(), check=False)
    assert r.returncode != 0 and "committer" in r.stderr.lower()
