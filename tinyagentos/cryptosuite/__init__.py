"""Shared agile crypto formats (Q01): one key list, one signing frame, one
sealing suite. Format reference: docs/specs/cryptosuite-v2.md.

Importing this package fails with CryptosuiteUnavailable when the installed
`cryptography` library cannot seal and open with the hybrid KEM, so no
caller can ever run a classical-only sealing path by accident.
"""
from __future__ import annotations

from .errors import CryptosuiteError, CryptosuiteUnavailable
from .seal import KemPrivateKey, hpke_info, open_sealed, require_hybrid_kem, seal

require_hybrid_kem()

from .algs import kid_for  # noqa: E402
from .frame import (  # noqa: E402
    Signer,
    frame_bytes,
    verify_framed,
    verify_framed_binary,
    verify_possession,
)
from .keyset import KeySet, key_entry, ksid_for  # noqa: E402
from .mac import confirm_mac, key_mac, mac_equal  # noqa: E402
from .policy import check_device_policy, check_rotation, check_signer_rights  # noqa: E402
from .registry import (  # noqa: E402
    ALGS,
    DEVICE_TABLE,
    FORMAT_V,
    KINDS,
    MARKER_KINDS,
    MIN_FORMAT_V,
    SEAL_SUITE,
    SEAL_SUITES,
)
from .statements import ZERO_HEAD, check_chain, check_statement, entry_hash, make_marker  # noqa: E402
from .tcj2 import b64u_decode, b64u_encode, tcj2_decode, tcj2_encode  # noqa: E402

__all__ = [
    "ALGS", "DEVICE_TABLE", "FORMAT_V", "KINDS", "MARKER_KINDS", "MIN_FORMAT_V",
    "SEAL_SUITE", "SEAL_SUITES", "ZERO_HEAD",
    "CryptosuiteError", "CryptosuiteUnavailable", "KemPrivateKey", "KeySet", "Signer",
    "b64u_decode", "b64u_encode", "check_chain", "check_device_policy", "check_rotation",
    "check_signer_rights", "check_statement", "confirm_mac", "entry_hash", "frame_bytes",
    "hpke_info", "key_entry", "key_mac", "kid_for", "ksid_for", "mac_equal", "make_marker",
    "open_sealed", "require_hybrid_kem", "seal", "tcj2_decode", "tcj2_encode",
    "verify_framed", "verify_framed_binary", "verify_possession",
]
