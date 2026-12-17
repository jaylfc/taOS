"""Write the agent's bus-identity status where the controller can read it."""
from __future__ import annotations

import json
import time
from pathlib import Path

from ._atomic import atomic_write

STATUS_FILE = "kilo-identity.json"
REQUEST_FILE = "bus-request.json"


def write_status(state_dir: Path, state: str, message: str, online: bool) -> None:
    """Never receives the token: only a state word and a human message."""
    body = {"state": state, "message": message, "online": online, "ts": int(time.time())}
    atomic_write(Path(state_dir) / STATUS_FILE, json.dumps(body), 0o644)


def load_request_id(state_dir: Path) -> str:
    try:
        return json.loads((Path(state_dir) / REQUEST_FILE).read_text()).get("request_id", "")
    except (FileNotFoundError, ValueError):
        return ""


def save_request_id(state_dir: Path, request_id: str) -> None:
    atomic_write(Path(state_dir) / REQUEST_FILE, json.dumps({"request_id": request_id}), 0o644)
