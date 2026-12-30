"""What a deploy writes into an agent's ``AGENTS.md``.

Frameworks in ``agent_git.AGENTS_MD_PATHS`` pick the file up on every turn (per
the taosmd contract, issue #378). Each block sits between its own HTML comment
sentinels, so whatever a person wrote outside them is preserved.
"""
from __future__ import annotations

import logging
import os
import tempfile

from tinyagentos.list_rules import splice_list_rules_block
from tinyagentos.prompt_assembly import AGENT_LIST_RULE

logger = logging.getLogger(__name__)

_TAOSMD_BEGIN = "<!-- taosmd:rules-begin -->"
_TAOSMD_END = "<!-- taosmd:rules-end -->"


def _splice_taosmd_block(existing: str, new_rules: str) -> str:
    """Insert or replace the taosmd-rules sentinel block in *existing*,
    preserving any user content outside the sentinels.

    Sentinels are HTML comments so they're invisible in rendered Markdown
    but trivial to find in raw text.  The pattern follows tools like
    pre-commit, direnv and nvm that manage a section inside user-editable
    files without silently blowing away the rest.

    Four cases:
      1. Sentinels present  → replace only the content between them.
      2. File empty/absent  → return only the sentinel-wrapped block.
      3. Exactly one sentinel  → cut short by hand or by a write that stopped:
         the file stays as it is. A second block would double the half one and
         could swallow the person's own text at the next deploy.
      4. File exists, no sentinels → append block with a blank separator.
    """
    block = f"{_TAOSMD_BEGIN}\n{new_rules.rstrip()}\n{_TAOSMD_END}"
    if _TAOSMD_BEGIN in existing and _TAOSMD_END in existing:
        before, _, rest = existing.partition(_TAOSMD_BEGIN)
        _, _, after = rest.partition(_TAOSMD_END)
        return f"{before}{block}{after}"
    if not existing.strip():
        return block + "\n"
    if _TAOSMD_BEGIN in existing or _TAOSMD_END in existing:
        logger.warning(
            "AGENTS.md has only one of the two taosmd markers; the file stays as "
            "it is. Remove the marker by hand and deploy again."
        )
        return existing
    return existing.rstrip() + "\n\n" + block + "\n"


def _memory_rules(framework: str, agent_name: str) -> str:
    """The taosmd rules for this agent, or "" when taosmd cannot supply them."""
    try:
        import taosmd

        agent_rules = getattr(taosmd, "agent_rules", None)
        if callable(agent_rules):
            return agent_rules().replace("<your-agent-name>", agent_name)
    except ImportError:
        logger.warning("%s: taosmd not installed, no taosmd rules in AGENTS.md", framework)
    except Exception:
        logger.exception("%s: taosmd rules failed", framework)
    return ""


async def write_agents_md(framework: str, container_name: str, agent_name: str, *,
                          target_path: str, with_memory: bool, run, push) -> None:
    """Splice the blocks into the container's AGENTS.md. Never raises.

    ``memory_mode='framework'`` opts out of taOSmd (``with_memory`` False): the
    memory block is then neither added nor touched. The list rule always goes in.
    """
    try:
        # Only a file that is not there counts as empty: after a failed read,
        # writing would replace text a person put in it.
        code, content = await run(container_name, [
            "sh", "-c", 'if [ -e "$1" ] || [ -L "$1" ]; then cat -- "$1"; fi', "sh", target_path])
        if code != 0:
            logger.warning("%s: could not read AGENTS.md (rc=%s), left as it is: %s",
                           framework, code, content[-200:])
            return
        rules = _memory_rules(framework, agent_name) if with_memory else ""
        if rules:
            content = _splice_taosmd_block(content, rules)
        content = splice_list_rules_block(content, AGENT_LIST_RULE)
        handle = tempfile.NamedTemporaryFile("w", suffix=".md", delete=False)
        try:
            with handle:
                handle.write(content)
            code, output = await push(container_name, handle.name, target_path)
        finally:
            os.unlink(handle.name)
        if code != 0:
            logger.warning("%s: failed to push AGENTS.md (rc=%s): %s",
                           framework, code, output[-200:])
        else:
            logger.info("%s: pushed AGENTS.md to %s", framework, target_path)
    except Exception:
        logger.exception("%s: AGENTS.md injection failed", framework)
