// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Walks a loaded app page and lists every pressable item whose touch reach is under Look.minHit by Look.minHit in a
// phone window. The measure is reach (contains()), not the drawn size. An item's TARGET is its drawn box, widened to
// minHit in a direction where it is smaller. The whole target is tried, corners, edges and inside. A point of it is:
//   small    lost: contains() says no there
//   clipped  lost: a clip:true ancestor (or the window edge) cuts it off and no scrolling brings it into view
//   covered  lost: a press there goes to another pressable
// Not lost: a press that goes to something inside the item (a part of it, or a smaller pressable whose drawn box lies
// inside the item's: the x at the end of a row, within that control's own 44 px and no further, and not where that
// control or its 44 px is nine tenths of the item). An item that a sheet or scrim covers completely is not part of
// the page. Each connected patch of lost points is named on its own.
//
// Only what is in view counts: a point cut off by a clip or the window edge is lost only where that leaves less than
// minHit of the target in that direction and no scrolling brings the point in.
//
// The step: points at most 4 px apart in both directions, the outermost half a px inside the target's edges. That
// finds every lost rectangle of 4 x 4 px or more, and every loss reaching in from an edge (by more than half a px)
// for 4 px or more along that edge. A narrower notch, or a hole thinner than 4 px, can pass between two points. Where
// a point is lost the surrounding area is measured again at 1 px, which gives the row its sides, depths and share.
//
// A disabled control takes no press, so it is nobody's loss now. Where one lies over a target it is named in the
// walk's output (TOUCHOFF ... would lose to a disabled control): it would take that part once enabled.
#include <QDir>
#include <QGuiApplication>
#include <QHash>
#include <QPainter>
#include <QPointer>
#include <QQmlComponent>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickWindow>
#include <QRegularExpression>
#include <QSet>
#include <QtQml/qqmlinfo.h>
#include <QtTest>
#include <algorithm>
#include <cstdio>
#include <memory>
#include <taosqt/qmlapp.h>

// The environment has to be set before the application exists, so a touch test uses this and not QTEST_MAIN.
#define TOUCH_MAIN(TestClass)                                                                                          \
    int main(int argc, char *argv[])                                                                                   \
    {                                                                                                                  \
        qputenv("QT_QPA_PLATFORM", "offscreen");                                                                       \
        qputenv("QT_QUICK_BACKEND", "software");                                                                       \
        qputenv("QT_SCALE_FACTOR", "2");                                                                               \
        qputenv("TAOS_PHONE_CHROME", "1"); /* as the phone runs the apps: no title bar */                              \
        QGuiApplication app(argc, argv);                                                                               \
        TestClass test;                                                                                                \
        return QTest::qExec(&test, argc, argv);                                                                        \
    }

namespace touch {

inline const QSize Phone(540, 1200);
inline const QSize Desktop(1440, 900);

inline void line(const QString &s)
{
    std::fprintf(stdout, "%s\n", s.toUtf8().constData());
    std::fflush(stdout);
}

/// An app or page that is not walked is always named, with the reason.
inline void notWalked(const QString &what, const QString &why)
{
    line(QStringLiteral("NOTWALKED|%1|%2").arg(what, why));
}

/// A value of the kit's Look singleton: the one place that says what a phone is and how big a target is.
inline QVariant look(QQmlEngine *engine, const QString &expression)
{
    QQmlComponent c(engine);
    c.setData(QStringLiteral("import QtQuick\nimport Taos.Apps 1.0\nQtObject { property var v: %1 }").arg(expression).toUtf8(),
              QUrl(QStringLiteral("qrc:/touch_look.qml")));
    std::unique_ptr<QObject> o(c.create());
    if (!o) {
        qWarning().noquote() << c.errorString();
        return {};
    }
    return o->property("v");
}

inline QRectF sceneRect(const QQuickItem *i)
{
    return i->mapRectToScene(QRectF(0, 0, i->width(), i->height()));
}

inline QString typeName(const QObject *o)
{
    QString n = QString::fromLatin1(o->metaObject()->className());
    n.remove(QRegularExpression(QStringLiteral("_QML(TYPE)?_\\d+.*$")));
    if (n.startsWith(QStringLiteral("QQuick")))
        n.remove(0, 6);
    return n;
}

inline bool hasTapHandler(const QQuickItem *i)
{
    for (const QObject *c : i->children())
        if (c->inherits("QQuickTapHandler") && c->property("enabled").toBool() && c->property("acceptedButtons").toInt() != 0)
            return true;
    return false;
}

inline bool isControl(const QQuickItem *i)
{
    return i->inherits("QQuickAbstractButton") || i->inherits("QQuickComboBox") || i->inherits("QQuickSlider")
        || i->inherits("QQuickRangeSlider") || i->inherits("QQuickSpinBox");
}

/// True when `i` is a plain QQuickItem whose pointer handlers are all passive (PointHandler or HoverHandler).
inline bool isPassiveHandlerLayer(const QQuickItem *i)
{
    const QMetaObject *mo = i->metaObject();
    if (mo != &QQuickItem::staticMetaObject) {
        const QByteArray name(mo->className());
        if (!name.startsWith("QQuickItem_QML_"))
            return false;
    }
    bool hasHandler = false;
    for (const QObject *c : i->children()) {
        if (!c->inherits("QQuickPointerHandler"))
            continue;
        hasHandler = true;
        if (!c->inherits("QQuickPointHandler") && !c->inherits("QQuickHoverHandler"))
            return false;
    }
    return hasHandler;
}

/// True when the item takes a press that lands on it.
inline bool takesPress(const QQuickItem *i)
{
    if (i->inherits("QQuickOverlay"))
        return false;
    if (isPassiveHandlerLayer(i))
        return false;
    if (i->inherits("QQuickMouseArea") && !i->property("enabled").toBool())   // MouseArea has its own `enabled`
        return false;
    if (i->inherits("QQuickFlickable") && !i->property("interactive").toBool())
        return false;
    // Text accepts the button only for its links, and lets every other press through
    if (i->inherits("QQuickText"))
        return hasTapHandler(i);
    return (i->acceptedMouseButtons() & Qt::LeftButton) || hasTapHandler(i);
}

/// What kind of pressable this is, empty when it is none.
inline QString pressableKind(const QQuickItem *i)
{
    if (i->inherits("QQuickAbstractButton"))
        return QStringLiteral("button");
    if (i->inherits("QQuickComboBox"))
        return QStringLiteral("combo");
    if (i->inherits("QQuickSlider") || i->inherits("QQuickRangeSlider"))
        return QStringLiteral("slider");
    if (i->inherits("QQuickSpinBox"))
        return QStringLiteral("spinbox");
    if (i->inherits("QQuickTextInput") || i->inherits("QQuickTextEdit"))
        return QStringLiteral("textinput");
    if (i->inherits("QQuickMouseArea"))
        return takesPress(i) ? QStringLiteral("mousearea") : QString();   // NoButton (TouchTarget itself) is skipped
    if (hasTapHandler(i))
        return QStringLiteral("taphandler");
    return {};
}

inline QList<QQuickItem *> paintOrder(const QQuickItem *i)
{
    QList<QQuickItem *> kids = i->childItems();
    std::stable_sort(kids.begin(), kids.end(), [](QQuickItem *a, QQuickItem *b) { return a->z() < b->z(); });
    return kids;
}

/// A delegate a ListView has put away for reuse (reuseItems): it keeps its old place and stays "visible", but Qt culls
/// it, so it is not drawn and gets no press (QQuickDeliveryAgent skips culled items; tst_touch_kit holds that with a
/// real touch). Culled is private, so it is told by what only a delegate has: a child of the view's contentItem that
/// the view itself marked as its own (the attached object with `view` set), and that sits under no index. An item
/// written into a list by hand is never marked, so it never matches.
inline bool isPooled(const QQuickItem *i)
{
    const QQuickItem *content = i->parentItem();
    QQuickItem *view = content ? content->parentItem() : nullptr;
    if (!view || !view->inherits("QQuickListView") || view->property("contentItem").value<QQuickItem *>() != content)
        return false;
    const auto marked = [view](const QObject *o) {
        return o->inherits("QQuickListViewAttached") && o->property("view").value<QQuickItem *>() == view;
    };
    if (std::none_of(i->children().cbegin(), i->children().cend(), marked))
        return false;
    for (int n = 0, count = view->property("count").toInt(); n < count; ++n) {
        QQuickItem *live = nullptr;
        QMetaObject::invokeMethod(view, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, live), Q_ARG(int, n));
        if (live == i)
            return false;
    }
    return true;
}

