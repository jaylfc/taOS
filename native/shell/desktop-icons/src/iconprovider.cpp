// SPDX-License-Identifier: AGPL-3.0-or-later
#include "iconprovider.h"
#include "iconwatch.h"

#include <QFileInfo>
#include <QIcon>
#include <QUrl>

namespace {
QIcon lookup(const QString &name) {
    if (name.startsWith(u'/') || name.startsWith(u":/")) return QFileInfo::exists(name) ? QIcon(name) : QIcon();
    QIcon ic = QIcon::fromTheme(name);
    if (ic.isNull()) ic = QIcon::fromTheme(name.toLower());
    return ic;
}
}  // namespace

void DesktopIconProvider::chooseTheme() {
    QIcon::setFallbackThemeName(QStringLiteral("Adwaita"));
    if (QIcon::fromTheme(QStringLiteral("user-home")).isNull()) QIcon::setThemeName(QStringLiteral("Adwaita"));
}

QPixmap DesktopIconProvider::requestPixmap(const QString &rawId, QSize *size, const QSize &requested) {
    const QString id = QUrl::fromPercentEncoding(taos::IconWatch::plainId(rawId).toUtf8());
    const QSize want = requested.isValid() && requested.width() > 0 ? requested : QSize(64, 64);
    const bool symbolic = id.startsWith(u"sym:");
    const QStringList names = (symbolic ? id.mid(4) : id).split(u'|', Qt::SkipEmptyParts);   // "name|fallback|..."
    const QString name = names.value(0);
    QIcon ic;
    if (symbolic) ic = lookup(name + QStringLiteral("-symbolic"));
    for (const QString &n : names) { if (!ic.isNull()) break; ic = lookup(n); }
    if (ic.isNull() && !symbolic) {
        const QString family = name.section(u'-', 0, 0);   // "text-markdown" -> "text"
        for (const QString &f : {family + QStringLiteral("-x-generic"), QStringLiteral("text-x-generic"), QStringLiteral("application-x-generic")}) {
            ic = lookup(f);
            if (!ic.isNull()) break;
        }
    }
    QPixmap pm = ic.isNull() ? QPixmap() : ic.pixmap(want);
    if (pm.isNull()) { pm = QPixmap(1, 1); pm.fill(Qt::transparent); }
    if (size) *size = pm.size();
    return pm;
}
