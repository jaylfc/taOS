// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QPointer>
#include <QQuickItem>
#include <QRectF>
#include <QSet>
#include <QString>
#include <QTimer>
#include <QVariant>
#include <QVector>
#include <functional>

#include "glassregion.h"

// Walks the Qt Quick visual hierarchy (QQuickItem::childItems), NOT QObject::findChildren,
// so dynamically created Repeater delegates and Loader items (e.g. dock submenus) are found.
namespace GlassPanels {

inline void walkAll(QQuickItem *item, const QString &name, QVector<QQuickItem *> *out) {
    if (!item) return;
    if (item->objectName() == name) out->append(item);
    const auto kids = item->childItems();
    for (QQuickItem *child : kids) walkAll(child, name, out);
}

inline void walkVisible(QQuickItem *item, const QString &name, QVector<QQuickItem *> *out) {
    if (!item || !item->isVisible() || item->opacity() <= 0.01) return;
    if (item->objectName() == name) out->append(item);
    const auto kids = item->childItems();
    for (QQuickItem *child : kids) walkVisible(child, name, out);
}

// Finds all matching panels, including hidden or faded ones (for signal wiring before openAnim).
inline QVector<QQuickItem *> findAll(QQuickItem *root, const QString &name = QStringLiteral("glassPanel")) {
    QVector<QQuickItem *> out;
    walkAll(root, name, &out);
    return out;
}

// Finds only currently visible and non-faded panels (pruning hidden/faded ancestor subtrees).
inline QVector<QQuickItem *> find(QQuickItem *root, const QString &name = QStringLiteral("glassPanel")) {
    QVector<QQuickItem *> out;
    walkVisible(root, name, &out);
    return out;
}

inline QVector<GlassRect> collect(QQuickItem *root, const QString &name = QStringLiteral("glassPanel")) {
    QVector<GlassRect> rects;
    const auto items = find(root, name);
    for (QQuickItem *panel : items) {
        const QVariant wants = panel->property("wantsBlur");   // a panel that is solid right now says so
        if (wants.isValid() && !wants.toBool()) continue;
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

// Shared tracker owned by a window: discovers all matching glass panels (even when hidden/faded at
// show() time), wires geometry/scale/opacity/visibility signals on each panel and its ancestors up
// to root, coalesces updates on a 16 ms timer, and delivers the currently visible GlassRects.
class Tracker : public QObject {
public:
    using Callback = std::function<void(const QVector<GlassRect> &)>;

    Tracker(QQuickItem *root, Callback onRects, const QString &name = QStringLiteral("glassPanel"),
            QObject *parent = nullptr)
        : QObject(parent), m_root(root), m_name(name), m_onRects(std::move(onRects)) {
        m_timer.setSingleShot(true);
        m_timer.setInterval(16);
        QObject::connect(&m_timer, &QTimer::timeout, this, [this]() { syncNow(); });
        if (m_root && m_root->metaObject()->indexOfSignal("curChanged()") >= 0) {
            QObject::connect(m_root, SIGNAL(curChanged()), &m_timer, SLOT(start()));
        }
        syncNow();
    }

    void schedule() { m_timer.start(); }

    void syncNow() {
        if (!m_root) return;
        rescan();
        if (m_onRects) m_onRects(collect(m_root, m_name));
    }

private:
    void wire(QQuickItem *item) {
        if (!item || m_connected.contains(item)) return;
        m_connected.insert(item);
        QObject::connect(item, &QObject::destroyed, this, [this, item]() { m_connected.remove(item); });
        auto sched = [this]() { m_timer.start(); };
        QObject::connect(item, &QQuickItem::xChanged, this, sched);
        QObject::connect(item, &QQuickItem::yChanged, this, sched);
        QObject::connect(item, &QQuickItem::widthChanged, this, sched);
        QObject::connect(item, &QQuickItem::heightChanged, this, sched);
        QObject::connect(item, &QQuickItem::scaleChanged, this, sched);
        QObject::connect(item, &QQuickItem::opacityChanged, this, sched);
        QObject::connect(item, &QQuickItem::visibleChanged, this, sched);
        QObject::connect(item, &QQuickItem::childrenChanged, this, sched);
    }

    void rescan() {
        if (!m_root) return;
        wire(m_root);
        const auto panels = findAll(m_root, m_name);
        for (QQuickItem *panel : panels) {
            for (QQuickItem *it = panel; it; it = it->parentItem()) {
                wire(it);
                if (it == m_root) break;
            }
        }
    }

    QPointer<QQuickItem> m_root;
    QString m_name;
    Callback m_onRects;
    QTimer m_timer;
    QSet<QQuickItem *> m_connected;
};

}  // namespace GlassPanels