/// The item that would get a press at this point of the window: front to back, the way Qt delivers it.
inline QQuickItem *topAt(QQuickItem *i, const QPointF &p)
{
    if (!i->isVisible() || !i->isEnabled() || isPooled(i))
        return nullptr;
    const bool inside = i->contains(i->mapFromScene(p));
    if (i->clip() && !inside)
        return nullptr;
    const QList<QQuickItem *> kids = paintOrder(i);
    for (auto it = kids.crbegin(); it != kids.crend(); ++it)
        if ((*it)->z() >= 0)
            if (QQuickItem *r = topAt(*it, p))
                return r;
    if (inside && takesPress(i))
        return i;
    for (auto it = kids.crbegin(); it != kids.crend(); ++it)
        if ((*it)->z() < 0)
            if (QQuickItem *r = topAt(*it, p))
                return r;
    return nullptr;
}

/// Where the item was declared (file:line), from the QML engine's own message.
inline QString whereDeclared(const QObject *o)
{
    static QString captured;
    captured.clear();
    QtMessageHandler previous = qInstallMessageHandler([](QtMsgType, const QMessageLogContext &, const QString &m) { captured = m; });
    qmlInfo(o) << "@";
    qInstallMessageHandler(previous);
    static const QRegularExpression re(QStringLiteral("^(?:qrc:|file://)?(.*?\\.qml):(\\d+)"));
    const auto m = re.match(captured);
    return m.hasMatch() ? m.captured(1) + u':' + m.captured(2) : QStringLiteral("?");
}

/// The item's type and the nearest enclosing type declared in QML, for a reader of the list.
inline QString describeType(const QQuickItem *i)
{
    QString own = typeName(i);
    for (const QQuickItem *p = i->parentItem(); p; p = p->parentItem())
        if (QByteArray(p->metaObject()->className()).contains("_QMLTYPE_"))
            return own + QStringLiteral(" in ") + typeName(p);
    return own;
}

inline QString labelOf(const QQuickItem *i)
{
    QStringList out;
    if (!i->objectName().isEmpty())
        out << u'#' + i->objectName();
    for (const char *prop : {"text", "accessibleName", "placeholderText"}) {
        const QString v = i->property(prop).toString();
        if (!v.isEmpty()) {
            out << v.left(40);
            break;
        }
    }
    return out.join(u' ').replace(u'|', u'/').replace(u'\n', u' ');
}

struct Row {
    QString group, kind, type, where, label, drawn, reach, by;
    QImage picture;   // the window with the target outlined and the lost points in red, when TOUCH_LOST_SHOTS is set
};

struct Walk {
    QList<Row> rows;
    int pressables = 0;
    QStringList offscreen, behind, disabled;   // not measured: said by name, never dropped silently
    QStringList latent;                         // targets a disabled control would cut into once enabled
};

struct Walker {
    QQuickWindow *win;
    qreal minHit;
    QQuickItem *root;   // the content item, or the open popup

