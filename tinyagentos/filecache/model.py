"""Entry states and the cache entry record."""
from __future__ import annotations

import time
from dataclasses import dataclass, field

PLACEHOLDER = "placeholder"
CACHED = "cached"
PINNED = "pinned"
LOCALLY_MODIFIED = "locally-modified"


@dataclass
class CacheEntry:
    path: str
    state: str = PLACEHOLDER
    size: int = 0
    mtime: float = 0.0
    hash: str = ""
    version: int = 0
    base_version: int | None = None
    accessed_at: float = field(default_factory=time.time)
    local_path: str | None = None
