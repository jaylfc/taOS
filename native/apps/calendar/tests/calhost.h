// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The running app against the fake controller, and the few things every test does with it.
#include <QAccessible>

#include "apphost.h"

using namespace Qt::StringLiterals;

struct CalHost {
    std::unique_ptr<FakeHost> fake;
    std::unique_ptr<AppHost> host;
    QQuickWindow *window = nullptr;

    void start()
    {
        QLocale::setDefault(QLocale(QLocale::English, QLocale::UnitedKingdom));
        fake = std::make_unique<FakeHost>();
        QVERIFY(fake->ok());
        host = std::make_unique<AppHost>(fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.calendar"_s);
        QVERIFY(host->waitSignedIn());
    }
    static QJsonObject calendar(const QString &id, const QString &name, const QString &color, bool main = false)
    {
        return {{u"id"_s, id}, {u"name"_s, name}, {u"color"_s, color}, {u"is_default"_s, main}};
    }
    static QJsonObject event(const QString &id, const QString &title, const QString &start, const QString &end,
                             const QJsonObject &more = {})
    {
        QJsonObject e{{u"id"_s, id}, {u"calendar_id"_s, u"work"_s}, {u"title"_s, title}, {u"start"_s, start},
                      {u"end"_s, end}};
        for (auto it = more.begin(); it != more.end(); ++it)
            e.insert(it.key(), it.value());
        return e;
    }
    /// Put these events on the fake and open the app (a fresh window) at `width` by `height`.
    void open(const QJsonArray &events, int width = 1440, int height = 900)
    {
        host->unload();
        fake->config({{u"calendar_fail_write"_s, 0}, {u"fail"_s, QJsonValue()},
                      {u"calendars"_s, QJsonArray{calendar(u"work"_s, u"Work"_s, u"#3b82f6"_s, true),
                                                  calendar(u"home"_s, u"Personal"_s, u"#22c55e"_s)}},
                      {u"events"_s, events}});
        window = host->load(u"qrc:/my.taos.calendar/Main.qml"_s);
        QVERIFY(window);
        window->resize(width, height);
        window->requestActivate();
        QVERIFY(waitFor([this] { return engine() && engine()->property("loaded").toBool(); }));
        QTest::qWait(150);
    }
    QObject *engine() const { return window ? window->findChild<QObject *>(u"calendarEngine"_s) : nullptr; }
    /// The visible item of that name, or nullptr.
    QQuickItem *item(const QString &name) const
    {
        return findItem(window->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); });
    }
    QQuickItem *need(const QString &name, int ms = 4000) const
    {
        waitFor([&] { return item(name) != nullptr; }, ms);
        QQuickItem *i = item(name);
        if (!i)
            qWarning().noquote() << "no visible item" << name;
        return i;
    }
    static QPoint middle(QQuickItem *i) { return i ? i->mapToScene(QPointF(i->width() / 2, i->height() / 2)).toPoint() : QPoint(); }
    static QRectF box(QQuickItem *i) { return i ? i->mapRectToScene(QRectF(0, 0, i->width(), i->height())) : QRectF(); }
    bool click(const QString &name)
    {
        QQuickItem *i = need(name);
        if (!i)
            return false;
        QTest::mouseClick(window, Qt::LeftButton, {}, middle(i));
        QTest::qWait(60);
        return true;
    }
    static QString spoken(QQuickItem *i)
    {
        QAccessibleInterface *a = i ? QAccessible::queryAccessibleInterface(i) : nullptr;
        return a ? a->text(QAccessible::Name) : QString();
    }
    static QString text(QQuickItem *i) { return i ? i->property("text").toString() : QString(); }
    void type(const QString &name, const QString &words)
    {
        QQuickItem *i = need(name);
        QVERIFY(i);
        QTest::mouseClick(window, Qt::LeftButton, {}, middle(i));
        QTest::keyClick(window, Qt::Key_A, Qt::ControlModifier);
        for (const QChar c : words)
            QTest::keyClick(window, c.toLatin1());
        QTest::qWait(30);
    }
    void key(Qt::Key k, Qt::KeyboardModifiers m = Qt::NoModifier)
    {
        QTest::keyClick(window, k, m);
        QTest::qWait(60);
    }
    /// Press on an item, move by (dx, dy) in steps, and release (unless `hold`).
    void drag(QQuickItem *i, int dx, int dy, bool hold = false, QPoint from = {})
    {
        QVERIFY(i);
        const QPoint start = from.isNull() ? middle(i) : from;
        QTest::mousePress(window, Qt::LeftButton, {}, start);
        for (int s = 1; s <= 8; ++s) {
            QTest::mouseMove(window, start + QPoint(dx * s / 8, dy * s / 8));
            QTest::qWait(10);
        }
        if (!hold) {
            QTest::mouseRelease(window, Qt::LeftButton, {}, start + QPoint(dx, dy));
            QTest::qWait(60);
        }
    }
    // ---- what the fake holds ------------------------------------------
    QJsonObject stats() { return QJsonDocument::fromJson(fake->get("/__fake/stats")).object(); }
    QJsonObject stored(const QString &id)
    {
        for (const QJsonValue &v : stats().value(u"calendar_events"_s).toArray())
            if (v.toObject().value(u"id"_s).toString() == id)
                return v.toObject();
        return {};
    }
    QList<QJsonObject> writes()
    {
        QList<QJsonObject> out;
        for (const QJsonValue &v : stats().value(u"calendar_calls"_s).toArray())
            if (v.toObject().value(u"method"_s).toString() != u"GET"_s)
                out << v.toObject();
        return out;
    }
    /// A picture of the window as it is now, when TAOS_SHOT_DIR asks for them.
    void shot(const QString &name)
    {
        const QString dir = qEnvironmentVariable("TAOS_SHOT_DIR");
        if (dir.isEmpty())
            return;
        QTest::qWait(400);
        window->grabWindow().save(dir + u'/' + name + u".png"_s);
    }
    double rowHeight()
    {
        QQuickItem *g = need(u"cal.grid"_s);
        return g ? g->property("rowHeight").toDouble() : 0;
    }
    double columnWidth()
    {
        QQuickItem *g = need(u"cal.grid"_s);
        return g ? g->property("columnWidth").toDouble() : 0;
    }
};
