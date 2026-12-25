// SPDX-License-Identifier: AGPL-3.0-or-later
#include "sprites.h"
#include <QFontMetricsF>
#include <QPainter>
#include <QPainterPath>
#include <QRadialGradient>
#include <QTextLayout>
#include <cmath>

namespace Scene {
namespace {

const QColor kText(0xEC, 0xEC, 0xF0), kGrey(0x96, 0x9A, 0xA5), kGlass(0x12, 0x12, 0x17);

QFont letters(double pixels, int weight) {
    QFont font(QStringLiteral("Inter"));
    font.setPixelSize(qMax(1, qRound(pixels)));
    font.setWeight(QFont::Weight(weight));
    return font;
}

QImage blank(double w, double h) {
    QImage image(qMax(1, int(std::ceil(w))), qMax(1, int(std::ceil(h))), QImage::Format_RGBA8888_Premultiplied);
    image.fill(Qt::transparent);
    return image;
}

void quality(QPainter &p) { p.setRenderHints(QPainter::Antialiasing | QPainter::TextAntialiasing); }

// At most "most" lines from the top left of "at", the last one cut with an ellipsis. Right to left text stands right.
void lines(QPainter &p, const QString &text, const QFont &font, const QColor &colour, QPointF at, double width, int most) {
    QTextLayout layout(text, font);
    QTextOption option;
    option.setWrapMode(QTextOption::WrapAtWordBoundaryOrAnywhere);
    layout.setTextOption(option);
    const QFontMetricsF metrics(font);
    p.setFont(font);
    p.setPen(colour);
    layout.beginLayout();
    for (int n = 0; n < most; ++n) {
        QTextLine line = layout.createLine();
        if (!line.isValid()) break;
        line.setLineWidth(width);
        const bool more = n == most - 1 && line.textStart() + line.textLength() < text.size();
        QString part = text.mid(line.textStart(), more ? -1 : line.textLength()).trimmed();
        if (more) part = metrics.elidedText(part, Qt::ElideRight, width);
        const int side = text.isRightToLeft() ? Qt::AlignRight : Qt::AlignLeft;
        p.drawText(QRectF(at.x(), at.y() + n * font.pixelSize() * 1.35, width, font.pixelSize() * 1.5),
                   side | Qt::AlignAbsolute | Qt::AlignVCenter | Qt::TextSingleLine, part);
    }
    layout.endLayout();
}

struct Card {
    double w, h, u, rest;
    QColor colour;
    QString title, text, meta;
};

QImage card(const Card &c) {
    QImage image = blank(c.w, c.h);
    QPainter p(&image);
    quality(p);
    const double u = c.u, pad = 14 * u;
    const QFont title = letters(qMax(11.0, 17 * u), QFont::DemiBold), body = letters(qMax(12.0, 19 * u), QFont::Normal),
                meta = letters(qMax(10.0, 14 * u), QFont::Normal);
    const QRectF all(1, 1, c.w - 2, c.h - 2);
    QPainterPath glass;
    glass.addRoundedRect(all, 18 * u, 18 * u);
    QColor fill = kGlass;
    fill.setAlphaF(0.93f);
    p.fillPath(glass, fill);
    // The light comes from the side of the web, and ends at exactly nothing inside the card.
    QRadialGradient light(QPointF(all.right(), all.center().y()), c.w * 0.7);
    QColor near = c.colour, none = c.colour;
    near.setAlphaF(0.24f);
    none.setAlphaF(0);
    light.setColorAt(0, near);
    light.setColorAt(1, none);
    p.fillPath(glass, light);
    QColor edge = c.colour;
    edge.setAlphaF(0.45f);
    p.setPen(QPen(edge, qMax(1.0, 1.2 * u)));
    p.drawPath(glass);

    const double row = title.pixelSize() * 1.4, room = c.w - 2 * pad;
    p.setPen(Qt::NoPen);
    p.setBrush(c.colour);
    p.drawEllipse(QPointF(pad + 5 * u, pad + row / 2), 4.5 * u, 4.5 * u);
    p.setBrush(Qt::NoBrush);
    lines(p, c.title, title, c.colour, {pad + 18 * u, pad}, room - 18 * u, 1);
    if (c.rest >= 1) {
        lines(p, c.text, body, kText, {pad, pad + row}, room, 3);
    } else {
        // Shrinking: only the first line goes along, the others and the small line fade.
        lines(p, c.text, body, kText, {pad, pad + row}, room, 1);
        if (c.rest > 0) {
            p.setOpacity(c.rest);
            p.setClipRect(QRectF(0, pad + row + body.pixelSize() * 1.35, c.w, c.h));
            lines(p, c.text, body, kText, {pad, pad + row}, room, 3);
            p.setClipping(false);
        }
    }
    if (c.rest > 0 && !c.meta.isEmpty()) {
        p.setOpacity(c.rest);
        lines(p, c.meta, meta, kGrey, {pad, c.h - pad - meta.pixelSize() * 1.4}, room, 1);
    }
    return image;
}

QImage plain(const QString &text, const QFont &font, const QColor &colour, double most) {
    const QFontMetricsF metrics(font);
    const QString shown = metrics.elidedText(text, Qt::ElideRight, most);
    QImage image = blank(qMin(most, metrics.horizontalAdvance(shown)) + 4, metrics.height() + 2);
    QPainter p(&image);
    quality(p);
    p.setFont(font);
    p.setPen(colour);
    p.drawText(QRectF(0, 0, image.width(), image.height()), Qt::AlignCenter | Qt::TextSingleLine, shown);
    return image;
}

}

QList<Sprite> Painter::paint(const QJSValue &items) {
    QList<Sprite> out;
    QHash<QString, QImage> kept;
    const int count = items.property(QStringLiteral("length")).toInt();
    for (int i = 0; i < count; ++i) {
        const QJSValue item = items.property(quint32(i));
        const auto number = [&](const char *name) { return item.property(QLatin1String(name)).toNumber(); };
        const auto string = [&](const char *name) { return item.property(QLatin1String(name)).toString(); };
        Sprite s;
        s.alpha = float(number("alpha"));
        if (s.alpha <= 0.004f) continue;
        const QString kind = string("t");
        double x = number("x"), y = number("y");
        if (kind == QLatin1String("card")) {
            Card c{number("w"), number("h"), number("unit"), 0, QColor::fromString(string("colour")),
                   string("title"), string("text"), string("meta")};
            c.rest = std::round(qBound(0.0, 1 - 2 * number("small"), 1.0) * 10) / 10;
            s.key = QStringList{QStringLiteral("card"), QString::number(qRound(c.w)), QString::number(qRound(c.h)),
                                QString::number(c.u), QString::number(c.rest), c.colour.name(), c.title, c.text,
                                c.meta}.join(QChar(0x1f));
            s.image = m_kept.value(s.key);
            if (s.image.isNull()) s.image = card(c);
        } else {
            const double size = number("size"), most = number("max");
            const int weight = item.property(QStringLiteral("weight")).isNumber() ? int(number("weight")) : 500;
            const QColor colour = QColor::fromString(string("colour"));
            const QString text = string("text");
            s.key = QStringList{QStringLiteral("text"), QString::number(qRound(size)), QString::number(weight),
                                QString::number(qRound(most)), colour.name(), text}.join(QChar(0x1f));
            s.image = m_kept.value(s.key);
            if (s.image.isNull()) s.image = plain(text, letters(size, weight), colour, most);
            x -= string("align") == QLatin1String("right") ? s.image.width() : s.image.width() / 2.0;
        }
        // Whole pixels: letters stay sharp.
        s.x = float(std::round(x));
        s.y = float(std::round(y));
        kept.insert(s.key, s.image);
        out.append(s);
    }
    m_kept = kept;
    return out;
}

}
