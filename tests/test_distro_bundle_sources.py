"""The bundle carries GPL libraries, so it is published only together with their source archives.

Real callers: native/ci/publish-native-bundle.sh with a stub gh that records its calls, and
native/ci/fetch-source.sh against a source package on disk.
"""
import hashlib
import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
CI = REPO / "native" / "ci"
ARCHIVE = "taos-native-0.1.0-amd64.tar.zst"
SOURCES = ("libzim_1.0.orig.tar.gz", "libzim_1.0-1.debian.tar.xz", "libzim_1.0-1.dsc")

pytestmark = pytest.mark.skipif(
    not all(shutil.which(t) for t in ("tar", "zstd", "sha256sum", "curl")), reason="needs tar, zstd, sha256sum, curl"
)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_bundle(tmp_path, offer=True, carries_libzim=True, filler=0):
    bundle, root = tmp_path / "bundle", tmp_path / "root"
    (bundle / "sources").mkdir(parents=True)
    licences = root / "opt/taos/apps/licenses"
    licences.mkdir(parents=True)
    if carries_libzim:
        (root / "opt/taos/apps/lib").mkdir()
        (root / "opt/taos/apps/lib/libzim.so.8").write_text("stand-in")
    # names that follow libzim in the archive listing, as the Qt runtime's do
    (root / "opt/taos/qt").mkdir()
    for number in range(filler):
        (root / "opt/taos/qt" / f"{number:05d}-{'x' * 100}").touch()
    for name in SOURCES:
        (bundle / "sources" / name).write_text(name)
    if offer:
        lines = [f"source {digest(bundle / 'sources' / name)} {name}" for name in SOURCES]
        (licences / "SOURCES.txt").write_text("Libraries\n" + "\n".join(lines) + "\n")
    subprocess.run(["tar", "--zstd", "--sort=name", "-cf", str(bundle / ARCHIVE), "-C", str(root), "opt"], check=True)
    (bundle / f"{ARCHIVE}.sha256").write_text(f"{digest(bundle / ARCHIVE)}  {ARCHIVE}\n")
    (bundle / "manifest.tsv").write_text("# manifest\n")
    return bundle


def publish(tmp_path, bundle, existing="", ignore_sigpipe=False, **env):
    stub = tmp_path / "stub" / "gh"
    stub.parent.mkdir(exist_ok=True)
    stub.write_text('#!/bin/sh\necho "$*" >>"$GH_LOG"\n[ "$2" != view ] || [ "$3" = "$GH_EXISTING" ]\n')
    stub.chmod(0o755)
    log = tmp_path / "gh.log"
    log.write_text("")
    result = subprocess.run(
        ["sh", str(CI / "publish-native-bundle.sh"), str(bundle)], capture_output=True, text=True,
        env={**os.environ, "PATH": f"{stub.parent}:{os.environ['PATH']}", "GH_LOG": str(log),
             "GH_EXISTING": existing, "GITHUB_SHA": "0123456789abcdef", **env},
        restore_signals=not ignore_sigpipe,  # CI runner steps start with SIGPIPE ignored, as Python itself does
    )
    return result, log.read_text().splitlines()


@pytest.mark.parametrize("existing", ["", "native-latest"])
def test_sources_reach_both_releases_before_the_bundle(tmp_path, existing):
    result, calls = publish(tmp_path, make_bundle(tmp_path), existing)
    assert result.returncode == 0, result.stderr
    for tag, asset in (("native-latest", ARCHIVE), ("native-012345678", "amd64-012345678.tar.zst")):
        uploads = [c for c in calls if c.startswith(f"release upload {tag} ")]
        assert all(name in uploads[0] for name in SOURCES), uploads
        assert asset not in uploads[0] and asset in uploads[1], uploads
    created = [c.split()[2] for c in calls if c.startswith("release create ")]
    assert created == ([t for t in ("native-latest", "native-012345678") if t != existing])


@pytest.mark.parametrize("breakage", ["file-missing", "checksum", "no-list", "list-without-orig"])
def test_nothing_is_published_without_every_source(tmp_path, breakage):
    bundle = make_bundle(tmp_path, offer=breakage != "no-list")
    if breakage == "file-missing":
        (bundle / "sources" / SOURCES[0]).unlink()
    elif breakage == "checksum":
        (bundle / "sources" / SOURCES[1]).write_text("something else")
    elif breakage == "list-without-orig":
        root = tmp_path / "root"
        text = root / "opt/taos/apps/licenses/SOURCES.txt"
        text.write_text("".join(x for x in text.read_text().splitlines(True) if ".orig." not in x))
        subprocess.run(["tar", "--zstd", "-cf", str(bundle / ARCHIVE), "-C", str(root), "opt"], check=True)
        (bundle / f"{ARCHIVE}.sha256").write_text(f"{digest(bundle / ARCHIVE)}  {ARCHIVE}\n")
    result, calls = publish(tmp_path, bundle)
    assert result.returncode != 0, result.stdout
    assert calls == []


def test_a_long_archive_listing_is_read_without_an_io_error(tmp_path):
    """grep -q stopped reading at libzim and the shell reported "printf: I/O error" in the publish log."""
    result, calls = publish(tmp_path, make_bundle(tmp_path, filler=2000), ignore_sigpipe=True)
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert calls


def test_dry_run_prints_and_calls_nothing(tmp_path):
    result, calls = publish(tmp_path, make_bundle(tmp_path), PUBLISH_DRY_RUN="1")
    assert result.returncode == 0, result.stderr
    assert calls == [] and "dry run: gh release upload native-latest" in result.stdout


def source_package(tmp_path, content="the source"):
    where = tmp_path / "archive" / "libzim" / "1.0-1"
    where.mkdir(parents=True)
    orig = where / "libzim_1.0.orig.tar.gz"
    orig.write_text("the source")
    (where / "libzim_1.0-1.dsc").write_text(
        f"Source: libzim\nVersion: 1.0-1\nChecksums-Sha256:\n {digest(orig)} 10 {orig.name}\nFiles:\n x 10 {orig.name}\n")
    orig.write_text(content)
    return tmp_path / "archive"


def fetch(tmp_path, archive):
    return subprocess.run(["sh", str(CI / "fetch-source.sh"), "libzim", "1.0-1", str(tmp_path / "out")],
                          capture_output=True, text=True,
                          env={**os.environ, "TAOS_SOURCE_URL": f"file://{archive}"})


def test_fetch_source_downloads_and_checks_the_exact_version(tmp_path):
    result = fetch(tmp_path, source_package(tmp_path))
    assert result.returncode == 0, result.stderr
    assert [line.split()[1] for line in result.stdout.splitlines()] == ["libzim_1.0.orig.tar.gz", "libzim_1.0-1.dsc"]


def test_fetch_source_refuses_a_file_that_does_not_match(tmp_path):
    result = fetch(tmp_path, source_package(tmp_path, content="changed"))
    assert result.returncode != 0 and "does not match" in result.stderr
