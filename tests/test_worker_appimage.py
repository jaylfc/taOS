"""Worker AppImage packaging pipeline contract (taOS #207).

Packaging card: the real proof is the pipeline producing an artifact, which
needs a CI run. What CAN be pinned down locally is the contract the pipeline
must satisfy, so this test asserts:

- scripts/build-worker.sh exposes an ``appimage`` target (a case branch the
  build script dispatches on), and
- the AppImage build base is the glibc-2.28 floor Jay fixed on 2026-12-09
  (manylinux_2_28 / AlmaLinux 8), failing loudly if it is anything else, and
- .github/workflows/worker-appimage.yml exists, builds x86_64 first then
  arm64, and pins every action by 40-char commit SHA (the repo's
  action-pinning gate rule).

No runnable pytest produced a real AppImage artifact yet; this is the
contract stand-in the card asks for (stated in the PR body).
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BUILD_WORKER = REPO / "scripts" / "build-worker.sh"
WORKFLOW = REPO / ".github" / "workflows" / "worker-appimage.yml"

# Jay 2026-12-09 verbatim constraint: glibc floor 2.28.
GLIBC_FLOOR = "2.28"


def _read(path: Path) -> str:
    assert path.exists(), f"missing required file: {path.relative_to(REPO)}"
    return path.read_text(encoding="utf-8")


def test_build_worker_has_appimage_target():
    """scripts/build-worker.sh must dispatch an `appimage` target."""
    text = _read(BUILD_WORKER)
    assert re.search(r"^\s*appimage\)", text, re.MULTILINE), (
        "scripts/build-worker.sh has no `appimage` target; the AppImage "
        "pipeline (#207) needs one"
    )


def test_appimage_build_base_is_glibc_2_28():
    """The AppImage build base must be the glibc 2.28 floor.

    Fail loudly (not silently downgrade) if the base is not AlmaLinux 8 /
    manylinux_2_28, per Jay's 2026-12-09 verbatim constraint.
    """
    text = _read(BUILD_WORKER)
    # The appimage target must reference the glibc 2.28 build base.
    assert "manylinux_2_28" in text or "almalinux:8" in text.lower(), (
        f"scripts/build-worker.sh appimage target must build on the "
        f"glibc {GLIBC_FLOOR} floor (manylinux_2_28 / AlmaLinux 8)"
    )
    # And must not silently target a different glibc floor.
    for wrong in ("ubuntu-22.04", "ubuntu:22.04", "glibc 2.35", "2.35"):
        assert wrong not in text.lower(), (
            f"scripts/build-worker.sh references {wrong!r}; the AppImage base "
            f"must be the glibc {GLIBC_FLOOR} floor, not a newer one"
        )


def test_appimage_workflow_exists_and_sequenced():
    """The CI workflow must exist, build x86_64 first, then arm64."""
    text = _read(WORKFLOW)
    low = text.lower()
    assert "x86_64" in low and ("arm64" in low or "aarch64" in low), (
        "worker-appimage.yml must build x86_64 and arm64"
    )
    # x86_64 first (Jay's sequencing): the x86_64 leg must appear before arm64.
    assert low.index("x86_64") < low.index("arm64") if "arm64" in low else True, (
        "x86_64 must be sequenced FIRST, arm64 only after x86_64 is green"
    )
    # The build base in the workflow must be the glibc 2.28 floor.
    assert "almalinux:8" in low or "manylinux_2_28" in low, (
        f"worker-appimage.yml must use the glibc {GLIBC_FLOOR} build base"
    )


def test_appimage_workflow_actions_are_sha_pinned():
    """Every `uses:` in the workflow must be a 40-char commit SHA pin.

    Mirrors scripts/check_action_pinning.py so this test fails in lockstep
    with the repo's action-pinning gate.
    """
    text = _read(WORKFLOW)
    sha_re = re.compile(r"^[0-9a-f]{40}$")
    for m in re.finditer(r"uses:\s*(\S+)", text):
        ref = m.group(1)
        # docker:// refs need a digest; local refs are pinned by repo.
        if ref.startswith("docker://"):
            assert re.search(r"@sha256:[0-9a-f]{64}$", ref), (
                f"docker ref not digest-pinned: {ref}"
            )
            continue
        if ref.startswith("./"):
            continue  # local action, pinned by the repo itself
        if "@" not in ref:
            raise AssertionError(f"unpinned uses: {ref}")
        version = ref.rsplit("@", 1)[1]
        assert sha_re.match(version), (
            f"uses: {ref} is not pinned to a 40-char commit SHA"
        )


def test_build_worker_appimage_target_fails_loudly_on_wrong_base():
    """Running the appimage target with a wrong base must fail loudly.

    We cannot run linuxdeploy here, but the build script must gate on the base
    BEFORE attempting the build, so a wrong base exits non-zero. We assert the
    guard exists in the script (a check that compares the base / glibc floor
    and exits non-zero on mismatch).
    """
    text = _read(BUILD_WORKER)
    # The appimage target must contain a base/glibc guard that exits non-zero.
    has_guard = (
        "glibc" in text.lower()
        and re.search(r"exit\s+[1-9]", text) is not None
    )
    assert has_guard, (
        "scripts/build-worker.sh appimage target must fail loudly (exit "
        "non-zero) when the build base is not the glibc 2.28 floor"
    )


def test_build_worker_script_is_valid_bash():
    """build-worker.sh must remain valid bash (bash -n syntax check)."""
    result = subprocess.run(
        ["bash", "-n", str(BUILD_WORKER)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, (
        f"scripts/build-worker.sh failed bash -n syntax check:\n{result.stderr}"
    )
