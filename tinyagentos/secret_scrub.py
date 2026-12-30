"""Mask secrets inside text, for every file that leaves the box.

The one text scrub of the backup download and the settings export. It knows
addresses (sign-in part, query values, long random path parts), commands
(``--token X``, ``-e API_KEY=X``, ``-H "X-Key: X"``, ``-u name:pass``),
``name: value`` text, sign-in schemes and the shapes of known keys. Like
``secret_names`` it hides too much rather than too little: every query value
and every variable is masked unless its name is known to be harmless.
"""
from __future__ import annotations

import re

from tinyagentos.log_redaction import _TOKEN_SHAPE_RE, PLACEHOLDER
from tinyagentos.secret_names import env_name_ok, header_name_ok, is_secret_key

P = PLACEHOLDER

_PEM_RE = re.compile(
    r"(-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----).*?(-----END [A-Z0-9 ]*PRIVATE KEY-----|\Z)", re.DOTALL)
_WEBHOOK_RE = re.compile(
    r"(?P<pre>https://(?:discord\.com|discordapp\.com)/api/webhooks/"
    r"|https://hooks\.slack\.com/services/)(?P<secret>[^\s\"'<>]+)")
_SCHEME_RE = re.compile(r"(?i)\b((?:bearer|digest|negotiate)\s+)(?!\[REDACTED\])[^\s\"',;]+")
_BASIC_RE = re.compile(r"(?i)(\bbasic\s+)(?=[a-z0-9+/]*[A-Z0-9+/=])(?-i:(?=\S*[A-Z0-9=]))[A-Za-z0-9+/]{6,}=*")
_MORE_SHAPES_RE = re.compile(
    r"\b(?:hf|gsk|r8|xai|pplx|nvapi|glpat|dop_v1|github_pat|tskey|whsec|taosdev|sk|pk|rk)[-_][A-Za-z0-9_\-]{16,}"
    r"|\bya29\.[A-Za-z0-9_\-]{16,}|\b\d{6,12}:[A-Za-z0-9_\-]{25,}")

# --- addresses -------------------------------------------------------------
_URL_RE = re.compile(r"(?<![A-Za-z0-9+.\-])[A-Za-z0-9+.\-]+://[^\s<>]+")
_URL_PARTS_RE = re.compile(
    r"^(?P<scheme>[A-Za-z][A-Za-z0-9+.\-]*://)?(?P<host>[^/?#]*)(?P<path>[^?#]*)"
    r"(?P<query>\?[^#]*)?(?P<frag>#.*)?$", re.DOTALL)
_QUERY_KEEP = frozenset({"api-version", "api_version", "version", "format", "region", "timeout",
                         "sslmode", "charset"})
_PLAIN_VALUE_RE = re.compile(r"^[A-Za-z0-9._\-]{0,24}$")
_UUID_RE = re.compile(r"(?i)^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$")
_PATH_WORDS = frozenset({"token", "key", "apikey", "api_key", "api-key", "secret", "password"})


def _is_random(segment: str) -> bool:
    if _UUID_RE.match(segment):
        return True
    runs = re.findall(r"[A-Za-z0-9]+", segment)
    longest = max(runs, key=len, default="")
    return len(longest) >= 16 and bool(re.search(r"\d", longest)) and bool(re.search(r"[A-Za-z]", longest))


def _mask_query(query: str) -> str:
    def _one(part: str) -> str:
        name, eq, value = part.partition("=")
        if not part or (eq and not value):
            return part
        if eq and name.lower() in _QUERY_KEEP and _PLAIN_VALUE_RE.match(value):
            return part
        return f"{name}={P}" if eq else P
    return "".join(_one(p) if i % 2 == 0 else p for i, p in enumerate(re.split(r"([&;])", query)))


def _mask_path(path: str) -> str:
    out, hide = [], False
    for segment in path.split("/"):
        name, eq, value = segment.partition("=")
        if segment and (hide or _is_random(segment)):
            out.append(P)
        elif eq and value and is_secret_key(name.rsplit(";", 1)[-1]):
            out.append(f"{name}={P}")
        else:
            out.append(segment)
        hide = segment.lower() in _PATH_WORDS
    return "/".join(out)