    /// The topmost open popup (a tooltip is none): while one is up, it is the page.
    static QQuickItem *openPopup(QQuickWindow *win)
    {
        QQuickItem *found = nullptr;
        for (QQuickItem *o : win->contentItem()->childItems()) {
            if (!o->inherits("QQuickOverlay") || !o->isVisible())
                continue;
            for (QQuickItem *c : paintOrder(o))
                if (c->isVisible() && c->inherits("QQuickPopupItem") && c->parent() && !c->parent()->inherits("QQuickToolTip"))
                    found = c;
        }
        return found;
    }

    Walker(QQuickWindow *w, qreal hit) : win(w), minHit(hit), root(openPopup(w))
    {
        if (!root)
            root = w->contentItem();
    }

    /// A disabled control gets no press, so it is not measured; it goes to `disabled` to be said by name.
    void collect(QQuickItem *i, QQuickItem *owner, QList<QPointer<QQuickItem>> &out, QList<QPointer<QQuickItem>> &disabled) const
    {
        if (!i->isVisible() || i->opacity() < 0.01 || isPooled(i))
            return;
        QQuickItem *next = owner;
        if (!pressableKind(i).isEmpty() && i->width() > 0 && i->height() > 0 && !(owner && isOwnPart(i, owner))) {
            (i->isEnabled() ? out : disabled) << i;
            next = i;
        }
        for (QQuickItem *c : i->childItems())
            collect(c, next, out, disabled);
    }

    /// A control's inner parts are not a second target: what a combo or spin box holds, and a press area that only
    /// serves its owner by covering it.
    static bool isOwnPart(const QQuickItem *i, const QQuickItem *owner)
    {
        if (owner->inherits("QQuickComboBox") || owner->inherits("QQuickSpinBox"))
            return true;
        if (isControl(i))
            return false;
        const QRectF o = sceneRect(owner), x = o.intersected(sceneRect(i));
        return x.width() * x.height() >= 0.9 * o.width() * o.height();
    }

    /// True when the taker is a child of t that collect() counts as t itself, not as a target of its own.
    static bool isPartOf(const QQuickItem *t, const QQuickItem *taker)
    {
        const QQuickItem *q = taker;
        for (; q && q != t; q = q->parentItem())
            if (!pressableKind(q).isEmpty() && !isOwnPart(q, t))
                return false;
        return q == t;
    }

    static bool isAncestor(const QQuickItem *a, const QQuickItem *of)
    {
        for (const QQuickItem *p = of->parentItem(); p; p = p->parentItem())
            if (p == a)
                return true;
        return false;
    }

    QRectF windowRect() const { return QRectF(0, 0, win->width(), win->height()); }

    /// The part of the window in which this item can be seen at all.
    QRectF viewOf(const QQuickItem *t) const
    {
        QRectF v = windowRect();
        for (const QQuickItem *p = t->parentItem(); p; p = p->parentItem())
            if (p->clip())
                v &= sceneRect(p);
        return v;
    }

    struct Scrolled {
        QPointer<QQuickItem> flick;
        qreal x, y;
    };

    /// Scrolls every Flickable above the item so that its target box is in view, as a person would before tapping.
    QList<Scrolled> scrollIntoView(QQuickItem *t) const
    {
        QList<Scrolled> back;
        // a list lays itself out on the next frame, and with rows of unequal height that can move the item again:
        // scroll, let it lay out, look again
        bool moved = true;
        for (int attempt = 0; attempt < 3 && moved; ++attempt) {
            moved = false;
            for (QQuickItem *p = t->parentItem(); p; p = p->parentItem()) {
                if (!p->inherits("QQuickFlickable"))
                    continue;
                const QRectF view = sceneRect(p) & windowRect();
                QRectF box(0, 0, minHit, minHit);
                box.moveCenter(sceneRect(t).center());
                box |= sceneRect(t);
                if (view.contains(box))
                    continue;
                if (std::none_of(back.cbegin(), back.cend(), [p](const Scrolled &s) { return s.flick == p; }))
                    back << Scrolled{p, p->property("contentX").toReal(), p->property("contentY").toReal()};
                moved = true;
                const auto axis = [&](const char *pos, const char *origin, const char *extent, const char *before,
                                      const char *after, qreal size, qreal delta) {
                    const qreal content = p->property(extent).toReal();
                    const qreal lo = p->property(origin).toReal() - p->property(before).toReal();
                    const qreal hi = p->property(origin).toReal() + content + p->property(after).toReal() - size;
                    if (content > 0 && hi > lo)
                        p->setProperty(pos, qBound(lo, p->property(pos).toReal() + delta, hi));
                };
                const QPointF d = sceneRect(t).center() - view.center();
                if (box.left() < view.left() || box.right() > view.right())
                    axis("contentX", "originX", "contentWidth", "leftMargin", "rightMargin", p->width(), d.x());
                if (box.top() < view.top() || box.bottom() > view.bottom())
                    axis("contentY", "originY", "contentHeight", "topMargin", "bottomMargin", p->height(), d.y());
            }
            if (moved)
                QTest::qWait(50);
        }
        return back;
    }

    static bool containsScene(const QQuickItem *t, const QPointF &p) { return t->contains(t->mapFromScene(p)); }

    /// How far contains() answers from the middle in one direction, up to half a target.
    qreal extent(const QQuickItem *t, const QPointF &c, const QPointF &dir) const
    {
        qreal d = 0;
        while (d + 0.5 <= minHit / 2 && containsScene(t, c + dir * (d + 0.5)))
            d += 0.5;
        return d;
    }

    /// True when what took the middle of the item belongs to a sheet or scrim: the outermost part of the taker's
    /// branch holds the whole item and fills half the window or more.
    bool isUnderLayer(const QQuickItem *t, const QQuickItem *taker) const
    {
        const QQuickItem *layer = taker;
        while (layer->parentItem() && !isAncestor(layer->parentItem(), t))
            layer = layer->parentItem();
        const QRectF l = sceneRect(layer) & windowRect();
        return l.contains(sceneRect(t) & windowRect()) && l.width() * l.height() >= 0.5 * win->width() * win->height();
    }

