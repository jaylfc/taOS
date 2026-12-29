"""Shared validation limits for worker-hosted service manifests and heartbeats."""
from __future__ import annotations

import re

SERVICE_ID_RE = re.compile(r"^svc-[a-z0-9-]{1,60}$")
MAX_SERVICES_PER_HEARTBEAT = 64
MAX_LABEL_LEN = 80
MAX_KIND_LEN = 40
MAX_LIST_ITEMS = 16
MAX_ITEM_LEN = 80


def valid_utf8(s: str) -> bool:
    try:
        s.encode("utf-8")
        return True
    except UnicodeEncodeError:
        return False
