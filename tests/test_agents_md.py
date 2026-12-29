"""AGENTS.md is read before it is written: what a person wrote there is never lost."""
from __future__ import annotations

import asyncio
import shutil

import pytest

from tinyagentos.agents_md import write_agents_md
from tinyagentos.list_rules import LIST_RULES_BEGIN


async def _run(_name, cmd, **_kw):
    """The container's shell, on this machine."""
    proc = await asyncio.create_subprocess_exec(
        *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    out, _ = await proc.communicate()
    return proc.returncode, out.decode()


async def _push(_name, src, dst):
    shutil.copyfile(src, dst)
    return 0, ""


async def _write(target, run=_run):
    await write_agents_md("openclaw", "c", "mira", target_path=str(target),
                          with_memory=False, run=run, push=_push)


@pytest.mark.asyncio
async def test_a_missing_file_is_made_with_the_list_rule(tmp_path):
    target = tmp_path / "AGENTS.md"
    await _write(target)
    assert target.read_text().startswith(LIST_RULES_BEGIN)


@pytest.mark.asyncio
async def test_a_persons_text_is_kept(tmp_path):
    target = tmp_path / "AGENTS.md"
    target.write_text("Always answer in French.\n")
    await _write(target)
    await _write(target)
    text = target.read_text()
    assert text.startswith("Always answer in French.\n") and text.count(LIST_RULES_BEGIN) == 1


@pytest.mark.asyncio
async def test_a_file_that_cannot_be_read_is_left_alone(tmp_path):
    target = tmp_path / "AGENTS.md"
    target.write_text("Always answer in French.\n")

    async def broken(_name, _cmd, **_kw):
        return 1, "Error: websocket closed"

    await _write(target, run=broken)
    assert target.read_text() == "Always answer in French.\n"
