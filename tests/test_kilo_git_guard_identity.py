"""Test that kilo git guard uses provisioned owner identity, not hardcoded maintainer.

RED-FIRST: this test must FAIL on the base commit (hardcoded jaylfc identity).
After the fix, a non-maintainer owner should be able to commit and push.
"""
from __future__ import annotations

import os
import subprocess

import pytest

from tinyagentos.kilo_agent.git_guard import hook_files, install_git_guard


def _git(cwd, *args, env=None, check=True):
    e = {"PATH": os.environ["PATH"], "HOME": str(cwd), "GIT_CONFIG_NOSYSTEM": "1",
         "GIT_CONFIG_GLOBAL": "/dev/null", **(env or {})}
    r = subprocess.run(["git", *args], cwd=cwd, env=e, capture_output=True, text=True)
    if check:
        assert r.returncode == 0, r.stderr
    return r


@pytest.fixture
def repo_with_custom_owner(tmp_path):
    """Create a repo with hooks for a custom owner (not jaylfc)."""
    custom_name = "alice"
    custom_email = "alice@example.com"
    custom_ident = f"{custom_name} <{custom_email}>"

    hooks = tmp_path / "hooks"
    hooks.mkdir()
    for name, text in hook_files(owner_name=custom_name, owner_email=custom_email).items():
        p = hooks / name
        p.write_text(text)
        p.chmod(0o755)

    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    _git(work, "config", "core.hooksPath", str(hooks))
    (work / "f").write_text("x")
    _git(work, "add", "f")

    return work, custom_name, custom_email, custom_ident


def test_custom_owner_can_commit(repo_with_custom_owner):
    """A non-maintainer owner should be able to commit with their identity."""
    work, name, email, ident = repo_with_custom_owner
    env = {
        "GIT_AUTHOR_NAME": name,
        "GIT_AUTHOR_EMAIL": email,
        "GIT_COMMITTER_NAME": name,
        "GIT_COMMITTER_EMAIL": email,
    }
    # This should succeed with the custom owner identity
    r = _git(work, "commit", "-qm", "ok", env=env, check=False)
    assert r.returncode == 0, f"Custom owner commit failed: {r.stderr}"


def test_custom_owner_can_push(repo_with_custom_owner, tmp_path):
    """A non-maintainer owner should be able to push their commits."""
    work, name, email, ident = repo_with_custom_owner
    env = {
        "GIT_AUTHOR_NAME": name,
        "GIT_AUTHOR_EMAIL": email,
        "GIT_COMMITTER_NAME": name,
        "GIT_COMMITTER_EMAIL": email,
    }

    bare = tmp_path / "remote.git"
    _git(tmp_path, "init", "-q", "--bare", str(bare))
    _git(work, "remote", "add", "origin", str(bare))

    _git(work, "commit", "-qm", "ok", env=env)
    r = _git(work, "push", "origin", "main", env=env, check=False)
    assert r.returncode == 0, f"Custom owner push failed: {r.stderr}"


def test_no_hardcoded_maintainer_in_git_guard():
    """Scan tinyagentos/kilo_agent/git_guard.py for hardcoded maintainer name/email literals."""
    import pathlib

    maintainer_name = "jaylfc"
    maintainer_email = "jaylfc25@gmail.com"

    git_guard = pathlib.Path("tinyagentos/kilo_agent/git_guard.py")
    text = git_guard.read_text()

    violations = []
    for i, line in enumerate(text.splitlines(), 1):
        if maintainer_name in line or maintainer_email in line:
            violations.append(f"{git_guard}:{i}: {line.strip()}")

    assert not violations, f"Found hardcoded maintainer identity in git_guard.py:\n" + "\n".join(violations)


def test_hook_files_accept_owner_params():
    """hook_files() should accept owner_name and owner_email parameters."""
    # This tests the API change - hook_files should be callable with custom identity
    hooks = hook_files(owner_name="bob", owner_email="bob@example.com")
    assert "pre-commit" in hooks
    assert "pre-push" in hooks
    assert 'bob <bob@example.com>' in hooks["pre-commit"]
    assert 'bob <bob@example.com>' in hooks["pre-push"]


def test_install_git_guard_accepts_owner_params():
    """install_git_guard should accept owner_name and owner_email parameters."""
    # This tests the API change - we can't easily test the full async function
    # without a container, but we can verify the signature accepts the params
    import inspect
    sig = inspect.signature(install_git_guard)
    params = list(sig.parameters.keys())
    assert "owner_name" in params, f"install_git_guard missing owner_name param: {params}"
    assert "owner_email" in params, f"install_git_guard missing owner_email param: {params}"
