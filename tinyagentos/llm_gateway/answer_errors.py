"""Whether a backend's answer, or a chunk of its stream, says that it failed."""
from __future__ import annotations

from typing import Any


def _choices(data: dict) -> list:
    choices = data.get("choices")
    return [c for c in choices if isinstance(c, dict)] if isinstance(choices, list) else []


def body_failed(data: dict) -> bool:
    """A whole answer that carries an error, in the body or in any choice."""
    return bool(data.get("error")) or any(c.get("error") for c in _choices(data))


def chunk_failed(chunk: Any) -> bool:
    """A stream chunk with an error, or a choice with an error or finish_reason "error"."""
    if not isinstance(chunk, dict):
        return False
    return bool(chunk.get("error")) or any(
        c.get("error") or c.get("finish_reason") == "error" for c in _choices(chunk))
