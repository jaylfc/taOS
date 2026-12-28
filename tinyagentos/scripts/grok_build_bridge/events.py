"""Pure mapping: one grok reply onto taOS reply kinds.

``grok --output-format json`` returns one object per turn, so a turn maps to
exactly one ``final`` or one ``error`` (no deltas or tool frames yet; the
streaming formats are a follow-up).
"""
from __future__ import annotations

from .grok_cli import GrokReply


def map_grok_reply(reply: GrokReply) -> list[tuple[str, dict]]:
    if reply.ok:
        return [("final", {"content": reply.text})]
    if reply.timed_out:
        return [("error", {"error": reply.error})]
    return [("error", {"error": f"grok error: {reply.error}"})]
