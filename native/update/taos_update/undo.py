# SPDX-License-Identifier: AGPL-3.0-or-later
"""What "Go back" reads out of the undo folders: what one change replaced, or several in a row."""
from . import files, session
from .config import Config


def of(previous: dict):
    """The change, or changes (oldest first), between what is installed now and `previous`."""
    return previous.get("undos") or previous["undo"]


def earlier(cfg: Config, txns) -> tuple:
    """(files outside the version folders, session step) that put back what the changes `txns` replaced."""
    desired, sessions = {}, []
    for txn in reversed([txns] if isinstance(txns, str) else txns):      # the oldest copy wins
        saved = cfg.state_dir / "undo" / txn
        record = files.read_json(saved / "outside.json", {})
        desired.update({rel: (saved / "files" / rel if existed else None) for rel, existed in record.items()})
        if (saved / "session.json").is_file():
            sessions.insert(0, saved)
    return desired, session.Restore(cfg, *sessions) if sessions else None
