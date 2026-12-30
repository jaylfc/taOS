"""Store apps work through the signed-in /apps/<id>/ proxy.

Apps are written for the root of their own origin: their pages ask for
/static/..., /search, /img/... With the raw app ports closed (loopback only),
those requests must still reach the app, through the controller, with the
same sign-in. Every test drives the real controller app against a real
loopback upstream (tests/service_proxy_upstream.py).
"""
from __future__ import annotations

import asyncio

import httpx
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from tests.service_proxy_upstream import Upstream
from tinyagentos.app import create_app
from tinyagentos.routes import service_proxy


@pytest.fixture
def upstream():
    up = Upstream().start()
    yield up
    up.stop()


@pytest_asyncio.fixture
async def proxied(tmp_data_dir, upstream, monkeypatch):
    app = create_app(data_dir=tmp_data_dir)
    store = app.state.installed_apps
    await store.init()
    await store.install("svc", "1.0")
    await store.update_runtime_location("svc", host="127.0.0.1", port=upstream.port)
    app.state.auth.setup_user("admin", "Admin", "", "testpass")
    rec = app.state.auth.find_user("admin")
    token = app.state.auth.create_session(user_id=rec["id"], long_lived=True)
    # A fresh client per test (event loops differ), built the way production builds it.
    real_client = service_proxy._new_http_client()
    monkeypatch.setattr(service_proxy, "_http_client", real_client)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test",
                           cookies={"taos_session": token}) as signed_in, \
            AsyncClient(transport=transport, base_url="http://test") as anonymous:
        yield signed_in, anonymous, upstream
    await real_client.aclose()
    await store.close()
    await app.state.http_client.aclose()


# --- root-relative URLs in pages and stylesheets ---------------------------

@pytest.mark.asyncio
async def test_page_urls_point_back_into_the_app(proxied):
    client, _, _ = proxied
    resp = await client.get("/apps/svc/")
    assert resp.status_code == 200
    html = resp.text
    for expected in (
        'href="/apps/svc/static/app.css"',
        "href='/apps/svc/static/favicon.png'",
        'src="/apps/svc/static/app.js"',
        'href="/apps/svc/search?q=1"',
        'srcset="/apps/svc/img/a.png 1x, /apps/svc/img/b.png 2x"',
        'src="/apps/svc/img/a.png"',
        'action="/apps/svc/search"',
        "url(/apps/svc/img/bg.png)",
        "url('/apps/svc/img/c.png')",
    ):
        assert expected in html, expected
    # Relative, external, scheme-relative and fragment links are left alone.
    for untouched in ('href="relative/page"', 'href="https://example.com/x"',
                      'href="//cdn.example.com"', 'href="#top"'):
        assert untouched in html, untouched


@pytest.mark.asyncio
async def test_stylesheet_urls_point_back_into_the_app_even_when_gzipped(proxied):
    client, _, upstream = proxied
    resp = await client.get("/apps/svc/static/app.css", headers={"Accept-Encoding": "gzip"})
    assert resp.status_code == 200
    assert "url(/apps/svc/fonts/f.woff2)" in resp.text
    assert 'url("../img/rel.png")' in resp.text


@pytest.mark.asyncio
async def test_compressed_passthrough_body_matches_its_headers(proxied):
    # A script is streamed, not rewritten. Whatever Content-Encoding the
    # response claims must be what the bytes actually are.
    client, _, _ = proxied
    resp = await client.get("/apps/svc/static/app.js", headers={"Accept-Encoding": "gzip"})
    assert resp.status_code == 200
    assert resp.text.startswith("console.log('app script ")


@pytest.mark.asyncio
async def test_app_is_told_its_prefix(proxied):
    client, _, upstream = proxied
    await client.get("/apps/svc/")
    assert upstream.seen["/"]["x-forwarded-prefix"] == "/apps/svc"
    assert upstream.seen["/"]["x-script-name"] == "/apps/svc"


@pytest.mark.asyncio
async def test_already_prefixed_location_is_not_prefixed_twice(proxied):
    client, _, _ = proxied
    resp = await client.get("/apps/svc/go-prefixed", follow_redirects=False)
    assert resp.status_code == 302
    assert resp.headers["location"] == "/apps/svc/landing"


# --- Referer: app pages send it so leftovers can be routed back -----------

@pytest.mark.asyncio
async def test_app_pages_send_a_same_origin_referer(proxied):
    client, _, _ = proxied
    resp = await client.get("/apps/svc/")
    assert resp.headers["referrer-policy"] == "same-origin"
    assert '<meta name="referrer" content="same-origin">' in resp.text


@pytest.mark.asyncio
async def test_root_request_from_an_app_page_is_sent_back_to_the_app(proxied):
    # A URL the app's own JavaScript builds ("/api/data") is never in the
    # HTML, so it arrives at the controller root carrying the app page as
    # its Referer. It belongs to the app.
    client, _, _ = proxied
    resp = await client.get("/static/app.js?v=2", headers={"Referer": "http://test/apps/svc/page"},
                            follow_redirects=False)
    assert resp.status_code == 307
    assert resp.headers["location"] == "/apps/svc/static/app.js?v=2"
    followed = await client.get(resp.headers["location"])
    assert followed.text.startswith("console.log('app script ")


