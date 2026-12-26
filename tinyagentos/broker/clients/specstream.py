"""Thin async SpecStream client: web search and page extract.

Both calls send the key as an ``Authorization: Bearer`` header, never in the
URL or body. An empty key raises before any HTTP call, so nothing leaves the
box unless the user has set a key.
"""

from __future__ import annotations

import httpx

SPECSTREAM_BASE_URL = "https://api.specstream.ai"
SPECSTREAM_SEARCH_URL = f"{SPECSTREAM_BASE_URL}/v1/web-search"
SPECSTREAM_EXTRACT_URL = f"{SPECSTREAM_BASE_URL}/v1/extract"


def _headers(api_key: str) -> dict[str, str]:
    if not api_key:
        raise RuntimeError("SpecStream API key not set")
    return {"Authorization": f"Bearer {api_key}"}


async def specstream_search(
    api_key: str, query: str, num_results: int = 5, *, fast: bool = False
) -> list[dict]:
    """Run a SpecStream web search and return the ``data.sources`` list.

    Each source has ``url``, ``title``, ``snippet`` and ``published``.
    ``fast=True`` asks for the fast tier (``speed=fast``).

    Raises ``RuntimeError`` on a non-200 status or an empty API key.
    """
    headers = _headers(api_key)
    params: dict[str, str | int] = {"q": query, "num": num_results}
    if fast:
        params["speed"] = "fast"
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(SPECSTREAM_SEARCH_URL, headers=headers, params=params)
    if resp.status_code != 200:
        raise RuntimeError(f"SpecStream search failed: {resp.status_code} {resp.text[:200]}")
    return (resp.json().get("data") or {}).get("sources", [])


async def specstream_extract(
    api_key: str, page_url: str, max_chars: int | None = None
) -> dict:
    """Read a page's main text as markdown.

    Returns the page dict from ``data.results``: ``{url, status, title, text,
    published, ...}``. A 200 can still carry a page whose ``status`` is not
    ``"ok"`` (``blocked``, ``not_found``, ``empty``, ...), so callers check it.

    Raises ``RuntimeError`` on a non-200 status, an empty API key or a reply
    with no result.
    """
    headers = _headers(api_key)
    payload: dict[str, object] = {"urls": [page_url], "format": "markdown"}
    if max_chars:
        payload["max_chars"] = max_chars
    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.post(SPECSTREAM_EXTRACT_URL, headers=headers, json=payload)
    if resp.status_code != 200:
        raise RuntimeError(f"SpecStream extract failed: {resp.status_code} {resp.text[:200]}")
    results = (resp.json().get("data") or {}).get("results") or []
    if not results:
        raise RuntimeError("SpecStream extract returned no result")
    return results[0]
