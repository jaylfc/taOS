"""What a GitHub notification is about: its number, its page and no state GitHub did not send."""
from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from test_routes_github import _build_app, _make_http_client, _make_response


@pytest.mark.parametrize("subject_type, subject_url, number, page", [
    ("Issue", "https://api.github.com/repos/o/r/issues/42", 42, "https://github.com/o/r/issues/42"),
    ("PullRequest", "https://api.github.com/repos/o/r/pulls/7", 7, "https://github.com/o/r/pull/7"),
    ("Release", "https://api.github.com/repos/o/r/releases/9001", 0, "https://github.com/o/r"),
    ("CheckSuite", None, 0, "https://github.com/o/r"),
])
@pytest.mark.asyncio
async def test_notification_names_what_it_is_about(subject_type, subject_url, number, page):
    raw = [{
        "id": "n1", "unread": True, "updated_at": "2026-02-01T00:00:00Z",
        "subject": {"type": subject_type, "title": "T", "url": subject_url},
        "repository": {"full_name": "o/r", "html_url": "https://github.com/o/r"},
    }]
    app = _build_app(http_client=_make_http_client(_make_response(raw)))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        got = (await c.get("/api/github/notifications")).json()["notifications"][0]
    assert (got["id"], got["number"], got["url"]) == ("n1", number, page)
    assert got["state"] == ""  # GitHub does not send it: never claim "open"
