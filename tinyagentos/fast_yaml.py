"""yaml.safe_load with the C reader when this Python has it: the same result, many times faster.

For files read in numbers, such as the manifests of the catalogue at every start.
"""
from __future__ import annotations

from typing import Any

import yaml

_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def load_yaml(text: str) -> Any:
    return yaml.load(text, Loader=_LOADER)
