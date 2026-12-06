"""Write the agent's bus-identity status where the controller can read it."""
from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path

STATUS_FILE = "kilo-identity.json"
REQUEST_FILE = "bus-request.json"


def _atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".st-")
    with os.fdopen(fd, "w") as fh:
        fh.write(text)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def write_status(state_dir: Path, state: str, message: str, online: bool) -> None:
    """Never receives the token: only a state word and a human message."""
    body = {"state": state, "message": message, "online": online, "ts": int(time.time())}
    _atomic(Path(state_dir) / STATUS_FILE, json.dumps(body))


def load_request_id(state_dir: Path) -> str:
    try:
        return json.loads((Path(state_dir) / REQUEST_FILE).read_text()).get("request_id", "")
    except (FileNotFoundError, ValueError):
        return ""


def save_request_id(state_dir: Path, request_id: str) -> None:
    _atomic(Path(state_dir) / REQUEST_FILE, json.dumps({"request_id": request_id}))
