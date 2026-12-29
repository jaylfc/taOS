"""The console lock screen's picture.

The standard is the desktop's very picture; the owner may choose another. Both
choices live with the other desktop settings (``wallpaper``, ``lockOwn``,
``lockWallpaper``, ``wallpaperScheme``), so they follow the person.

Only built-in pictures are ever drawn: this page is shown before sign-in, so
nothing from the settings is written into it except a name checked against the
files on disk.
"""
from __future__ import annotations

import logging
import math
import re
from pathlib import Path

logger = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

#: The veil behind the clock and the password field, and the alpha of the
#: faintest text on it. A dark picture is veiled black under white text, a light
#: one white under dark text. Either way 4.5:1 holds over any pixel.
SCRIM = 0.62
TEXT_ALPHA = 0.92
#: (veil, text) as RGB.
DARK = ((0, 0, 0), (255, 255, 255))
LIGHT = ((255, 255, 255), (16, 16, 20))

#: The desktop's gradient wallpapers (desktop/src/stores/theme-store.ts).
GRADIENTS = {
    "deep-indigo": "linear-gradient(160deg, #1a1b2e 0%, #1e2140 40%, #252848 100%)",
    "midnight": "linear-gradient(135deg, #0f0c29 0%, #302b63 50%, #24243e 100%)",
    "aurora": "linear-gradient(135deg, #0f2027 0%, #203a43 40%, #2c5364 100%)",
    "dusk": "linear-gradient(135deg, #1a1a2e 0%, #16213e 40%, #0f3460 100%)",
    "forest": "linear-gradient(160deg, #0d1b0e 0%, #1a2f1a 40%, #1e3a1e 100%)",
    "ocean": "linear-gradient(160deg, #0a192f 0%, #0d2847 40%, #112d4e 100%)",
    "charcoal": "linear-gradient(180deg, #1c1c1c 0%, #2d2d2d 100%)",
    "gunmetal": "linear-gradient(165deg, #16181f 0%, #1f232c 50%, #252a35 100%)",
}

#: Single-picture wallpapers: (scheme, shape) -> file under /static/.
SINGLES = {
    "graphite": {
        ("dark", "wide"): "wallpaper-graphite.png",
        ("dark", "tall"): "wallpaper-graphite-mobile.png",
        ("light", "wide"): "wallpaper-graphite-light.png",
        ("light", "tall"): "wallpaper-graphite-light-mobile.png",
    },
    "default": {
        ("dark", "wide"): "wallpaper.png",
        ("dark", "tall"): "wallpaper-mobile.png",
    },
}

#: One picture per screen class: (media query or None, the size to aim for).
CLASSES = (
    (None, (2560, 1440)),
    ("(min-aspect-ratio: 21/10)", (3440, 1440)),
    ("(min-aspect-ratio: 29/10)", (3840, 1200)),
    ("(orientation: portrait)", (1080, 2400)),
)


def _fit(sizes: list[tuple[int, int]], want: tuple[int, int]) -> tuple[int, int]:
    """The web desktop's pick (pick-wallpaper-file.ts): same orientation,
    nearest shape, then the smallest large enough, else the largest."""
    w, h = want
    pool = [s for s in sizes if (s[0] >= s[1]) == (w >= h)] or sizes

    def distance(s):
        return abs(math.log((s[0] / s[1]) / (w / h)))

    nearest = min(distance(s) for s in pool)
    same = sorted((s for s in pool if distance(s) == nearest), key=lambda s: s[0] * s[1])
    return next((s for s in same if s[0] >= w and s[1] >= h), same[-1])


def pictures(wallpaper: object, scheme: str) -> list[tuple[str | None, str]] | None:
    """``[(media query, CSS image)]`` for a wallpaper, or None if the lock
    screen cannot draw it (unknown, removed, animated, or from the web)."""
    if not isinstance(wallpaper, str) or not re.fullmatch(r"[a-z][a-z0-9-]*", wallpaper):
        return None
    if wallpaper in GRADIENTS:
        return [(None, GRADIENTS[wallpaper])]
    single = SINGLES.get(wallpaper)
    if single:
        wide = single.get((scheme, "wide")) or single[("dark", "wide")]
        tall = single.get((scheme, "tall")) or single[("dark", "tall")]
        return [(None, f"url('/static/{wide}')"),
                ("(orientation: portrait)", f"url('/static/{tall}')")]
    folder = STATIC_DIR / "wallpapers" / wallpaper
    sizes = []
    for path in folder.glob(f"{scheme}-*x*.jpg"):
        match = re.fullmatch(rf"{scheme}-(\d+)x(\d+)\.jpg", path.name)
        if match:
            sizes.append((int(match[1]), int(match[2])))
    if not sizes:
        return None
    out = []
    for query, want in CLASSES:
        w, h = _fit(sizes, want)
        out.append((query, f"url('/static/wallpapers/{wallpaper}/{scheme}-{w}x{h}.jpg')"))
    return out