@pytest.mark.asyncio
async def test_root_post_from_an_app_page_keeps_its_method(proxied):
    client, _, _ = proxied
    resp = await client.post("/search", content=b"q=x",
                             headers={"Referer": "http://test/apps/svc/",
                                      "Origin": "http://test",
                                      "Content-Type": "application/x-www-form-urlencoded"},
                             follow_redirects=False)
    assert resp.status_code == 307
    assert resp.headers["location"] == "/apps/svc/search"


@pytest.mark.asyncio
async def test_controller_requests_without_an_app_referer_are_untouched(proxied):
    client, _, upstream = proxied
    for referer in (None, "http://test/desktop", "http://other.example/apps/svc/"):
        headers = {"Referer": referer} if referer else {}
        resp = await client.get("/api/health", headers=headers, follow_redirects=False)
        assert resp.status_code == 200, referer
    assert upstream.hits == []


@pytest.mark.asyncio
async def test_sign_in_pages_are_never_sent_to_an_app(proxied):
    _, anonymous, _ = proxied
    resp = await anonymous.get("/auth/login", headers={"Referer": "http://test/apps/svc/"},
                               follow_redirects=False)
    assert resp.status_code != 307


@pytest.mark.asyncio
async def test_signed_out_root_request_never_serves_app_content(proxied):
    # /static/ is open on the controller. Routing an app's /static/... back
    # must redirect into /apps/<id>/ (signed-in) and never proxy in place.
    _, anonymous, upstream = proxied
    resp = await anonymous.get("/static/app.js", headers={"Referer": "http://test/apps/svc/"},
                               follow_redirects=False)
    assert resp.status_code == 307
    followed = await anonymous.get(resp.headers["location"], follow_redirects=False)
    assert followed.status_code in (303, 401)
    assert upstream.hits == []


# --- the app's own forms and cookies ---------------------------------------

@pytest.mark.asyncio
async def test_same_origin_form_post_reaches_the_app(proxied):
    client, _, upstream = proxied
    resp = await client.post("/apps/svc/search", content=b"q=hello",
                             headers={"Origin": "http://test",
                                      "Content-Type": "application/x-www-form-urlencoded"})
    assert resp.status_code == 200
    assert resp.json() == {"method": "POST", "body": "q=hello"}
    # The app's own cross-site check sees a request from itself.
    assert upstream.seen["/search"]["origin"] == f"http://127.0.0.1:{upstream.port}"


@pytest.mark.asyncio
async def test_cross_origin_post_is_refused_before_the_app(proxied):
    client, _, upstream = proxied
    for origin in ("http://evil.example", "http://test:7000", "null"):
        resp = await client.post("/apps/svc/search", content=b"q=x", headers={"Origin": origin})
        assert resp.status_code == 403, origin
    resp = await client.post("/apps/svc/search", content=b"q=x",
                             headers={"Sec-Fetch-Site": "cross-site"})
    assert resp.status_code == 403
    assert "/search" not in upstream.hits


@pytest.mark.asyncio
async def test_app_cookies_are_kept_scoped_and_cannot_replace_the_session(proxied):
    client, _, _ = proxied
    resp = await client.get("/apps/svc/")
    cookies = resp.headers.get_list("set-cookie")
    app_cookies = [c for c in cookies if c.startswith("app_")]
    assert len(app_cookies) == 2
    assert "app_sid=abc; Path=/apps/svc/; HttpOnly" in app_cookies
    assert "app_pref=dark; Path=/apps/svc/settings" in app_cookies
    assert not any(c.startswith("taos_session=") for c in cookies)


@pytest.mark.asyncio
async def test_app_inline_scripts_are_not_blocked_by_the_desktop_policy(proxied):
    # The desktop's own CSP (script-src 'self') is for the desktop. Applied
    # to an app page it blocks the app's inline scripts (Gitea's page config).
    client, _, _ = proxied
    resp = await client.get("/apps/svc/")
    csp = resp.headers.get("content-security-policy", "")
    assert "script-src" not in csp
    assert "frame-ancestors 'self'" in csp


@pytest.mark.asyncio
async def test_an_app_cookie_is_never_sent_on_someone_elses_request(proxied):
    # The proxy's upstream client is shared by every user and every app. If
    # it kept the cookies apps set, one person's app sign-in would ride on
    # the next person's requests (and on other apps at the same host).
    client, _, upstream = proxied
    session = client.cookies.get("taos_session")
    await client.get("/apps/svc/")
    client.cookies.clear()
    client.cookies.set("taos_session", session)
    await client.get("/apps/svc/search")
    assert "app_sid" not in upstream.seen["/search"].get("cookie", "")


