"""What a deploy writes into an agent's ``AGENTS.md``."""
from __future__ import annotations

_TAOSMD_BEGIN = "<!-- taosmd:rules-begin -->"
_TAOSMD_END = "<!-- taosmd:rules-end -->"

def _splice_taosmd_block(existing: str, new_rules: str) -> str:
    """Insert or replace the taosmd-rules sentinel block in *existing*,
    preserving any user content outside the sentinels.

    Sentinels are HTML comments so they're invisible in rendered Markdown
    but trivial to find in raw text.  The pattern follows tools like
    pre-commit, direnv and nvm that manage a section inside user-editable
    files without silently blowing away the rest.

    Three cases:
      1. Sentinels present  → replace only the content between them.
      2. File empty/absent  → return only the sentinel-wrapped block.
      3. File exists, no sentinels → append block with a blank separator.
    """
    block = f"{_TAOSMD_BEGIN}\n{new_rules.rstrip()}\n{_TAOSMD_END}"
    if _TAOSMD_BEGIN in existing and _TAOSMD_END in existing:
        before, _, rest = existing.partition(_TAOSMD_BEGIN)
        _, _, after = rest.partition(_TAOSMD_END)
        return f"{before}{block}{after}"
    if not existing.strip():
        return block + "\n"
    return existing.rstrip() + "\n\n" + block + "\n"
