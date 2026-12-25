"""Text repair utilities for handling damaged Unicode characters from the A2A bus.

When a message text was cut in the middle of a character (it then holds a lone
surrogate), Python can read the JSON but
``JSONResponse`` cannot write it back as UTF-8, raising
``UnicodeEncodeError``.  These functions repair such damage so the damaged
character never hides the other messages.
"""


def clean_text(text: str) -> str:
    """Repair a single string so it can be encoded as UTF-8.

    1. If ``text.encode("utf-8")`` works, return *text* unchanged.
    2. Else if ``text.encode("utf-8", "surrogateescape")`` works, decode the
       resulting bytes with ``"replace"``: this recovers a whole character that
       arrived as three escaped bytes, and gives U+FFFD for a cut one.
    3. Else replace every character in the surrogate range U+D800..U+DFFF with
       U+FFFD.

    Returns the repaired string.
    """
    try:
        text.encode("utf-8")
        return text
    except UnicodeEncodeError:
        pass

    try:
        return text.encode("utf-8", "surrogateescape").decode("utf-8", "replace")
    except UnicodeEncodeError:
        pass

    return "".join("\ufffd" if 0xD800 <= ord(c) <= 0xDFFF else c for c in text)


def clean_json(value) -> object:
    """Recursively repair every string inside *dicts* (keys AND values) and
    lists, leaving every other value unchanged.

    A new container is built; the input is never mutated.

    Returns the repaired container.
    """
    if isinstance(value, str):
        return clean_text(value)
    if isinstance(value, dict):
        return {clean_json(k): clean_json(v) for k, v in value.items()}
    if isinstance(value, list):
        return [clean_json(v) for v in value]
    return value
