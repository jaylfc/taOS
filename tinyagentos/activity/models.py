"""Models as somebody would call them: "Opus", and "Opus 5.6" beside another Opus."""
from __future__ import annotations

import re

PREFIX = "model:"
_CLAUDE = re.compile(r"claude-(?P<old>\d+(?:-\d{1,2})?-)?(?P<family>[a-z]+)(?:-(?P<version>\d{1,2}(?:-\d{1,2})?))?(?:-\d{6,})?$")
_GEMINI = re.compile(
    r"gemini-(?P<version>\d[^-]*)-(?P<family>[a-z]+)"
    r"(?:-(?P<effort>none|low|medium|xhigh|high|max))?$"
)
_QWEN = re.compile(r"qwen(?P<version>\d+(?:\.\d+)?)(?:-(?P<build>.+))?$")
_MAX = 18


def _parts(model: str) -> tuple[str, str, str | None]:
    """(name, version, group). One group is one model: efforts and builds share it."""
    leaf = model.rsplit("/", 1)[-1]
    stem, colon, _tag = leaf.partition(":")
    if (found := _CLAUDE.match(stem)) is not None:
        version = (found["version"] or (found["old"] or "").rstrip("-")).replace("-", ".")
        return found["family"].capitalize(), version, None
    if colon:
        return stem[:_MAX], "", None
    if (found := _GEMINI.match(stem)) is not None:
        return found["family"].capitalize(), found["version"], f"gemini:{found['version']}:{found['family']}"
    # A coder line stays plain: instruct and base still need the id that tells them apart.
    if (found := _QWEN.match(stem)) is not None and "coder" not in (found["build"] or "").split("-"):
        return f"Qwen {found['version']}", "", f"qwen:{found['version']}"
    return stem[:_MAX], "", None


def _grows(ids: list[str], parts: dict[str, tuple[str, str, str | None]]) -> bool:
    """A shared label grows when it covers different models, not two efforts or two builds."""
    if len(ids) < 2:
        return False
    groups = []
    makers = []
    for model in ids:
        group = parts[model][2]
        if group is None:
            return True
        groups.append(group)
        makers.append(model.rpartition("/")[0])
    named = {maker for maker in makers if maker}
    return len(set(groups)) > 1 or len(named) > 1


def short_names(models: list[str]) -> dict[str, str]:
    """Short where that tells them apart, else with the tag, else the whole id."""
    parts = {model: _parts(model) for model in models}
    out: dict[str, str] = {}
    for model, (name, version, group) in parts.items():
        if group is None:
            alone = sum(1 for other in parts.values() if other[0] == name) == 1
            out[model] = name if alone or not version else f"{name} {version}"
        else:
            versions = {other[1] for other in parts.values() if other[2] and other[0] == name}
            out[model] = f"{name} {version}" if version and len(versions) > 1 else name
    for longer in (lambda model: model.rsplit("/", 1)[-1], lambda model: model):
        buckets: dict[str, list[str]] = {}
        for model, label in out.items():
            buckets.setdefault(label, []).append(model)
        out = {model: longer(model) if _grows(buckets[label], parts) else label for model, label in out.items()}
    return out
