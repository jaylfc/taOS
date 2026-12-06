"""Store the agent's registry token in a 0600 file; never log it."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

TOKEN_FILE = "bus.token"
ENV_NAME = "TAOS_AGENT_TOKEN"
DEFAULT_DIR = Path("/root/.config/taos")


def save_token(state_dir: Path, token: str) -> Path:
    """Write the token atomically with mode 0600 (mkstemp is 0600 from birth)."""
    state_dir = Path(state_dir)
    state_dir.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=state_dir, prefix=".bus-token-")
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write(token)
        os.chmod(tmp, 0o600)
        dest = state_dir / TOKEN_FILE
        os.replace(tmp, dest)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return dest


def load_token(state_dir: Path, env: dict | None = None) -> str:
    """The stored token, else the deploy-time env token (persisted 0600). '' if none."""
    env = os.environ if env is None else env
    path = Path(state_dir) / TOKEN_FILE
    try:
        stored = path.read_text().strip()
    except FileNotFoundError:
        stored = ""
    if stored:
        return stored
    fresh = (env.get(ENV_NAME) or "").strip()
    if fresh:
        save_token(state_dir, fresh)
    return fresh
