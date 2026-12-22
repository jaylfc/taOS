"""Civitai URL parsing and LoRA slugs (pure helpers for LoRA Studio)."""
from __future__ import annotations

import re
from urllib.parse import parse_qs, urlparse

ALLOWED_CIVITAI_HOSTS = frozenset({"civitai.com", "civitai.red"})



class CivitaiUrlError(ValueError):
    """A Civitai URL failed the host allowlist or the /models/<id> shape."""


_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slugify(text: str) -> str:
    return _SLUG_RE.sub("-", text.lower().strip()).strip("-")


def lora_slug(url_slug: str | None, model_id: int) -> str:
    """Return the directory/id slug for a Civitai model.

    Prefers the human-readable slug already present in the model URL
    (``/models/<id>/<slug>``); always appends the numeric model id so the
    slug is guaranteed unique even without one.
    """
    base = _slugify(url_slug) if url_slug else ""
    return f"{base}-{model_id}" if base else str(model_id)


def slug_from_lora_id(lora_id: str) -> str:
    return lora_id[len("lora-"):] if lora_id.startswith("lora-") else lora_id


def parse_civitai_url(url: str) -> tuple[int, str | None, int | None]:
    """Parse a Civitai model URL into (model_id, url_slug, version_id).

    Accepts ``/models/<id>`` and ``/models/<id>/<slug>``, with an optional
    ``?modelVersionId=`` query param. Raises CivitaiUrlError for any other
    host or shape.
    """
    try:
        parsed = urlparse(url)
    except ValueError as e:
        raise CivitaiUrlError(f"Could not parse URL {url!r}: {e}") from e

    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if host not in ALLOWED_CIVITAI_HOSTS:
        raise CivitaiUrlError(
            f"Unsupported host {host!r}; only {sorted(ALLOWED_CIVITAI_HOSTS)} are allowed"
        )

    parts = [p for p in parsed.path.split("/") if p]
    if len(parts) < 2 or parts[0] != "models":
        raise CivitaiUrlError(f"Could not find a model id in {url!r} (expected /models/<id>)")
    try:
        model_id = int(parts[1])
    except ValueError:
        raise CivitaiUrlError(f"Model id {parts[1]!r} in {url!r} is not numeric") from None

    url_slug = parts[2] if len(parts) > 2 else None

    version_id: int | None = None
    qs = parse_qs(parsed.query)
    if "modelVersionId" in qs:
        try:
            version_id = int(qs["modelVersionId"][0])
        except (ValueError, IndexError):
            version_id = None

    return model_id, url_slug, version_id


def is_civitai_url(url: str) -> bool:
    """True if *url*'s host is on the Civitai allowlist (used by detect_kind)."""
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return False
    if host.startswith("www."):
        host = host[4:]
    return host in ALLOWED_CIVITAI_HOSTS
