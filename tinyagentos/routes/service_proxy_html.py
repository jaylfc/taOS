"""Rewrite the attributes of a proxied app page, and nothing else in it.

A page is read once from start to end, the way a browser reads it: comments,
script text and the text of ``<textarea>`` / ``<title>`` are copied as they
are, a ``<style>`` body is treated as CSS, and in every start tag only real
attribute values are changed. Each step moves past what it has read, so the
time grows with the size of the page, also when its markup is broken.
"""
from __future__ import annotations

import re
from collections.abc import Callable

# A comment ends at "-->" or "--!>" (HTML standard).
_COMMENT_END_RE = re.compile(r"--!?>")
_TAG_OPEN_RE = re.compile(r"<([a-zA-Z][^\s/>]*)")
# An attribute name may start with "=" (HTML standard, "before attribute name").
_NAME_RE = re.compile(r"[ \t\r\n\f/]*(=?[^ \t\r\n\f/>=]*)")
_EQUALS_RE = re.compile(r"[ \t\r\n\f]*=[ \t\r\n\f]*")
_BARE_VALUE_RE = re.compile(r"[^ \t\r\n\f>]*")
# Elements whose content is text, with the end tag that closes them.
_TEXT_ELEMENTS = {
    name: re.compile(rf"</{name}(?=[ \t\r\n\f/>])", re.IGNORECASE)
    for name in ("script", "style", "textarea", "title")
}

#: name (lower case), start and end of the value in the page
Attribute = tuple[str, int, int]


def _read_attributes(text: str, pos: int) -> tuple[list[Attribute], int] | None:
    """The attributes from *pos* and the position after ``>``; None when the tag never ends."""
    found: list[Attribute] = []
    size = len(text)
    while True:
        name = _NAME_RE.match(text, pos)
        pos = name.end()
        if pos >= size:
            return None
        if not name.group(1):
            return found, pos + 1  # only ">" can follow here
        equals = _EQUALS_RE.match(text, pos)
        if not equals:
            continue
        pos = equals.end()
        quote = text[pos:pos + 1]
        if quote and quote in "\"'":
            end = text.find(quote, pos + 1)
            if end < 0:
                return None
            found.append((name.group(1).lower(), pos + 1, end))
            pos = end + 1
        else:
            end = _BARE_VALUE_RE.match(text, pos).end()
            found.append((name.group(1).lower(), pos, end))
            pos = end


def _comment_end(text: str, start: int) -> int:
    """The position after the comment that starts at *start*; -1 when it never ends."""
    # "<!-->" is complete, "<!--!>" and "<!---!>" are not.
    end = _COMMENT_END_RE.search(text, start + 2)
    while end and end.start() < start + 4 and end.group() == "--!>":
        end = _COMMENT_END_RE.search(text, end.start() + 1)
    return end.end() if end else -1


def rewrite_page(text: str, change_value: Callable[[dict[str, str], str, str], str],
                 change_css: Callable[[str], str]) -> str:
    """Return *text* with its attribute values and ``<style>`` bodies changed.

    ``change_value(attributes, name, value)`` gets all attributes of the tag
    (first one wins, as in a browser) and returns the new value of one.
    """
    out: list[str] = []
    done = pos = 0
    in_svg = False
    while (start := text.find("<", pos)) >= 0:
        if text.startswith("<!--", start):
            pos = _comment_end(text, start)
            if pos < 0:
                break
            continue
        tag = _TAG_OPEN_RE.match(text, start)
        if not tag:
            if text[start:start + 5].lower() == "</svg":
                in_svg = False
            pos = start + 1
            continue
        read = _read_attributes(text, tag.end())
        if read is None:
            break  # a browser drops a tag that never ends
        attributes, pos = read
        values: dict[str, str] = {}
        for name, first, last in attributes:
            values.setdefault(name, text[first:last])
        for name, first, last in attributes:
            old = text[first:last]
            new = change_value(values, name, old)
            if new != old:
                out += (text[done:first], new)
                done = last
        element = tag.group(1).lower()
        # "<title/>" is complete inside an SVG picture, but not in the page itself.
        complete = in_svg and text[pos - 2] == "/"
        if element == "svg":
            in_svg = text[pos - 2] != "/"
        closing = _TEXT_ELEMENTS.get(element)
        if closing and not complete:
            close = closing.search(text, pos)
            if element == "style":
                # Without an end tag the rest of the page is the stylesheet.
                end = close.start() if close else len(text)
                out += (text[done:pos], change_css(text[pos:end]))
                done = end
            if not close:
                break
            pos = close.start() + 2
    out.append(text[done:])
    return "".join(out)
