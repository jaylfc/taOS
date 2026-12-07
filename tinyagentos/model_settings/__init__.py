"""Model settings engine: per-agent, per-chat and per-model defaults for LLM
sampling parameters (temperature, top_p, ...), the effective view that resolves
which setting wins for a given (agent, chat, model) triple, gateway apply of
forced settings, and an audit log of every change.

Cards:
  tsk-dyhnic -- the engine (this package).
  tsk-2xsqcw -- the HTTP API and taosctl command group over this engine.
"""
from __future__ import annotations

from tinyagentos.model_settings.store import ModelSettingsStore
from tinyagentos.model_settings.resolver import effective_setting, effective_settings
from tinyagentos.model_settings.gateway import apply_forced_settings

__all__ = [
    "ModelSettingsStore",
    "effective_setting",
    "effective_settings",
    "apply_forced_settings",
]
