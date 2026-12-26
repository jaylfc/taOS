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
    double w, h, u, pad, title, body, meta;
    int lines;
    QColor colour;
    QString name, text, foot;
};

QImage card(const Card &c) {
    QImage image = blank(c.w, c.h);
    QPainter p(&image);
    quality(p);
    const double u = c.u, pad = c.pad;
    const QFont title = letters(c.title, QFont::DemiBold), body = letters(c.body, QFont::Normal),
                meta = letters(c.meta, QFont::Normal);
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
    lines(p, c.name, title, c.colour, {pad + 18 * u, pad}, room - 18 * u, 1);
    lines(p, c.text, body, kText, {pad, pad + row}, room, c.lines);
    if (!c.foot.isEmpty()) lines(p, c.foot, meta, kGrey, {pad, c.h - pad - meta.pixelSize() * 1.4}, room, 1);
    return image;
}

// The card's shape in black.
QImage cover(double w, double h, double u) {
    QImage image = blank(w, h);
    QPainter p(&image);
    quality(p);
    QPainterPath shape;
    shape.addRoundedRect(QRectF(1, 1, w - 2, h - 2), 18 * u, 18 * u);
    p.fillPath(shape, QColor(0, 0, 0, 237));
    return image;
}

// "edge" pixels wide, the letters' own outline in black instead of the letters.
QImage plain(const QString &text, const QFont &font, const QColor &colour, double most, int edge = 0) {
    const QFontMetricsF metrics(font);
    const QString shown = metrics.elidedText(text, Qt::ElideRight, most);
    QImage image = blank(qMin(most, metrics.horizontalAdvance(shown)) + 4 + 2 * edge, metrics.height() + 2 + 2 * edge);
    QPainter p(&image);
    quality(p);
    p.setFont(font);
    p.setPen(colour);
    const QRectF all(0, 0, image.width(), image.height());
    for (int i = 0; i < 16 && edge; ++i) {
        const double a = i * M_PI / 8, r = i % 2 ? edge : edge * 0.6;
        p.drawText(all.translated(r * std::cos(a), r * std::sin(a)), Qt::AlignCenter | Qt::TextSingleLine, shown);
    }
    p.drawText(all, Qt::AlignCenter | Qt::TextSingleLine, shown);
    if (edge) {
        p.setCompositionMode(QPainter::CompositionMode_SourceIn);
        p.fillRect(all, Qt::black);
    }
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
            const Card c{number("w"), number("h"), number("unit"), number("pad"), number("titleSize"), number("bodySize"),
                         number("metaSize"), qMax(1, int(number("lines"))), QColor::fromString(string("colour")),
                         string("title"), string("text"), string("meta")};
            s.key = QStringList{QStringLiteral("card"), QString::number(qRound(c.w)), QString::number(qRound(c.h)),
                                QString::number(c.u), c.colour.name(), c.name, c.text, c.foot}.join(QChar(0x1f));
            s.image = m_kept.value(s.key);
            if (s.image.isNull()) s.image = card(c);
        } else if (kind == QLatin1String("cover")) {
            const double w = number("w"), h = number("h"), u = number("unit");
            s.key = QStringList{kind, QString::number(qRound(w)), QString::number(qRound(h)), QString::number(u)}.join(QChar(0x1f));
            s.image = m_kept.value(s.key);
            if (s.image.isNull()) s.image = cover(w, h, u);
        } else {
            const double size = number("size"), most = number("max");
            const int weight = item.property(QStringLiteral("weight")).isNumber() ? int(number("weight")) : 500;
            const QColor colour = QColor::fromString(string("colour"));
            const QString text = string("text");
            const int edge = kind == QLatin1String("shade") ? qMax(2, qRound(size * 0.18)) : 0;
            s.key = QStringList{edge ? QStringLiteral("shade") : QStringLiteral("text"), QString::number(qRound(size)), QString::number(weight),
                                QString::number(qRound(most)), colour.name(), text}.join(QChar(0x1f));
            s.image = m_kept.value(s.key);
            if (s.image.isNull()) s.image = plain(text, letters(size, weight), colour, most, edge);
            y -= edge;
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
