#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Verify >= 4.5 WCAG contrast for solid #EDEDEE lock screen ink over:
1. The brightest 0.1% of all six built-in dark wallpapers in both 3840x2160 (desktop)
   and 1080x2400 (mobile) behind the 25% #0B0B0C (#400B0B0C) scrim.
2. Pure white (#FFFFFF) theme-own wallpaper behind the strong scrim (#A60B0B0C desktop,
   #AD0B0B0C mobile).
"""
import math
import os
import sys

try:
    from PIL import Image
except ImportError:
    print("SKIP: Pillow not installed")
    sys.exit(0)

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
WP_ROOT = os.path.join(REPO, "distro", "packages", "taos-wallpapers", "usr", "share", "taos", "wallpapers")
WALLPAPERS = ("neural", "fjord", "terrain", "dune", "mesh", "flow")
INK_RGB = (0xED / 255.0, 0xED / 255.0, 0xEE / 255.0)
SCRIM_RGB = (0x0B / 255.0, 0x0B / 255.0, 0x0C / 255.0)


def lin(c: float) -> float:
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def rel_lum(r: float, g: float, b: float) -> float:
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def composite(fg, bg, alpha: float):
    return tuple(bg[i] * (1.0 - alpha) + fg[i] * alpha for i in range(3))


def contrast(fg, bg) -> float:
    l1, l2 = rel_lum(*fg), rel_lum(*bg)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def check_builtin() -> None:
    scrim_alpha = 0x40 / 255.0  # 25% #0B0B0C
    for size, base_rgb, label in (
        ("3840x2160", (0x0B / 255.0, 0x0B / 255.0, 0x0C / 255.0), "desktop"),
        ("1080x2400", (0x14 / 255.0, 0x14 / 255.0, 0x15 / 255.0), "mobile"),
    ):
        for wp in WALLPAPERS:
            path = os.path.join(WP_ROOT, wp, f"dark-{size}.jpg")
            assert os.path.isfile(path), f"missing {path}"
            im = Image.open(path).convert("RGB")
            # Downsample slightly for speed while preserving distribution; check 99.9th percentile.
            im.thumbnail((640, 640))
            lums = sorted(rel_lum(r / 255.0, g / 255.0, b / 255.0) for r, g, b in im.getdata())
            idx = min(len(lums) - 1, int(math.floor(len(lums) * 0.999)))
            # Approximate brightest 0.1% sRGB channel from its luminance for conservative worst-case composite.
            p999_lum = lums[idx]
            # Inverse sRGB for grey with luminance p999_lum:
            c = p999_lum * 12.92 if p999_lum <= 0.0031308 else 1.055 * (p999_lum ** (1.0 / 2.4)) - 0.055
            c = max(0.0, min(1.0, c))
            after_wp = composite((c, c, c), base_rgb, 0.55)
            after_scrim = composite(SCRIM_RGB, after_wp, scrim_alpha)
            cr = contrast(INK_RGB, after_scrim)
            print(f"ok   {label:7s} {wp:8s} {size} p99.9 contrast={cr:.2f}")
            assert cr >= 4.5, f"{label} {wp} {size}: contrast {cr:.2f} < 4.5"


def check_pure_white_own() -> None:
    for label, base_rgb, strong_alpha in (
        ("desktop", (0x0B / 255.0, 0x0B / 255.0, 0x0C / 255.0), 0xA6 / 255.0),
        ("mobile", (0x14 / 255.0, 0x14 / 255.0, 0x15 / 255.0), 0xAD / 255.0),
    ):
        after_wp = composite((1.0, 1.0, 1.0), base_rgb, 0.55)
        after_scrim = composite(SCRIM_RGB, after_wp, strong_alpha)
        cr = contrast(INK_RGB, after_scrim)
        print(f"ok   {label:7s} pure-white own-picture contrast={cr:.2f}")
        assert cr >= 4.5, f"{label} pure white own picture: contrast {cr:.2f} < 4.5"


if __name__ == "__main__":
    check_builtin()
    check_pure_white_own()
    print("-- all 14 lock screen contrast checks passed")
