// SPDX-License-Identifier: AGPL-3.0-or-later
#include "thumbs.h"

#include <QFile>
#include <QFileInfo>
#include <QImageReader>
#include <QImage>
#include <QPixmap>
#include <QDebug>

namespace Thumb {

QPixmap thumbFor(const QString &filePath, int maxWidth, int maxHeight)
{
    QPixmap result;

    QFileInfo info(filePath);
    if (!info.exists() || info.isDir())
        return result;

    const qint64 maxFileSize = 10 * 1024 * 1024; // 10 MB
    if (info.size() > maxFileSize)
        return result;

    // Check extension for supported image types
    QString ext = info.suffix().toLower();
    if (ext != "png" && ext != "jpg" && ext != "webp" && ext != "gif")
        return result;

    // Try to load the image
    QImage image(filePath);
    if (image.isNull()) {
        qWarning() << "Failed to load image:" << filePath;
        return result;
    }

    // Scale the image, maintaining aspect ratio
    QSize originalSize = image.size();
    qreal ratio = qMin(qreal(maxWidth) / originalSize.width(),
                       qreal(maxHeight) / originalSize.height());

    if (ratio < 1.0) {
        image = image.scaled(QSize(originalSize.width() * ratio, originalSize.height() * ratio),
                            Qt::KeepAspectRatio,
                            Qt::SmoothTransformation);
    }

    result = QPixmap::fromImage(image);
    return result;
}

} // namespace Thumb