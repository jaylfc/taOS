# Third-party material in native/

The taOS-written code in this tree is AGPL-3.0-or-later (see [`LICENSE.md`](LICENSE.md)). The items
below are not taOS-written, or are derived from other projects. This is the complete list of files
in the tree that carry third-party text. Shell-specific link-time dependencies and data sources are
in [`shell/THIRD-PARTY.md`](shell/THIRD-PARTY.md).

## Files in the tree

| File | Source | Licence | Where the notice lives |
|---|---|---|---|
| `shell/protocols/ext-foreign-toplevel-list-v1.xml` | wayland-protocols | HPND-style permission notice (as shipped by wayland-protocols) | the `<copyright>` element at the top of the file |
| `shell/protocols/ext-image-capture-source-v1.xml` | wayland-protocols | MIT | the `<copyright>` element at the top of the file |
| `shell/protocols/ext-image-copy-capture-v1.xml` | wayland-protocols | MIT | the `<copyright>` element at the top of the file |
| `shell/protocols/plasma-window-management.xml` | KDE plasma-wayland-protocols 1.17.0, unchanged | LGPL-2.1-or-later | the `<copyright>` element at the top of the file |
| `shell/frame/tests/vptool/wlr-virtual-pointer-unstable-v1.xml` | wlr-protocols (`unstable/wlr-virtual-pointer-unstable-v1.xml`), Copyright 2019 Josef Gajdusek | MIT | the `<copyright>` element at the top of the file (verbatim upstream copy); used only by the test tool `vptool` |
| `kwin/tests/saver-lock/wlr-layer-shell-unstable-v1.xml` | wlr-protocols (`unstable/wlr-layer-shell-unstable-v1.xml`, copied from KWin 6.3.6), Copyright 2017 Drew DeVault | HPND-style permission notice | the `<copyright>` element at the top of the file (verbatim copy); used only by the lock screen test program |
| `compositor/patches/swayfx-0.6.1-minimize-registration.patch` | a patch written for taOS against swayfx 0.6.1 (swayfx is a fork of sway) | MIT, the licence of swayfx and sway (Copyright 2016-2017 Drew DeVault and contributors). A patch to an MIT project is distributed under that project's licence. | this file and `compositor/README.md`; the patch itself is left byte-identical because `compositor/build.sh` pins its sha256 |
| `mesh/tests/fixtures/meshtastic.json` (four frames marked `recorded`) | byte strings copied from the test files of meshtastic/python (captures of a real Heltec V2.1 radio), GPL-3.0 | GPL-3.0, compatible with AGPL-3.0-or-later; used as test data only | `source` URL on each frame |
| `plugins/org.taos.airpods/src/aap.h`, `aap.cpp`, `aapsession.h`, `aapsession.cpp` | the AirPods accessory protocol (AAP) as implemented and documented by LibrePods (<https://github.com/librepods-org/librepods>: `linux/airpods_packets.h`, `linux/BasicControlCommand.hpp`, `linux/battery.hpp`, `linux/eardetection.hpp`, `linux/enums.h`, `linux/main.cpp`, `docs/AAP Definitions.md`), Copyright (C) 2025 LibrePods contributors; rewritten for taOS, no LibrePods file copied whole | GPL-3.0-or-later; the AirPods plugin as a whole is distributed under AGPL-3.0-or-later as GPL-3.0 section 13 permits | the header of each file and the plugin's `NOTICE` (shipped inside the plugin package) |
| `plugins/org.taos.airpods/tests/test_aap.cpp`, `tests/fakeaap.h` (packet bytes) | example packets from LibrePods' `docs/AAP Definitions.md` and the packet constants of its Linux code; the metadata packet is made up (the documented one carries real serial numbers and is not copied) | GPL-3.0-or-later (protocol facts; listed for completeness) | the comment at the top of the file |
| `mesh/src/meshtastic_enums.rs` | enum names and numbers (regions, modem presets, roles, hardware models) generated from the meshtastic/protobufs files by `mesh/tests/fixtures/gen_device_fixtures.py`, GPL-3.0 | GPL-3.0, compatible with AGPL-3.0-or-later; data tables only | header of the generated file |
| `kwin/swaybg/taos-swaybg-namespace.patch`, `kwin/swaybg/LICENSE`, `kwin/swaybg/README` | a patch written for taOS against swaybg 1.2.1 (<https://github.com/swaywm/swaybg>) and swaybg's licence text | MIT, the licence of swaybg (Copyright 2016-2017 Drew DeVault and contributors). A patch to an MIT project is distributed under that project's licence. The compiled `taos-kwin-swaybg` is never committed: `kwin/swaybg/build.sh` builds it from the sha256-pinned upstream tarball. The patch owes an upstream request (a namespace option) and goes away when the own wallpaper client replaces it. | `kwin/swaybg/LICENSE` and `kwin/swaybg/README` |
| `kwin/grants/org.kde.spectacle.desktop` | a copy of the Spectacle (KDE) desktop and global-shortcut definitions, kept so KWin grants Spectacle its screenshot interfaces; interim until the taOS screenshot face | GPL-2.0-or-later (KDE Spectacle), compatible with AGPL-3.0-or-later | KDE Spectacle's own licence; not bundled as a program: KWin and Spectacle come from the distribution |

## Fetched at build time, not in the tree

`compositor/build.sh` downloads sha256-pinned source tarballs of wayland, wayland-protocols,
libdrm, pixman, wlroots, scenefx and swayfx (MIT or MIT-style licences). They are built into a
private prefix and are not part of this repository.

## Libraries linked, not copied

Qt 6 and LayerShellQt (LGPL-3.0, dynamically linked), libwayland (MIT), GStreamer 1.x and its plugin sets (LGPL-2.1-or-later, loaded at run time by `stream/`, with `x264enc` from gst-plugins-ugly, GPL-2.0-or-later, as the software fallback; the `gstreamer*` Rust bindings are MIT/Apache-2.0), `wf-recorder` (MIT, run as a child process by `stream/`), libzim and libxapian (GPL-2.0-or-later, dynamically linked, from the distribution; Survival Studio, see `apps/survival/NOTICE`), `serialport` (MPL-2.0), `zbus` and `nix` (MIT), used by `mesh/` and linked unmodified, and the Rust crates named in
`Cargo.lock` (each under its own licence; none is vendored here). No library source is copied
into the tree.

`scene/saver/protocols/kde-lockscreen-overlay-v1.xml` is the protocol description from KDE's plasma-wayland-protocols (SPDX-FileCopyrightText 2022 Aleix Pol Gonzalez, LGPL-2.1-or-later), copied unchanged; `wayland-scanner` turns it into code at build time.

Qt Shader Tools (library LGPL-3.0, the `qsb` tool GPL-3.0) is installed by `ci/install-qt.sh` and used only while building, to compile shaders to `.qsb` files; it is not linked into the desktop bundle and is not shipped.

## Libraries copied into the desktop bundle

The CI-built desktop bundle links Survival Studio against the build runner's libzim (`libzim.so.8`), which Debian 13 does
not package, so it carries that library and the ICU it uses (`libicu74`, Unicode licence) in `/opt/taos/apps/lib`,
unmodified apart from the RUNPATH. libzim is GPL-2.0-or-later with some files GPL-3.0-or-later (upstream source headers),
so as a whole GPL-3.0-or-later. Its source package (exact version, with Ubuntu's patches) and our build scripts are
attached to every release that carries the bundle; `/opt/taos/apps/licenses` holds the copyright files, the GPL texts
and `SOURCES.txt`, which names those archives. libxapian (GPL-2.0-or-later), libzstd and liblzma come from Debian's own
packages: they are not carried and not linked in statically.

It also carries libyaml (`libyaml-0.so.2`, MIT), which `taos-store-index` reads the Debian catalogue with, in the same
folder and with its copyright file beside the others.

## Artwork, fonts, sounds, wallpapers

* Icons: the SVG application icons under `apps/icons/` and `apps/settings/icons/` were drawn for taOS from
  plain shapes (rectangles, paths, strokes) and are AGPL-3.0-or-later like the rest of the tree. They
  are not derived from any third-party icon set.
* Line icons: `apps/common/qml/Taos/Apps/Glyph.qml` holds path data from the Lucide icon set (ISC), itself a fork of
  Feather (MIT); these shapes ARE derived from third-party work. The two permission notices follow.
* Store artwork (`apps/store/assets/`, details in `apps/store/assets/NOTICE`):
  * `icons/webapp-*.svg` (8 files): glyphs from Simple Icons 13.21.0, CC0 1.0, drawn white on a rounded square in the
    brand colour. CC0 does not waive trademark or brand-guideline rights; the marks only identify the sites they open.
  * `icons/*.png` (47 files, 128 px): app and project icons from the dashboard-icons collection
    (https://github.com/homarr-labs/dashboard-icons, Apache-2.0), plus `hermes-agent.png` from this repository.
    The names and logos belong to their owners and are used only to identify the apps in the Store.
  * `covers/*.jpg` (15 files): the banner art of the web Store (`desktop/public/store-covers` in this repository),
    which are the projects' own promotional pictures or screenshots, converted from webp. They identify the apps and
    are not covered by this tree's licence; each stays under its owner's terms.
* Fonts: the UI asks for `Inter`, `Noto Sans` or `DejaVu Sans` from the system and bundles none, except the Parallax
  theme (`shell/themes/parallax/fonts/`), which carries six TrueType files used under the SIL Open Font License 1.1,
  each family with its licence text beside it (`OFL-<family>.txt`) and listed in `shell/themes/parallax/NOTICE`:
  Chakra Petch (Copyright 2018 The Chakra Petch Project Authors), IBM Plex Mono (Copyright © 2017 IBM Corp. with Reserved Font Name "Plex") and
  Barlow (Copyright 2017 The Barlow Project Authors). The fonts are unmodified.
* Sounds: none.
* Wallpapers: `shell/themes/parallax/wallpaper-ember.png`, `wallpaper-paper.png`, `wallpaper-signal.png` and
  `shell/themes/workbench/wallpaper.png` were generated for the themes from plain shapes and gradients (a polar grid
  and scattered points, a flat gradient) and are part of taOS, AGPL-3.0-or-later. No photograph or third-party image
  is used.
* Other wallpapers: none are in this tree. The greeter and session read wallpapers from
  `/usr/share/taos/wallpapers` (or `TAOS_WALLPAPER_DIR`); when no wallpaper is installed they draw
  a plain colour. A wallpaper set, if one is installed, is licensed separately by its own notice.
* Weather data and the WMO code table: see `shell/THIRD-PARTY.md`. `shell/weather/wmo-codes.tsv` is a
  taOS-written mapping from WMO code numbers to icon ids and short English phrases.

### Lucide and Feather permission notices (Glyph.qml)

    Lucide (ISC) and Feather (MIT) notices for the line icons in Taos.Apps Glyph.qml
    
      Glyph.qml holds path data taken from, or traced on, the Lucide icon set (https://lucide.dev), which is itself a fork
      of Feather. Some of the shapes are therefore derived from third-party work, not drawn for taOS from scratch.
    
      ISC License (Lucide)
      Copyright (c) for portions of Lucide are held by Cole Bemis 2013-2022 as part of Feather (MIT).
      All other copyright (c) for Lucide are held by Lucide Contributors 2022.
      Permission to use, copy, modify, and/or distribute this software for any purpose with or without fee is hereby
      granted, provided that the above copyright notice and this permission notice appear in all copies.
      THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES WITH REGARD TO THIS SOFTWARE INCLUDING ALL
      IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR ANY SPECIAL, DIRECT,
      INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN
      AN ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF OR IN CONNECTION WITH THE USE OR
      PERFORMANCE OF THIS SOFTWARE.
    
      MIT License (Feather)
      Copyright (c) 2013-2023 Cole Bemis
      Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
      documentation files (the "Software"), to deal in the Software without restriction, including without limitation the
      rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to
      permit persons to whom the Software is furnished to do so, subject to the following conditions: The above copyright
      notice and this permission notice shall be included in all copies or substantial portions of the Software.
      THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE
      WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
      COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
      OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
