# Third party material in native/shell

No icon set, font or other asset is bundled. The login screen's weather glyphs, avatars and buttons are drawn in code, and its type is the system's `Inter` (SIL OFL 1.1, not shipped here). The bar's glyphs (network,
volume, battery) are drawn from plain QML rectangles, and the text uses the
system font (`Inter`, then `Noto Sans`, then `DejaVu Sans`) found at runtime.

Link-time dependencies, all LGPL-3.0 and dynamically linked:

| Component | Licence | Use |
|---|---|---|
| Qt (Core, Gui, Qml, Quick, WaylandClient; Test for tests only) | LGPL-3.0 | UI toolkit |
| LayerShellQt | LGPL-3.0-or-later | layer-shell surfaces |
| Qt DBus, Qt Network, Qt Quick Shapes and Effects | LGPL-3.0 | login screen (AccountsService, greetd socket, drawing) |

`remoteapp/` (`taos-remote-app`) is GPL-3.0-or-later and links, besides Qt:

| Component | Licence | Use |
|---|---|---|
| [moonlight-common-c](https://github.com/moonlight-stream/moonlight-common-c), with ENet (MIT) and nanors (MIT) | GPL-3.0 | the Moonlight stream; built in statically from the commit in `remoteapp/moonlight.ref`, fetched at build time |
| FFmpeg (libavcodec, libavutil) | LGPL-2.1-or-later, or GPL when the distribution builds it so | decoding |
| Opus, PulseAudio client library, OpenSSL | BSD-3-Clause, LGPL-2.1-or-later, Apache-2.0 | sound, this device's certificate |

Data (not shipped): the weather text the login screen shows comes from
[Open-Meteo](https://open-meteo.com), fetched by `weather/taos-weather-cache`
only when the owner opts in. Open-Meteo data is offered under CC BY 4.0; the
free API is for non-commercial use, so a commercial distribution needs their
subscription or its own weather source.

Wayland protocols vendored in `protocols/` (XML with their licence headers intact; the client glue is
generated from them at build time with `wayland-scanner`): `ext-foreign-toplevel-list-v1`,
`ext-image-capture-source-v1` and `ext-image-copy-capture-v1`, from wayland-protocols (MIT licence);
`blur.xml` (`org_kde_kwin_blur_manager`) and `contrast.xml` (`org_kde_kwin_contrast_manager`), from
KDE `plasma-wayland-protocols` (LGPL-2.1-or-later);
`plasma-window-management.xml` (`org_kde_plasma_window_management`), from KDE `plasma-wayland-protocols`
1.17.0 (LGPL-2.1-or-later), used by `taos-bar` for its Window menu.
`taos-overview` and `taos_common` also link libwayland-client (MIT).
