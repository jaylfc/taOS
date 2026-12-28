"""Mirror upstream ``reasoning`` into ``reasoning_content`` (moved out of forward.py)."""
from __future__ import annotations


def mirror_reasoning(target) -> bool:  # noqa: ANN001
    """Add ``reasoning_content`` (same text) beside upstream ``reasoning``.

    LiteLLM answered with ``reasoning_content``; OpenRouter-style upstreams
    send ``reasoning`` (+ ``reasoning_details``). Clients that read either
    (hermes, openclaw) are unaffected by the copy; a client that reads only
    ``reasoning_content`` keeps working after LiteLLM is gone. Upstream's own
    fields are left as they are and an upstream ``reasoning_content`` is never
    overwritten. Returns True when ``target`` was changed.
    """
    if not isinstance(target, dict) or "reasoning_content" in target:
        return False
    reasoning = target.get("reasoning")
    if not isinstance(reasoning, str) or not reasoning:
        return False
    target["reasoning_content"] = reasoning
    return True


def mirror_choices(body, field: str) -> bool:  # noqa: ANN001
    """``mirror_reasoning`` on ``choices[*][field]``; True if any changed."""
    changed = False
    if isinstance(body, dict):
        for choice in body.get("choices") or []:
            if isinstance(choice, dict) and mirror_reasoning(choice.get(field)):
                changed = True
    return changed
