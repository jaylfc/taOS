"""tsk-oqv3ue: after a branch switch the update check and the background
probe must still see the tracked branch's remote tip.

On a single-branch clone ``git fetch origin -- <branch>`` writes no
refs/remotes/origin/<branch> (only FETCH_HEAD), so every reader of
origin/<branch> goes stale the moment the clone's refspec is narrow. The
fetch helper must use an explicit refspec so the remote-tracking ref moves,
the not-found match must be narrow, the person-facing message must carry no
git commands, and the documented "local" failure kind must be set where the
switch is refused because of local changes.
"""
import asyncio
import subprocess
from types import SimpleNamespace

import pytest

from tinyagentos.update_runner import switch_to_branch


def _g(cwd, *a):
    subprocess.run(["git", *a], cwd=cwd, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _sha(cwd, ref="HEAD"):
    return subprocess.run(["git", "rev-parse", ref], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


def _single_branch_clone(tmp_path):
    """origin has master + dev; the clone tracks ONLY master (narrow refspec).

    This is the shape where a bare ``git fetch origin -- dev`` leaves
    refs/remotes/origin/dev stale (or absent), so the update check and the
    probe never see new commits after the branch switch.
    """
    origin = tmp_path / "origin.git"
    seed = tmp_path / "seed"; seed.mkdir()
    _g(seed, "init", "-q"); _g(seed, "config", "user.email", "t@t"); _g(seed, "config", "user.name", "t")
    _g(seed, "checkout", "-q", "-b", "master"); (seed / "f").write_text("m1"); _g(seed, "add", "."); _g(seed, "commit", "-qm", "m1")
    _g(seed, "checkout", "-q", "-b", "dev"); (seed / "d").write_text("d1"); _g(seed, "add", "."); _g(seed, "commit", "-qm", "d1")
    _g(seed, "checkout", "-q", "master")
    subprocess.run(["git", "clone", "-q", "--bare", str(seed), str(origin)], check=True)
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", "--single-branch", "--branch", "master", str(origin), str(clone)], check=True)
    _g(clone, "config", "user.email", "t@t"); _g(clone, "config", "user.name", "t")
    return seed, origin, clone


def test_update_check_and_probe_see_new_commits_after_switch(tmp_path, monkeypatch):
    """One-branch clone: switch to dev, a new commit lands on the remote's
    dev, then the update check says has_updates and the probe returns the new
    commit (tsk-oqv3ue)."""
    seed, origin, clone = _single_branch_clone(tmp_path)

    # 1. Switch the install to dev (what Settings > Updates does).
    res = asyncio.run(switch_to_branch("dev", clone))
    assert res.ok is True, f"switch failed: {res.message}"

    # 2. A new commit lands on the remote's dev.
    _g(seed, "checkout", "-q", "dev")
    (seed / "d2").write_text("d2")
    _g(seed, "add", "."); _g(seed, "commit", "-qm", "d2")
    new_tip = _sha(seed, "dev")
    subprocess.run(["git", "push", str(origin), "dev:dev"], cwd=seed, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # 3. The update check must offer it: point check_for_updates at the clone.
    import tinyagentos.routes.settings as s

    fake_pkg = clone / "pkg" / "routes"
    fake_pkg.mkdir(parents=True)
    monkeypatch.setattr(s, "__file__", str(fake_pkg / "settings.py"))

    async def fake_resolve(store, project_dir):
        return "dev"

    monkeypatch.setattr(s, "resolve_tracked_branch", fake_resolve)
    monkeypatch.setattr("tinyagentos.update_preflight.get_project_dir", lambda: clone)

    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        desktop_settings=SimpleNamespace())))
    result = asyncio.run(s.check_for_updates(request))
    assert result.get("has_updates") is True, (
        f"update check missed the new dev commit: {result}")
    assert result.get("fetch_error") is None

    # 4. The background probe must return the new tip too.
    from tinyagentos.auto_update import AutoUpdateService

    class _Prefs:
        async def get_preference(self, user, ns):
            return {"tracked_branch": "dev"}

    svc = AutoUpdateService(project_dir=clone, notif_store=SimpleNamespace(),
                            settings_store=_Prefs())
    tip = asyncio.run(svc._probe_remote())
    assert tip == new_tip, (
        f"probe returned {tip!r}, expected the new dev tip {new_tip!r}")


def test_repo_not_found_is_not_reported_as_missing_branch(tmp_path, monkeypatch):
    """A repository-level 'not found' (a repo problem, not a missing branch)
    must not be misread as branch-not-found (tsk-oqv3ue)."""
    import tinyagentos.update_runner as ur

    async def fake_fetch_branch(cwd, branch):
        return 128, "remote: Repository not found.\nfatal: repository 'https://example.invalid/y.git/' not found."

    monkeypatch.setattr(ur, "fetch_branch", fake_fetch_branch)
    res = asyncio.run(ur.switch_to_branch("dev", tmp_path))
    assert res.ok is False
    assert res.failure_kind == "network", (
        f"a repo problem must not be reported as branch-not-found: "
        f"{res.failure_kind!r} / {res.message!r}")


