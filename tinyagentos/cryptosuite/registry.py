"""The compiled registry: algorithms, the sealing suite, signature kinds,
device kinds and limits.

Everything here is a constant compiled into the controller (read-only
mappings, frozen rows). Nothing is read
from configuration, the environment or a server: a server that could lower
the minimum version or the required-algorithm table would hold a downgrade
lever. Changing a row is a code change with its own review.

Ids are never redefined: a new draft or a final RFC gets a NEW id.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

FORMAT_V: Final = 2
MIN_FORMAT_V: Final = 2  # no v1 signing or verification exists in this module


def version_ok(v) -> bool:
    """Accept MIN_FORMAT_V <= v <= FORMAT_V; refuse anything else."""
    return type(v) is int and MIN_FORMAT_V <= v <= FORMAT_V


@dataclass(frozen=True)
class AlgSpec:
    use: str  # "sig" or "kem"
    pub_len: int
    out_len: int  # signature length, or KEM ciphertext length
    cls: str  # "classical", "pq" or "hybrid"


ALGS: Final = MappingProxyType({
    "ed25519": AlgSpec("sig", 32, 64, "classical"),
    "ecdsa-p256-sha256": AlgSpec("sig", 65, 64, "classical"),
    "ml-dsa-65": AlgSpec("sig", 1952, 3309, "pq"),
    "xwing-d06": AlgSpec("kem", 1216, 1120, "hybrid"),
})
CLASSICAL_SIG_ALGS: Final = frozenset({"ed25519", "ecdsa-p256-sha256"})

# One sealing suite. `-d06` is provisional until the cross-library vector
# gate (Python, JavaScript, Rust) shows which draft they agree on.
SEAL_SUITE: Final = "hpke-xwing-d06-hkdfsha256-a256gcm"
SEAL_SUITES: Final = frozenset({SEAL_SUITE})

CUSTODIES: Final = frozenset({"hw", "os", "page"})

# Kind and purpose strings.
KIND_RE: Final = re.compile(r"[a-z0-9._-]{1,48}")


@dataclass(frozen=True)
class KindSpec:
    payload: str  # "tcj2" or "binary"
    page_may_sign: bool = False
    signer_kinds: frozenset | None = None  # None = every roster device kind


_DESKTOP_SERVER = frozenset({"desktop", "server"})

# Signature kinds (what a listed key may sign). Anything else is refused.
KINDS: Final = MappingProxyType({
    "device.possess": KindSpec("tcj2"),
    "device.endorse": KindSpec("tcj2"),
    "device.remove_request": KindSpec("tcj2"),
    "device.removed": KindSpec("tcj2"),
    "device.rotate": KindSpec("tcj2"),
    "token.request": KindSpec("tcj2"),
    "token.issuer": KindSpec("tcj2"),
    "payload.sign": KindSpec("tcj2"),
    "face.exchange": KindSpec("tcj2"),
    "face.keys.update": KindSpec("tcj2"),
    "channel.auth.v3": KindSpec("binary", page_may_sign=True),
    "ledger.entry": KindSpec("tcj2", signer_kinds=_DESKTOP_SERVER),
})

# Unsigned server markers in the roster log. Never signed, never counted as
# an endorsement.
MARKER_KINDS: Final = frozenset({"account.first_device", "account.recovery", "account.remove"})


@dataclass(frozen=True)
class DeviceRow:
    classical: str  # the one classical signing algorithm
    classical_custody: frozenset
    mldsa: str  # "required", "allowed" or "absent"
    kem: str  # "required" or "allowed"
    roster: bool  # True = account roster kind; False = engine device list only


_OS = frozenset({"os"})
_HW = frozenset({"hw"})

_DESKTOP_ROW = DeviceRow("ed25519", _OS, "required", "required", True)

# Compiled per-device-kind table. Each kind lists the shapes it may take; a
# key set must fit one of them exactly.
# desktop/laptop/server/kiosk: Ed25519 plus ML-DSA, both required (the
#   fail-closed choice; relaxing it is a one-row change).
# phone: a native app keeps P-256 in the secure chip, ML-DSA joins later by
#   rotation; a phone on a Linux base holds keys like a desktop.
# watch: P-256 in the secure chip; no ML-DSA.
# web: engine device list only (custody page), never the account roster.
DEVICE_TABLE: Final = MappingProxyType({
    "desktop": (_DESKTOP_ROW,),
    "laptop": (_DESKTOP_ROW,),
    "server": (_DESKTOP_ROW,),
    "kiosk": (_DESKTOP_ROW,),
    "phone": (DeviceRow("ecdsa-p256-sha256", _HW, "allowed", "required", True), _DESKTOP_ROW),
    "watch": (DeviceRow("ecdsa-p256-sha256", _HW, "absent", "required", True),),
    "web": (DeviceRow("ecdsa-p256-sha256", frozenset({"page"}), "absent", "allowed", False),),
})

# Limits.
MAX_KEYS: Final = 4
MAX_SIGS: Final = 4
MAX_KEYSET_BYTES: Final = 8 * 1024
MAX_STATEMENT_BYTES: Final = 24 * 1024
MAX_BINARY_PAYLOAD: Final = 64 * 1024
MAX_SEAL_PLAINTEXT: Final = 16 * 1024 * 1024  # larger data is chunked by the caller

# Domain-separation prefixes. Each derivation has its own; none reuses another.
SIG_PREFIX: Final = b"taos/sig/v2"
KID_PREFIX: Final = b"taos/kid/v1"
KSID_PREFIX: Final = b"taos/ksid/v1"
MAC_PREFIX: Final = b"taos/mac/v2"
HPKE_PREFIX: Final = b"taos/hpke/v1"
