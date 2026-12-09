# SPDX-License-Identifier: AGPL-3.0-or-later
"""The native desktop bundle: a relocatable /opt/taos tree published as a downloadable archive.

These tests are RED until the bundle CI job exists (brief work/native-iso.md STEP 2): they name
native/ci/build-native-bundle.sh (the packer the job runs) and assert that what it packs can be
unpacked into a fake root and that every installed ELF resolves its libraries from /opt/taos
(ldd shows no 'not found'). Before the job exists the script is absent and the tests fail.

The ldd property is the one that matters for the netinst ISO: the first boot downloads the
native-latest bundle, unpacks it into /, and the desktop must run from /opt/taos with no build
tree, no LD_LIBRARY_PATH and no distribution Qt of the wrong version.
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
    """RED until STEP 2.

    Build a small fake-root bundle the way the job does (a shell binary and an app binary linked
    against a staged Qt runtime under /opt/taos), pack it with the bundle script, unpack it into a
    fresh fake root, and assert that every installed ELF resolves every library: ldd must show no
    'not found' for any file under the unpacked root.
    """
    if not BUNDLE_SCRIPT.is_file():
        pytest.fail(
            "native/ci/build-native-bundle.sh is missing: the bundle job (STEP 2) has not landed"
        )

    with tempfile.TemporaryDirectory(prefix="taos-bundle-test-") as tmp:
        tmp_path = Path(tmp)
        # a fake staged root with a tiny ELF that has a RUNPATH into /opt/taos (the property the
        # real installer guarantees): we only need *some* ELF whose resolution we can check.
        src = tmp_path / "src"
        root = tmp_path / "root"
        (src / "opt" / "taos" / "shell" / "bin").mkdir(parents=True)
        (src / "opt" / "taos" / "apps" / "bin").mkdir(parents=True)
        # a real ELF compiled here, with a RUNPATH relative to itself, copied into the fake root
        c = shutil.which("cc") or shutil.which("gcc")
        if c is None:
            pytest.skip("no C compiler to make a test ELF")
        assert c is not None
        elf = tmp_path / "taos-bar"
        subprocess.run(
            [c, "-x", "c", "-o", str(elf), "-"],
            input=b"int main(void){return 0;}\n",
            check=True,
            cwd=tmp,
        )
        # give it a RUNPATH relative to itself (what the installer does)
        subprocess.run(
            [
                str(c), "-x", "c", "-o", str(elf), "-Wl,--enable-new-dtags,-rpath,$ORIGIN/../../qt/lib", "-",
            ],
            input=b"int main(void){return 0;}\n",
            check=True,
            cwd=tmp,
        )
        shutil.copy2(elf, src / "opt" / "taos" / "shell" / "bin" / "taos-bar")
        shutil.copy2(elf, src / "opt" / "taos" / "apps" / "bin" / "taos-dashboard")

        # pack it the way the job packs the real bundle
        out_dir = tmp_path / "out"
        out_dir.mkdir()
        env = dict(os.environ, TAOS_BUNDLE_OUT=str(out_dir))
        subprocess.run(
            ["sh", str(BUNDLE_SCRIPT), "--root", str(src), "--out", str(out_dir)],
            check=True,
            env=env,
            cwd=REPO,
        )
        archives = list(out_dir.glob("taos-native-*-amd64.tar.zst"))
        assert archives, f"the bundle script produced no tar.zst in {out_dir}"
        sha = out_dir / (archives[0].name + ".sha256")
        assert sha.is_file(), "the bundle script produced no .sha256 beside the archive"
        manifest = out_dir / "manifest.tsv"
        assert manifest.is_file(), "the bundle script produced no manifest"

        # unpack into a fresh fake root and ldd-check every ELF
        fake = tmp_path / "fake"
        fake.mkdir()
        subprocess.run(["tar", "--zstd", "-xf", str(archives[0]), "-C", str(fake)], check=True)
        elfs = [p for p in fake.rglob("*") if p.is_file() and _is_elf(p)]
        assert elfs, "the unpacked bundle contains no ELF files"
        missing = []
        for e in elfs:
            r = subprocess.run(["ldd", str(e)], capture_output=True, text=True)
            if "not found" in r.stdout + r.stderr:
                missing.append(str(e.relative_to(fake)))
        assert not missing, f"ELF files with unresolved libraries: {missing}"


def _is_elf(path: Path) -> bool:
    try:
        with open(path, "rb") as f:
            return f.read(4) == b"\x7fELF"
    except OSError:
        return False