    /// The drawn box, widened to minHit where it is smaller.
    QRectF targetOf(const QQuickItem *t) const
    {
        const QRectF box = sceneRect(t);
        QRectF target(0, 0, std::max(box.width(), minHit), std::max(box.height(), minHit));
        target.moveCenter(box.center());
        return target;
    }

    struct Hit {
        QQuickItem *item;
        QList<QQuickItem *> clips;   // itself and its ancestors with clip: true
        bool disabled;
        QRectF bound;   // no point outside it is asked about: see gather()
    };

    /// What topAt() would look at for a point of `area`, in its order: front to back. Made once per item, because
    /// walking the whole tree at every point of a target costs too much. A reach goes at most half a target past a
    /// drawn box, so a box further than minHit from the area cannot take a point of it.
    void gather(QQuickItem *i, QList<QQuickItem *> clips, const QRectF &area, QList<Hit> &out) const
    {
        if (!i->isVisible() || isPooled(i))
            return;
        if (i->clip()) {
            if (!sceneRect(i).intersects(area))
                return;
            clips << i;
        }
        const QList<QQuickItem *> kids = paintOrder(i);
        for (auto it = kids.crbegin(); it != kids.crend(); ++it)
            if ((*it)->z() >= 0)
                gather(*it, clips, area, out);
        const bool disabled = !i->isEnabled() || (i->inherits("QQuickMouseArea") && !i->property("enabled").toBool());
        // takesPress() without its own look at `enabled`
        const bool wouldTake = !i->inherits("QQuickOverlay") && !i->inherits("QQuickText") && !i->inherits("QQuickFlickable")
            && !isPassiveHandlerLayer(i) && ((i->acceptedMouseButtons() & Qt::LeftButton) || hasTapHandler(i));
        const QRectF bound = sceneRect(i).adjusted(-minHit, -minHit, minHit, minHit);
        if ((disabled ? wouldTake : takesPress(i)) && bound.intersects(area))
            out << Hit{i, clips, disabled, bound};
        for (auto it = kids.crbegin(); it != kids.crend(); ++it)
            if ((*it)->z() < 0)
                gather(*it, clips, area, out);
    }

    static QQuickItem *takerAt(const QList<Hit> &hits, const QPointF &p, bool evenDisabled = false)
    {
        for (const Hit &h : hits)
            if ((evenDisabled || !h.disabled) && h.bound.contains(p) && containsScene(h.item, p)
                && std::all_of(h.clips.cbegin(), h.clips.cend(), [&p](const QQuickItem *c) { return containsScene(c, p); }))
                return h.item;
        return nullptr;
    }

    /// True when the taker is, or is part of, a smaller pressable whose drawn box lies inside t's, and p is within
    /// that control's own 44 px. One that covers t (nine tenths of it, as in isOwnPart), drawn or with its 44 px, is
    /// not inside it, and a reach past the 44 px is excused no more than a neighbour's.
    bool isInside(const QQuickItem *t, const QQuickItem *taker, const QPointF &p) const
    {
        const QRectF box = sceneRect(t);
        const auto most = [&box](const QRectF &r) { return r.width() * r.height() >= 0.9 * box.width() * box.height(); };
        for (const QQuickItem *q = taker; q && q != t && !isAncestor(q, t); q = q->parentItem()) {
            const QRectF r = sceneRect(q), own = targetOf(q);
            if (takesPress(q) && box.adjusted(-0.5, -0.5, 0.5, 0.5).contains(r) && !most(r) && !most(own & box)
                && own.adjusted(-0.5, -0.5, 0.5, 0.5).contains(p))
                return true;
        }
        return false;
    }

    /// A point that is cut off now, and that scrolling brings into view.
    bool scrollsTo(const QQuickItem *t, const QPointF &p) const
    {
        for (const QQuickItem *a = t->parentItem(); a; a = a->parentItem()) {
            if (a->inherits("QQuickFlickable") && a->property("interactive").toBool()) {
                const QRectF view = sceneRect(a) & windowRect();
                const auto can = [a](const char *pos, const char *origin, const char *extent, const char *before,
                                     const char *after, qreal size, qreal by) {
                    if (by == 0)
                        return true;
                    const qreal lo = a->property(origin).toReal() - a->property(before).toReal();
                    const qreal hi = a->property(origin).toReal() + a->property(extent).toReal() + a->property(after).toReal() - size;
                    const qreal to = a->property(pos).toReal() + by;
                    return to >= lo - 0.5 && to <= hi + 0.5;
                };
                const qreal dx = p.x() < view.left() ? p.x() - view.left() : p.x() > view.right() ? p.x() - view.right() : 0;
                const qreal dy = p.y() < view.top() ? p.y() - view.top() : p.y() > view.bottom() ? p.y() - view.bottom() : 0;
                if ((dx != 0 || dy != 0)
                    && can("contentX", "originX", "contentWidth", "leftMargin", "rightMargin", a->width(), dx)
                    && can("contentY", "originY", "contentHeight", "topMargin", "bottomMargin", a->height(), dy))
                    return true;
            }
            if (a->clip() && !a->contains(a->mapFromScene(p)))
                return false;   // cut inside whatever scrolls further out: it moves with the content
        }
        return false;
    }

    static QString nameOf(const QQuickItem *i)
    {
        return describeType(i) + u' ' + whereDeclared(i) + u' ' + labelOf(i);
    }

    struct Loss {
        QString group;                      // empty: nothing is lost
        const QQuickItem *who = nullptr;    // the taker, or for `clipped` the clip (none: the window edge)
    };

