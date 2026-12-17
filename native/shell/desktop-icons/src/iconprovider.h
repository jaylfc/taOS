// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QQuickImageProvider>

// image://desktopicon/<icon name, absolute path or :/resource>[|fallback...]: the icon theme's art at the requested size. A mime icon the theme
// lacks falls back to its generic family ("text-markdown" to "text-x-generic"), then to a plain document, so a tile
// never shows an empty square. Symbolic menu glyphs ("folder-new") are looked up as "<name>-symbolic" first.
class DesktopIconProvider : public QQuickImageProvider {
public:
    DesktopIconProvider() : QQuickImageProvider(QQuickImageProvider::Pixmap) {}
    QPixmap requestPixmap(const QString &id, QSize *size, const QSize &requested) override;
    // Makes sure a theme with real art is in use: the configured one when it exists, else Adwaita.
    static void chooseTheme();
};
