import pytest
from unittest.mock import AsyncMock, patch

from tinyagentos.projects.canvas.unfurl import fetch_link_metadata


@pytest.mark.asyncio
async def test_unfurl_extracts_og_tags():
    html = """<html><head>
        <meta property="og:title" content="My Title" />
        <meta property="og:description" content="My Description" />
        <meta property="og:image" content="https://x.example/i.png" />
        <link rel="icon" href="https://x.example/f.ico" />
    </head></html>"""
    with patch("tinyagentos.projects.canvas.unfurl._http_get", AsyncMock(return_value=(200, html))):
        meta = await fetch_link_metadata("https://x.example/page")
    assert meta["title"] == "My Title"
    assert meta["description"] == "My Description"
    assert meta["preview_image_url"] == "https://x.example/i.png"
    assert meta["favicon_url"] == "https://x.example/f.ico"
    assert meta["url"] == "https://x.example/page"


@pytest.mark.asyncio
async def test_unfurl_falls_back_to_html_title():
    html = "<html><head><title>Plain Title</title></head><body></body></html>"
    with patch("tinyagentos.projects.canvas.unfurl._http_get", AsyncMock(return_value=(200, html))):
        meta = await fetch_link_metadata("https://x.example/page")
    assert meta["title"] == "Plain Title"
    assert meta["description"] == ""


@pytest.mark.asyncio
async def test_unfurl_handles_non_200():
    with patch("tinyagentos.projects.canvas.unfurl._http_get", AsyncMock(return_value=(500, ""))):
        meta = await fetch_link_metadata("https://x.example/page")
    assert meta["title"] == "https://x.example/page"
    assert meta["description"] == ""


@pytest.mark.asyncio
async def test_unfurl_handles_timeout():
    with patch("tinyagentos.projects.canvas.unfurl._http_get",
               AsyncMock(side_effect=TimeoutError)):
        meta = await fetch_link_metadata("https://x.example/page")
    assert meta["title"] == "https://x.example/page"


# --- outbound-request guard (shared SSRF guard) -----------------------------

import ipaddress
import socket

import httpcore
from httpcore._backends.anyio import AnyIOBackend

_PUBLIC = "93.184.216.34"


class _Net:
    """Scripted resolver plus a connection recorder.

    Stands in for `socket.getaddrinfo` (a different answer per call for the
    same name) and for the point where httpcore opens the socket: it does
    the connection's own lookup, records the address it lands on, then
    refuses the connection so nothing real is ever contacted.
    """

    def __init__(self, answers: dict[str, list[str]] | None = None) -> None:
        self.answers = answers or {}
        self.calls: dict[str, int] = {}
        self.connected: list[str] = []

    def getaddrinfo(self, host, port=0, *args, **kwargs):
        name = host.decode() if isinstance(host, bytes) else str(host)
        try:
            ipaddress.ip_address(name)
            addr = name
        except ValueError:
            script = self.answers[name.lower()]
            i = min(self.calls.get(name.lower(), 0), len(script) - 1)
            self.calls[name.lower()] = i + 1
            addr = script[i]
        family = socket.AF_INET6 if ":" in addr else socket.AF_INET
        return [(family, socket.SOCK_STREAM, socket.IPPROTO_TCP, "",
                 (addr, port if isinstance(port, int) else 0))]

    async def connect_tcp(self, backend, host, port, *args, **kwargs):
        addr = self.getaddrinfo(host, port)[0][4][0]
        self.connected.append(addr)
        raise httpcore.ConnectError("test: connection refused")

    def patched(self):
        from contextlib import ExitStack
        stack = ExitStack()
        stack.enter_context(patch("socket.getaddrinfo", self.getaddrinfo))
        stack.enter_context(patch.object(
            AnyIOBackend, "connect_tcp",
            lambda b, *a, **k: self.connect_tcp(b, *a, **k),
        ))
        return stack


@pytest.mark.asyncio
@pytest.mark.parametrize("url", [
    "http://100.64.0.1/",           # CGNAT literal
    "http://[fec0::1]/",            # deprecated IPv6 site-local literal
])
async def test_unfurl_refuses_blocked_literal(url):
    net = _Net()
    with net.patched():
        meta = await fetch_link_metadata(url)
    assert net.connected == [], f"connection opened against {net.connected}"
    assert meta["title"] == url
    assert meta["description"] == ""


@pytest.mark.asyncio
async def test_unfurl_refuses_rebinding_second_lookup():
    net = _Net({"rebind.test": [_PUBLIC, "127.0.0.1"]})
    with net.patched():
        meta = await fetch_link_metadata("http://rebind.test/page")
    assert "127.0.0.1" not in net.connected, (
        f"connection opened against {net.connected}"
    )
    assert meta["title"] == "http://rebind.test/page"


@pytest.mark.asyncio
async def test_unfurl_public_host_still_connects():
    """Control: a host that resolves public is dialled at that address."""
    net = _Net({"ok.test": [_PUBLIC, _PUBLIC]})
    with net.patched():
        meta = await fetch_link_metadata("http://ok.test/page")
    assert net.connected == [_PUBLIC]
    assert meta["title"] == "http://ok.test/page"  # refused connection -> fallback


@pytest.mark.asyncio
async def test_an_address_that_is_no_text_still_gets_the_fallback():
    from tinyagentos.projects.canvas import unfurl

    assert (await unfurl.fetch_link_metadata(42))["title"] == 42


@pytest.mark.asyncio
@pytest.mark.parametrize("failing", ["_http_get", "_parse_metadata"])
async def test_a_failure_never_writes_the_address(caplog, failing):
    """The text of an exception and its trace can hold the address, and an address can hold a password."""
    from tinyagentos.projects.canvas import unfurl

    url = "https://jo:hunter2@x.example/page"
    with patch.object(unfurl, "_http_get", AsyncMock(return_value=(200, "<html></html>"))), \
         patch.object(unfurl, failing, side_effect=ValueError(f"cannot read {url}")), \
         caplog.at_level("DEBUG", logger=unfurl.logger.name):
        assert (await unfurl.fetch_link_metadata(url))["title"] == url
    assert "hunter2" not in caplog.text
    assert "ValueError" in caplog.text