def mask_address(url: str) -> str:
    """*url* without sign-in part, query values, fragment and random path parts."""
    # A password may itself hold "/", "?" or "#": user:pa/ss@host. The digits
    # of host:8080/path@x are a port, except where a user name is the rule.
    web = re.match(r"(?i)(?:https?|wss?)://", url)
    # An @ before the first "/", "?" or "#" ends the sign-in part; a later one
    # belongs to the path or query. Only without it is the whole text searched.
    signin = re.match(r"^([A-Za-z][A-Za-z0-9+.\-]*://)[^/?#]*@", url) or re.match(r"^([A-Za-z][A-Za-z0-9+.\-]*://)([^/?#\s:@]*:" + (r"(?!\d+(?:[/?#]|$))" if web else "")
                      + r"[^@]*|[^/?#]*)@(?!.*@[^/?#]*$)", url, re.DOTALL)
    head = ""
    if signin:
        head, url = f"{signin.group(1)}{P}@", url[signin.end():]
        while "@" in re.split(r"[/?#]", url, maxsplit=1)[0]:
            url = url.split("@", 1)[1]
    parts = _URL_PARTS_RE.match(url)
    if parts is None:  # pragma: no cover - the pattern matches any text
        return P
    out = head + (parts["scheme"] or "") + parts["host"] + _mask_path(parts["path"])
    if parts["query"]:
        out += "?" + _mask_query(parts["query"][1:])
    if parts["frag"] and len(parts["frag"]) > 1:
        out += "#" + P
    return out


def _mask_addresses(text: str) -> str:
    out, at = [], 0
    while m := _URL_RE.search(text, at):
        end, quote = m.end(), text[m.start() - 1:m.start()]
        # A quoted address ends at its quote; what follows is read again.
        if quote and quote in "\"'`" and quote in m.group(0):
            end = text.index(quote, m.start())
        out.append(text[at:m.start()] + mask_address(text[m.start():end]))
        at = end
    return "".join(out) + text[at:]


# --- commands --------------------------------------------------------------
# A shell word: quotes keep their spaces, an open quote runs to the end.
_WORD_RE = re.compile(r"""(?:\\.|"(?:\\.|[^"\\])*(?:"|$)|'[^']*(?:'|$)|[^\s"'\\]|\\$)+""", re.DOTALL)
_FLAG_RE = re.compile(r"^(--?)([A-Za-z][\w.\-]*)(=(.*))?$", re.DOTALL)
_ASSIGN_RE = re.compile(r"^([A-Za-z_][\w.\-]*)=(.+)$", re.DOTALL)
_ENV_FLAGS = frozenset({"e", "env", "build-arg", "setenv"})
_HEADER_FLAGS = frozenset({"H", "header", "headers", "proxy-header"})
_SIGNIN_FLAGS = frozenset({"u", "user", "proxy-user"})
_ATTACHED_RE = re.compile(r"^-([eHu])([^\-=\s].*)$", re.DOTALL)
_PASSWORD_TOOLS = re.compile(r"(\bsshpass\s+-p\s*|\bredis-cli\b[^|;&\n]{0,300}?\s-a\s*|\b(?:mysql|mariadb)\w*\b"
                             r"[^|;&\n]{0,300}?\s-p)(?=[^\s])" + _WORD_RE.pattern, re.DOTALL)


def _unquote(word: str) -> tuple[str, str]:
    if len(word) >= 2 and word[0] in "\"'" and word[-1] == word[0]:
        return word[0], word[1:-1]
    if word[:1] in ("\"", "'"):
        return word[0], word[1:]
    return "", word


def mask_env_item(text: str) -> str:
    """``NAME=value`` lines: the value goes unless NAME is known-safe."""
    def _line(line: str) -> str:
        name, eq, value = line.partition("=")
        if eq:
            return line if not value or env_name_ok(name.strip()) else f"{name}={P}"
        # A bare NAME passes a variable on; anything else is a value.
        return line if not line.strip() or re.match(r"^\s*[A-Za-z_][A-Za-z0-9_]{0,40}\s*$", line) \
            and not _is_random(line) else P
    return "\n".join(_line(x) for x in text.split("\n"))


def mask_header_item(text: str) -> str:
    """``Name: value`` lines, by the same rule."""
    def _line(line: str) -> str:
        name, colon, value = line.partition(":")
        if colon:
            return line if not value.strip() or header_name_ok(name) else f"{name}: {P}"
        return P if line.strip() else line
    return "\n".join(_line(x) for x in text.split("\n"))


def flag_takes(word: str) -> str:
    """What the argument after *word* is: "secret", "env", "headers" or ""."""
    m = _FLAG_RE.match(word)
    if not m or m[3]:
        return ""
    name = m[2]
    if name in _ENV_FLAGS:
        return "env"
    if name in _HEADER_FLAGS:
        return "headers"
    if name in _SIGNIN_FLAGS:
        return "signin"
    return "secret" if is_secret_key(name) else ""


_BY_PLACE = {"env": mask_env_item, "headers": mask_header_item, "secret": lambda _t: P,
             # -u name:pass; "systemctl --user restart" holds no password.
             "signin": lambda t: P if ":" in t else t}