#: Pictures with the taOS name in them, besides the "-taos" ones: the neural
#: pictures and the earlier ones with a faint name.
_ALSO_NAMED = ("graphite", "default", "flow", "mesh", "terrain")


def style_for(settings: dict) -> str:
    """The lock screen's ``<style>`` for these settings; empty keeps it plain."""
    scheme = "light" if settings.get("wallpaperScheme") == "light" else "dark"
    own = pictures(settings.get("lockWallpaper"), scheme) if settings.get("lockOwn") else None
    # A missing own picture falls back to the desktop's.
    name = settings.get("lockWallpaper") if own else settings.get("wallpaper")
    chosen = own or pictures(name, scheme)
    if not chosen:
        return ""
    named = name.endswith("-taos") or name in _ALSO_NAMED
    rules = []
    for query, image in chosen:
        rule = f"body.lockscreen-on {{ --ls-picture: {image}; }}"
        rules.append(f"@media {query} {{ {rule} }}" if query else rule)
    # Gradients and the Classic picture are dark in both schemes.
    light = scheme == "light" and any("light" in image for _, image in chosen)
    css = "\n".join(rules) + _chrome(*(LIGHT if light else DARK))
    if named:
        css += _LIST_ABOVE_NAME
    return "<style>\n" + css + "</style>\n"


def _chrome(veil: tuple[int, int, int], ink: tuple[int, int, int]) -> str:
    """The veil leaves 42% to 72% of the height alone: the taOS name stands there."""
    def shade(alpha):
        return f"rgba({veil[0]},{veil[1]},{veil[2]},{alpha:.3g})"

    def text(alpha=TEXT_ALPHA):
        return f"rgba({ink[0]},{ink[1]},{ink[2]},{alpha:.3g})"

    css = f"""
body.lockscreen-on:not(.ls-black) {{
  background:
    linear-gradient(180deg, {shade(SCRIM)} 0 31%, {shade(SCRIM * 0.7)} 35%,
                    {shade(SCRIM * 0.25)} 39%, {shade(0)} 42%, {shade(0)} 72%,
                    {shade(SCRIM * 0.6)} 75%, {shade(SCRIM)} 78%),
    var(--ls-picture) center / cover no-repeat {f"rgb{veil}"};
}}
body.lockscreen-on .lockscreen[data-closing="1"],
body.lockscreen-on .lockscreen[data-opening="1"] {{ background: inherit; }}
body.lockscreen-on .ls-date,
body.lockscreen-on .ls-unlock-label,
body.lockscreen-on .ls-statusbar .ls-widget,
body.lockscreen-on .ls-statusbar .ls-widget b,
body.lockscreen-on .ls-weather *,
body.lockscreen-on .ls-empty,
body.lockscreen-on .ls-empty b {{ color: {text()}; }}
body.lockscreen-on .ls-empty {{ background: {shade(SCRIM)}; border-radius: 14px; padding: 8px 14px; }}
@media (orientation: landscape) and (max-height: 560px) {{
  body.lockscreen-on:not(.ls-black) {{
    background:
      linear-gradient({shade(SCRIM)}, {shade(SCRIM)}),
      var(--ls-picture) center / cover no-repeat {f"rgb{veil}"};
  }}
}}
"""
    if ink != DARK[1]:
        css += f"""body.lockscreen-on .ls-time {{ color: {text(1)}; }}
body.lockscreen-on .ls-view-tab,
body.lockscreen-on .ls-quick {{ color: {text()}; }}
body.lockscreen-on .ls-quick {{ background: {text(0.1)}; }}
body.lockscreen-on .ls-quick[aria-pressed="true"] {{ background: #fff; }}
body.lockscreen-on .ls-unlock .ls-grabber {{ background: {text(0.45)}; }}
"""
    return css + _PASSWORD_ROW


