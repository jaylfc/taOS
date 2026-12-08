"""Store the agent's registry token in a 0600 file; never log it."""
from __future__ import annotations

import os
from pathlib import Path

from ._atomic import atomic_write

TOKEN_FILE = "bus.token"
ENV_NAME = "TAOS_AGENT_TOKEN"
DEFAULT_DIR = Path("/root/.config/taos")


def save_token(state_dir: Path, token: str) -> Path:
    """Write the token durably and atomically with mode 0600."""
    dest = Path(state_dir) / TOKEN_FILE
    atomic_write(dest, token, 0o600)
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
