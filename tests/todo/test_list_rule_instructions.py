"""tsk-2g3oow care item 2: the list rule reaches every kind of agent, once.

The rule (the card's words): add every request, error and change request at
once with the person's own words; check it against the list and earlier
decisions; if they conflict, ask; work from the top; done only with proof;
never drop one silently.

It must go into the instructions of every kind of agent EXACTLY ONCE, also
after a second start, and existing agents get it at their next start. Nothing
a person wrote in those instructions may be changed or lost.

Two surfaces carry it (both existing):
- ``prompt_assembly.assemble_system_prompt``: the runtime backstop, assembled
  every turn for every agent, so an EXISTING agent gets it at its next start
  with no redeploy. The rule is a fixed block, so it appears once by
  construction, and the agent's own text (soul_md / agent_md) is kept after it.
- ``deployer._splice_list_rules_block``: the sentinel-aware splice into
  AGENTS.md at deploy (openclaw / hermes), idempotent across a second deploy,
  preserving the person's text before and after the block.
"""

from __future__ import annotations

from types import SimpleNamespace


# ---------------------------------------------------------------------------
# The rule constant: present, short, and stable.
# ---------------------------------------------------------------------------

def test_rule_constant_exists_and_is_short():
    from tinyagentos import prompt_assembly as pa

    rule = getattr(pa, "AGENT_LIST_RULE", "")
    assert rule.strip(), "prompt_assembly must define AGENT_LIST_RULE"
    # short: a handful of sentences, not an essay.
    assert len(rule) < 1200, "the rule must stay short"
    # carries the card's six beats.
    for beat in ("own words", "conflict", "top", "proof", "silently"):
        assert beat in rule.lower(), f"rule missing the beat: {beat!r}"


# ---------------------------------------------------------------------------
# prompt_assembly: every agent gets it exactly once, own text kept.
# ---------------------------------------------------------------------------

def test_assemble_includes_the_rule_for_a_plain_agent():
    from tinyagentos import prompt_assembly as pa

    agent = SimpleNamespace(slug="x", memory_plugin="none",
                            soul_md="", agent_md="")
    prompt = pa.assemble_system_prompt(agent)
    assert pa.AGENT_LIST_RULE in prompt


def test_rule_appears_exactly_once_even_when_agent_md_repeats_nothing():
    from tinyagentos import prompt_assembly as pa

    agent = SimpleNamespace(slug="x", memory_plugin="none",
                            soul_md="be kind", agent_md="")
    prompt = pa.assemble_system_prompt(agent)
    assert prompt.count(pa.AGENT_LIST_RULE) == 1, "the rule must appear once"


def test_person_text_before_and_after_is_kept():
    """Care item 2: nothing a person wrote may be changed or lost."""
    from tinyagentos import prompt_assembly as pa

    agent = SimpleNamespace(slug="x", memory_plugin="none",
                            soul_md="MY SOUL TEXT", agent_md="MY AGENT TEXT")
    prompt = pa.assemble_system_prompt(agent)
    assert "MY SOUL TEXT" in prompt
    assert "MY AGENT TEXT" in prompt
    assert pa.AGENT_LIST_RULE in prompt


def test_rule_is_idempotent_across_two_assemblies():
    """Assembling twice (two turns / two starts) yields the same single rule."""
    from tinyagentos import prompt_assembly as pa

    agent = SimpleNamespace(slug="x", memory_plugin="none",
                            soul_md="", agent_md="")
    first = pa.assemble_system_prompt(agent)
    second = pa.assemble_system_prompt(agent)
    assert first == second
    assert first.count(pa.AGENT_LIST_RULE) == 1


# ---------------------------------------------------------------------------
# deployer: the sentinel splice into AGENTS.md, idempotent, text preserved.
# ---------------------------------------------------------------------------

def test_splice_list_rules_wraps_in_sentinels():
    from tinyagentos.list_rules import splice_list_rules_block

    out = splice_list_rules_block("", "THE RULE")
    assert "list-rules-begin" in out and "list-rules-end" in out
    assert "THE RULE" in out


def test_splice_list_rules_idempotent_second_start():
    """A second deploy (second start) does not duplicate the block."""
    from tinyagentos.list_rules import splice_list_rules_block

    first = splice_list_rules_block("", "THE RULE")
    second = splice_list_rules_block(first, "THE RULE")
    assert second.count("list-rules-begin") == 1
    assert second.count("THE RULE") == 1


def test_splice_list_rules_preserves_person_text_before_and_after():
    """Care item 2: a person's own text before AND after the block is kept."""
    from tinyagentos.list_rules import splice_list_rules_block

    existing = "MY HEADER TEXT\n\n<!-- taos:list-rules-begin -->\nOLD\n<!-- taos:list-rules-end -->\n\nMY FOOTER TEXT"
    out = splice_list_rules_block(existing, "THE RULE")
    assert "MY HEADER TEXT" in out
    assert "MY FOOTER TEXT" in out
    assert "THE RULE" in out
    assert "OLD" not in out  # the block content was replaced, not stacked
    assert out.count("list-rules-begin") == 1


def test_splice_list_rules_appends_when_no_sentinels_present():
    """A file with a person's text but no sentinels gets the block appended,
    their text untouched."""
    from tinyagentos.list_rules import splice_list_rules_block

    existing = "ALL MY OWN NOTES\nDO NOT TOUCH"
    out = splice_list_rules_block(existing, "THE RULE")
    assert "ALL MY OWN NOTES" in out
    assert "DO NOT TOUCH" in out
    assert "list-rules-begin" in out
    assert out.startswith("ALL MY OWN NOTES")


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])