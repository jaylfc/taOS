"""The list-rule block spliced into AGENTS.md at deploy (tsk-2g3oow care 2).

Kept out of ``deployer.py`` so that baselined file does not grow: the deployer
imports ``splice_list_rules_block`` and calls it where it already splices the
taosmd rules. The block has its own sentinels, so it never collides with the
taosmd block or a person's template, and a second deploy replaces only the
content between them (idempotent: exactly once after a second start). The
person's text outside the sentinels is preserved, never changed.
"""

from __future__ import annotations

LIST_RULES_BEGIN = "<!-- taos:list-rules-begin -->"
LIST_RULES_END = "<!-- taos:list-rules-end -->"


def splice_list_rules_block(existing: str, new_rules: str) -> str:
    """Insert or replace the list-rules sentinel block in *existing*.

    Three cases:
      1. Sentinels present  -> replace only the content between them.
      2. File empty/absent  -> return only the sentinel-wrapped block.
      3. File exists, no sentinels -> append the block, person text untouched.
    """
    block = f"{LIST_RULES_BEGIN}\n{new_rules.rstrip()}\n{LIST_RULES_END}"
    if LIST_RULES_BEGIN in existing and LIST_RULES_END in existing:
        before, _, rest = existing.partition(LIST_RULES_BEGIN)
        _, _, after = rest.partition(LIST_RULES_END)
        return f"{before}{block}{after}"
    if not existing.strip():
        return block + "\n"
    return existing.rstrip() + "\n\n" + block + "\n"
