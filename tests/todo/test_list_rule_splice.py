"""The list rule in AGENTS.md: malformed markers and deploys without taOSmd
(tsk-2g3oow review round 3)."""
from __future__ import annotations

import sys
from unittest.mock import AsyncMock, patch

import pytest

from tinyagentos.deployer import DeployRequest, deploy_agent
from tinyagentos.list_rules import (
    LIST_RULES_BEGIN as B,
    LIST_RULES_END as E,
    splice_list_rules_block,
)

MALFORMED = {
    "end_before_begin": f"HEAD\n{E}\nMIDDLE\n{B}\nTAIL\n",
    "missing_end": f"HEAD\n{B}\nMY OWN INSTRUCTIONS\n",
    "missing_begin": f"HEAD\n{E}\nTAIL\n",
    "two_pairs": f"HEAD\n{B}\nold\n{E}\nMINE\n{B}\nold\n{E}\nTAIL\n",
    "nested_begin": f"HEAD\n{B}\nMINE\n{B}\nold\n{E}\nTAIL\n",
}


@pytest.mark.parametrize("case", sorted(MALFORMED))
def test_malformed_markers_lose_nothing_twice_in_a_row(case):
    original = MALFORMED[case]
    once = splice_list_rules_block(original, "THE RULE")
    twice = splice_list_rules_block(once, "THE RULE")
    assert once == original
    assert twice == original


async def _deploy(tmp_path, *, memory_mode: str, taosmd, framework="openclaw") -> list[str]:
    pushed: list[str] = []

    async def push(_container, src, dst):
        if dst.endswith("AGENTS.md"):
            with open(src) as handle:
                pushed.append(handle.read())
        return 0, ""

    async def run(_name, cmd, **_kw):
        line = " ".join(cmd)
        if "hostname -I" in line:
            return 0, "10.0.0.5"
        if "cat" in line and "AGENTS.md" in line:
            return 0, "MY OWN NOTES\n"
        return 0, "ok"

    with patch.dict(sys.modules, {"taosmd": taosmd}), \
         patch("tinyagentos.deployer.create_container", new_callable=AsyncMock,
               return_value={"success": True, "name": "taos-agent-r"}), \
         patch("tinyagentos.deployer.exec_in_container", side_effect=run), \
         patch("tinyagentos.deployer.push_file", side_effect=push), \
         patch("tinyagentos.deployer.add_proxy_device", new_callable=AsyncMock,
               return_value={"success": True, "output": ""}), \
         patch("tinyagentos.deployer.is_image_present", new_callable=AsyncMock,
               return_value=False):
        result = await deploy_agent(DeployRequest(
            name="r", framework=framework, model=None, data_dir=tmp_path,
            extra_config={"agent_controller_port": 6972}, memory_mode=memory_mode))
    assert result["success"] is True, result
    return pushed


def _taosmd(rules):
    import types

    module = types.ModuleType("taosmd")
    if rules is not None:
        module.agent_rules = rules
    return module


def _broken():
    raise RuntimeError("no rules today")


@pytest.mark.asyncio
@pytest.mark.parametrize("memory_mode,rules", [
    ("framework", lambda: "MEMORY RULES"),
    ("both", None),
    ("both", "absent-module"),
    ("both", _broken),
], ids=["framework-memory", "no-helper", "no-taosmd", "helper-raises"])
async def test_the_list_rule_goes_in_without_the_memory_block(tmp_path, memory_mode, rules):
    module = None if rules == "absent-module" else _taosmd(rules)
    pushed = await _deploy(tmp_path, memory_mode=memory_mode, taosmd=module)
    assert len(pushed) == 1, pushed
    assert B in pushed[0] and pushed[0].startswith("MY OWN NOTES")
    assert "taosmd:rules-begin" not in pushed[0]
