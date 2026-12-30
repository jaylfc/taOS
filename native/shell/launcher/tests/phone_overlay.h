// SPDX-License-Identifier: AGPL-3.0-or-later
// What only the review pictures of the phone's home screen have: the camera hole and the round corners of the glass.
#pragma once
#include <QImage>
#include <QPainter>
#include <QPainterPath>

namespace phoneshots {

/// False for a picture that shows nothing: empty, see-through, or one single colour.
inline bool isDrawn(const QImage &picture) {
    const QImage img = picture.convertToFormat(QImage::Format_ARGB32);
    for (int y = 0; y < img.height(); ++y) {
        const auto *row = reinterpret_cast<const QRgb *>(img.constScanLine(y));
        for (int x = 0; x < img.width(); ++x)
            if (row[x] != img.pixel(0, 0)) return true;
    }
    return false;
}

/// The camera hole (centre 57.5,34, radius 13) in black, and everything outside the 54 px corners see-through.
inline QImage withPhoneGlass(const QImage &picture) {
    QImage out(picture.size(), QImage::Format_ARGB32_Premultiplied);
    out.fill(Qt::transparent);
    QPainter p(&out);
    p.setRenderHint(QPainter::Antialiasing);
    QPainterPath glass;
    glass.addRoundedRect(QRectF(out.rect()), 54, 54);
    p.setClipPath(glass);
    p.drawImage(0, 0, picture);
    p.setPen(Qt::NoPen);
    p.setBrush(Qt::black);
    p.drawEllipse(QPointF(57.5, 34), 13, 13);
    return out;
}

} // namespace phoneshots
