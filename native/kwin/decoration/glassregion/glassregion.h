// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once

#include <QColor>
#include <QObject>
#include <QRegion>
#include <QVariantList>
#include <QtQml/qqmlregistration.h>
#include <memory>

#include "accentsource.h"

class GlassRegion : public QObject {
    Q_OBJECT
    QML_ELEMENT
    Q_PROPERTY(QVariantList rects READ rects WRITE setRects NOTIFY rectsChanged)
    Q_PROPERTY(qreal scale READ scale WRITE setScale NOTIFY scaleChanged)
    Q_PROPERTY(QRegion region READ region NOTIFY regionChanged)
    Q_PROPERTY(QColor accent READ accent NOTIFY accentChanged)

public:
    explicit GlassRegion(QObject *parent = nullptr);

    QVariantList rects() const { return m_rects; }
    void setRects(const QVariantList &rects);

    qreal scale() const { return m_scale; }
    void setScale(qreal scale);

    QRegion region() const { return m_region; }
    QColor accent() const { return m_accent->color(); }

    Q_INVOKABLE QVariant readConfig(const QString &key, const QVariant &defaultValue = {}) const;

    static QRegion buildRoundedRect(qreal x, qreal y, qreal w, qreal h, qreal radius, qreal scale = 1.0);

signals:
    void rectsChanged();
    void scaleChanged();
    void regionChanged();
    void accentChanged();

private:
    void rebuild();

    QVariantList m_rects;
    qreal m_scale = 1.0;
    QRegion m_region;
    std::shared_ptr<AccentSource> m_accent;
};