    /// The clip:true ancestor that cuts this point off, or nullptr for the window edge.
    static const QQuickItem *clipAt(const QQuickItem *t, const QPointF &p)
    {
        for (const QQuickItem *a = t->parentItem(); a; a = a->parentItem())
            if (a->clip() && !a->contains(a->mapFromScene(p)))
                return a;
        return nullptr;
    }

    /// `view` is the part of the target that can be seen where the item now is.
    Loss lossAt(const QQuickItem *t, const QList<Hit> &hits, const QRectF &view, const QPointF &p) const
    {
        const QQuickItem *clip = clipAt(t, p);
        if (clip || !windowRect().contains(p)) {
            const bool tooNarrow = (p.x() < view.left() || p.x() > view.right()) && view.width() < minHit - 0.01;
            const bool tooLow = (p.y() < view.top() || p.y() > view.bottom()) && view.height() < minHit - 0.01;
            if ((!tooNarrow && !tooLow) || scrollsTo(t, p))
                return {};
            return {QStringLiteral("clipped"), clip};
        }
        const QQuickItem *taker = takerAt(hits, p);
        if (taker && (isPartOf(t, taker) || isInside(t, taker, p)))
            return {};
        if (!containsScene(t, p))
            return {QStringLiteral("small"), taker};
        return taker ? Loss{QStringLiteral("covered"), taker} : Loss{};
    }

    static QList<QPointF> grid(const QRectF &r, qreal step)
    {
        const auto axis = [step](qreal from, qreal size) {
            QList<qreal> at;
            const int n = qMax(1, int(std::ceil((size - 1) / step)));
            for (int i = 0; i <= n; ++i)
                at << from + 0.5 + (size - 1) * i / n;
            return at;
        };
        QList<QPointF> out;
        const QList<qreal> xs = axis(r.left(), r.width()), ys = axis(r.top(), r.height());
        for (const qreal x : xs)
            for (const qreal y : ys)
                out << QPointF(x, y);
        return out;
    }

    /// The points in patches that touch: two strips lost to one neighbour are named one by one. Points are at most
    /// 1 px apart here, so neighbours round to the same or the next pixel.
    static QList<QList<QPointF>> connected(const QList<QPointF> &at, const QPointF &origin)
    {
        QHash<QPair<int, int>, QList<QPointF>> cells;
        for (const QPointF &p : at)
            cells[{qRound(p.x() - origin.x()), qRound(p.y() - origin.y())}] << p;
        QList<QList<QPointF>> out;
        for (const QPointF &first : at) {
            QList<QPair<int, int>> open{{qRound(first.x() - origin.x()), qRound(first.y() - origin.y())}};
            if (!cells.contains(open.first()))
                continue;
            QList<QPointF> patch = cells.take(open.first());
            while (!open.isEmpty()) {
                const auto c = open.takeLast();
                for (int dx = -1; dx <= 1; ++dx)
                    for (int dy = -1; dy <= 1; ++dy) {
                        const QPair<int, int> n{c.first + dx, c.second + dy};
                        if (!cells.contains(n))
                            continue;
                        patch << cells.take(n);
                        open << n;
                    }
            }
            out << patch;
        }
        return out;
    }

    /// "right end 10 px", "bottom 9 px", "top-right corner 10x10 px": where in the target the lost points lie.
    static QString sideOf(const QRectF &lost, const QRectF &target, int percent)
    {
        const bool l = lost.left() <= target.left() + 1, r = lost.right() >= target.right() - 1;
        const bool t = lost.top() <= target.top() + 1, b = lost.bottom() >= target.bottom() - 1;
        const int w = qRound(lost.width()) + 1, h = qRound(lost.height()) + 1;
        const QString size = QStringLiteral("%1x%2 px").arg(w).arg(h);
        const QString across = l ? QStringLiteral("left") : QStringLiteral("right");
        const QString down = t ? QStringLiteral("top") : QStringLiteral("bottom");
        if (l && r && t && b)
            return percent >= 90 ? QStringLiteral("all of it") : QStringLiteral("parts on every side");
        if (t && b && (l || r))
            return QStringLiteral("%1 end %2 px").arg(across).arg(w);
        if (l && r && (t || b))
            return QStringLiteral("%1 %2 px").arg(down).arg(h);
        if (t && b)
            return QStringLiteral("a band down the middle %1 px wide").arg(w);
        if (l && r)
            return QStringLiteral("a band across the middle %1 px high").arg(h);
        if ((l || r) && (t || b))
            return QStringLiteral("%1-%2 corner %3").arg(down, across, size);
        if (l || r)
            return QStringLiteral("%1 side %2").arg(across, size);
        if (t || b)
            return QStringLiteral("%1 side %2").arg(down, size);
        return QStringLiteral("inside ") + size;
    }

