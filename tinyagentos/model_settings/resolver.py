"""Validation and the effective (resolved) view of model settings.

Resolution precedence, most specific first: agent-level entry, then
channel-level entry, then per-model default, then the built-in default. The
winning entry determines ``value``, ``source`` and ``forced``; ``dropped_reason``
is set when the winning value would be dropped at call time because the
model's provider does not accept the setting.
"""
from __future__ import annotations

from tinyagentos.model_settings.definitions import SETTINGS, setting_def, supports
from tinyagentos.model_settings.store import ModelSettingsStore


def validate_setting(
    name: str, value: object, mode: str, provider: str | None
) -> str | None:
    """Return a human-readable validation error message, or None when valid.

    ``mode`` only matters for provider support: a forced setting must be
    accepted by the model's provider. Range and type are always checked.
    """
    defn = setting_def(name)
    if defn is None:
        return f"unknown setting {name!r}"
    if mode not in ("default", "forced"):
        return f"invalid mode {mode!r}: expected 'default' or 'forced'"
    if defn.kind == "integer":
        if isinstance(value, bool) or not isinstance(value, int):
            return f"{name} must be an integer"
    else:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return f"{name} must be a number"
    if defn.minimum is not None and value < defn.minimum:
        return f"{name} {value} is below the minimum {defn.minimum}"
    if defn.maximum is not None and value > defn.maximum:
        return f"{name} {value} exceeds the maximum {defn.maximum}"
    if mode == "forced" and provider is not None and not supports(name, provider):
        return f"{name} is not supported by the {provider} provider"
    return None


async def effective_settings(
    store: ModelSettingsStore,
    *,
    agent: str | None,
    channel: str | None,
    model: str | None,
    provider: str | None,
) -> dict[str, dict]:
    """Resolve every known setting for the given (agent, channel, model) triple.

    Returns ``{setting: {value, source, forced, dropped_reason}}``.
    """
    result: dict[str, dict] = {}
    agent_entries: dict[str, dict] = {}
    channel_entries: dict[str, dict] = {}
    model_entries: dict[str, dict] = {}
    if agent is not None:
        agent_entries = {e["setting"]: e for e in await store.list_agent_settings(agent)}
    if channel is not None:
        channel_entries = {e["setting"]: e for e in await store.list_channel_settings(channel)}
    if model is not None:
        model_entries = {e["setting"]: e for e in await store.list_model_defaults(model)}

    for name in sorted(SETTINGS):
        defn = setting_def(name)
        assert defn is not None
        entry = (
            agent_entries.get(name)
            or channel_entries.get(name)
            or model_entries.get(name)
        )
        if entry is None:
            result[name] = {
                "value": defn.default,
                "source": "default",
                "forced": False,
                "dropped_reason": None,
            }
            continue
        forced = entry.get("mode") == "forced"
        dropped_reason: str | None = None
        if provider is not None and not supports(name, provider):
            dropped_reason = (
                f"dropped by {provider}: setting {name!r} is not accepted upstream"
            )
        result[name] = {
            "value": entry.get("value"),
            "source": entry.get("source", "default"),
            "forced": forced,
            "dropped_reason": dropped_reason,
        }
    return result
