// SPDX-License-Identifier: AGPL-3.0-or-later
#include "glassregion.h"

#include <QSettings>
#include <QStandardPaths>
#include <QVariantMap>
#include <algorithm>
#include <cmath>

GlassRegion::GlassRegion(QObject *parent) : QObject(parent), m_accent(AccentSource::shared()) {
    connect(m_accent.get(), &AccentSource::changed, this, &GlassRegion::accentChanged);
}

void GlassRegion::setRects(const QVariantList &rects) {
    if (m_rects == rects) return;
    m_rects = rects;
    emit rectsChanged();
    rebuild();
}

void GlassRegion::setScale(qreal scale) {
    const qreal clamped = scale > 0.0 ? scale : 1.0;
    if (qFuzzyCompare(m_scale, clamped)) return;
    m_scale = clamped;
    emit scaleChanged();
    rebuild();
}

QRegion GlassRegion::buildRoundedRect(qreal x, qreal y, qreal w, qreal h, qreal radius, qreal scale) {
    if (w <= 0.0 || h <= 0.0) return {};
    const qreal s = scale > 0.0 ? scale : 1.0;
    const int rx = qRound(x * s);
    const int ry = qRound(y * s);
    const int rw = qRound(w * s);
    const int rh = qRound(h * s);
    if (rw <= 0 || rh <= 0) return {};

    const int maxR = std::min(rw, rh) / 2;
    const int rr = std::clamp(qRound(radius * s), 0, maxR);
    if (rr <= 0) return QRegion(QRect(rx, ry, rw, rh));

    QRegion out;
    if (rh > 2 * rr) {
        out += QRect(rx, ry + rr, rw, rh - 2 * rr);
    }
    const double r2 = double(rr) * double(rr);
    for (int row = 0; row < rr; ++row) {
        const double dy = double(rr) - (double(row) + 0.5);
        const double dx = std::sqrt(std::max(0.0, r2 - dy * dy));
        const int inset = std::clamp(int(std::lround(double(rr) - dx)), 0, rr);
        const int spanW = rw - 2 * inset;
        if (spanW > 0) {
            out += QRect(rx + inset, ry + row, spanW, 1);
            out += QRect(rx + inset, ry + rh - 1 - row, spanW, 1);
        }
    }
    return out;
}

void GlassRegion::rebuild() {
    QRegion next;
    for (const QVariant &item : std::as_const(m_rects)) {
        const QVariantMap m = item.toMap();
        const qreal x = m.value(QStringLiteral("x")).toReal();
        const qreal y = m.value(QStringLiteral("y")).toReal();
        const qreal w = m.value(QStringLiteral("width")).toReal();
        const qreal h = m.value(QStringLiteral("height")).toReal();
        const qreal r = m.value(QStringLiteral("radius")).toReal();
        const QRegion piece = buildRoundedRect(x, y, w, h, r, m_scale);
        if (!piece.isEmpty()) next += piece;
    }
    if (next == m_region && next.isNull() == m_region.isNull()) return;
    m_region = next;
    emit regionChanged();
}

QVariant GlassRegion::readConfig(const QString &key, const QVariant &defaultValue) const {
    const QString cfgDir = QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation);
    if (cfgDir.isEmpty()) return defaultValue;
    QSettings ini(cfgDir + QStringLiteral("/auroraerc"), QSettings::IniFormat);
    ini.beginGroup(QStringLiteral("taos"));
    const QVariant val = ini.value(key, defaultValue);
    ini.endGroup();
    return val;
}
