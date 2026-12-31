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

QIcon lookupSetIcon(const QString &id, bool dark) {
    if (id.isEmpty() || id.startsWith(QLatin1Char('/'))) return {};
    const QString variant = dark ? QStringLiteral("dark") : QStringLiteral("light");
    const QString rel = QStringLiteral("/taos-sets/waves/") + variant + QLatin1Char('/') + id + QStringLiteral(".svg");
    for (const QString &d : QIcon::themeSearchPaths()) {
        const QString f = d + rel;
        if (QFileInfo::exists(f)) return QIcon(f);
    }
    for (const QString &base : {QStringLiteral("/usr/local/share/icons"), QStringLiteral("/usr/share/icons")}) {
        const QString f = base + rel;
        if (QFileInfo::exists(f)) return QIcon(f);
    }
    return {};
}

QIcon lookupIcon(const QString &id, bool dark = true) {
    if (id.isEmpty()) return {};
    if (id.startsWith(QLatin1Char('/'))) {
        return QFileInfo::exists(id) ? QIcon(id) : QIcon();
    }
    if (isBundledTaosIcon(id)) {
        QIcon setIc = lookupSetIcon(id, dark);
        if (!setIc.isNull()) return setIc;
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
    QIcon tile = lookupSetIcon(QStringLiteral("taos-app-tile"), dark);
    if (!tile.isNull()) return tile;
    const QString primary = dark ? QStringLiteral("taos-app-tile-dark") : QStringLiteral("taos-app-tile-light");
    tile = lookupIcon(primary, dark);
    if (tile.isNull()) tile = lookupIcon(QStringLiteral("taos-app-tile"), dark);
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

    QIcon ic = lookupIcon(id, dark);
    if (ic.isNull()) {
        // Missing icon: use taos-app-fallback.svg (never a letter).
        QIcon fb = lookupIcon(QStringLiteral("taos-app-fallback"), dark);
        QPixmap pm = fb.isNull() ? QPixmap() : fb.pixmap(want);
        if (pm.isNull()) { pm = QPixmap(1, 1); pm.fill(Qt::transparent); }
        if (size) *size = pm.size();
        return pm;
    }

    // Survival's own logo goes on the taOS tile, centred at 64%. Any other maker's icon stays as it is: no tile, its own
    // shape and proportions, transparent around it.
    const bool onTile = id == QLatin1String("my.taos.survival");
    const QIcon tile = onTile ? lookupTile(dark) : QIcon();
    const double part = tile.isNull() ? 1.0 : 0.64;
    const QSize room(std::max(1, int(std::lround(want.width() * part))), std::max(1, int(std::lround(want.height() * part))));
    QPixmap out(want);
    out.fill(Qt::transparent);
    QPainter p(&out);
    p.setRenderHint(QPainter::Antialiasing, true);
    p.setRenderHint(QPainter::SmoothPixmapTransform, true);
    if (!tile.isNull()) p.drawPixmap(QRect(QPoint(0, 0), want), tile.pixmap(want));
    const QPixmap logo = ic.pixmap(room);
    if (!logo.isNull()) {
        const QSize scaled = logo.size().scaled(room, Qt::KeepAspectRatio);
        p.drawPixmap(QRect(QPoint((want.width() - scaled.width()) / 2, (want.height() - scaled.height()) / 2), scaled), logo);
    }
    p.end();
    if (size) *size = out.size();
    return out;
}
