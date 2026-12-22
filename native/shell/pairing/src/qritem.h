// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Draws the pairing code: black on white with a four module light border, the same in every theme, one
// whole number of screen pixels per module so it stays sharp at any scale. The modules come from the
// controller object in C++; nothing about them is readable from QML.
#include <QQuickItem>

#include "pairingcontroller.h"

namespace Taos::Pairing {

class QrItem : public QQuickItem
{
    Q_OBJECT
    Q_PROPERTY(QObject *source READ source WRITE setSource NOTIFY sourceChanged)
public:
    explicit QrItem(QQuickItem *parent = nullptr);
    QObject *source() const { return m_source; }
    void setSource(QObject *source);

    static constexpr int kBorder = 4;
    /// The whole code with its border, `pixels` screen pixels per module. Null when there is none.
    static QImage render(const Taos::Qr::QrResult &qr, int pixels);

Q_SIGNALS:
    void sourceChanged();

protected:
    QSGNode *updatePaintNode(QSGNode *old, UpdatePaintNodeData *) override;
    void geometryChange(const QRectF &now, const QRectF &before) override;
    void itemChange(ItemChange change, const ItemChangeData &data) override;

private:
    QPointer<PairingController> m_source;
};

} // namespace Taos::Pairing
