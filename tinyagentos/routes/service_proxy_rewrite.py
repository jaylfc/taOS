"""Keep a proxied Store app inside its /apps/<id>/ prefix.

Apps are written for the root of their own origin, so their pages ask for
``/static/app.css``, post to ``/search`` and redirect to ``/login``. Behind
the controller those paths belong to taOS. These helpers move every
root-relative URL the proxy can see (HTML attributes, CSS ``url()``,
redirects, cookie paths) under the app's prefix. URLs only the app's own
JavaScript builds are routed back by ``middleware.app_referer_route``.

Every rewrite is idempotent: an app that already honours
``X-Forwarded-Prefix`` / ``X-Script-Name`` is left as it is.
"""
from __future__ import annotations

import re

from tinyagentos.issued_cookies import TAOS_ISSUED_COOKIES

# Bodies up to this size are rewritten; larger ones stream through untouched.
MAX_REWRITE_BYTES = 8 * 1024 * 1024
REWRITE_TYPES = ("text/html", "text/css")
# The browser sends the app page as Referer on its own requests, which is
# what lets the controller route an app's leftover root requests back to it.
APP_REFERRER_POLICY = "same-origin"

_URL_ATTRS = r"href|src|action|formaction|poster|data|background|ping|manifest"
# name="/path" or name='/path' (not //host) after whitespace, so a JavaScript
# property assignment such as el.href="/x" is not mistaken for markup.
_QUOTED_ATTR_RE = re.compile(
    r"""(?P<lead>[\s"'](?:""" + _URL_ATTRS + r""")[ \t\r\n]*=[ \t\r\n]*)(?P<q>["'])(?P<url>/(?!/)[^"']*)(?P=q)""",
    re.IGNORECASE,
)
_BARE_ATTR_RE = re.compile(
    r"""(?P<lead>\s(?:""" + _URL_ATTRS + r""")[ \t\r\n]*=[ \t\r\n]*)(?P<url>/(?!/)[^\s"'>]*)""",
    re.IGNORECASE,
)
_SRCSET_RE = re.compile(r"""(?P<lead>\s(?:srcset|imagesrcset)[ \t\r\n]*=[ \t\r\n]*)(?P<q>["'])(?P<val>[^"']*)(?P=q)""",
                        re.IGNORECASE)
_META_TAG_RE = re.compile(r"<meta\b[^>]*>", re.IGNORECASE)
_CONTENT_RE = re.compile(r"""(\bcontent[ \t\r\n]*=[ \t\r\n]*)(["'])([^"']*)\2""", re.IGNORECASE)
_REFRESH_URL_RE = re.compile(r"(url[ \t]*=[ \t]*['\"]?)(/(?!/)[^'\";]*)", re.IGNORECASE)
_CSS_URL_RE = re.compile(r"""(url\([ \t\r\n]*)(["']?)(/(?!/)[^"')\s]*)(\2[ \t\r\n]*\))""", re.IGNORECASE)
_CSS_IMPORT_RE = re.compile(r"""(@import[ \t\r\n]+)(["'])(/(?!/)[^"']*)(\2)""", re.IGNORECASE)


def app_prefix(app_id: str) -> str:
    return f"/apps/{app_id}"


def prefix_path(url: str, prefix: str) -> str:
    """Put a root-relative URL under *prefix*; anything else is returned as is."""
    if not url.startswith("/") or url.startswith("//"):
        return url
    if url == prefix or url.startswith(prefix + "/") or url.startswith(prefix + "?"):
        return url
    return prefix + url


def rewrite_css(text: str, prefix: str) -> str:
    text = _CSS_URL_RE.sub(lambda m: m.group(1) + m.group(2) + prefix_path(m.group(3), prefix) + m.group(4), text)
    return _CSS_IMPORT_RE.sub(lambda m: m.group(1) + m.group(2) + prefix_path(m.group(3), prefix) + m.group(4), text)