@pytest.mark.asyncio
async def test_app_basic_auth_reaches_the_app_but_taos_tokens_do_not(proxied):
    # Apps such as NZBGet sign people in with HTTP Basic: the browser holds
    # those credentials for the app. taOS's own credentials are Bearer tokens
    # and never leave the controller.
    client, _, upstream = proxied
    await client.get("/apps/svc/search", headers={"Authorization": "Basic dXNlcjpwYXNz"})
    assert upstream.seen["/search"]["authorization"] == "Basic dXNlcjpwYXNz"
    await client.get("/apps/svc/search", headers={"Authorization": "Bearer taos-local-token"})
    assert "authorization" not in upstream.seen["/search"]


@pytest.mark.asyncio
async def test_script_text_is_left_alone(proxied):
    # Strings inside scripts are not markup; requests built from them are
    # routed back by Referer instead (see the 307 tests above).
    client, _, _ = proxied
    html = (await client.get("/apps/svc/")).text
    assert 'var u = "/api/data"; el.href="/js-built";' in html


@pytest.mark.asyncio
async def test_downloaded_files_are_not_rewritten(proxied):
    # A file app (File Browser, code-server) serving someone's .html file as
    # a download must hand it over byte for byte.
    client, _, _ = proxied
    resp = await client.get("/apps/svc/download")
    assert resp.text == '<a href="/x">user file</a>'


@pytest.mark.asyncio
async def test_app_cookie_domain_is_dropped(proxied):
    # The browser addressed the controller, not the app's loopback host; a
    # Domain naming the app's host would make the browser refuse the cookie.
    client, _, _ = proxied
    resp = await client.get("/apps/svc/domain-cookie")
    assert resp.headers.get_list("set-cookie")[0] == "dc=1; Path=/apps/svc/"


@pytest.mark.asyncio
async def test_signed_out_requests_never_reach_the_app(proxied):
    _, anonymous, upstream = proxied
    for method in ("GET", "OPTIONS", "POST"):
        resp = await anonymous.request(method, "/apps/svc/search",
                                       headers={"Origin": "http://test", "X-Forwarded-Host": "test"})
        assert resp.status_code in (303, 401), method
    assert upstream.hits == []


@pytest.mark.asyncio
async def test_a_request_without_a_body_is_sent_without_one(proxied):
    # A GET forwarded as "Transfer-Encoding: chunked" leaves a stray chunk
    # terminator on the kept-alive connection; qBittorrent's WebUI reads it
    # as the next request and answers 400 to whatever comes next.
    client, _, upstream = proxied
    await client.get("/apps/svc/search")
    assert "transfer-encoding" not in upstream.seen["/search"]
    resp = await client.post("/apps/svc/search", content=b"q=1", headers={"Origin": "http://test"})
    assert resp.json()["body"] == "q=1"


# --- an app that is still starting -------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("reset", [False, True])
@pytest.mark.parametrize("method", ["GET", "POST"])
async def test_an_app_that_takes_the_connection_and_hangs_up_is_reported(proxied, reset, method):
    client, _, _ = proxied

    async def hang_up(reader, writer):
        await reader.read(10)
        if reset:
            writer.transport.abort()
        else:
            writer.close()

    server = await asyncio.start_server(hang_up, "127.0.0.1", 0)
    store = client._transport.app.state.installed_apps
    await store.update_runtime_location("svc", host="127.0.0.1", port=server.sockets[0].getsockname()[1])
    try:
        headers = {"Origin": "http://test"} if method == "POST" else {}
        resp = await client.request(method, "/apps/svc/", headers=headers)
    finally:
        server.close()
    assert resp.status_code == 502
    assert "still starting" in resp.text


# --- an app that stalls or breaks off after its headers ----------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("ending, status", [("stall", 504), ("break", 502)])
async def test_an_answer_that_never_ends_is_reported_and_closed(proxied, monkeypatch, ending, status):
    client, _, _ = proxied
    let_go = asyncio.Event()
    closed = asyncio.Event()

    async def half_an_answer(reader, writer):
        await reader.readuntil(b"\r\n\r\n")
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: 999\r\n\r\n<p>")
        await writer.drain()
        if ending == "stall":
            await reader.read()  # returns when the proxy closes the connection
            closed.set()
        writer.close()
        let_go.set()

    server = await asyncio.start_server(half_an_answer, "127.0.0.1", 0)
    monkeypatch.setattr(service_proxy._http_client, "_timeout", httpx.Timeout(5, read=0.3))
    store = client._transport.app.state.installed_apps
    await store.update_runtime_location("svc", host="127.0.0.1", port=server.sockets[0].getsockname()[1])
    try:
        resp = await client.get("/apps/svc/")
        assert resp.status_code == status, resp.text
        assert "svc" in resp.json()["error"]
        await asyncio.wait_for(let_go.wait(), 5)
        assert closed.is_set() == (ending == "stall")
    finally:
        server.close()