    void measure(QQuickItem *t, Walk &out) const
    {
        const QRectF box = sceneRect(t);
        const QRectF visible = box & viewOf(t);
        const QString where = whereDeclared(t);
        if (visible.isEmpty()) {
            out.offscreen << describeType(t) + u' ' + where;
            return;
        }
        ++out.pressables;
        const QRectF target = targetOf(t);
        QList<Hit> hits;
        gather(win->contentItem(), {}, target, hits);

        // under a sheet or scrim the item is not part of this state: the middle of what is in view says so
        const QPointF mid = (target & viewOf(t)).center();
        if (const QQuickItem *taker = takerAt(hits, mid);
            taker && taker != t && !isAncestor(t, taker) && !isAncestor(taker, t) && isUnderLayer(t, taker)) {
            --out.pressables;
            out.behind << describeType(t) + u' ' + where + QStringLiteral(" behind ") + describeType(taker);
            return;
        }

        const QRectF view = target & viewOf(t);
        const bool anyDisabled = std::any_of(hits.cbegin(), hits.cend(), [](const Hit &h) { return h.disabled; });
        QRectF around;   // of the lost points of the 4 px pass
        QList<const QQuickItem *> latent;
        for (const QPointF &p : grid(target, 4)) {
            if (!lossAt(t, hits, view, p).group.isEmpty()) {
                around |= QRectF(p - QPointF(4, 4), QSizeF(8, 8));
                continue;
            }
            if (!anyDisabled || !windowRect().contains(p) || clipAt(t, p))
                continue;
            const QQuickItem *would = takerAt(hits, p, true);
            if (would && would != takerAt(hits, p) && !isPartOf(t, would) && !isAncestor(would, t)
                && !isInside(t, would, p) && !latent.contains(would))
                latent << would;
        }
        for (const QQuickItem *would : std::as_const(latent))
            out.latent << nameOf(t) + QStringLiteral(" would lose to disabled ") + nameOf(would);
        if (around.isEmpty())
            return;

        struct Part {
            QString group;
            const QQuickItem *who;
            QList<QPointF> at;
        };
        QList<Part> parts;
        const QList<QPointF> fine = grid(target, 1);
        for (const QPointF &p : fine) {
            if (!around.contains(p))
                continue;
            const Loss loss = lossAt(t, hits, view, p);
            if (loss.group.isEmpty())
                continue;
            auto part = std::find_if(parts.begin(), parts.end(),
                                     [&loss](const Part &x) { return x.group == loss.group && x.who == loss.who; });
            if (part == parts.end())
                part = parts.insert(parts.end(), Part{loss.group, loss.who, {}});
            part->at << p;
        }

        QList<Part> patches;
        for (const Part &part : std::as_const(parts))
            for (const QList<QPointF> &at : connected(part.at, target.topLeft()))
                patches << Part{part.group, part.who, at};
        parts = patches;

        Row r;
        QStringList by;
        for (const QString &group : {QStringLiteral("small"), QStringLiteral("clipped"), QStringLiteral("covered")}) {
            for (const Part &part : std::as_const(parts)) {
                if (part.group != group)
                    continue;
                if (r.group.isEmpty())
                    r.group = group;
                qreal l = part.at.first().x(), rt = l, top = part.at.first().y(), bot = top;
                for (const QPointF &p : part.at) {
                    l = qMin(l, p.x());
                    rt = qMax(rt, p.x());
                    top = qMin(top, p.y());
                    bot = qMax(bot, p.y());
                }
                const int percent = qMax(1, qRound(100.0 * part.at.size() / fine.size()));
                QString say = QStringLiteral("%1 (%2%) ").arg(sideOf(QRectF(l, top, rt - l, bot - top), target, percent)).arg(percent);
                if (group == u"small")
                    say += QStringLiteral("out of reach") + (part.who ? QStringLiteral(", taken by ") + nameOf(part.who) : QString());
                else if (group == u"clipped")
                    say += QStringLiteral("cut by ")
                           + (part.who ? QStringLiteral("clip of ") + typeName(part.who) + u' ' + whereDeclared(part.who)
                                       : QStringLiteral("window edge"));
                else
                    say += QStringLiteral("taken by ") + nameOf(part.who);
                by << say;
            }
        }
        const QPointF c = box.center();
        const qreal reachW = box.width() >= minHit - 0.01 ? box.width() : extent(t, c, {-1, 0}) + extent(t, c, {1, 0});
        const qreal reachH = box.height() >= minHit - 0.01 ? box.height() : extent(t, c, {0, -1}) + extent(t, c, {0, 1});
        r.kind = pressableKind(t);
        r.type = describeType(t);
        r.where = where;
        r.label = labelOf(t);
        r.drawn = QStringLiteral("%1x%2").arg(qRound(box.width())).arg(qRound(box.height()));
        r.reach = QStringLiteral("%1x%2").arg(qRound(reachW)).arg(qRound(reachH));
        r.by = by.join(QStringLiteral("; "));
        if (!qEnvironmentVariableIsEmpty("TOUCH_LOST_SHOTS")) {
            r.picture = win->grabWindow();
            r.picture.setDevicePixelRatio(win->devicePixelRatio());   // the marks below are in the window's px
            QPainter paint(&r.picture);
            for (const Part &part : std::as_const(parts))
                for (const QPointF &p : part.at)
                    paint.fillRect(QRectF(p - QPointF(0.5, 0.5), QSizeF(1, 1)), QColor(255, 0, 0, 150));
            paint.setPen(QPen(Qt::yellow, 1));
            paint.drawRect(target);
        }
        out.rows << r;
    }

    Walk run() const
    {
        Walk out;
        QSet<QQuickItem *> seen;
        // again after scrolling: a list makes its rows as they come into view
        for (int pass = 0; pass < 3; ++pass) {
            QList<QPointer<QQuickItem>> found, disabled;
            collect(root, nullptr, found, disabled);
            for (const QPointer<QQuickItem> &t : std::as_const(disabled))
                if (t && !seen.contains(t.data())) {
                    seen.insert(t.data());
                    out.disabled << describeType(t) + u' ' + whereDeclared(t) + u' ' + labelOf(t);
                }
            for (const QPointer<QQuickItem> &t : std::as_const(found)) {
                if (!t || seen.contains(t.data()) || !t->isVisible())
                    continue;
                seen.insert(t.data());
                const QList<Scrolled> back = scrollIntoView(t);
                if (t && !isPooled(t))
                    measure(t, out);
                for (auto it = back.crbegin(); it != back.crend(); ++it)
                    if (it->flick) {
                        it->flick->setProperty("contentX", it->x);
                        it->flick->setProperty("contentY", it->y);
                    }
                if (!back.isEmpty())
                    QTest::qWait(50);   // the list lays out again before the next item is measured
            }
        }
        return out;
    }
};

