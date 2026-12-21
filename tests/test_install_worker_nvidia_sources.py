"""NVIDIA driver install: apt sources editing (tsk-l2zvka).

Split from ``tests/test_install_worker_nvidia.py`` (file-size gate); same
harness, ``tests/helpers/nvidia_install_harness.py``. These cases check that
the deb822 and classic sources gain ``contrib non-free non-free-firmware``
as whole words, idempotently, and that a non-Debian sources file is untouched.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from helpers.nvidia_install_harness import (
    _run,
)

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None, reason="bash required to exercise the installer"
)


def test_second_run_changes_nothing(tmp_path: Path) -> None:
    sources = tmp_path / "debian.sources"
    sources.write_text(
        "Types: deb\n"
        "URIs: http://deb.debian.org/debian\n"
        "Suites: bookworm\n"
        "Components: main contrib non-free non-free-firmware\n"
        "Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg\n"
    )
    before = sources.read_text()
    result = _run(
        tmp_path,
        sources_deb822=str(sources),
        env={"TAOS_ACCEPT_NVIDIA_LICENCE": "1"},
    )
    assert "RC=0" in result.stdout, result.stdout
    assert sources.read_text() == before, "an idempotent run rewrote the sources file"


def test_component_only_in_a_comment_is_still_added(tmp_path: Path) -> None:
    """A 'non-free' mentioned only in a comment must not count as present: the
    deb line still gains it (the old whole-file grep would have skipped it)."""
    sources_list = tmp_path / "sources.list"
    sources_list.write_text(
        "# non-free is not enabled yet\n"
        "deb http://deb.debian.org/debian bookworm main\n"
    )
    result = _run(
        tmp_path,
        sources_deb822=str(tmp_path / "absent.sources"),
        sources_list=str(sources_list),
        env={"TAOS_ACCEPT_NVIDIA_LICENCE": "1"},
    )
    assert "RC=0" in result.stdout, result.stdout
    text = sources_list.read_text()
    deb = [l for l in text.splitlines() if l.startswith("deb ")][0]
    for c in ("contrib", "non-free", "non-free-firmware"):
        assert c in deb, deb
    assert (tmp_path / "sources.list.bak").exists()


def test_debian_default_non_free_firmware_still_gains_non_free(tmp_path: Path) -> None:
    """The Debian 12/13 installer default is 'main non-free-firmware'. The
    driver lives in 'non-free', which must be added as its own word: a match
    inside 'non-free-firmware' does not count as present (deb822 and classic)."""
    sources = tmp_path / "debian.sources"
    sources.write_text(
        "Types: deb\n"
        "URIs: http://deb.debian.org/debian\n"
        "Suites: trixie trixie-updates\n"
        "Components: main non-free-firmware\n"
        "Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg\n"
    )
    sources_list = tmp_path / "sources.list"
    sources_list.write_text("deb http://deb.debian.org/debian trixie main non-free-firmware\n")
    result = _run(
        tmp_path,
        sources_deb822=str(sources),
        sources_list=str(sources_list),
        env={"TAOS_ACCEPT_NVIDIA_LICENCE": "1"},
    )
    assert "RC=0" in result.stdout, result.stdout
    comp = [l for l in sources.read_text().splitlines() if l.startswith("Components:")][0]
    deb = [l for l in sources_list.read_text().splitlines() if l.startswith("deb ")][0]
    for line in (comp, deb):
        words = line.split()
        for c in ("contrib", "non-free", "non-free-firmware"):
            assert words.count(c) == 1, line


def test_sources_list_without_a_debian_deb_line_is_untouched(tmp_path: Path) -> None:
    sources_list = tmp_path / "sources.list"
    sources_list.write_text(
        "# a non-debian mirror only\n"
        "deb http://example.invalid/repo stable main\n"
    )
    before = sources_list.read_text()
    result = _run(
        tmp_path,
        sources_deb822=str(tmp_path / "absent.sources"),
        sources_list=str(sources_list),
        env={"TAOS_ACCEPT_NVIDIA_LICENCE": "1"},
    )
    assert "RC=0" in result.stdout, result.stdout
    assert sources_list.read_text() == before, "a non-debian sources.list was edited"
    assert not (tmp_path / "sources.list.bak").exists()
