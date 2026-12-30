"""What the page rewriter changes in an app's page, what it leaves alone, and
that broken markup cannot keep it busy (tinyagentos/routes/service_proxy_rewrite.py).
"""
from __future__ import annotations

import time

import pytest

from tinyagentos.routes.service_proxy_rewrite import (
    rewrite_css,
    rewrite_html,
    rewrite_location,
)

P = "/apps/svc"


@pytest.mark.parametrize("page", [
    "<script>var data = /foo/;</script>",
    "<script>if (a < b) { var src = /x>y/g; }</script>",
    """<script>var t = '<a href="/x">'; var c = "url(/y)";</script>""",
    "<SCRIPT type=module>let action = /a/</SCRIPT >",
    "<!-- <a href='/x'> -->",
    "<!--!> <a href='/x'> -->",
    "<!---!> <a href='/x'> -->",
    "<!-- <a href='/x'> --!",
    '<textarea><a href="/x"></textarea>',
    '<p>write href="/x" or href=/x in your page</p>',
    '<a title=\'say href="/x"\'>t</a>',
    '<input value="a data=/x">',
])
def test_text_that_is_not_an_attribute_is_left_alone(page):
    assert rewrite_html(page, P) == page


@pytest.mark.parametrize("page, expected", [
    ("<a href=/x>", "<a href=/apps/svc/x>"),
    ("<a class='b'href='/x'>", "<a class='b'href='/apps/svc/x'>"),
    ('<a title="a > b" HREF = "/x">', '<a title="a > b" HREF = "/apps/svc/x">'),
    ('<a title="a < b" href="/x">', '<a title="a < b" href="/apps/svc/x">'),
    ("<img\n src=\"/a.png\"/>", "<img\n src=\"/apps/svc/a.png\"/>"),
    ('<script src="/a.js">var href = /b/;</script><a href="/c">',
     '<script src="/apps/svc/a.js">var href = /b/;</script><a href="/apps/svc/c">'),
    ('<style>a{b:url(/c)}</style><p style="b:url(\'/d\')">',
     '<style>a{b:url(/apps/svc/c)}</style><p style="b:url(\'/apps/svc/d\')">'),
    ('<svg><title/><style/></svg><a href="/x">', '<svg><title/><style/></svg><a href="/apps/svc/x">'),
    ('<meta http-equiv="refresh" content="0; url=/next">',
     '<meta http-equiv="refresh" content="0; url=/apps/svc/next">'),
    ("<!-- a --!><a href=/x><!-- b -->", "<!-- a --!><a href=/apps/svc/x><!-- b -->"),
    ("<!--><a href=/x>", "<!--><a href=/apps/svc/x>"),
    ("<!----!><a href=/x>", "<!----!><a href=/apps/svc/x>"),
    ("<style>body{background:url(/auth/bg.png)}", "<style>body{background:url(/apps/svc/auth/bg.png)}"),
    ('<img srcset="data:image/jpeg;base64,/9j/4AAQ 1x, /b.png 2x">',
     '<img srcset="data:image/jpeg;base64,/9j/4AAQ 1x, /apps/svc/b.png 2x">'),
    ('<img srcset=" /a.png,\n/b.png 2x,/c.png 3x , //cdn/d.png 4x">',
     '<img srcset=" /apps/svc/a.png,\n/apps/svc/b.png 2x,/apps/svc/c.png 3x , //cdn/d.png 4x">'),
    ('<img srcset="/apps/svc, /b.png 2x">', '<img srcset="/apps/svc, /apps/svc/b.png 2x">'),
    ('<img srcset="/a.png,, /b.png">', '<img srcset="/apps/svc/a.png,, /apps/svc/b.png">'),
    ("<img srcset='/a.png'>", "<img srcset='/apps/svc/a.png'>"),
    ("<img srcset=''>", "<img srcset=''>"),
    ("<meta content=no-referrer name=referrer>", "<meta content=same-origin name=referrer>"),
    ('<meta name="description" content="url=/x">', '<meta name="description" content="url=/x">'),
])
def test_attributes_are_moved_under_the_app(page, expected):
    assert rewrite_html(page, P) == expected
    assert rewrite_html(expected, P) == expected  # a second time changes nothing


def test_css_urls_and_imports_are_moved_under_the_app():
    css = """@import "/a.css"; b{c:url( "/d(1).png" ) url(/e) url(//cdn/f) url(g)}"""
    assert rewrite_css(css, P) == (
        """@import "/apps/svc/a.css"; b{c:url( "/apps/svc/d(1).png" ) url(/apps/svc/e) url(//cdn/f) url(g)}""")


@pytest.mark.parametrize("piece", [
    "<meta ", "<a href=\"/", "<a href='", "<a b", "<!--", "<script>", "<style>", "<svg><title/>",
    "url(/", 'url("/', '@import "/', "<a style='url(/", "<", "</", "= ", "<a = ", "<a " + " " * 50,
    "<!-- --!", "<!---!", "<img srcset='(", "<img srcset='/a (,",
])
@pytest.mark.parametrize("rewrite", [rewrite_html, rewrite_css, lambda t, p: rewrite_html(f"<img srcset='{t}'>", p)])
def test_broken_markup_takes_time_by_its_size_only(rewrite, piece):
    # 1 MB of tags and brackets that never close. Reading the rest again for
    # each of them took minutes; one pass takes well under a second.
    page = piece * (1024 * 1024 // len(piece))
    began = time.process_time()
    rewrite(page, P)
    assert time.process_time() - began < 10


@pytest.mark.parametrize("sent, seen", [
    ("http://127.0.0.1:8123", "/apps/svc/"),
    ("http://127.0.0.1:8123?x=1", "/apps/svc/?x=1"),
    ("http://127.0.0.1:8123#top", "/apps/svc/#top"),
    ("HTTP://127.0.0.1:8123/a", "/apps/svc/a"),
    ("http://127.0.0.1:8123/ui?x=1", "/apps/svc/?x=1"),
    ("http://127.0.0.1:8123/ui/a?next=/ui", "/apps/svc/a?next=/ui"),
    ("/ui?x=1", "/apps/svc/?x=1"),
    ("/ui#top", "/apps/svc/#top"),
    ("/uid?x=1", "/apps/svc/uid?x=1"),
    ("/apps/svc?x=1", "/apps/svc?x=1"),
    ("/apps/svc/a#b", "/apps/svc/a#b"),
    ("/login?next=http://127.0.0.1:8123/ui", "/apps/svc/login?next=http://127.0.0.1:8123/ui"),
    ("http://127.0.0.1:81234/a", "http://127.0.0.1:81234/a"),
    ("http://127.0.0.1:8123@other.example/a", "http://127.0.0.1:8123@other.example/a"),
    ("https://127.0.0.1:8123/a", "https://127.0.0.1:8123/a"),
    ("http://127.0.0.1:port/a", "http://127.0.0.1:port/a"),
    ("//other.example/a", "//other.example/a"),
    ("next?x=/ui", "next?x=/ui"),
])
def test_redirects_stay_in_the_app(sent, seen):
    assert rewrite_location(sent, "http://127.0.0.1:8123", "/ui", P) == seen


def test_a_redirect_without_the_usual_port_is_the_same_app():
    assert rewrite_location("http://127.0.0.1/a?b", "http://127.0.0.1:80", "", P) == "/apps/svc/a?b"