def test_missing_branch_message_names_the_version_without_git_commands(tmp_path, monkeypatch):
    """git's real 'couldn't find remote ref' text maps to not_found, and the
    person-facing message names the version with no git command in it
    (tsk-oqv3ue)."""
    import tinyagentos.update_runner as ur

    async def fake_fetch_branch(cwd, branch):
        return 128, "fatal: couldn't find remote ref refs/heads/no-such-branch"

    monkeypatch.setattr(ur, "fetch_branch", fake_fetch_branch)
    res = asyncio.run(ur.switch_to_branch("no-such-branch", tmp_path))
    assert res.ok is False
    assert res.failure_kind == "not_found"
    msg = res.message
    assert "no-such-branch" in msg
    assert "git " not in msg
    assert "128" not in msg and "exited with non-zero" not in msg


def test_network_message_has_no_git_commands(tmp_path, monkeypatch):
    """The network-failure message carries no git command and no raw git
    output; the technical text goes to the log (tsk-oqv3ue)."""
    import tinyagentos.update_runner as ur

    async def fake_fetch_branch(cwd, branch):
        return 128, "fatal: unable to access 'https://example.invalid/y.git/': Could not resolve host: example.invalid"

    monkeypatch.setattr(ur, "fetch_branch", fake_fetch_branch)
    res = asyncio.run(ur.switch_to_branch("dev", tmp_path))
    assert res.ok is False
    assert res.failure_kind == "network"
    assert "git " not in res.message
    assert "unable to access" not in res.message


def test_stash_refusal_is_reported_as_a_local_failure(tmp_path, monkeypatch):
    """The documented 'local' failure kind is set where the switch is refused
    because local changes could not be stashed, and the person-facing message
    carries no git command (tsk-oqv3ue)."""
    import tinyagentos.update_runner as ur

    seed, origin, clone = _single_branch_clone(tmp_path)
    # A dirty tracked file makes switch_to_branch stash before checking out.
    (clone / "f").write_text("dirty-edit")

    real_run = ur._run

    async def fake_run(args, cwd, timeout=30):
        if list(args)[:2] == ["git", "stash"]:
            # What the real _run says when a command fails.
            raise RuntimeError("Command 'git' exited with non-zero exit code 1")
        return await real_run(args, cwd, timeout=timeout)

    monkeypatch.setattr(ur, "_run", fake_run)
    res = asyncio.run(ur.switch_to_branch("dev", clone))
    assert res.ok is False
    assert res.failure_kind == "local", (
        f"the documented 'local' kind must be set on a stash refusal: "
        f"{res.failure_kind!r}")
    assert "git" not in res.message and "Command" not in res.message
    assert "local changes" in res.message


def test_what_a_failed_command_said_is_in_the_log(tmp_path, caplog):
    import tinyagentos.update_runner as ur

    with caplog.at_level("INFO", logger=ur.logger.name), pytest.raises(RuntimeError) as err:
        asyncio.run(ur._run(["git", "rev-parse", "--verify", "no-such-thing"], tmp_path))
    assert "exit code" in str(err.value)
    assert "git rev-parse failed: fatal" in caplog.text


def test_a_local_edit_that_does_not_fit_leaves_a_clean_tree(tmp_path):
    seed, origin, clone = _single_branch_clone(tmp_path)
    _g(seed, "checkout", "-q", "dev"); (seed / "f").write_text("dev says"); _g(seed, "commit", "-qam", "d2")
    _g(seed, "push", "-q", str(origin), "dev:dev")
    (clone / "f").write_text("my own edit")
    (clone / "new file").write_text("mine too")

    res = asyncio.run(switch_to_branch("dev", clone))

    assert res.ok is True and res.stash_restored is False
    assert "stash" in res.message
    assert (clone / "f").read_text() == "dev says"
    status = subprocess.run(["git", "status", "--porcelain", "-u"], cwd=clone, capture_output=True, text=True)
    assert status.stdout == "", "nothing half restored is left for the rebuild"

    def saved(rev):
        return subprocess.run(["git", "show", rev], cwd=clone, capture_output=True, text=True).stdout

    assert saved("stash@{0}:f") == "my own edit"
    assert saved("stash@{0}^3:new file") == "mine too"


def test_a_tree_that_cannot_be_cleaned_is_not_a_success(tmp_path, monkeypatch):
    import tinyagentos.update_runner as ur

    seed, origin, clone = _single_branch_clone(tmp_path)
    _g(seed, "checkout", "-q", "dev"); (seed / "f").write_text("dev says"); _g(seed, "commit", "-qam", "d2")
    _g(seed, "push", "-q", str(origin), "dev:dev")
    (clone / "f").write_text("my own edit")
    real_run = ur._run

    async def no_reset(args, cwd, timeout=30):
        if list(args)[:3] == ["git", "reset", "--hard"]:
            raise RuntimeError("Command 'git' exited with non-zero exit code 1")
        return await real_run(args, cwd, timeout=timeout)

    monkeypatch.setattr(ur, "_run", no_reset)
    res = asyncio.run(ur.switch_to_branch("dev", clone))
    assert (res.ok, res.failure_kind) == (False, "local")


def test_a_leftover_lock_is_a_local_failure(tmp_path):
    seed, origin, clone = _single_branch_clone(tmp_path)
    lock = clone / ".git/refs/remotes/origin/dev.lock"
    lock.parent.mkdir(parents=True, exist_ok=True); lock.touch()
    res = asyncio.run(switch_to_branch("dev", clone))
    assert (res.ok, res.failure_kind) == (False, "local")
    assert "git" not in res.message and "server" not in res.message