def _rewrite_srcset(value: str, prefix: str) -> str:
    parts = []
    for item in value.split(","):
        stripped = item.strip()
        url, sep, descriptor = stripped.partition(" ")
        lead = item[: len(item) - len(item.lstrip())]
        parts.append(lead + prefix_path(url, prefix) + sep + descriptor)
    return ",".join(parts)


def _rewrite_meta(tag: str, prefix: str) -> str:
    lower = tag.lower()
    if "referrer" in lower and re.search(r"\bname[ \t]*=[ \t]*[\"']?referrer", lower):
        return _CONTENT_RE.sub(lambda m: m.group(1) + m.group(2) + APP_REFERRER_POLICY + m.group(2), tag)
    if "refresh" in lower:
        return _CONTENT_RE.sub(
            lambda m: m.group(1) + m.group(2)
            + _REFRESH_URL_RE.sub(lambda r: r.group(1) + prefix_path(r.group(2), prefix), m.group(3))
            + m.group(2),
            tag,
        )
    return tag


def rewrite_html(text: str, prefix: str) -> str:
    text = _META_TAG_RE.sub(lambda m: _rewrite_meta(m.group(0), prefix), text)
    text = _QUOTED_ATTR_RE.sub(
        lambda m: m.group("lead") + m.group("q") + prefix_path(m.group("url"), prefix) + m.group("q"), text)
    text = _BARE_ATTR_RE.sub(lambda m: m.group("lead") + prefix_path(m.group("url"), prefix), text)
    text = _SRCSET_RE.sub(
        lambda m: m.group("lead") + m.group("q") + _rewrite_srcset(m.group("val"), prefix) + m.group("q"), text)
    return rewrite_css(text, prefix)


def rewrite_body(body: bytes, content_type: str, charset: str, prefix: str) -> bytes:
    text = body.decode(charset, errors="surrogateescape")
    if content_type.startswith("text/css"):
        text = rewrite_css(text, prefix)
    else:
        text = rewrite_html(text, prefix)
    return text.encode(charset, errors="surrogateescape")


def rewrite_location(location: str, upstream_base: str, ui_path: str, prefix: str) -> str:
    """Keep a redirect inside the app.

    ``upstream_base`` is ``http://host:port`` of the app. Absolute URLs to the
    app and root-relative paths are moved under *prefix* (dropping the app's
    ``ui_path`` mount); scheme-relative, relative and foreign URLs pass through.
    """
    if location.startswith(upstream_base + "/") or location == upstream_base:
        location = location[len(upstream_base):] or "/"
    elif not location.startswith("/") or location.startswith("//"):
        return location
    if location == prefix or location.startswith(prefix + "/"):
        return location
    if ui_path and ui_path != "/":
        if location.startswith(ui_path + "/"):
            location = location[len(ui_path):]
        elif location == ui_path:
            location = "/"
    return prefix_path(location, prefix)


_COOKIE_PATH_RE = re.compile(r"(;[ \t]*path[ \t]*=[ \t]*)([^;]*)", re.IGNORECASE)
_COOKIE_DOMAIN_RE = re.compile(r";[ \t]*domain[ \t]*=[^;]*", re.IGNORECASE)


def rewrite_set_cookie(value: str, prefix: str) -> str | None:
    """Scope an app cookie to the app; None for a cookie named like a taOS one.

    A taOS-named cookie from an app could replace the signed-in session (or
    the CSRF token) for the whole controller, so it is dropped. A Domain
    attribute names the app's own host, not the one the browser addressed,
    so it is removed (the browser would refuse the cookie).
    """
    name = value.split("=", 1)[0].strip()
    if name in TAOS_ISSUED_COOKIES:
        return None

    def _path(m: re.Match) -> str:
        path = m.group(2).strip()
        if path == "/":
            return m.group(1) + prefix + "/"
        return m.group(1) + prefix_path(path, prefix)

    return _COOKIE_PATH_RE.sub(_path, _COOKIE_DOMAIN_RE.sub("", value))
