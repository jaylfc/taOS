"""The lock screen's agent list ends above the taOS name in the picture and
scrolls inside itself. The other tabs are not cut.
"""
from __future__ import annotations

#: Where the list may end, as (wide screen, tall screen), by where the name
#: stands in the picture. The "-taos" pictures have it from 41.9% (wide) and
#: 45.6% (tall) of the height.
_TAOS = ("40vh", "44vh")
#: The earlier Flow, Mesh and Terrain: 45% on a wide one, 41% on a tall one.
_EARLIER = ("40vh", "40vh")
#: The neural pictures are one 16:10 file, so a wider screen crops the top and
#: the name moves up with the width: 50vh - 5.8vw, never below 40.7%.
_NEURAL = ("min(38.5vh, 50vh - 5.9vw)", "44vh")
_NAMED = {"graphite": _NEURAL, "default": _NEURAL,
          "flow": _EARLIER, "mesh": _EARLIER, "terrain": _EARLIER}


def list_above_name(wallpaper: str) -> str:
    """CSS for the shown picture; empty when it carries no name."""
    line = _TAOS if wallpaper.endswith("-taos") else _NAMED.get(wallpaper)
    if not line:
        return ""
    wide, tall = line
    return f"body.lockscreen-on {{ --ls-line: {wide}; --ls-line-tall: {tall}; }}\n" + _CSS


# --ls-above is what stands over the head: padding, status bar and gap (54px)
# and the head's own margin. Short screens give up margins and clock size.
_CSS = """
@media (min-height: 561px) {
  body.lockscreen-on { --ls-above: calc(4vh + 54px); }
  body.lockscreen-on .lockscreen .ls-head:has(> .ls-feed[data-view="agents"]) {
    max-height: calc(var(--ls-line) - var(--ls-above));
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
@media (min-height: 561px) and (orientation: portrait) {
  body.lockscreen-on { --ls-line: var(--ls-line-tall); --ls-above: calc(1vh + 54px); }
  body.lockscreen-on .lockscreen .ls-head { margin-top: 1vh; gap: 2px; }
}
@media (min-height: 561px) and (max-height: 1000px) and (orientation: landscape),
       (min-height: 561px) and (max-height: 740px) and (orientation: portrait) {
  body.lockscreen-on { --ls-above: 54px; }
  body.lockscreen-on .lockscreen .ls-head { margin-top: 0; gap: 2px; }
  body.lockscreen-on .ls-time { font-size: min(clamp(56px, 17vw, 88px), 7.5vh); }
  body.lockscreen-on .ls-weather { margin-top: 2px; }
  body.lockscreen-on .ls-views { margin-top: 4px; }
}
"""
