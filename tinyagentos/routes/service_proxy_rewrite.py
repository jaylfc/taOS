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
from urllib.parse import urlsplit

from tinyagentos.issued_cookies import is_controller_owned_cookie
from tinyagentos.routes.service_proxy_html import rewrite_page

# Bodies up to this size are rewritten; larger ones stream through untouched.
MAX_REWRITE_BYTES = 8 * 1024 * 1024
REWRITE_TYPES = ("text/html", "text/css")
# The browser sends the app page as Referer on its own requests, which is
# what lets the controller route an app's leftover root requests back to it.
APP_REFERRER_POLICY = "same-origin"

_URL_ATTRS = frozenset(("href", "src", "action", "formaction", "poster", "data", "background", "ping", "manifest"))
_REFRESH_URL_RE = re.compile(r"(url[ \t]*=[ \t]*['\"]?)(/(?!/)[^'\";]*)", re.IGNORECASE)
# Neither pattern looks for a closing quote or bracket: without one, every
# "url(" of a broken stylesheet would read the rest of the file again.
_CSS_URL_RE = re.compile(r"""(url\([ \t\r\n]*["']?)(/(?!/)[^"'()\s]*)""", re.IGNORECASE)
_CSS_IMPORT_RE = re.compile(r"""(@import[ \t\r\n]+["'])(/(?!/)[^"']*)""", re.IGNORECASE)
# One srcset candidate, read as a browser does: the URL goes up to the next
# space (a data: URL has commas in it), its descriptor up to the next comma.
_SRCSET_URL_RE = re.compile(r"([ \t\r\n\f,]*)([^ \t\r\n\f]+)")
_SRCSET_DESCRIPTOR_RE = re.compile(r"[^,(]*(?:\([^)]*\)?[^,(]*)*")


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
    text = _CSS_URL_RE.sub(lambda m: m.group(1) + prefix_path(m.group(2), prefix), text)
    return _CSS_IMPORT_RE.sub(lambda m: m.group(1) + prefix_path(m.group(2), prefix), text)


def _rewrite_srcset(value: str, prefix: str) -> str:
    parts = []
    pos = 0
    while found := _SRCSET_URL_RE.match(value, pos):
        lead, url = found.groups()
        # Commas at its end part it from the next one, they are not its own.
        bare = url.rstrip(",")
        parts += (lead, prefix_path(bare, prefix), url[len(bare):])
        pos = found.end()
        if not url.endswith(","):
            descriptor = _SRCSET_DESCRIPTOR_RE.match(value, pos)
            parts.append(descriptor.group())
            pos = descriptor.end()
    return "".join(parts) + value[pos:]


def _rewrite_value(attributes: dict[str, str], name: str, value: str, prefix: str) -> str:
    if name in _URL_ATTRS:
        return prefix_path(value, prefix)
    if name in ("srcset", "imagesrcset"):
        return _rewrite_srcset(value, prefix)
    if name == "style":
        return rewrite_css(value, prefix)
    if name == "content":
        # Only <meta> has these two: the page's referrer policy and a refresh.
        if attributes.get("name", "").strip().lower() == "referrer":
            return APP_REFERRER_POLICY
        if attributes.get("http-equiv", "").strip().lower() == "refresh":
            return _REFRESH_URL_RE.sub(lambda m: m.group(1) + prefix_path(m.group(2), prefix), value)
    return value


def rewrite_html(text: str, prefix: str) -> str:
    return rewrite_page(
        text,
        lambda attributes, name, value: _rewrite_value(attributes, name, value, prefix),
        lambda css: rewrite_css(css, prefix),
    )


def rewrite_body(body: bytes, content_type: str, charset: str, prefix: str) -> bytes:
    text = body.decode(charset, errors="surrogateescape")
    if content_type.startswith("text/css"):
        text = rewrite_css(text, prefix)
    else:
        text = rewrite_html(text, prefix)
    return text.encode(charset, errors="surrogateescape")


_ORIGIN_RE = re.compile(r"[a-z][a-z0-9+.-]*://[^/?#]*", re.IGNORECASE)
_PATH_RE = re.compile(r"[^?#]*")


def _origin(url: str) -> tuple | None:
    """Scheme, host and port as a browser compares them; None for what is no address."""
    try:
        parts = urlsplit(url)
        return parts.scheme, parts.hostname, parts.port or {"http": 80, "https": 443}.get(parts.scheme)
    except ValueError:
        return None


def rewrite_location(location: str, upstream_base: str, ui_path: str, prefix: str) -> str:
    """Keep a redirect inside the app.

    ``upstream_base`` is ``http://host:port`` of the app. Absolute URLs to the
    app and root-relative paths are moved under *prefix* (dropping the app's
    ``ui_path`` mount); scheme-relative, relative and foreign URLs pass through.
    """
    absolute = _ORIGIN_RE.match(location)
    if absolute:
        if _origin(absolute.group()) != _origin(upstream_base):
            return location
        location = location[absolute.end():]
        if not location.startswith("/"):    # "http://host:port?x=1" has no path
            location = "/" + location
    elif not location.startswith("/") or location.startswith("//"):
        return location
    # The mount is a part of the path; a query or fragment only follows it.
    path = _PATH_RE.match(location).group()
    rest = location[len(path):]
    if path == prefix or path.startswith(prefix + "/"):
        return location
    if ui_path and ui_path != "/" and (path == ui_path or path.startswith(ui_path + "/")):
        path = path[len(ui_path):] or "/"
    return prefix_path(path, prefix) + rest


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
    if is_controller_owned_cookie(name):
        return None

    def _path(m: re.Match) -> str:
        path = m.group(2).strip()
        if path == "/":
            return m.group(1) + prefix + "/"
        return m.group(1) + prefix_path(path, prefix)

    return _COOKIE_PATH_RE.sub(_path, _COOKIE_DOMAIN_RE.sub("", value))
