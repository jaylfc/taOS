"""Which config keys hold a secret, for every file that leaves the box.

Shared by the backup download and the settings export (see ``secret_scrub``
for text). Wrong towards hiding: a hidden setting is typed in again, a missed
key is lost to whoever gets the file. Names are matched by whole words
(``monkey`` is not a ``key``), singular and plural, snake, kebab and camel.
"""
from __future__ import annotations

import re
from typing import Any

from tinyagentos.log_redaction import _SENSITIVE_KEYS

_BASE = {k.lower().replace("-", "_") for k in _SENSITIVE_KEYS} | {
    "key", "pin", "hash", "salt", "pass", "pwd", "pw", "passcode", "otp", "totp",
    "mnemonic", "sig", "signature", "dsn", "pat", "creds", "apitoken",
}
SECRET_WORDS = frozenset(_BASE | {w + "s" for w in _BASE} | {"hashes"})
# Written without a separator: hfToken splits, "hftoken" and "sshkey" do not.
_ENDINGS = re.compile(r"(?:token|secret|password|passwd|passphrase|credential"
                      r"|(?:api|access|secret|private|auth|ssh|license|encryption|signing)key)s?$")
# A number under one of these is a size or a time (max_tokens, session_ttl).
_MEASURES = frozenset({
    "max", "min", "num", "total", "context", "budget", "limit", "limits", "count", "ttl",
    "timeout", "expiry", "expires", "seconds", "minutes", "hours", "days", "size", "length",
    "window", "interval", "age", "rate", "per",
})
_CAMEL_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_NON_WORD_RE = re.compile(r"[^A-Za-z0-9]+")

# Values that name a locale, a zone or a terminal and cannot be a credential.
_ENV_KEEP = frozenset({"LANG", "LANGUAGE", "TZ", "TERM"})
_HEADER_KEEP = frozenset({"accept", "accept_encoding", "accept_language", "cache_control",
                          "content_type", "user_agent"})
_ADDRESS_WORDS = frozenset({"url", "urls", "uri", "uris", "endpoint", "endpoints", "address",
                            "addr", "link", "href", "host", "hostname", "target"})


def key_words(key: str) -> list[str]:
    words: list[str] = []
    for part in _NON_WORD_RE.split(key):
        words.extend(w.lower() for w in _CAMEL_RE.split(part) if w)
    return words


def is_secret_key(key: str) -> bool:
    words = key_words(key)
    if "_".join(words) in SECRET_WORDS or any(w in SECRET_WORDS or _ENDINGS.search(w) for w in words):
        return True
    return any(f"{a}_{b}" in SECRET_WORDS for a, b in zip(words, words[1:]))


def env_name_ok(name: str) -> bool:
    """True for the few variables whose value may be shown."""
    return name in _ENV_KEEP or (name.startswith("LC_") and name.isupper())


def header_name_ok(name: str) -> bool:
    return "_".join(key_words(name)) in _HEADER_KEEP


# --- where a value stands decides how it is read ---------------------------
# "" plain, "secret" hidden whole, "env"/"headers" name-value pairs of which
# only known-safe names keep their value, "webhooks" addresses are the secret.

def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def place_of(place: str, key: str, value: Any) -> str:
    """The place of *value*, found under *key* in a mapping at *place*."""
    if place == "secret":
        return "secret"
    if place == "env":
        return "" if env_name_ok(key) else "secret"
    if place == "headers":
        return "" if header_name_ok(key) else "secret"
    words = key_words(key)
    nested = isinstance(value, (dict, list, tuple))
    if is_secret_key(key):
        return "" if _is_number(value) and _MEASURES.intersection(words) else "secret"
    if "webhook" in words or "webhooks" in words:
        return "webhooks" if nested else "secret"
    if place == "webhooks":
        return "secret" if not nested and _ADDRESS_WORDS.intersection(words) else "webhooks"
    last = words[-1] if words else ""
    joined = "_".join(words)
    if last in ("env", "envs", "environ", "environment", "environments", "envvars") or joined in (
            "env_vars", "env_variables", "environment_variables", "environment_vars"):
        return "env" if nested or (isinstance(value, str) and "=" in value) else ""
    if last in ("header", "headers"):
        return "headers" if nested or (isinstance(value, str) and ":" in value) else ""
    return ""


def pair_name_field(mapping: dict) -> str | None:
    """The field naming the pair in ``{"name": "API_KEY", "value": "..."}``."""
    if "value" not in mapping:
        return None
    return next((f for f in ("name", "key", "header", "variable", "var")
                 if isinstance(mapping.get(f), str)), None)


def places_in_mapping(place: str, mapping: dict) -> dict:
    """The place of every value of *mapping*, by its key."""
    named = pair_name_field(mapping) if place != "secret" else None
    out = {}
    for key, value in mapping.items():
        if named and key == named:
            out[key] = ""
        elif named and key == "value":
            out[key] = place_of(place, mapping[named], value)
        else:
            out[key] = place_of(place, str(key), value)
    return out
