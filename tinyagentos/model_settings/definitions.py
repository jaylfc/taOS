"""Built-in model setting definitions and the per-provider capability table.

Each setting carries the value kind, the accepted range, the factory default
(used when nothing is stored) and the set of provider prefixes that accept it
at call time. Providers that do not accept a setting will silently drop it
(per the OpenAI contract, unknown parameters are ignored), so a stored value
is still legal -- it just never reaches those backends.
"""
from __future__ import annotations

from dataclasses import dataclass

# Provider prefixes the gateway forwards to (tinyagentos.llm_gateway.forward).
FORWARDABLE_PROVIDERS = frozenset(
    {"openai", "openrouter", "deepseek", "ollama", "ollama_chat"}
)

# Providers known to honour each setting at call time. Anything not listed
# drops the parameter upstream (which is allowed -- the value stays stored).
_SETTING_PROVIDERS: dict[str, frozenset[str]] = {
    "temperature": frozenset({"openai", "openrouter", "deepseek", "ollama", "ollama_chat"}),
    "top_p": frozenset({"openai", "openrouter", "deepseek", "ollama", "ollama_chat"}),
    "max_tokens": frozenset({"openai", "openrouter", "deepseek", "ollama", "ollama_chat"}),
}


@dataclass(frozen=True)
class SettingDef:
    name: str
    kind: str  # "number" | "integer"
    minimum: float | int | None
    maximum: float | int | None
    default: float | int | None
    step: float | int | None
    unit: str = ""
    description: str = ""


SETTINGS: dict[str, SettingDef] = {
    "temperature": SettingDef(
        name="temperature",
        kind="number",
        minimum=0.0,
        maximum=2.0,
        default=0.7,
        step=0.1,
        unit="",
        description="Sampling temperature.",
    ),
    "top_p": SettingDef(
        name="top_p",
        kind="number",
        minimum=0.0,
        maximum=1.0,
        default=1.0,
        step=0.01,
        unit="",
        description="Nucleus sampling probability mass.",
    ),
    "max_tokens": SettingDef(
        name="max_tokens",
        kind="integer",
        minimum=1,
        maximum=4096,
        default=None,
        step=None,
        unit="tokens",
        description="Maximum number of tokens to generate.",
    ),
}


def setting_names() -> list[str]:
    return sorted(SETTINGS)


def setting_def(name: str) -> SettingDef | None:
    return SETTINGS.get(name)


def providers_for(name: str) -> frozenset[str]:
    """Provider prefixes that accept *name* at call time."""
    return _SETTING_PROVIDERS.get(name, frozenset())


def supports(name: str, provider: str) -> bool:
    return provider in providers_for(name)


def capability_table(provider: str) -> list[dict]:
    """The settings *provider* accepts, each with its range -- for a face to
    draw correct controls. Unknown providers return an empty table."""
    out = []
    for name in setting_names():
        defn = setting_def(name)
        if defn is None:
            continue
        out.append({
            "setting": name,
            "kind": defn.kind,
            "minimum": defn.minimum,
            "maximum": defn.maximum,
            "default": defn.default,
            "step": defn.step,
            "unit": defn.unit,
            "supported": supports(name, provider),
            "description": defn.description,
        })
    out.sort(key=lambda item: item["setting"])
    return out
