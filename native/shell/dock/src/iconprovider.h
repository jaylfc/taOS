// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QQuickImageProvider>

class Theme;

// image://dockicon/<name or absolute path>[?v=dark|light]:
// - bundled taOS Waves icons (my.taos.* except survival, user-trash, taos-app-fallback, taos-app-tile): drawn directly
// - third-party apps (and my.taos.survival): their own logo centred at 64% on taos-app-tile (dark or light)
// - missing icon: taos-app-fallback.svg (never a letter)
class DockIconProvider : public QQuickImageProvider {
public:
    explicit DockIconProvider(const Theme *theme = nullptr)
        : QQuickImageProvider(QQuickImageProvider::Pixmap), m_theme(theme) {}
    QPixmap requestPixmap(const QString &id, QSize *size, const QSize &requested) override;

private:
    const Theme *m_theme = nullptr;
};
