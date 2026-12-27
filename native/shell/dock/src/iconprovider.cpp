// SPDX-License-Identifier: AGPL-3.0-or-later
#include "iconprovider.h"

#include <QFileInfo>
#include <QIcon>
#include <QPainter>
#include <QUrlQuery>
#include <cmath>

#include "iconwatch.h"
#include "theme.h"

namespace {

bool isBundledTaosIcon(const QString &id) {
    if (id == QLatin1String("my.taos.survival")) return false;   // Survival keeps its own logo on the tile
    if (id.startsWith(QLatin1String("my.taos."))) return true;
    return id == QLatin1String("user-trash")
        || id == QLatin1String("taos-app-fallback")
        || id == QLatin1String("taos-app-tile")
        || id == QLatin1String("taos-app-tile-dark")
        || id == QLatin1String("taos-app-tile-light");
}

QIcon lookupIcon(const QString &id) {
    if (id.isEmpty()) return {};
    if (id.startsWith(QLatin1Char('/'))) {
        return QFileInfo::exists(id) ? QIcon(id) : QIcon();
    }
    QIcon ic = QIcon::fromTheme(id);
    if (ic.isNull()) ic = QIcon::fromTheme(id.toLower());
    if (ic.isNull()) {
        // A hicolor tree without an index.theme (a build tree, a bare prefix): look for the scalable file.
        for (const QString &d : QIcon::themeSearchPaths()) {
            const QString f = d + QStringLiteral("/hicolor/scalable/apps/") + id + QStringLiteral(".svg");
            if (QFileInfo::exists(f)) { ic = QIcon(f); break; }
        }
    }
    return ic;
}

QIcon lookupTile(bool dark) {
    const QString primary = dark ? QStringLiteral("taos-app-tile-dark") : QStringLiteral("taos-app-tile-light");
    QIcon tile = lookupIcon(primary);
    if (tile.isNull()) tile = lookupIcon(QStringLiteral("taos-app-tile"));
    return tile;
}

}  // namespace

QPixmap DockIconProvider::requestPixmap(const QString &rawId, QSize *size, const QSize &requested) {
    const QString id = rawId.section(QLatin1Char('?'), 0, 0);
    const QSize want = requested.isValid() && requested.width() > 0 ? requested : QSize(64, 64);

    bool dark = !m_theme || m_theme->dark();
    const int qm = rawId.indexOf(QLatin1Char('?'));
    if (qm >= 0) {
        const QUrlQuery q(rawId.mid(qm + 1));
        const QString v = q.queryItemValue(QStringLiteral("v"));
        if (v == QLatin1String("light")) dark = false;
        else if (v == QLatin1String("dark")) dark = true;
    }

    QIcon ic = lookupIcon(id);
    if (ic.isNull()) {
        // Missing icon: use taos-app-fallback.svg (never a letter).
        QIcon fb = lookupIcon(QStringLiteral("taos-app-fallback"));
        QPixmap pm = fb.isNull() ? QPixmap() : fb.pixmap(want);
        if (pm.isNull()) { pm = QPixmap(1, 1); pm.fill(Qt::transparent); }
        if (size) *size = pm.size();
        return pm;
    }

    if (isBundledTaosIcon(id)) {
        QPixmap pm = ic.pixmap(want);
        if (pm.isNull()) { pm = QPixmap(1, 1); pm.fill(Qt::transparent); }
        if (size) *size = pm.size();
        return pm;
    }

    // Third-party app (or my.taos.survival): composite its own logo centred at 64% on taos-app-tile.
    const QIcon tile = lookupTile(dark);
    if (!tile.isNull()) {
        QPixmap out(want);
        out.fill(Qt::transparent);
        QPainter p(&out);
        p.setRenderHint(QPainter::Antialiasing, true);
        p.setRenderHint(QPainter::SmoothPixmapTransform, true);
        const QPixmap tilePm = tile.pixmap(want);
        p.drawPixmap(QRect(QPoint(0, 0), want), tilePm);
        const QSize logoWant(std::max(1, int(std::lround(want.width() * 0.64))),
                             std::max(1, int(std::lround(want.height() * 0.64))));
        const QPixmap logoPm = ic.pixmap(logoWant);
        if (!logoPm.isNull()) {
            const QSize scaled = logoPm.size().scaled(logoWant, Qt::KeepAspectRatio);
            const QPoint at((want.width() - scaled.width()) / 2, (want.height() - scaled.height()) / 2);
            p.drawPixmap(QRect(at, scaled), logoPm);
        }
        p.end();
        if (size) *size = out.size();
        return out;
    }

    QPixmap pm = ic.pixmap(want);
    if (pm.isNull()) { pm = QPixmap(1, 1); pm.fill(Qt::transparent); }
    if (size) *size = pm.size();
    return pm;
}