# The password as one low row, so it starts below the taOS name.
_PASSWORD_ROW = f"""
/* the sheet's own grey button and hints are under 4.5:1 */
body.lockscreen-on .ls-foot button[type="submit"] {{ background: #5b6170; }}
body.lockscreen-on .ls-foot input::placeholder {{ color: rgba(255,255,255,0.6); }}
body.lockscreen-on .ls-foot .method-switch {{ color: rgba(255,255,255,{TEXT_ALPHA}); }}
/* a low sheet's shadow would still show at the foot while it is put away */
body.lockscreen-on .lockscreen:not([data-sheet="passcode"]) .ls-foot {{ box-shadow: none; }}
@media (min-height: 561px) {{
  body.lockscreen-on .lockscreen .ls-foot {{
    max-width: 700px; padding: 2px 14px calc(env(safe-area-inset-bottom, 0px) + 2px);
  }}
  body.lockscreen-on .ls-foot .pw-panel:not([hidden]) {{
    display: flex; flex-wrap: wrap; align-items: center; justify-content: center;
    gap: 2px 12px; width: 100%; max-width: none;
  }}
  body.lockscreen-on .ls-foot label.field {{ flex: 1 1 180px; max-width: 320px; margin: 0; }}
  body.lockscreen-on .ls-foot label.field > span {{
    position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%);
  }}
  body.lockscreen-on .ls-foot input[type="password"] {{ height: 44px; }}
  body.lockscreen-on .ls-foot .pw-panel button[type="submit"] {{
    width: auto; min-height: 44px; margin: 0; padding: 0 22px; order: 1;
  }}
  body.lockscreen-on .ls-foot .checkbox {{
    margin: 0; min-height: 20px; order: 2; color: rgba(255,255,255,{TEXT_ALPHA});
  }}
  body.lockscreen-on .ls-foot .method-switch {{ flex-basis: 100%; order: 3; }}
}}
"""


# The agent list ends above the name and scrolls inside itself. The name starts
# at about 45% of a phone's height and 41% of a wide screen's; the 54px is what
# stands above the head (padding, status bar, gap). The other tabs are not cut.
_LIST_ABOVE_NAME = """
@media (min-height: 561px) {
  body.lockscreen-on .lockscreen .ls-head:has(> .ls-feed[data-view="agents"]) {
    max-height: calc(40vh - 4vh - 54px);
  }
  body.lockscreen-on .ls-head > * { flex-shrink: 0; }
  body.lockscreen-on .ls-head > .ls-feed { flex-shrink: 1; min-height: 62px; }
  body.lockscreen-on .ls-time { font-size: min(clamp(56px, 17vw, 88px), 9vh); }
  body.lockscreen-on .ls-feed .ls-islands { margin-top: 0; }
  body.lockscreen-on .ls-feed[data-fade="bottom"],
  body.lockscreen-on .ls-feed[data-fade="both"] {
    -webkit-mask-image: linear-gradient(to bottom, #000 calc(100% - 14px), transparent 100%);
    mask-image: linear-gradient(to bottom, #000 calc(100% - 14px), transparent 100%);
  }
}
@media (min-height: 561px) and (max-height: 800px) and (orientation: landscape) {
  body.lockscreen-on .lockscreen .ls-head { margin-top: 0; gap: 2px; }
  body.lockscreen-on .lockscreen .ls-head:has(> .ls-feed[data-view="agents"]) {
    max-height: calc(40vh - 54px);
  }
  body.lockscreen-on .ls-time { font-size: 7.5vh; }
  body.lockscreen-on .ls-weather { margin-top: 2px; }
  body.lockscreen-on .ls-views { margin-top: 4px; }
}
@media (min-height: 561px) and (orientation: portrait) {
  body.lockscreen-on .lockscreen .ls-head { margin-top: 1vh; gap: 2px; }
  body.lockscreen-on .lockscreen .ls-head:has(> .ls-feed[data-view="agents"]) {
    max-height: calc(44vh - 1vh - 54px);
  }
}
"""


async def dress(request, page: str) -> str:
    """Put the chosen picture on a rendered lock screen."""
    try:
        settings = await request.app.state.desktop_settings.get_settings("user")
        style = style_for(settings)
    except Exception:
        # Signing in matters more than the picture: keep the plain screen.
        logger.warning("lock screen picture unavailable", exc_info=True)
        return page
    return page.replace("</head>", style + "</head>", 1)
