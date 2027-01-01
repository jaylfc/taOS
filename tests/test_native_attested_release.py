"""The attested release: the manifest the desktop updater verifies, when CI may attest it, and how it is published.

Real callers: native/ci/update_manifest.py and native/ci/publish-native-bundle.sh, run as the workflow runs them.
"""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from test_distro_bundle_sources import ARCHIVE, make_bundle, publish, pytestmark  # noqa: F401

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "native" / "ci" / "update_manifest.py"


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t.invalid", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


def commit(repo, files, message):
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", message)
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path):
    """A native branch: a merge of native work, a merge of web-only work, then a direct push."""
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-qb", "native")
    commit(repo, {"README.md": "x"}, "start")
    for branch, files in (("one", {"native/a": "1", "changelog.d/1-bar.md": "### Added\n\n- The bar shows a clock. Look top right.\n"}),
                          ("web", {"web/a": "1", "changelog.d/2-web.md": "- A web change.\n"})):
        git(repo, "checkout", "-qb", branch)
        commit(repo, files, branch)
        git(repo, "checkout", "-q", "native")
        git(repo, "merge", "-q", "--no-ff", "-m", f"Merge {branch}", branch)
    return repo


def tool(*args):
    return subprocess.run([sys.executable, str(TOOL), *args], capture_output=True, text=True)


def release_dir(tmp_path):
    bundle = make_bundle(tmp_path)
    (bundle / "manifest.tsv").write_text("# git_sha\tx\n# qt_version\t6.12.1\n")
    (bundle / "taos-desktop-session_0.2.1+r7_all.deb").write_bytes(b"a deb")
    return bundle


def test_manifest_names_exactly_what_will_be_published(tmp_path, repo):
    bundle = release_dir(tmp_path)
    head = git(repo, "rev-parse", "HEAD")
    done = tool("manifest", "--bundle-dir", str(bundle), "--repo", str(repo), "--commit", head, "--build", "7",
                "--deb-version", "0.2.1+r7")
    assert done.returncode == 0, done.stderr
    got = json.loads((bundle / "update-manifest.json").read_text())
    short = git(repo, "rev-parse", "--short", head)
    assert (got["scheme"], got["version"], got["commit"], got["build"], got["qt"]) == (
        "taos-update-manifest", 1, head, 7, "6.12.1")
    assert got["release"] == f"native-{short}"
    assert got["bundle"] == {"name": f"taos-native-0.1.0-amd64-{short}.tar.zst",
                             "sha256": hashlib.sha256((bundle / ARCHIVE).read_bytes()).hexdigest(),
                             "size": (bundle / ARCHIVE).stat().st_size}
    deb = got["session_deb"]
    assert deb == {"name": f"taos-desktop-session-{short}.deb", "version": "0.2.1+r7",
                   "sha256": hashlib.sha256(b"a deb").hexdigest()}
    assert (bundle / deb["name"]).read_bytes() == b"a deb"
    # changes in plain words, only from merges that touched the native tree
    assert got["changes"] == [{"id": "1-bar", "title": "The bar shows a clock.", "text": "Look top right."}]


@pytest.mark.parametrize("event,ref,where,want", [
    ("push", "refs/heads/native", "merge", "true"),
    ("push", "refs/heads/native", "direct", "false"),
    ("workflow_dispatch", "refs/heads/native", "merge", "false"),
    ("push", "refs/heads/other", "merge", "false"),
    ("pull_request", "refs/pull/1/merge", "merge", "false"),
])
def test_only_a_pushed_merge_on_native_is_attested(repo, event, ref, where, want):
    head = git(repo, "rev-parse", "HEAD") if where == "merge" else commit(repo, {"native/b": "2"}, "direct")
    done = tool("attestable", "--repo", str(repo), "--commit", head, "--event", event, "--ref", ref)
    assert done.stdout.strip() == f"attest={want}", done.stderr


def test_a_push_to_native_that_stays_unsigned_says_so_on_the_run(repo):
    """A squash merge has one parent: the bundle is published, but no desktop can install it. Never silently."""
    def ask(head, event="push", ref="refs/heads/native"):
        return tool("attestable", "--repo", str(repo), "--commit", head, "--event", event, "--ref", ref)

    merged = git(repo, "rev-parse", "HEAD")
    squashed = commit(repo, {"native/b": "2"}, "squashed (#1)")
    done = ask(squashed)
    assert done.returncode == 0 and done.stdout.strip() == "attest=false"     # stdout is the step's output file
    assert done.stderr.startswith("::warning title=This build is not signed::") and squashed[:9] in done.stderr
    assert "merge commit" in done.stderr
    assert "::warning" not in ask(merged).stderr
    assert "::warning" not in ask(squashed, event="workflow_dispatch").stderr


def test_the_manifest_reaches_the_rolling_release_last(tmp_path):
    bundle = release_dir(tmp_path)
    (bundle / "update-manifest.json").write_text(json.dumps(
        {"release": "native-012345678", "session_deb": {"name": "taos-desktop-session-012345678.deb"}}))
    (bundle / "taos-desktop-session-012345678.deb").write_bytes(b"a deb")
    (bundle / "update-manifest.sigstore.json").write_text("{}")
    result, calls = publish(tmp_path, bundle)
    assert result.returncode == 0, result.stderr
    uploads = [c for c in calls if c.startswith("release upload ")]
    assert uploads[-1].startswith("release upload native-latest ") and "update-manifest.sigstore.json" in uploads[-1]
    dated = next(c for c in uploads if "amd64-012345678.tar.zst " in c)
    assert all(n in dated for n in ("taos-desktop-session-012345678.deb", "update-manifest.json"))


def test_an_unattested_build_never_replaces_the_verified_manifest(tmp_path):
    bundle = release_dir(tmp_path)
    (bundle / "update-manifest.json").write_text("{}")
    result, calls = publish(tmp_path, bundle)
    assert result.returncode == 0, result.stderr
    assert not [c for c in calls if c.startswith("release upload native-latest ") and "update-manifest" in c]


def test_workflow_attests_only_in_the_publish_job_behind_the_guard():
    text = (REPO / ".github" / "workflows" / "native.yml").read_text()
    head, publish_job = text.split("\n  native-bundle-publish:")
    assert "id-token" not in head and "attestations:" not in head
    assert "id-token: write" in publish_job and "attestations: write" in publish_job
    assert "needs: native-bundle" in publish_job
    step = publish_job.split("actions/attest-build-provenance@")[1]
    assert len(step.split()[0]) == 40, "pinned by commit"
    before = publish_job.split("actions/attest-build-provenance@")[0]
    assert "update_manifest.py attestable" in before and "steps.guard.outputs.attest == 'true'" in before
    assert "subject-path:" in step and "update-manifest.json" in step
    assert "update-manifest.sigstore.json" in step
    bundle_job = head.split("\n  native-bundle:")[1]
    assert "distro/build-debs.sh" in bundle_job and "--only taos-desktop-session" in bundle_job


def test_the_ci_deb_version_is_newer_than_the_checked_in_one(tmp_path):
    env = {**os.environ, "TAOS_DEB_VERSION_SUFFIX": "+r9"}
    done = subprocess.run(["sh", str(REPO / "distro" / "build-debs.sh"), "--only", "taos-desktop-session",
                           "--out", str(tmp_path)], capture_output=True, text=True, env=env, cwd=REPO)
    assert done.returncode == 0, done.stderr
    assert [p.name.endswith("+r9_all.deb") for p in tmp_path.glob("*.deb")] == [True]
