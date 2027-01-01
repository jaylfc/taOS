"""TCJ2: the canonical bytes every signed object is made of, and canonical
unpadded base64url.

TCJ2 is restricted JSON chosen so that no encoder ever needs an escape and
code-unit order equals byte order in every language:
- objects, arrays, strings and integers only (no float, bool or null);
- integers within +/- (2^53 - 1);
- keys match [a-z0-9_]{1,32}, sorted bytewise, no duplicates, no whitespace;
- string values are printable ASCII 0x20..0x7E without `"` and `\\`.

Decoding is strict: parse, then re-encode and require byte equality with the
input. Anything that does not re-encode to itself is refused.
"""
from __future__ import annotations

import base64
import json
import re

from .errors import refuse

MAX_INT = 2**53 - 1
MAX_DEPTH = 16
_KEY_RE = re.compile(r"[a-z0-9_]{1,32}")
_B64U_RE = re.compile(r"[A-Za-z0-9_-]*")


def _check_str(s: str, code: str) -> None:
    for ch in s:
        o = ord(ch)
        if o < 0x20 or o > 0x7E or ch in '"\\':
            raise refuse(code, "string values are printable ASCII without quote or backslash")


def _check(v, depth: int) -> None:
    if depth > MAX_DEPTH:
        raise refuse("tcj2_depth", "nesting too deep")
    if isinstance(v, bool) or v is None or isinstance(v, float):
        raise refuse("tcj2_type", "only object, array, string and integer are allowed")
    if isinstance(v, int):
        if not -MAX_INT <= v <= MAX_INT:
            raise refuse("tcj2_range", "integer outside +/- (2^53 - 1)")
    elif isinstance(v, str):
        _check_str(v, "tcj2_string")
    elif isinstance(v, list):
        for item in v:
            _check(item, depth + 1)
    elif isinstance(v, dict):
        for k, item in v.items():
            if not isinstance(k, str) or not _KEY_RE.fullmatch(k):
                raise refuse("tcj2_key", "keys match [a-z0-9_]{1,32}")
            _check(item, depth + 1)
    else:
        raise refuse("tcj2_type", f"type {type(v).__name__} is not allowed")


def tcj2_encode(obj: dict) -> bytes:
    """Encode a TCJ2 object. The top level must be an object."""
    if not isinstance(obj, dict):
        raise refuse("tcj2_type", "the top level is an object")
    _check(obj, 0)
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def _no_dupes(pairs):
    seen = {}
    for k, v in pairs:
        if k in seen:
            raise refuse("tcj2_duplicate", f"duplicate key {k!r}")
        seen[k] = v
    return seen


def _no_float(_s):
    raise refuse("tcj2_type", "floats are not allowed")


def _no_constant(_s):
    raise refuse("tcj2_type", "NaN and Infinity are not allowed")


def tcj2_decode(data: bytes, max_len: int = 1 << 20) -> dict:
    """Strict-parse TCJ2 bytes. Refuses anything that does not re-encode to
    exactly the bytes received."""
    if not isinstance(data, (bytes, bytearray)):
        raise refuse("tcj2_type", "bytes expected")
    if len(data) > max_len:
        raise refuse("too_large", f"over {max_len} bytes")
    if any(b > 0x7E or b < 0x20 for b in data):
        raise refuse("tcj2_ascii", "TCJ2 bytes are printable ASCII")
    if _depth(data) > MAX_DEPTH:
        raise refuse("tcj2_depth", "nesting too deep")
    try:
        obj = json.loads(
            data.decode("ascii"),
            object_pairs_hook=_no_dupes,
            parse_float=_no_float,
            parse_constant=_no_constant,
        )
    except RecursionError:
        raise refuse("tcj2_depth", "nesting too deep") from None
    except ValueError as exc:
        if hasattr(exc, "code"):
            raise
        raise refuse("tcj2_parse", "not valid JSON") from None
    if not isinstance(obj, dict):
        raise refuse("tcj2_type", "the top level is an object")
    _check(obj, 0)
    if tcj2_encode(obj) != bytes(data):
        raise refuse("tcj2_noncanonical", "bytes are not the canonical encoding")
    return obj


def _depth(data: bytes) -> int:
    """Bracket depth outside strings; a pre-check so the parser never recurses deeply."""
    depth = best = 0
    in_str = False
    for b in data:
        if b == 0x22:
            in_str = not in_str
        elif not in_str and b in (0x5B, 0x7B):
            depth += 1
            best = max(best, depth)
        elif not in_str and b in (0x5D, 0x7D):
            depth -= 1
    return best


def b64u_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def b64u_decode(text: str) -> bytes:
    """Canonical unpadded base64url: no padding, no other alphabet, and the
    unused trailing bits must be zero (checked by re-encoding)."""
    if not isinstance(text, str) or not _B64U_RE.fullmatch(text) or len(text) % 4 == 1:
        raise refuse("bad_encoding", "not canonical unpadded base64url")
    raw = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    if b64u_encode(raw) != text:
        raise refuse("bad_encoding", "not canonical unpadded base64url")
    return raw
