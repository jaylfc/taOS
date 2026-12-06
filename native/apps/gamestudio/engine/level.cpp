// SPDX-License-Identifier: AGPL-3.0-or-later
#include "level.h"

#include <QHash>
#include <QJsonDocument>
#include <QPainter>
#include <QPainterPath>

using namespace Qt::StringLiterals;

namespace Taos::Game {

namespace {
const QStringList kKinds = {u"ground"_s, u"block"_s, u"track"_s, u"hazard"_s, u"pickup"_s, u"player"_s, u"goal"_s};
const int kCell = 32;   // pixels per cell in the Godot scene

// The colours of the block-out. This is the picture of a game, not taOS interface: it is the same in every theme,
// as a running game would be.
struct Paint { QColor fill; QColor edge; };
Paint paintOf(const QString &kind)
{
    if (kind == u"ground"_s) return {QColor(0x3A, 0x41, 0x50), QColor(0x5B, 0x65, 0x7A)};
    if (kind == u"block"_s) return {QColor(0x4B, 0x53, 0x65), QColor(0x70, 0x7B, 0x92)};
    if (kind == u"track"_s) return {QColor(0x2A, 0x2F, 0x3A), QColor(0x3D, 0x44, 0x54)};
    if (kind == u"hazard"_s) return {QColor(0xD0, 0x63, 0x5A), QColor(0xE8, 0x8B, 0x83)};
    if (kind == u"pickup"_s) return {QColor(0xE3, 0xB4, 0x54), QColor(0xF2, 0xD0, 0x8A)};
    if (kind == u"player"_s) return {QColor(0xED, 0xED, 0xEE), QColor(0xFF, 0xFF, 0xFF)};
    return {QColor(0x6F, 0xBF, 0x8E), QColor(0x9A, 0xDB, 0xB2)};   // goal
}
const QColor kSky(0x14, 0x16, 0x1A);
const QColor kGrid(0x1C, 0x1F, 0x25);

QString key(const QJsonObject &o)
{
    return u"%1:%2:%3:%4:%5"_s.arg(o.value(u"kind"_s).toString()).arg(o.value(u"x"_s).toInt()).arg(o.value(u"y"_s).toInt())
        .arg(o.value(u"w"_s).toInt()).arg(o.value(u"h"_s).toInt());
}
QString nodeName(const QString &kind)
{
    return kind.left(1).toUpper() + kind.mid(1);
}
} // namespace

Level Level::fromJson(const QJsonObject &o)
{
    Level l;
    l.width = o.value(u"width"_s).toInt(32);
    l.height = o.value(u"height"_s).toInt(18);
    l.view = o.value(u"view"_s).toString(u"side"_s);
    l.items = o.value(u"items"_s).toArray();
    return l;
}

QJsonObject Level::toJson() const
{
    return {{u"width"_s, width}, {u"height"_s, height}, {u"view"_s, view}, {u"items"_s, items}};
}

bool Level::valid(QString *error) const
{
    auto fail = [error](const QString &e) { if (error) *error = e; return false; };
    if (width < 4 || height < 4 || width > 256 || height > 256)
        return fail(u"The level is %1 by %2 cells; it must be between 4 and 256 each way."_s.arg(width).arg(height));
    if (view != u"side"_s && view != u"top"_s)
        return fail(u"The view \"%1\" is not known (side or top)."_s.arg(view));
    if (items.size() > 2000)
        return fail(u"The level has %1 pieces; the most is 2000."_s.arg(items.size()));
    for (const QJsonValue &v : items) {
        const QJsonObject o = v.toObject();
        const QString kind = o.value(u"kind"_s).toString();
        if (!kKinds.contains(kind))
            return fail(u"A piece of kind \"%1\" is not known."_s.arg(kind));
        const int x = o.value(u"x"_s).toInt(-1), y = o.value(u"y"_s).toInt(-1), w = o.value(u"w"_s).toInt(), h = o.value(u"h"_s).toInt();
        if (w < 1 || h < 1 || x < 0 || y < 0 || x + w > width || y + h > height)
            return fail(u"A %1 at %2,%3 (%4 by %5) is outside the level."_s.arg(kind).arg(x).arg(y).arg(w).arg(h));
    }
    if (error) error->clear();
    return true;
}

int Level::count(const QString &kind) const
{
    int n = 0;
    for (const QJsonValue &v : items)
        if (v.toObject().value(u"kind"_s).toString() == kind)
            ++n;
    return n;
}

QJsonObject levelDiff(const Level &before, const Level &after)
{
    QHash<QString, int> seen;
    for (const QJsonValue &v : before.items)
        ++seen[key(v.toObject())];
    int added = 0, unchanged = 0;
    for (const QJsonValue &v : after.items) {
        const QString k = key(v.toObject());
        if (seen.value(k) > 0) {
            --seen[k];
            ++unchanged;
        } else {
            ++added;
        }
    }
    int removed = 0;
    for (auto it = seen.cbegin(); it != seen.cend(); ++it)
        removed += it.value();
    return {{u"added"_s, added}, {u"removed"_s, removed}, {u"unchanged"_s, unchanged}};
}

QImage renderLevel(const Level &level, const QSize &pixels)
{
    if (pixels.isEmpty())
        return {};
    QImage img(pixels, QImage::Format_RGB32);
    img.fill(kSky);
    QPainter p(&img);
    p.setRenderHint(QPainter::Antialiasing, true);
    const qreal cell = qMin(qreal(pixels.width()) / level.width, qreal(pixels.height()) / level.height);
    const qreal ox = (pixels.width() - cell * level.width) / 2, oy = (pixels.height() - cell * level.height) / 2;
    // the building grid, every second cell, so the picture reads as a block-out
    p.setPen(QPen(kGrid, 1));
    for (int x = 0; x <= level.width; x += 2)
        p.drawLine(QPointF(ox + x * cell, oy), QPointF(ox + x * cell, oy + level.height * cell));
    for (int y = 0; y <= level.height; y += 2)
        p.drawLine(QPointF(ox, oy + y * cell), QPointF(ox + level.width * cell, oy + y * cell));
    const bool side = level.view == u"side"_s;
    const qreal r = qMax<qreal>(1.5, cell * 0.14);
    for (const QJsonValue &v : level.items) {
        const QJsonObject o = v.toObject();
        const QString kind = o.value(u"kind"_s).toString();
        const Paint c = paintOf(kind);
        const QRectF box(ox + o.value(u"x"_s).toInt() * cell, oy + o.value(u"y"_s).toInt() * cell,
                         o.value(u"w"_s).toInt() * cell, o.value(u"h"_s).toInt() * cell);
        p.setPen(Qt::NoPen);
        p.setBrush(c.fill);
        if (kind == u"pickup"_s) {
            // a gem: a diamond inside its cells
            const QRectF g = box.adjusted(box.width() * 0.18, box.height() * 0.18, -box.width() * 0.18, -box.height() * 0.18);
            QPainterPath d;
            d.moveTo(g.center().x(), g.top());
            d.lineTo(g.right(), g.center().y());
            d.lineTo(g.center().x(), g.bottom());
            d.lineTo(g.left(), g.center().y());
            d.closeSubpath();
            p.drawPath(d);
        } else if (kind == u"hazard"_s && side) {
            // spikes along the floor
            const int n = qMax(1, int(box.width() / (cell * 0.5)));
            const qreal w = box.width() / n;
            QPainterPath s;
            for (int i = 0; i < n; ++i) {
                s.moveTo(box.left() + i * w, box.bottom());
                s.lineTo(box.left() + (i + 0.5) * w, box.top() + box.height() * 0.15);
                s.lineTo(box.left() + (i + 1) * w, box.bottom());
                s.closeSubpath();
            }
            p.drawPath(s);
        } else if (kind == u"hazard"_s) {
            p.drawEllipse(box.adjusted(cell * 0.12, cell * 0.12, -cell * 0.12, -cell * 0.12));
        } else if (kind == u"goal"_s && side) {
            // a flag on a pole
            p.drawRect(QRectF(box.left() + box.width() * 0.2, box.top(), qMax<qreal>(2, cell * 0.12), box.height()));
            QPainterPath f;
            f.moveTo(box.left() + box.width() * 0.32, box.top());
            f.lineTo(box.left() + box.width() * 1.25, box.top() + cell * 0.45);
            f.lineTo(box.left() + box.width() * 0.32, box.top() + cell * 0.9);
            f.closeSubpath();
            p.drawPath(f);
        } else if (kind == u"goal"_s) {
            p.setBrush(Qt::NoBrush);
            p.setPen(QPen(c.fill, qMax<qreal>(2, cell * 0.16)));
            p.drawRoundedRect(box.adjusted(cell * 0.15, cell * 0.15, -cell * 0.15, -cell * 0.15), r, r);
        } else if (kind == u"player"_s) {
            p.drawRoundedRect(box.adjusted(cell * 0.1, cell * 0.06, -cell * 0.1, 0), r * 1.6, r * 1.6);
        } else {
            p.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), r, r);
            // a lighter top edge gives the blocks a surface to stand on
            if (kind != u"track"_s) {
                p.setBrush(c.edge);
                p.drawRoundedRect(QRectF(box.left() + 0.5, box.top() + 0.5, box.width() - 1, qMax<qreal>(1.5, cell * 0.14)), r / 2, r / 2);
            }
        }
    }
    return img;
}

