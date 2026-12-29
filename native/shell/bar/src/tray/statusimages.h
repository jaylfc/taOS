// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QColor>
#include <QPainter>
#include <QQuickImageProvider>

#include "statusicons.h"

// image://statusicons/<revision>/<id>, and for a symbolic icon image://statusicons/tint-<colour>/<revision>/<id>:
// its shape in the bar's text colour.
class StatusImages : public QQuickImageProvider {
public:
    explicit StatusImages(const StatusIcons *icons) : QQuickImageProvider(QQuickImageProvider::Image), m_icons(icons) {}
    QImage requestImage(const QString &id, QSize *size, const QSize &) override {
        QString rest = id;
        QColor tint;
        if (rest.startsWith(QLatin1String("tint-"))) {
            tint = QColor(QLatin1Char('#') + rest.section(QLatin1Char('/'), 0, 0).mid(5));
            rest = rest.section(QLatin1Char('/'), 1);
        }
        QImage image = m_icons->icon(rest.section(QLatin1Char('/'), 1));
        if (tint.isValid() && !image.isNull()) {
            image = image.convertToFormat(QImage::Format_ARGB32_Premultiplied);
            QPainter painter(&image);
            painter.setCompositionMode(QPainter::CompositionMode_SourceIn);
            painter.fillRect(image.rect(), tint);
        }
        if (size) *size = image.size();
        return image;
    }

private:
    const StatusIcons *m_icons;
};