def _mask_word(word: str) -> str:
    quote, bare = _unquote(word)
    close = quote if len(word) > 1 and word.endswith(quote) else ""
    if m := _ATTACHED_RE.match(bare):
        place, sign = {"e": ("env", "="), "H": ("headers", ":"), "u": ("signin", ":")}[m[1]]
        if sign in m[2]:
            return f"{quote}-{m[1]}{_BY_PLACE[place](m[2])}{close}"
    if (m := _FLAG_RE.match(bare)) and m[3]:
        place = flag_takes(m[1] + m[2])
        if place and m[4]:
            inner_quote, inner = _unquote(m[4])
            return f"{quote}{m[1]}{m[2]}={inner_quote}{_BY_PLACE[place](inner)}{inner_quote}{close}"
    if m := _ASSIGN_RE.match(bare):
        name = m[1]
        if is_secret_key(name) or (re.match(r"^[A-Z_][A-Z0-9_]+$", name) and not env_name_ok(name)):
            return f"{quote}{name}={P}{close}"
    if quote and re.search(r"\s", bare):
        return f"{quote}{_mask_words(bare)}{close}"  # sh -c "..."
    return word


def _mask_words(text: str) -> str:
    out, at, takes = [], 0, ""
    for m in _WORD_RE.finditer(text):
        out.append(text[at:m.start()])
        at, word = m.end(), m.group(0)
        next_takes = flag_takes(_unquote(word)[1])
        if takes and not next_takes:
            quote, bare = _unquote(word)
            out.append(f"{quote}{_BY_PLACE[takes](bare)}{quote}")
        else:
            out.append(_mask_word(word))
        takes = next_takes
    return "".join(out) + text[at:]


# --- name: value text ------------------------------------------------------
_NAME_RE = re.compile(r"(?<![/\w.\-])([\"']?)([\w.\-]+)\1(?:\s+is)?\s*[:=]\s*")
_VALUE_RE = re.compile(r"\"(?:\\.|[^\"\\])*(?:\"|$)|'[^']*(?:'|$)|[^\"'\n]+", re.DOTALL)


def _mask_named(text: str) -> str:
    out, at = [], 0
    for m in _NAME_RE.finditer(text):
        if m.start() < at or not is_secret_key(m[2]) or text.startswith("//", m.end()):
            continue
        value = _VALUE_RE.match(text, m.end())
        if value is None or value.group(0).startswith(P) or value.group(0).strip("\"'") in ("", P):
            continue
        quote = value.group(0)[0] if value.group(0)[0] in "\"'" else ""
        out.append(text[at:m.end()] + quote + P + quote)
        at = value.end()
    return "".join(out) + text[at:]


def mask_text(text: str) -> str:
    """*text* with everything that looks like a secret replaced by the marker."""
    text = _PEM_RE.sub(lambda m: m[1] + P + m[2], text)
    text = _WEBHOOK_RE.sub(lambda m: m["pre"] + P, text)
    text = _PASSWORD_TOOLS.sub(lambda m: m[1] + P, text)
    text = _mask_addresses(text)
    if "://" not in text:
        # The same without a scheme: name:pass@host, host/v1?api_key=...
        text = re.sub(r"(?<!\S)[^\s@/\"':]+:[^\s@]+@(?=[^\s@]+(?!\S))", P + "@", text)
        text = re.sub(r"\?([^\s\"'<>]+)",
                      lambda m: "?" + _mask_query(m[1]) if "=" in m[1] else m[0], text)
    text = _SCHEME_RE.sub(lambda m: m[1] + P, text)
    text = _BASIC_RE.sub(lambda m: m[1] + P, text)
    text = _mask_words(text)
    text = _mask_named(text)
    text = _TOKEN_SHAPE_RE.sub(P, text)
    return _MORE_SHAPES_RE.sub(P, text)


def mask_at(place: str, text: str) -> str:
    """*text* found at *place* (see ``secret_names.place_of``)."""
    if not text:
        return text
    if place == "webhooks":
        return P if re.match(r"\S+://", text) else mask_text(text)
    if place == "secret":
        return P
    return mask_text(_BY_PLACE[place](text) if place in _BY_PLACE else text)


def places_in_list(place: str, items) -> list[str]:
    """The place of every item: ``["--token", "X"]`` hides the X."""
    out, takes = [], ""
    for item in items:
        next_takes = flag_takes(item) if isinstance(item, str) and place != "secret" else ""
        out.append(takes if takes and not next_takes else place)
        takes = next_takes
    return out


_ONLY_URL_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*://\S+$")


def without_marks(text: str) -> str:
    """*text* usable without its secrets: an address keeps its address part,
    anything else (a command, a key) becomes empty rather than half a value."""
    if not _ONLY_URL_RE.match(text):
        return ""
    parts = _URL_PARTS_RE.match(text.replace(f"{P}@", "", 1))
    kept = [q for q in re.split(r"[&;]", (parts["query"] or "?")[1:]) if q and P not in q]
    clean = parts["scheme"] + parts["host"] + parts["path"] + ("?" + "&".join(kept) if kept else "")
    return "" if P in clean else clean
