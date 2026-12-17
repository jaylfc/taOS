"""The recipient's model context window (moved out of agent_chat_router.py)."""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def recipient_window(state, agent: dict) -> tuple[int | None, int]:
    """(context window, reasoning reserve) from the recipient's model manifest; (None, 0) when unknown."""
    from tinyagentos.cluster.model_resolver import _find_model_manifest

    model_id = (agent or {}).get("model") or ""
    registry = getattr(state, "registry", None)
    if not model_id or registry is None:
        return None, 0
    try:
        manifest = _find_model_manifest(registry, model_id)
    except Exception:  # noqa: BLE001 - advisory lookup; an unknown window is reported by recall()
        logger.debug("model manifest lookup failed for %s", model_id, exc_info=True)
        return None, 0
    if manifest is None:
        return None, 0
    window = int(getattr(manifest, "context_window", 0) or 0) or None
    reserve = int(getattr(manifest, "reasoning_reserve", 0) or 0)
    return window, reserve
