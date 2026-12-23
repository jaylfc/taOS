"""Models as somebody would call them: "Opus", and "Opus 5.6" beside another Opus."""
from __future__ import annotations

import re

PREFIX = "model:"
_CLAUDE = re.compile(r"claude-(?P<old>\d+(?:-\d{1,2})?-)?(?P<family>[a-z]+)(?:-(?P<version>\d{1,2}(?:-\d{1,2})?))?(?:-\d{6,})?$")
_MAX = 18


def _parts(model: str) -> tuple[str, str]:
    name = model.rsplit("/", 1)[-1].split(":", 1)[0]
    if (m := _CLAUDE.match(name)) is None:
        return name[:_MAX], ""
    return m["family"].capitalize(), (m["version"] or (m["old"] or "").rstrip("-")).replace("-", ".")


def short_names(models: list[str]) -> dict[str, str]:
    parts = {m: _parts(m) for m in models}
    out = {}
    for model, (name, version) in parts.items():
        alone = sum(1 for other in parts.values() if other[0] == name) == 1
        out[model] = name if alone or not version else f"{name} {version}"
    return out