/// Waits until nothing in the window has moved or appeared for a moment.
inline void settle(QQuickWindow *win)
{
    const auto picture = [win] {
        QString s;
        QList<QQuickItem *> q{win->contentItem()};
        while (!q.isEmpty()) {
            QQuickItem *i = q.takeFirst();
            if (!i->isVisible())
                continue;
            const QRectF r = sceneRect(i);
            s += QStringLiteral("%1,%2,%3,%4;").arg(qRound(r.x())).arg(qRound(r.y())).arg(qRound(r.width())).arg(qRound(r.height()));
            q += i->childItems();
        }
        return s;
    };
    QString last = picture();
    int still = 0;
    for (int i = 0; i < 40 && still < 3; ++i) {   // a spinner never stands still: four seconds is enough
        QTest::qWait(100);
        const QString now = picture();
        still = now == last ? still + 1 : 0;
        last = now;
    }
}

/// Call before putting a page into its state, so that the state is made in a phone window. The window is dressed as
/// the phone dresses it, by the product's own call (runQmlApp makes the same one).
inline void toPhone(QQuickWindow *win)
{
    Taos::applyPhoneChrome(win);
    win->resize(Phone);
    settle(win);
}

/// Pressables with a TouchTarget whose reach is not their own box: in a wide window there must be none.
inline void desktopWalk(QQuickItem *i, int &checked, QStringList &bad)
{
    if (!i->isVisible())
        return;
    for (QQuickItem *c : i->childItems()) {
        if (typeName(c) != QStringLiteral("TouchTarget"))
            continue;
        ++checked;
        const qreal w = i->width(), h = i->height();
        const bool outside = i->contains({w / 2, -0.5}) || i->contains({w / 2, h + 0.5}) || i->contains({-0.5, h / 2})
            || i->contains({w + 0.5, h / 2});
        const bool inside = i->contains({w / 2, 0.5}) && i->contains({w / 2, h - 0.5}) && i->contains({0.5, h / 2})
            && i->contains({w - 0.5, h / 2});
        if (w > 0 && h > 0 && (outside || !inside))
            bad << describeType(i) + u' ' + whereDeclared(i);
    }
    for (QQuickItem *c : i->childItems())
        desktopWalk(c, checked, bad);
}

/// The title bar of a TaosWindow that is still showing, if any.
inline bool showsTitleBar(const QQuickItem *i)
{
    if (!i->isVisible())
        return false;
    if (typeName(i) == QStringLiteral("TaosTitleBar") && i->height() > 0)
        return true;
    const QList<QQuickItem *> children = i->childItems();
    return std::any_of(children.begin(), children.end(), showsTitleBar);
}

/// A picture for comparing a change by eye and by pixel, when TOUCH_SHOTS names a folder. Kit windows are not apps.
inline void shot(QQuickWindow *win, const QString &app, const QString &page, const QString &size)
{
    const QString dir = qEnvironmentVariable("TOUCH_SHOTS");
    if (dir.isEmpty() || app.startsWith(u'('))
        return;
    QDir().mkpath(dir);
    QEvent leave(QEvent::Leave);   // no hover tint under a pointer that is not there
    QCoreApplication::sendEvent(win, &leave);
    QCoreApplication::processEvents();
    if (!win->grabWindow().save(QStringLiteral("%1/%2--%3--%4.png").arg(dir, app, page, size)))
        qWarning() << "cannot save the picture of" << app << page << size;
}

struct Result {
    Walk phone;
    int desktopChecked = 0;
    QStringList desktopBad;
    QString error;
};

/// The page that is up, walked at 540x1200 and checked at 1440x900; leaves the window at phone size.
inline Result walk(QQuickWindow *win, const QString &app, const QString &page)
{
    Result r;
    QQmlEngine *engine = qmlEngine(win);
    if (!engine) {
        r.error = QStringLiteral("no QML engine for the window");
        return r;
    }
    if (win->size() != Phone)
        toPhone(win);
    settle(win);
    const qreal minHit = look(engine, QStringLiteral("Look.minHit")).toReal();
    if (win->size() != Phone || !qFuzzyCompare(win->devicePixelRatio(), 2.0) || minHit <= 0
        || !look(engine, QStringLiteral("Look.isCompact(%1)").arg(win->width())).toBool()) {
        r.error = QStringLiteral("not a phone window: %1x%2 at scale %3, minHit %4")
                      .arg(win->width()).arg(win->height()).arg(win->devicePixelRatio()).arg(minHit);
        return r;
    }
    if (showsTitleBar(win->contentItem())) {
        r.error = QStringLiteral("the title bar is showing: the phone has none");
        return r;
    }
    shot(win, app, page, QStringLiteral("phone"));
    const Walker w(win, minHit);
    r.phone = w.run();
    const QString lostShots = qEnvironmentVariable("TOUCH_LOST_SHOTS");
    int shots = 0;
    for (const Row &row : std::as_const(r.phone.rows))
        if (!row.picture.isNull())
            row.picture.save(QStringLiteral("%1/%2--%3--%4.png").arg(lostShots, app, page).arg(shots++));
    for (const Row &row : std::as_const(r.phone.rows))
        line(QStringLiteral("TOUCHROW|%1|%2|%3|%4|%5|%6|%7|%8|%9")
                 .arg(app, page, row.group, row.where, row.type, row.label, row.drawn, row.reach, row.by));
    for (const QString &s : std::as_const(r.phone.offscreen))
        line(QStringLiteral("TOUCHOFF|%1|%2|off screen|%3").arg(app, page, s));
    for (const QString &s : std::as_const(r.phone.behind))
        line(QStringLiteral("TOUCHOFF|%1|%2|behind a layer|%3").arg(app, page, s));

    for (const QString &s : std::as_const(r.phone.latent))
        line(QStringLiteral("TOUCHOFF|%1|%2|would lose to a disabled control|%3").arg(app, page, s));
    for (const QString &s : std::as_const(r.phone.disabled))
        line(QStringLiteral("TOUCHOFF|%1|%2|not measured (disabled)|%3").arg(app, page, s));

    win->resize(Desktop);
    settle(win);
    if (look(engine, QStringLiteral("Look.isCompact(%1)").arg(win->width())).toBool())
        r.error = QStringLiteral("the desktop window is compact");
    desktopWalk(win->contentItem(), r.desktopChecked, r.desktopBad);
    for (const QString &s : std::as_const(r.desktopBad))
        line(QStringLiteral("TOUCHDESKTOP|%1|%2|%3").arg(app, page, s));
    if (!qEnvironmentVariableIsEmpty("TOUCH_SHOTS")) {
        // the desktop picture is the desktop's: with its title bar
        const bool dressed = win->property("titleBar").isValid();
        if (dressed)
            win->setProperty("titleBar", true);
        settle(win);
        shot(win, app, page, QStringLiteral("desktop"));
        if (dressed)
            win->setProperty("titleBar", false);
    }
    toPhone(win);

    line(QStringLiteral("TOUCHPAGE|%1|%2|pressables=%3|failing=%4|offscreen=%5|behind=%6|desktopTouchTargets=%7|desktopBad=%8|popup=%9|disabled=%10")
             .arg(app, page).arg(r.phone.pressables).arg(r.phone.rows.size()).arg(r.phone.offscreen.size())
             .arg(r.phone.behind.size()).arg(r.desktopChecked).arg(r.desktopBad.size()).arg(w.root != win->contentItem() ? 1 : 0)
             .arg(r.phone.disabled.size()));
    return r;
}

