"""taOS desktop terminal fonts: JetBrainsMono Nerd Font is the default monospace
with fontconfig fallback so every terminal shows Nerd glyphs (e.g. U+F07B)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
FONT = REPO / "native" / "shell" / "themes" / "parallax" / "fonts" / "JetBrainsMonoNerdFont-Regular.ttf"
THEME = REPO / "native" / "shell" / "themes" / "parallax" / "theme.json"
INSTALL = REPO / "native" / "install-desktop.sh"
GLYPH = "F07B"


def _fontconfig_available() -> bool:
    return shutil.which("fc-match") is not None and shutil.which("fc-cache") is not None


@pytest.mark.skipif(not _fontconfig_available(), reason="fontconfig not installed")
def test_nerd_font_vendored_listed_and_resolves(tmp_path: Path) -> None:
    # 1. the Nerd font ships with the parallax theme (desktop and phone)
    assert FONT.is_file(), f"vendored Nerd font missing: {FONT}"
    theme = THEME.read_text(encoding="utf-8")
    assert f'"{FONT.name}"' in theme, "parallax theme does not list the Nerd font"
    # 2. the desktop install wires it as the default monospace with fontconfig fallback
    install = INSTALL.read_text(encoding="utf-8")
    assert "61-taos-nerd-monospace.conf" in install
    assert "JetBrainsMono Nerd Font" in install
    # 3. fontconfig resolves the Nerd glyph codepoint to an installed font
    fonts = tmp_path / "fonts"
    fonts.mkdir()
    (fonts / FONT.name).write_bytes(FONT.read_bytes())
    conf = tmp_path / "fonts.conf"
    conf.write_text(
        '<?xml version="1.0"?>\n'
        '<!DOCTYPE fontconfig SYSTEM "fonts.dtd">\n'
        "<fontconfig>\n"
        f'  <dir>{fonts}</dir>\n'
        '  <match target="pattern">\n'
        '    <test name="family"><string>monospace</string></test>\n'
        '    <edit name="family" mode="prepend" binding="strong">\n'
        '      <string>JetBrainsMono Nerd Font</string>\n'
        '    </edit>\n'
        '  </match>\n'
        "</fontconfig>\n",
        encoding="utf-8",
    )
    subprocess.run(["fc-cache", str(fonts)], check=True, capture_output=True)
    res = subprocess.run(
        ["fc-match", f"monospace:charset={GLYPH}"],
        env={"HOME": str(tmp_path), "FONTCONFIG_FILE": str(conf), "PATH": "/usr/bin:/bin"},
        capture_output=True, text=True, check=True,
    )
    assert FONT.name in res.stdout, res.stdout
    assert "JetBrainsMono Nerd Font" in res.stdout, res.stdout
