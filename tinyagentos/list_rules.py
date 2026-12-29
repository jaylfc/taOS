"""The list-rule block spliced into AGENTS.md at deploy (tsk-2g3oow care 2).

Kept out of ``deployer.py`` so that baselined file does not grow: the deployer
imports ``splice_list_rules_block`` and calls it where it already splices the
taosmd rules. The block has its own sentinels, so it never collides with the
taosmd block or a person's template, and a second deploy replaces only the
content between them (idempotent: exactly once after a second start). The
person's text outside the sentinels is preserved, never changed.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

LIST_RULES_BEGIN = "<!-- taos:list-rules-begin -->"
LIST_RULES_END = "<!-- taos:list-rules-end -->"


def splice_list_rules_block(existing: str, new_rules: str) -> str:
    """Insert or replace the list rule block, keeping all other text.

    One begin marker followed by one end marker: only what is between them is
    replaced. No marker: the block is appended. Anything else (an end before its
    begin, a marker without its partner, two blocks) cannot be told apart from a
    person's own text, so the file is returned unchanged and a warning logged.
    """
    block = f"{LIST_RULES_BEGIN}\n{new_rules.rstrip()}\n{LIST_RULES_END}"
    begins = existing.count(LIST_RULES_BEGIN)
    ends = existing.count(LIST_RULES_END)
    if not begins and not ends:
        if not existing.strip():
            return block + "\n"
        return existing.rstrip() + "\n\n" + block + "\n"
    if begins == ends == 1 and existing.index(LIST_RULES_BEGIN) < existing.index(LIST_RULES_END):
        before, _, rest = existing.partition(LIST_RULES_BEGIN)
        _, _, after = rest.partition(LIST_RULES_END)
        return f"{before}{block}{after}"
    logger.warning(
        "AGENTS.md has unpaired list-rule markers (%d begin, %d end): left unchanged",
        begins, ends,
    )
    return existing
