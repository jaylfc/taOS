// SPDX-License-Identifier: AGPL-3.0-or-later
#include "qritem.h"

#include <QImage>
#include <QQuickWindow>
#include <QSGImageNode>

#include <cmath>

namespace Taos::Pairing {

QrItem::QrItem(QQuickItem *parent) : QQuickItem(parent) { setFlag(ItemHasContents); }

void QrItem::setSource(QObject *source)
{
    auto *c = qobject_cast<PairingController *>(source);
    if (c == m_source)
        return;
    if (m_source)
        m_source->disconnect(this);
    m_source = c;
    if (c)
        connect(c, &PairingController::qrChanged, this, &QQuickItem::update);
    Q_EMIT sourceChanged();
    update();
}

QImage QrItem::render(const Taos::Qr::QrResult &qr, int pixels)
{
    if (!qr.ok || pixels < 1)
        return {};
    const int side = (qr.size + 2 * kBorder) * pixels;
    QImage img(side, side, QImage::Format_RGB32);
    img.fill(qRgb(255, 255, 255));
    for (int row = 0; row < qr.size; ++row) {
        for (int col = 0; col < qr.size; ++col) {
            if (!qr.modules.at(row).at(col))
                continue;
            for (int y = 0; y < pixels; ++y) {
                QRgb *line = reinterpret_cast<QRgb *>(img.scanLine((row + kBorder) * pixels + y));
                std::fill_n(line + (col + kBorder) * pixels, pixels, qRgb(0, 0, 0));
            }
        }
    }
    return img;
}

QSGNode *QrItem::updatePaintNode(QSGNode *old, UpdatePaintNodeData *)
{
    delete old; // a new node each time: a dropped code leaves no texture behind
    if (!window() || !m_source || !m_source->hasQr())
        return nullptr;
    const qreal dpr = window()->effectiveDevicePixelRatio();
    const int modules = m_source->qr().size + 2 * kBorder;
    const int pixels = int(std::floor(std::min(width(), height()) * dpr / modules));
    const QImage img = render(m_source->qr(), pixels);
    if (img.isNull())
        return nullptr;
    // Centred, and on the screen's own pixel grid.
    const QPointF origin = mapToScene(QPointF(0, 0));
    const qreal side = img.width() / dpr;
    const qreal x = std::round((origin.x() + (width() - side) / 2) * dpr) / dpr - origin.x();
    const qreal y = std::round((origin.y() + (height() - side) / 2) * dpr) / dpr - origin.y();
    QSGImageNode *node = window()->createImageNode();
    node->setTexture(window()->createTextureFromImage(img));
    node->setOwnsTexture(true);
    node->setFiltering(QSGTexture::Nearest);
    node->setRect(QRectF(x, y, side, side));
    return node;
}

void QrItem::geometryChange(const QRectF &now, const QRectF &before)
{
    QQuickItem::geometryChange(now, before);
    update();
}

void QrItem::itemChange(ItemChange change, const ItemChangeData &data)
{
    QQuickItem::itemChange(change, data);
    if (change == ItemDevicePixelRatioHasChanged || change == ItemSceneChange)
        update();
}

} // namespace Taos::Pairing