QString godotProjectFile(const QString &title)
{
    QString name = title;
    name.replace(u'\\', u"\\\\"_s).replace(u'"', u"\\\""_s).replace(u'\n', u' ');
    return u"; A Godot 4 project made by taOS Game Studio. It is an ordinary project: open it in the editor if you like.\n"
           "config_version=5\n\n"
           "[application]\n\n"
           "config/name=\"%1\"\n"
           "run/main_scene=\"res://main.tscn\"\n\n"
           "[display]\n\n"
           "window/size/viewport_width=1024\n"
           "window/size/viewport_height=576\n\n"
           "[rendering]\n\n"
           "renderer/rendering_method=\"gl_compatibility\"\n"
           "environment/defaults/default_clear_color=Color(0.078, 0.086, 0.102, 1)\n"_s.arg(name);
}

QString godotScene(const Level &level)
{
    QString out = u"[gd_scene format=3]\n\n[node name=\"Main\" type=\"Node2D\"]\n\n"
                  "[node name=\"Camera2D\" type=\"Camera2D\" parent=\".\"]\n"
                  "position = Vector2(%1, %2)\n"_s.arg(level.width * kCell / 2).arg(level.height * kCell / 2);
    QHash<QString, int> seq;
    for (const QJsonValue &v : level.items) {
        const QJsonObject o = v.toObject();
        const QString kind = o.value(u"kind"_s).toString();
        const QColor c = paintOf(kind).fill;
        const int x = o.value(u"x"_s).toInt() * kCell, y = o.value(u"y"_s).toInt() * kCell;
        out += u"\n[node name=\"%1%2\" type=\"ColorRect\" parent=\".\"]\n"
               "offset_left = %3.0\noffset_top = %4.0\noffset_right = %5.0\noffset_bottom = %6.0\n"
               "color = Color(%7, %8, %9, 1)\n"_s
                   .arg(nodeName(kind)).arg(++seq[kind]).arg(x).arg(y)
                   .arg(x + o.value(u"w"_s).toInt() * kCell).arg(y + o.value(u"h"_s).toInt() * kCell)
                   .arg(c.redF(), 0, 'f', 3).arg(c.greenF(), 0, 'f', 3).arg(c.blueF(), 0, 'f', 3);
    }
    return out;
}

} // namespace Taos::Game
