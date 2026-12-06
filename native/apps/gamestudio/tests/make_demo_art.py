#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Small pictures for the Game Studio screenshots and tests, drawn here from nothing (no outside art).

  make_demo_art.py images <dir>             a handful of sprite and tile sheets as PNG files
  make_demo_art.py turntable <dir> <shape>  eight pictures around a crate or a barrel, as the stand-in Blender
                                            hands them back (FAKE_BLENDER_PICTURES points at the folder)
Only the standard library is used.
"""
import math
import os
import struct
import sys
import zlib


def write_png(path, w, h, px):
    raw = bytearray()
    for y in range(h):
        raw.append(0)
        for x in range(w):
            raw.extend(px[y * w + x])
    def chunk(tag, data):
        return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack("!IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b""))


def sprite(path, rows, palette, scale=16, bg=(24, 27, 33)):
    h, w = len(rows), len(rows[0])
    px = []
    for y in range(h * scale):
        for x in range(w * scale):
            px.append(palette.get(rows[y // scale][x // scale], bg))
    write_png(path, w * scale, h * scale, px)


def images(out):
    os.makedirs(out, exist_ok=True)
    sprite(os.path.join(out, "Fox runner.png"), [
        "................",
        "..o.......o.....",
        "..oo.....oo.....",
        "..ooooooooo.....",
        "..owooooowo.....",
        "..ooooooooo..o..",
        "...ooocooo..oo..",
        "....ooooooooo...",
        "...oooooooooo...",
        "...ooooooooow...",
        "...oo.oo.oo.....",
        "...oo.oo.oo.....",
        "................"], {"o": (226, 132, 62), "w": (244, 240, 232), "c": (40, 30, 26)})
    sprite(os.path.join(out, "Roof tiles.png"), [
        "aabbaabbaabbaabb",
        "abbaabbaabbaabba",
        "ccccccccccccccc.",
        "bbaabbaabbaabbaa",
        "baabbaabbaabbaab",
        "ccccccccccccccc.",
        "aabbaabbaabbaabb",
        "abbaabbaabbaabba",
        "ccccccccccccccc.",
        "bbaabbaabbaabbaa",
        "baabbaabbaabbaab",
        "ccccccccccccccc."], {"a": (120, 72, 66), "b": (150, 92, 80), "c": (70, 44, 44)})
    sprite(os.path.join(out, "Gem.png"), [
        "............",
        "....yyyy....",
        "...ywwyyy...",
        "..ywwyyyyy..",
        ".yywyyyyyyy.",
        ".yyyyyyyydd.",
        "..yyyyyydd..",
        "...yyyydd...",
        "....yydd....",
        ".....dd.....",
        "............"], {"y": (227, 180, 84), "w": (250, 232, 180), "d": (176, 128, 48)})
    # a night sky: a soft vertical fade with a few fixed stars and a moon
    w, h = 256, 144
    stars = {(23, 18), (60, 40), (97, 12), (140, 30), (181, 52), (220, 20), (201, 88), (36, 76), (120, 70), (160, 100)}
    px = []
    for y in range(h):
        t = y / (h - 1)
        base = (int(14 + 26 * t), int(18 + 30 * t), int(38 + 44 * t))
        for x in range(w):
            c = base
            if (x, y) in stars:
                c = (236, 236, 240)
            if (x - 206) ** 2 + (y - 36) ** 2 <= 14 ** 2:
                c = (232, 226, 204)
            px.append(c)
    write_png(os.path.join(out, "Night sky.png"), w, h, px)


def fill_polygon(buf, w, h, pts, colour):
    ys = [p[1] for p in pts]
    for y in range(max(0, int(min(ys))), min(h - 1, int(max(ys))) + 1):
        xs = []
        for i in range(len(pts)):
            (x1, y1), (x2, y2) = pts[i], pts[(i + 1) % len(pts)]
            if (y1 <= y + 0.5 < y2) or (y2 <= y + 0.5 < y1):
                xs.append(x1 + (y + 0.5 - y1) * (x2 - x1) / (y2 - y1))
        xs.sort()
        for a, b in zip(xs[0::2], xs[1::2]):
            for x in range(max(0, int(a + 0.5)), min(w - 1, int(b + 0.5)) + 1):
                buf[y * w + x] = colour


def solid(shape):
    """Vertices and faces (outward, counter-clockwise seen from outside) of a crate or a barrel."""
    if shape == "barrel":
        n, r, hgt = 18, 0.62, 1.7
        v = [(r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n), z) for z in (0, hgt) for i in range(n)]
        f = [[i, (i + 1) % n, n + (i + 1) % n, n + i] for i in range(n)]
        f.append([n + i for i in range(n)])
        f.append([n - 1 - i for i in range(n)])
        return v, f, (118, 132, 150)
    s = 0.8
    v = [(-s, -s, 0), (s, -s, 0), (s, s, 0), (-s, s, 0), (-s, -s, 2 * s), (s, -s, 2 * s), (s, s, 2 * s), (-s, s, 2 * s)]
    f = [[0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7], [4, 5, 6, 7], [3, 2, 1, 0]]
    return v, f, (168, 132, 92)


def turntable(out, shape, count=8, size=384):
    os.makedirs(out, exist_ok=True)
    verts, faces, base = solid(shape)
    tilt = math.radians(28)
    light = (0.35, -0.55, 0.76)
    for k in range(count):
        a = 2 * math.pi * k / count + 0.4
        cam = []
        for (x, y, z) in verts:
            xr, yr = x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)
            # the camera looks down on the object: depth and screen height from where the point is
            cam.append((xr, yr * math.cos(tilt) - (z - 0.8) * math.sin(tilt), (z - 0.8) * math.cos(tilt) + yr * math.sin(tilt)))
        buf = []
        for y in range(size):
            t = y / (size - 1)
            buf.extend([(int(30 + 14 * t), int(33 + 15 * t), int(40 + 16 * t))] * size)
        # the floor shadow
        fill_polygon(buf, size, size, [(size / 2 + 96 * math.cos(i / 12 * math.pi), size * 0.735 + 42 * math.sin(i / 12 * math.pi)) for i in range(24)], (24, 26, 32))
        drawn = []
        for face in faces:
            p0, p1, p2 = (verts[face[0]], verts[face[1]], verts[face[2]])
            nx = (p1[1] - p0[1]) * (p2[2] - p0[2]) - (p1[2] - p0[2]) * (p2[1] - p0[1])
            ny = (p1[2] - p0[2]) * (p2[0] - p0[0]) - (p1[0] - p0[0]) * (p2[2] - p0[2])
            nz = (p1[0] - p0[0]) * (p2[1] - p0[1]) - (p1[1] - p0[1]) * (p2[0] - p0[0])
            ln = math.sqrt(nx * nx + ny * ny + nz * nz) or 1
            nx, ny, nz = nx / ln, ny / ln, nz / ln
            # the normal turned with the object, then its depth part as the camera sees it
            rx, ry = nx * math.cos(a) - ny * math.sin(a), nx * math.sin(a) + ny * math.cos(a)
            depth = ry * math.cos(tilt) - nz * math.sin(tilt)
            if depth >= 0:
                continue
            shade = max(0.0, rx * light[0] + ry * light[1] + nz * light[2])
            col = tuple(min(255, int(c * (0.42 + 0.72 * shade))) for c in base)
            pts = [(size / 2 + cam[i][0] * size * 0.24, size * 0.56 - cam[i][2] * size * 0.24) for i in face]
            drawn.append((sum(cam[i][1] for i in face) / len(face), pts, col))
        for _, pts, col in sorted(drawn, key=lambda d: -d[0]):
            fill_polygon(buf, size, size, pts, col)
        write_png(os.path.join(out, "turn-%d.png" % k), size, size, buf)


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "images":
        images(sys.argv[2])
    elif len(sys.argv) >= 4 and sys.argv[1] == "turntable":
        turntable(sys.argv[2], sys.argv[3])
    else:
        sys.exit(__doc__)
