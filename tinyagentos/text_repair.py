"""Text repair utilities for handling damaged Unicode characters from the A2A bus.

When a message text was cut in the middle of a character (it then holds a lone
surrogate), Python can read the JSON but
``JSONResponse`` cannot write it back as UTF-8, raising
``UnicodeEncodeError``.  These functions repair such damage so the damaged
character never hides the other messages.

Repaired text is for showing. Two different damaged names can look the same
after the repair, so who may see something is decided on the names as they came.
"""

import re

# Surrogates that stand for no byte. The others, U+DC80..U+DCFF, each hold one
# byte of a character that was cut into its bytes.
_NO_BYTE = re.compile("[\ud800-\udc7f\udd00-\udfff]")


def clean_text(text: str) -> str:
    """Repair a single string so it can be encoded as UTF-8.

    1. If ``text.encode("utf-8")`` works, return *text* unchanged.
    2. Else every surrogate that stands for no byte becomes U+FFFD, and the
       other ones become their bytes again. A whole character that arrived as
       three escaped bytes is recovered, a cut one gives U+FFFD.

    Returns the repaired string.
    """
    try:
        text.encode("utf-8")
        return text
    except UnicodeEncodeError:
        pass

    text = _NO_BYTE.sub("\ufffd", text)
    return text.encode("utf-8", "surrogateescape").decode("utf-8", "replace")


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
