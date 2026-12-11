"""The release gate: a security-tagged dev commit must be on master."""
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "check_security_in_master.py"


def run(repo, *args, check=True):
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
           "PATH": "/usr/bin:/bin:/usr/local/bin", "HOME": str(repo)}
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, env=env, check=check)


def commit(repo, name, text, msg):
    p = Path(repo) / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    run(repo, "add", "-A")
    run(repo, "commit", "-q", "-m", msg)
    return run(repo, "rev-parse", "HEAD").stdout.strip()


def gate(repo, *extra):
    return subprocess.run([sys.executable, str(SCRIPT), "--repo", str(repo), "--master", "master",
                           "--dev", "dev", "--waivers", str(Path(repo) / "waivers.txt"), *extra],
                          capture_output=True, text=True)


def make_repo(tmp_path):
    run(tmp_path, "init", "-q", "-b", "master")
    commit(tmp_path, "a.txt", "1", "base")
    run(tmp_path, "checkout", "-q", "-b", "dev")
    return tmp_path


def test_plain_dev_commit_passes(tmp_path):
    r = make_repo(tmp_path)
    commit(r, "b.txt", "x", "ordinary change")
    assert gate(r).returncode == 0


def test_security_trailer_only_on_dev_is_refused(tmp_path):
    r = make_repo(tmp_path)
    sha = commit(r, "b.txt", "x", "fix a thing\n\nSecurity: private advisory")
    out = gate(r)
    assert out.returncode == 1
    assert sha[:12] in out.stdout


def test_security_fragment_only_on_dev_is_refused(tmp_path):
    r = make_repo(tmp_path)
    sha = commit(r, "changelog.d/tsk-x-fix.md", "### Security\n\n- A fix.\n", "fix")
    out = gate(r)
    assert out.returncode == 1 and sha[:12] in out.stdout


def test_non_security_fragment_passes(tmp_path):
    r = make_repo(tmp_path)
    commit(r, "changelog.d/tsk-x-fix.md", "### Fixed\n\n- A fix.\n", "fix")
    assert gate(r).returncode == 0


def test_promoted_commit_passes(tmp_path):
    r = make_repo(tmp_path)
    commit(r, "b.txt", "x", "fix\n\nSecurity: x")
    run(r, "checkout", "-q", "master")
    run(r, "merge", "-q", "--ff-only", "dev")
    run(r, "checkout", "-q", "dev")
    assert gate(r).returncode == 0


def test_clean_cherry_pick_passes(tmp_path):
    r = make_repo(tmp_path)
    sha = commit(r, "b.txt", "x", "fix\n\nSecurity: x")
    run(r, "checkout", "-q", "master")
    run(r, "cherry-pick", sha)
    run(r, "checkout", "-q", "dev")
    assert gate(r).returncode == 0


def test_adapted_backport_with_marker_passes(tmp_path):
    r = make_repo(tmp_path)
    sha = commit(r, "b.txt", "x", "fix\n\nSecurity: x")
    run(r, "checkout", "-q", "master")
    commit(r, "b.txt", "adapted", f"fix on master\n\nBackport-Of: {sha}")
    run(r, "checkout", "-q", "dev")
    assert gate(r).returncode == 0


def test_waiver_with_reason_passes_but_bare_sha_does_not(tmp_path):
    r = make_repo(tmp_path)
    sha = commit(r, "b.txt", "x", "fix\n\nSecurity: x")
    (Path(r) / "waivers.txt").write_text(sha + "\n")
    assert gate(r).returncode == 1
    (Path(r) / "waivers.txt").write_text(f"# held\n{sha} held for the next release\n")
    assert gate(r).returncode == 0


def test_bad_ref_is_an_error_not_a_pass(tmp_path):
    r = make_repo(tmp_path)
    out = subprocess.run([sys.executable, str(SCRIPT), "--repo", str(r), "--master", "nope", "--dev", "dev"],
                         capture_output=True, text=True)
    assert out.returncode == 2
