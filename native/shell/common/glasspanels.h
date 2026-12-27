// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QQuickItem>
#include <QRectF>
#include <QString>
#include <QVector>

#include "glassregion.h"

// Walks the Qt Quick visual hierarchy (QQuickItem::childItems), NOT QObject::findChildren,
// so dynamically created Repeater delegates and Loader items (e.g. dock submenus) are found.
namespace GlassPanels {

inline void collectItems(QQuickItem *item, const QString &name, QVector<QQuickItem *> *out) {
    if (!item || !item->isVisible() || item->opacity() <= 0.01) return;
    if (item->objectName() == name) {
        out->append(item);
    }
    const auto kids = item->childItems();
    for (QQuickItem *child : kids) {
        collectItems(child, name, out);
    }
}

inline QVector<QQuickItem *> find(QQuickItem *root, const QString &name = QStringLiteral("glassPanel")) {
    QVector<QQuickItem *> out;
    collectItems(root, name, &out);
    return out;
}

inline QVector<GlassRect> collect(QQuickItem *root, const QString &name = QStringLiteral("glassPanel")) {
    QVector<GlassRect> rects;
    const auto items = find(root, name);
    for (QQuickItem *panel : items) {
        const qreal w = panel->width();
        const qreal h = panel->height();
        if (w <= 0 || h <= 0) continue;
        const QRectF r = panel->mapRectToScene(QRectF(0, 0, w, h));
        if (r.width() <= 0 || r.height() <= 0) continue;
        const qreal scale = r.width() / w;
        const int rad = qRound(panel->property("radius").toReal() * scale);
        rects.append(GlassRect(qRound(r.x()), qRound(r.y()), qRound(r.width()), qRound(r.height()), rad));
    }
    return rects;
}

}  // namespace GlassPanels
