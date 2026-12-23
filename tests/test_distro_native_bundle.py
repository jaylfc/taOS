# SPDX-License-Identifier: AGPL-3.0-or-later
"""The native desktop bundle: a relocatable /opt/taos tree published as a downloadable archive.

These tests are RED until the bundle CI job exists (brief work/native-iso.md STEP 2): they name
native/ci/build-native-bundle.sh (the packer the job runs) and assert that what it packs can be
unpacked into a fake root and that every installed ELF resolves its libraries from /opt/taos
(ldd shows no 'not found'). Before the job exists the script is absent and the tests fail.

The ldd property is the one that matters for the netinst ISO: the first boot downloads the
native-latest bundle, unpacks it into /, and the desktop must run from /opt/taos with no build
tree, no LD_LIBRARY_PATH and no distribution Qt of the wrong version. The relocation test builds
a shared library into the bundle's qt/lib, links an executable against it through a relative
$ORIGIN RUNPATH (exactly what install-desktop.sh guarantees), packs and unpacks the bundle, and
proves ldd resolves that library from the RUNPATH alone: no copy of it exists anywhere on the
system the test controls, so a bundle that did not carry the runtime, or an ELF that did not get
a RUNPATH, would show 'not found'.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
BUNDLE_SCRIPT = REPO / "native" / "ci" / "build-native-bundle.sh"


def _have_tool(name: str) -> bool:
    return shutil.which(name) is not None


@pytest.mark.skipif(not _have_tool("ldd"), reason="ldd is not available")
def test_bundle_script_exists():
    """RED until STEP 2: the CI job runs native/ci/build-native-bundle.sh; it must exist."""
    assert BUNDLE_SCRIPT.is_file(), (
        "native/ci/build-native-bundle.sh is missing: the native-bundle CI job (STEP 2) "
        "has not landed yet"
    )


@pytest.mark.skipif(not _have_tool("ldd"), reason="ldd is not available")
def test_bundle_unpacks_and_every_elf_resolves_from_opt_taos():
    """RED until STEP 2: the ldd acceptance test the netinst ISO depends on.

    Build a fake staged root the way install-desktop.sh does: a shared library under
    opt/taos/qt/lib and an executable under opt/taos/shell/bin linked against it through the
    relative RUNPATH $ORIGIN/../../qt/lib (the installer's shell_runpath). Pack it with the
    bundle script, unpack it into a fresh fake root, and assert:

      * the unpacked tree carries the library and the executable (the bundle is complete);
      * ldd on every installed ELF shows no 'not found' (nothing is missing from the bundle);
      * the executable's library resolves from the RUNPATH inside the unpacked root, and the
        RUNPATH on disk is the relative one (the bundle is relocatable, not build-tree-bound).

    The library is built into the bundle only: no copy of it exists on the system the test
    controls, so a bundle that dropped the runtime, or an ELF that never got a RUNPATH, would
    fail with 'not found'.
    """
    if not BUNDLE_SCRIPT.is_file():
        pytest.fail(
            "native/ci/build-native-bundle.sh is missing: the bundle job (STEP 2) has not landed"
        )
    c = shutil.which("cc") or shutil.which("gcc")
    if c is None:
        pytest.skip("no C compiler to build the relocation test")
    assert c is not None  # narrows str | None -> str for the type checker

    with tempfile.TemporaryDirectory(prefix="taos-bundle-test-") as tmp:
        tmp_path = Path(tmp)
        src = tmp_path / "src"
        qt_lib = src / "opt" / "taos" / "qt" / "lib"
        shell_bin = src / "opt" / "taos" / "shell" / "bin"
        qt_lib.mkdir(parents=True)
        shell_bin.mkdir(parents=True)

        # a shared library that lives ONLY in the bundle's qt/lib (no system copy); the .so
        # dev symlink is what -l: needs, the .so.6 soname is what the executable records
        lib = qt_lib / "libtaostest.so.6"
        subprocess.run(
            [c, "-shared", "-fPIC", "-Wl,-soname,libtaostest.so.6", "-o", str(lib), "-x", "c", "-"],
            input=b"int taostest_answer(void){return 42;}\n",
            check=True,
            cwd=tmp,
        )
        (qt_lib / "libtaostest.so").symlink_to("libtaostest.so.6")
        # an executable linked against it through the installer's relative shell RUNPATH
        exe = shell_bin / "taos-bar"
        subprocess.run(
            [
                c, "-o", str(exe), "-x", "c", "-",
                "-Wl,-rpath,$ORIGIN/../../qt/lib",
                f"-Wl,-rpath-link,{qt_lib}",
                f"-L{qt_lib}", "-l:libtaostest.so.6",
            ],
            input=b"int taostest_answer(void);\nint main(void){return taostest_answer()==42?0:1;}\n",
            check=True,
            cwd=tmp,
        )

        # pack it the way the job packs the real bundle
        out_dir = tmp_path / "out"
        out_dir.mkdir()
        subprocess.run(
            ["sh", str(BUNDLE_SCRIPT), "--root", str(src), "--out", str(out_dir)],
            check=True,
            env=dict(os.environ),
            cwd=REPO,
        )
        archives = list(out_dir.glob("taos-native-*-amd64.tar.zst"))
        assert archives, f"the bundle script produced no tar.zst in {out_dir}"
        sha = out_dir / (archives[0].name + ".sha256")
        assert sha.is_file(), "the bundle script produced no .sha256 beside the archive"
        manifest = out_dir / "manifest.tsv"
        assert manifest.is_file(), "the bundle script produced no manifest"

        # unpack into a fresh fake root and check the tree, then ldd every ELF
        fake = tmp_path / "fake"
        fake.mkdir()
        subprocess.run(["tar", "--zstd", "-xf", str(archives[0]), "-C", str(fake)], check=True)

        packed_lib = fake / "opt" / "taos" / "qt" / "lib" / "libtaostest.so.6"
        packed_exe = fake / "opt" / "taos" / "shell" / "bin" / "taos-bar"
        assert packed_lib.is_file(), "the bundle did not carry the qt/lib runtime library"
        assert packed_exe.is_file(), "the bundle did not carry the shell binary"

        # the RUNPATH on disk is the relative one (relocatable, not build-tree-bound)
        if _have_tool("readelf"):
            dyn = subprocess.run(
                ["readelf", "-d", str(packed_exe)], capture_output=True, text=True, check=True
            ).stdout
            assert "RUNPATH" in dyn or "RPATH" in dyn, (
                "the packed executable has no RUNPATH: it cannot find its libraries when relocated"
            )
            assert "$ORIGIN/../../qt/lib" in dyn, (
                f"the packed executable's RUNPATH is not the relative one the installer sets:\n{dyn}"
            )

        elfs = [p for p in fake.rglob("*") if p.is_file() and _is_elf(p)]
        assert elfs, "the unpacked bundle contains no ELF files"
        missing = []
        for e in elfs:
            r = subprocess.run(
                ["ldd", str(e)], capture_output=True, text=True,
                env={"LD_LIBRARY_PATH": "", "PATH": os.environ.get("PATH", "/usr/bin:/bin")},
            )
            if "not found" in r.stdout + r.stderr:
                missing.append(f"{e.relative_to(fake)}: {r.stdout.strip() or r.stderr.strip()}")
        assert not missing, f"ELF files with unresolved libraries: {missing}"

        # the library resolves from the RUNPATH inside the unpacked root (self-contained bundle)
        r = subprocess.run(
            ["ldd", str(packed_exe)], capture_output=True, text=True,
            env={"LD_LIBRARY_PATH": "", "PATH": os.environ.get("PATH", "/usr/bin:/bin")},
        )
        assert "libtaostest.so.6 =>" in r.stdout, (
            f"the library did not resolve from the bundle's RUNPATH (the bundle is not self-contained):\n{r.stdout}{r.stderr}"
        )


def _is_elf(path: Path) -> bool:
    try:
        with open(path, "rb") as f:
            return f.read(4) == b"\x7fELF"
    except OSError:
        return False

def test_bundle_entries_owned_by_root():
    "Bundle entries must be stored as root:root so unpacking into / keeps system ownership."
    if not BUNDLE_SCRIPT.is_file():
        pytest.fail("native/ci/build-native-bundle.sh is missing")
    with tempfile.TemporaryDirectory(prefix="taos-bundle-owner-") as tmp:
        tmp_path = Path(tmp)
        src = tmp_path / "src"
        (src / "opt" / "taos" / "bin").mkdir(parents=True)
        f = src / "opt" / "taos" / "bin" / "hello"
        f.write_text("#!/bin/sh\necho hi\n")
        f.chmod(0o755)
        out_dir = tmp_path / "out"
        out_dir.mkdir()
        subprocess.run(
            ["sh", str(BUNDLE_SCRIPT), "--root", str(src), "--out", str(out_dir)],
            check=True,
            env=dict(os.environ),
            cwd=REPO,
        )
        archives = list(out_dir.glob("taos-native-*-amd64.tar.zst"))
        assert archives, f"no archive in {out_dir}"
        listing = subprocess.run(
            ["tar", "--numeric-owner", "-tvf", str(archives[0])],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        lines = [ln for ln in listing.splitlines() if ln.strip()]
        assert lines, "empty archive listing"
        bad = []
        for ln in lines:
            parts = ln.split()
            if len(parts) < 4:
                bad.append(ln)
                continue
            owner_group = parts[1]
            if owner_group != "0/0":
                bad.append(ln)
        assert not bad, "bundle entries not owned by 0/0:\n" + "\n".join(bad)


def test_bundle_rejects_group_or_world_writable_file():
    "A group/world-writable packed file must fail the build and be named."
    if not BUNDLE_SCRIPT.is_file():
        pytest.fail("native/ci/build-native-bundle.sh is missing")
    with tempfile.TemporaryDirectory(prefix="taos-bundle-perm-") as tmp:
        tmp_path = Path(tmp)
        src = tmp_path / "src"
        (src / "opt" / "taos" / "bin").mkdir(parents=True)
        ok = src / "opt" / "taos" / "bin" / "ok"
        ok.write_text("ok\n")
        ok.chmod(0o755)
        bad = src / "opt" / "taos" / "bin" / "bad"
        bad.write_text("bad\n")
        bad.chmod(0o777)
        out_dir = tmp_path / "out"
        out_dir.mkdir()
        r = subprocess.run(
            ["sh", str(BUNDLE_SCRIPT), "--root", str(src), "--out", str(out_dir)],
            capture_output=True,
            text=True,
            env=dict(os.environ),
            cwd=REPO,
        )
        assert r.returncode != 0, (
            "bundle script should fail on group/world-writable entry, got exit 0\n"
            f"stdout:\n{r.stdout}\nstderr:\n{r.stderr}"
        )
        combined = r.stdout + r.stderr
        assert "bad" in combined, f"failure should name the offending entry, got:\n{combined}"
