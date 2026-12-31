"""Which opencode taOS starts: its own copy first, and never a 2.x."""
from __future__ import annotations

import pytest

from tinyagentos import opencode_runtime as ocr
from tinyagentos.opencode_engine import engine_path

pytestmark = pytest.mark.no_opencode_spawn_guard


def _program(path, says: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/bin/sh\necho x >> '{path}.runs'\necho '{says}'\n")
    path.chmod(0o755)
    return path


@pytest.fixture
def on_path(tmp_path, monkeypatch):
    """Puts a program that answers ``--version`` with the given text on PATH."""
    monkeypatch.delenv("TAOS_OPENCODE_BIN", raising=False)
    monkeypatch.setattr(ocr, "_opencode_candidate_paths", lambda: [])

    def put(says: str):
        program = _program(tmp_path / "bin" / "opencode", says)
        monkeypatch.setattr(ocr.shutil, "which", lambda _name: str(program))
        return program
    return put


@pytest.mark.parametrize(("says", "taken"), [
    ("1.19.6", True), ("v1.4.0", True), ("opencode 1.2.3", True), ("2.7.0", False), ("opencode v2.0.1", False),
    ("no number", True),   # not known to be wrong: as before
])
def test_a_copy_on_path_is_taken_only_when_it_can_work(tmp_path, on_path, says, taken):
    program = on_path(says)
    assert ocr.resolve_opencode_binary(tmp_path) == (str(program) if taken else None)


def test_taos_own_copy_comes_first(tmp_path, on_path):
    on_path("1.19.6")
    own = _program(engine_path(tmp_path), "1.19.6")
    assert ocr.resolve_opencode_binary(tmp_path) == str(own)
    own.chmod(0o600)                      # half written or broken: not started
    assert ocr.resolve_opencode_binary(tmp_path) != str(own)


def test_the_version_is_asked_once(tmp_path, on_path):
    program = on_path("no number")
    for _ in range(3):
        ocr.resolve_opencode_binary(tmp_path)
    assert (tmp_path / "bin" / "opencode.runs").read_text().count("x") == 1, program
