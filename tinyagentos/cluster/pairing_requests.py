"""What a worker or an admin sends to pair, and the names a worker may not take."""
from __future__ import annotations

from pydantic import BaseModel

# The words that already mean the controller, or the computer itself, wherever a
# machine is named. A worker under one of them could not be told apart.
RESERVED_NAMES = frozenset({"local", "controller", "localhost"})


def reserved_name_reason(name: str) -> str | None:
    """Why a worker may not pair under this name, or None if it may."""
    word = name.strip().lower()
    if word not in RESERVED_NAMES:
        return None
    return f'"{word}" is a reserved name. Give this computer another name and pair it again.'


class PairingAnnounce(BaseModel):
    name: str
    url: str
    platform: str = ""
    code_hash: str


class PairingConfirm(BaseModel):
    name: str
    code: str


class PairingClaim(BaseModel):
    name: str
    code: str


class PairingIdentityProof(BaseModel):
    nonce: str
