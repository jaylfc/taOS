// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Walks a loaded app page and lists every pressable item whose touch reach is under Look.minHit by Look.minHit in a
// phone window. The measure is reach (contains()), not the drawn size. Three groups:
//   small    contains() says no at an edge of the minHit box around the item's middle
//   clipped  contains() says yes, but a clip:true ancestor (or the window edge) cuts that point off
//   covered  contains() says yes, but another item lying in front takes that point
// Each failing item prints one TOUCHROW line; each walked page one TOUCHPAGE line. No allow list: failures stay red.
#include <QDir>
#include <QGuiApplication>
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

/// True when the item takes a press that lands on it.
inline bool takesPress(const QQuickItem *i)
{
    if (i->inherits("QQuickOverlay"))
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
};

struct Walk {
    QList<Row> rows;
    int pressables = 0;
    QStringList offscreen, behind, disabled;   // not measured: said by name, never dropped silently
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

    /// The clip:true ancestor, or the window edge, that keeps a finger from this point.
    QString cutBy(const QQuickItem *t, const QPointF &p) const
    {
        if (!windowRect().contains(p))
            return QStringLiteral("window edge");
        for (const QQuickItem *a = t->parentItem(); a; a = a->parentItem())
            if (a->clip() && !a->contains(a->mapFromScene(p)))
                return QStringLiteral("clip of ") + typeName(a) + u' ' + whereDeclared(a);
        return {};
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
        const bool wide = box.width() >= minHit - 0.01, tall = box.height() >= minHit - 0.01;
        const qreal half = minHit / 2 - 0.5;
        // the middle of the item; for an item bigger than a target that is only partly in view, of the part in view
        QPointF c = box.center();
        if (wide && visible.width() >= minHit)
            c.setX(qBound(visible.left() + minHit / 2, c.x(), visible.right() - minHit / 2));
        if (tall && visible.height() >= minHit)
            c.setY(qBound(visible.top() + minHit / 2, c.y(), visible.bottom() - minHit / 2));

        const bool shortX = !wide && !(containsScene(t, c - QPointF(half, 0)) && containsScene(t, c + QPointF(half, 0)));
        const bool shortY = !tall && !(containsScene(t, c - QPointF(0, half)) && containsScene(t, c + QPointF(0, half)));
        const qreal reachW = wide ? box.width() : extent(t, c, {-1, 0}) + extent(t, c, {1, 0});
        const qreal reachH = tall ? box.height() : extent(t, c, {0, -1}) + extent(t, c, {0, 1});

        QString clipped, covered;
        // the middle first: under a sheet or scrim the item is not part of this state
        QList<QPointF> points{QPointF(0, 0)};
        for (const qreal dx : {-half, 0.0, half})
            for (const qreal dy : {-half, 0.0, half})
                if (dx != 0 || dy != 0)
                    points << QPointF(dx, dy);
        for (const QPointF &d : std::as_const(points)) {
            const QPointF p = c + d;
            if (!containsScene(t, p))
                continue;   // no reach there: that is the "small" group
            const QString cut = cutBy(t, p);
            if (!cut.isEmpty()) {
                if (clipped.isEmpty())
                    clipped = cut;
                continue;
            }
            QQuickItem *taker = topAt(win->contentItem(), p);
            if (!taker || taker == t || isAncestor(t, taker))
                continue;
            const QRectF tr = sceneRect(taker) & windowRect();
            if (d.isNull() && !isAncestor(taker, t) && isUnderLayer(t, taker)) {
                --out.pressables;
                out.behind << describeType(t) + u' ' + where + QStringLiteral(" behind ") + describeType(taker);
                return;
            }
            // a big item with something drawn on top of a part of it is a design, not a borrowed reach
            if (wide && tall && tr.contains(p) && !tr.contains(box))
                continue;
            if (covered.isEmpty())
                covered = describeType(taker) + u' ' + whereDeclared(taker) + u' ' + labelOf(taker);
        }

        Row r;
        if (shortX || shortY)
            r.group = QStringLiteral("small");
        else if (!clipped.isEmpty())
            r.group = QStringLiteral("clipped");
        else if (!covered.isEmpty())
            r.group = QStringLiteral("covered");
        else
            return;
        r.kind = pressableKind(t);
        r.type = describeType(t);
        r.where = where;
        r.label = labelOf(t);
        r.drawn = QStringLiteral("%1x%2").arg(qRound(box.width())).arg(qRound(box.height()));
        r.reach = QStringLiteral("%1x%2").arg(qRound(reachW)).arg(qRound(reachH));
        QStringList by;
        if (!clipped.isEmpty())
            by << QStringLiteral("cut by ") + clipped;
        if (!covered.isEmpty())
            by << QStringLiteral("taken by ") + covered;
        r.by = by.join(QStringLiteral("; "));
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
    for (const Row &row : std::as_const(r.phone.rows))
        line(QStringLiteral("TOUCHROW|%1|%2|%3|%4|%5|%6|%7|%8|%9")
                 .arg(app, page, row.group, row.where, row.type, row.label, row.drawn, row.reach, row.by));
    for (const QString &s : std::as_const(r.phone.offscreen))
        line(QStringLiteral("TOUCHOFF|%1|%2|off screen|%3").arg(app, page, s));
    for (const QString &s : std::as_const(r.phone.behind))
        line(QStringLiteral("TOUCHOFF|%1|%2|behind a layer|%3").arg(app, page, s));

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
    line(QStringLiteral("CONTROL|kit button with TouchTarget|%1").arg(kit ? "LISTED (wrong)" : "not listed"));
    line(QStringLiteral("CONTROL|bare 24 px MouseArea|%1").arg(bare ? "listed" : "NOT LISTED (wrong)"));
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