/// Walks the page; the returned text is empty when the page is clean. `sheet` says the page has a sheet or scrim
/// up, so items under it are expected; on any other page an item hidden under a layer is a failure.
inline QString check(QQuickWindow *win, const QString &app, const QString &page, bool sheet = false)
{
    // a helper that set the state up has failed: walking now would list another page under this name
    if (QTest::currentTestFailed())
        return QStringLiteral("the page was not reached, not walked");
    const Result r = walk(win, app, page);
    if (!r.error.isEmpty())
        return r.error;
    if (r.phone.pressables == 0)
        return QStringLiteral("nothing pressable found: the page did not load");
    QStringList out;
    if (!r.phone.rows.isEmpty())
        out << QStringLiteral("%1 of %2 pressables under the touch reach").arg(r.phone.rows.size()).arg(r.phone.pressables);
    if (!sheet && !r.phone.behind.isEmpty())
        out << QStringLiteral("%1 hidden under a layer on a page with no declared sheet").arg(r.phone.behind.size());
    // the apps outside the kit have to show that the desktop check watches them
    if (r.desktopChecked == 0 && (app == u"activity" || app == u"settings" || app == u"setup"))
        out << QStringLiteral("no TouchTarget for the desktop check to look at");
    if (!r.desktopBad.isEmpty())
        out << QStringLiteral("%1 reach past their box on desktop").arg(r.desktopBad.size());
    return out.join(QStringLiteral("; "));
}

/// The two controls every touch test runs: a kit button with TouchTarget is not listed, a bare 24 px MouseArea is.
/// Empty when both hold; otherwise the walk itself is wrong, whatever the apps do.
inline QString controls(QQmlEngine *engine)
{
    QQmlComponent c(engine);
    c.setData("import QtQuick\nimport QtQuick.Window\nimport Taos.Apps 1.0\n"
              "Window { width: 540; height: 1200\n"
              "TaosButton { objectName: \"control-kit\"; x: 100; y: 100; text: \"New\"; compact: true }\n"
              "MouseArea { objectName: \"control-bare\"; x: 300; y: 300; width: 24; height: 24 } }",
              QUrl(QStringLiteral("qrc:/touch_controls.qml")));
    std::unique_ptr<QObject> o(c.create());
    auto *win = qobject_cast<QQuickWindow *>(o.get());
    if (!win)
        return c.errorString();
    win->show();
    if (!QTest::qWaitForWindowExposed(win))
        return QStringLiteral("control window not exposed");
    const Result r = walk(win, QStringLiteral("(controls)"), QStringLiteral("controls"));
    if (!r.error.isEmpty())
        return r.error;
    bool kit = false, bare = false;
    for (const Row &row : r.phone.rows) {
        kit |= row.label.contains(QStringLiteral("control-kit"));
        bare |= row.label.contains(QStringLiteral("control-bare"));
    }
    line(QStringLiteral("CONTROL|kit button with TouchTarget|%1").arg(QString::fromUtf8(kit ? "LISTED (wrong)" : "not listed")));
    line(QStringLiteral("CONTROL|bare 24 px MouseArea|%1").arg(QString::fromUtf8(bare ? "listed" : "NOT LISTED (wrong)")));
    if (r.phone.pressables != 2)
        return QStringLiteral("the controls window has %1 pressables, not 2").arg(r.phone.pressables);
    if (kit || !bare)
        return QStringLiteral("a control failed: kit listed=%1, bare listed=%2").arg(kit).arg(bare);
    if (r.desktopChecked < 1 || !r.desktopBad.isEmpty())
        return QStringLiteral("desktop control: %1 checked, %2 wrong").arg(r.desktopChecked).arg(r.desktopBad.size());
    return {};
}

} // namespace touch

// One page: the state is set up by the caller, in a phone window. TOUCH_SHEET_PAGE is for a page with a sheet up.
#define TOUCH_PAGE(win, app, page) TOUCH_PAGE_AS(win, app, page, false)
#define TOUCH_SHEET_PAGE(win, app, page) TOUCH_PAGE_AS(win, app, page, true)
#define TOUCH_PAGE_AS(win, app, page, sheet)                                                                           \
    do {                                                                                                               \
        if (QTest::currentTestFailed()) /* the state was not reached */                                                \
            return;                                                                                                    \
        const QString touchError = touch::check((win), QStringLiteral(app), (page), (sheet));                                   \
        QVERIFY2(touchError.isEmpty(), qPrintable(touchError));                                                        \
    } while (false)
