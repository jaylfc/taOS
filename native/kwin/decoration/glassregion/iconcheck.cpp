// SPDX-License-Identifier: AGPL-3.0-or-later
#include "iconcheck.h"

#include <QIcon>
#include <QImage>
#include <QPixmap>

bool IconCheck::draws(const QVariant &icon) {
    if (icon.metaType() != QMetaType::fromType<QIcon>()) return false;
    const QImage img = icon.value<QIcon>().pixmap(QSize(32, 32)).toImage().convertToFormat(QImage::Format_ARGB32);
    for (int y = 0; y < img.height(); ++y) {
        const auto *line = reinterpret_cast<const QRgb *>(img.constScanLine(y));
        for (int x = 0; x < img.width(); ++x) {
            if (qAlpha(line[x]) > 0) return true;
        }
    }
    return false;
}
