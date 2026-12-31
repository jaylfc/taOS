// SPDX-License-Identifier: AGPL-3.0-or-later
// The new look of a notification row: groups, pictures, the clock, the unread dot,
// the dismiss control, and the empty and error lines.
#include "apphost.h"

#include <algorithm>
#include <memory>

#include <QAccessible>
#include <QQmlComponent>
#include <QQmlProperty>
#include <QQuickItem>
#include <QQuickWindow>
#include <QTemporaryDir>

using namespace Qt::StringLiterals;

namespace {
QStringList g_warnings;
QtMessageHandler g_prev = nullptr;

void noteMessage(QtMsgType type, const QMessageLogContext &ctx, const QString &msg)
{
    if (type == QtWarningMsg || type == QtCriticalMsg)
        g_warnings << msg;
    if (g_prev)
        g_prev(type, ctx, msg);
}

QQuickItem *byObjectName(QQuickItem *root, const QString &name)
{
    return findItem(root, [&](QQuickItem *i) { return i->objectName() == name; });
}
QQuickItem *byObjectName(QQuickWindow *w, const QString &name) { return byObjectName(w->contentItem(), name); }

QQuickItem *buttonNamed(QQuickItem *root, const QString &accessibleName)
{
    return findItem(root, [&](QQuickItem *i) {
        return i->property("accessibleName").toString() == accessibleName && i->metaObject()->indexOfSignal("clicked()") >= 0;
    });
}
QQuickItem *buttonWithText(QQuickItem *root, const QString &text)
{
    return findItem(root, [&](QQuickItem *i) {
        return i->property("text").toString() == text && i->metaObject()->indexOfSignal("clicked()") >= 0 && i->isVisible();
    });
}
void click(QQuickItem *b) { QMetaObject::invokeMethod(b, "clicked"); }

int rows(QObject *feed)
{
    auto *m = feed->property("model").value<QAbstractItemModel *>();
    return m ? m->rowCount() : -1;
}

QVariantMap rowWithId(QObject *feed, int id)
{
    QVariantMap out;
    QMetaObject::invokeMethod(feed, "rowById", Q_RETURN_ARG(QVariantMap, out), Q_ARG(qint64, id));
    return out;
}

QString accName(QQuickItem *i)
{
    return QQmlProperty(i, u"Accessible.name"_s, qmlContext(i)).read().toString();
}

QList<QQuickItem *> visibleText(QQuickItem *root, const QString &text)
{
    return findItems(root, [&](QQuickItem *i) { return i->isVisible() && i->property("text").toString() == text; });
}

bool containsText(QQuickItem *root, const QString &fragment)
{
    return findItem(root, [&](QQuickItem *i) {
        return i->isVisible() && i->property("text").toString().contains(fragment);
    }) != nullptr;
}

QAbstractItemModel *feedModel(QObject *feed)
{
    return feed->property("model").value<QAbstractItemModel *>();
}

QVariant roleAt(QObject *feed, int index, const char *role)
{
    auto *m = feedModel(feed);
    if (!m || index < 0 || index >= m->rowCount())
        return {};
    return m->index(index, 0).data(m->roleNames().key(QByteArray(role)));
}

QString expectGroup(bool pinned, double ts, qint64 nowMs)
{
    if (pinned)
        return u"waiting"_s;
    const qint64 ms = ts < 1e12 ? qint64(ts * 1000.0) : qint64(ts);
    const QDate day = QDateTime::fromMSecsSinceEpoch(ms).date();
    const QDate today = QDateTime::fromMSecsSinceEpoch(nowMs).date();
    return day == today ? u"today"_s : u"earlier"_s;
}

QString headingWords(const QString &group)
{
    if (group == u"waiting"_s)
        return u"Waiting for you"_s;
    if (group == u"today"_s)
        return u"Today"_s;
    if (group == u"earlier"_s)
        return u"Earlier"_s;
    return {};
}

QQuickItem *pictureOf(QQuickItem *row)
{
    return findItem(row, [](QQuickItem *i) {
        return i->isVisible() && qFuzzyCompare(i->width() + 1, 45) && qFuzzyCompare(i->height() + 1, 45)
            && i->property("radius").isValid();
    });
}

QQuickItem *glyphIn(QQuickItem *pic)
{
    return findItem(pic, [](QQuickItem *i) { return QByteArray(i->metaObject()->className()).startsWith("Glyph"); });
}
} // namespace

class TstNotificationsLook : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    QQuickWindow *m_win = nullptr;
    QObject *m_feed = nullptr;
    QQmlEngine *m_js = nullptr;

    QVariant js(const QString &expr)
    {
        if (!m_js) {
            m_js = new QQmlEngine;
            m_js->addImportPath(u"qrc:/taos/qml"_s);
        }
        QQmlComponent c(m_js);
        c.setData((u"import QtQml\nimport \"qrc:/taos/qml/Taos/Apps/Logic.js\" as L\nQtObject { property var r: "_s + expr + u" }"_s)
                      .toUtf8(),
                  QUrl(u"qrc:/test-logic.qml"_s));
        std::unique_ptr<QObject> o(c.create());
        if (!o) {
            qWarning().noquote() << c.errorString();
            return {};
        }
        return o->property("r");
    }

    QColor look(const QString &expr)
    {
        if (!m_js) {
            m_js = new QQmlEngine;
            m_js->addImportPath(u"qrc:/taos/qml"_s);
        }
        QQmlComponent c(m_js);
        c.setData((u"import QtQuick\nimport Taos.Apps 1.0\nQtObject { property color c: "_s + expr + u" }"_s).toUtf8(),
                  QUrl(u"qrc:/test-look.qml"_s));
        std::unique_ptr<QObject> o(c.create());
        if (!o) {
            qWarning().noquote() << c.errorString();
            return {};
        }
        return o->property("c").value<QColor>();
    }

    void openApp(const QString &app)
    {
        m_fake->reseed();
        m_win = m_host->load(u"qrc:/my.taos.%1/Main.qml"_s.arg(app));
        QVERIFY(m_win);
        m_feed = m_win->findChild<QObject *>(u"feed"_s);
    }

    void openLoaded()
    {
        openApp(u"notifications"_s);
        QVERIFY(m_feed);
        QVERIFY2(waitFor([&] { return rows(m_feed) == 6 && m_feed->property("live").toBool(); }),
                 qPrintable(u"rows=%1 live=%2"_s.arg(m_feed ? rows(m_feed) : -1).arg(m_feed ? m_feed->property("live").toString() : u"?"_s)));
        QTest::qWait(50);
    }

    QList<QQuickItem *> rowItems()
    {
        QQuickItem *stack = byObjectName(m_win, u"notificationStack"_s);
        QList<QQuickItem *> out;
        if (!stack)
            return out;
        for (QQuickItem *c : stack->childItems())
            if (c->property("group").isValid() && c->property("heading").isValid())
                out << c;
        std::sort(out.begin(), out.end(), [](QQuickItem *a, QQuickItem *b) {
            return a->property("index").toInt() < b->property("index").toInt();
        });
        return out;
    }

    QQuickItem *rowAtIndex(int index)
    {
        for (QQuickItem *row : rowItems())
            if (row->property("index").toInt() == index)
                return row;
        return nullptr;
    }

    QQuickItem *rowTitled(const QString &title)
    {
        return findItem(m_win->contentItem(), [&](QQuickItem *i) {
            return i->objectName() == u"rowHeader"_s && accName(i).startsWith(title + u". "_s);
        });
    }

    QQuickItem *rowOfHeader(QQuickItem *header)
    {
        for (QQuickItem *i = header; i; i = i->parentItem())
            if (i->property("group").isValid() && i->property("heading").isValid())
                return i;
        return nullptr;
    }

    void addNote(const QJsonObject &fields)
    {
        const int before = rows(m_feed);
        m_fake->config({{u"add_notification"_s, fields}});
        QVERIFY(waitFor([&] { return rows(m_feed) == before + 1; }));
    }

    QQuickItem *shown(const QString &name)
    {
        return findItem(m_win->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); });
    }
    void mouse(QQuickItem *i)
    {
        QVERIFY(i);
        QTest::qWait(60);
        QTest::mouseClick(m_win, Qt::LeftButton, {}, i->mapToScene(QPointF(i->width() / 2, i->height() / 2)).toPoint());
        QTest::qWait(60);
    }
    bool menuIsOpen(bool open)
    {
        QObject *menu = m_win->findChild<QObject *>(u"filterMenu"_s);
        return menu && waitFor([&] { return menu->property(open ? "opened" : "visible").toBool() == open; });
    }
    void openMenu()
    {
        QVERIFY(menuIsOpen(false));
        mouse(shown(u"filterButton"_s));
        QVERIFY(menuIsOpen(true));
    }
    // The lines of the open menu, top to bottom.
    QList<QQuickItem *> menuLines()
    {
        QList<QQuickItem *> out = findItems(m_win->contentItem(), [](QQuickItem *i) {
            return i->isVisible() && i->property("words").isValid();
        });
        std::sort(out.begin(), out.end(), [](QQuickItem *a, QQuickItem *b) { return a->mapToScene({}).y() < b->mapToScene({}).y(); });
        return out;
    }
    QStringList menuWords()
    {
        QStringList out;
        for (QQuickItem *i : menuLines())
            out << i->property("words").toString();
        return out;
    }
    QQuickItem *line(const QString &words)
    {
        for (QQuickItem *i : menuLines())
            if (i->property("words").toString() == words)
                return i;
        return nullptr;
    }
    bool checked(const QString &words) { return line(words) && line(words)->property("ticked").toBool(); }
    void choose(const QString &words)
    {
        openMenu();
        QVERIFY2(line(words), qPrintable(words));
        mouse(line(words));
        QVERIFY(menuIsOpen(false));
    }

    QTemporaryDir m_apps;

private Q_SLOTS:
    void initTestCase()
    {
        g_prev = qInstallMessageHandler(noteMessage);
        m_fake = new FakeHost;
        QVERIFY2(m_fake->ok(), "fake controller did not start");
        m_fake->reseed();
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.test"_s);
        QVERIFY(m_host->waitSignedIn());
        // Stand-ins for the apps a notification can open: a press starts the real program.
        QVERIFY(m_apps.isValid());
        for (const char *a : {"agents", "cluster", "decisions", "projects", "settings", "store"}) {
            QFile f(m_apps.filePath(u"taos-"_s + QLatin1String(a)));
            QVERIFY(f.open(QIODevice::WriteOnly));
            f.write("#!/bin/sh\n");
            f.close();
            QVERIFY(f.setPermissions(QFile::ReadOwner | QFile::WriteOwner | QFile::ExeOwner));
        }
        qputenv("PATH", QFile::encodeName(m_apps.path()) + ':' + qgetenv("PATH"));
    }
    void cleanupTestCase()
    {
        delete m_js;
        m_host->unload();
        delete m_host;
        delete m_fake;
        qInstallMessageHandler(g_prev);
    }
    void cleanup()
    {
        m_host->unload();
        m_win = nullptr;
        m_feed = nullptr;
    }
    void init() { g_warnings.clear(); }

    void the_groups_have_their_headings()
    {
        openLoaded();
        QCOMPARE(m_win->width(), 1000);
        QCOMPARE(m_win->height(), 800);
        QCOMPARE(m_win->minimumWidth(), 360);
        QCOMPARE(m_win->minimumHeight(), 460);
        QQuickItem *stack = byObjectName(m_win, u"notificationStack"_s);
        QVERIFY(stack);
        QVERIFY2(waitFor([&] { return qAbs(stack->width() - 680) < 1; }), qPrintable(QString::number(stack->width())));
        const qreal centre = stack->mapToScene(QPointF(stack->width() / 2, 0)).x();
        QVERIFY2(qAbs(centre - 500) < 2, qPrintable(QString::number(centre)));
        QCOMPARE(stack->property("spacing").toReal(), 8);

        m_win->resize(400, 700);
        QVERIFY(waitFor([&] { return qAbs(stack->width() - (400 - 24)) < 1; }));
        QVERIFY2(qAbs(stack->x() - 12) < 1, qPrintable(QString::number(stack->x())));
        m_win->resize(1000, 800);
        QVERIFY(waitFor([&] { return qAbs(stack->width() - 680) < 1; }));

        const qint64 now = QDateTime::currentMSecsSinceEpoch();
        QVERIFY(waitFor([&] { return visibleText(m_win->contentItem(), u"Waiting for you"_s).size() == 1; }));
        const auto list = rowItems();
        QCOMPARE(list.size(), 6);
        QString last;
        QStringList seen;
        for (QQuickItem *row : list) {
            const int index = row->property("index").toInt();
            const bool pinned = row->property("pinned").toBool();
            const double ts = roleAt(m_feed, index, "timestamp").toDouble();
            const QString group = expectGroup(pinned, ts, now);
            const QString heading = row->property("heading").toString();
            seen << u"%1 id=%2 pinned=%3 group=%4 heading=%5"_s.arg(index)
                        .arg(roleAt(m_feed, index, "id").toInt())
                        .arg(pinned)
                        .arg(group, heading);
            if (group != last)
                QCOMPARE(heading, group);
            else
                QCOMPARE(heading, QString());
            QQuickItem *label = byObjectName(row, u"groupHeading"_s);
            QVERIFY(label);
            if (heading.isEmpty()) {
                QVERIFY(!label->isVisible());
            } else {
                QVERIFY(label->isVisible());
                QCOMPARE(label->property("text").toString(), headingWords(heading));
                QCOMPARE(label->property("font").value<QFont>().pixelSize(), 15);
                QCOMPARE(label->property("font").value<QFont>().weight(), QFont::DemiBold);
                QCOMPARE(label->property("leftPadding").toReal(), 4);
                QCOMPARE(QQmlProperty(label, u"Accessible.role"_s, qmlContext(label)).read().toInt(), int(QAccessible::Heading));
            }
            last = group;
        }
        QVERIFY2(roleAt(m_feed, 0, "id").toInt() == 1 && rowAtIndex(0)->property("heading").toString() == u"waiting"_s, qPrintable(seen.join(u"\n"_s)));
        QVERIFY(roleAt(m_feed, 1, "id").toInt() == 2);
        QCOMPARE(rowAtIndex(1)->property("heading").toString(), QString());
        QCOMPARE(visibleText(m_win->contentItem(), u"Waiting for you"_s).size(), 1);
        // two groups at least (waiting, and today or earlier); never one heading per row
        int shown = 0;
        for (QQuickItem *row : list)
            if (!row->property("heading").toString().isEmpty())
                ++shown;
        QVERIFY(shown >= 2);
        QVERIFY(shown < 6);
        if (list.size() >= 2) {
            // A resize moves the rows, and that move is animated. The gap is the column's 8 px.
            qreal gap = 0;
            QVERIFY(waitFor([&] {
                gap = list.at(1)->y() - list.at(0)->y() - list.at(0)->height();
                return qAbs(gap - 8) < 0.05;
            }));
            QVERIFY2(qAbs(gap - 8) < 0.05, qPrintable(QString::number(gap, 'f', 4)));
        }
    }

    void a_new_row_moves_the_heading()
    {
        openLoaded();
        QVERIFY(waitFor([&] { return visibleText(m_win->contentItem(), u"Waiting for you"_s).size() == 1; }));
        addNote({{u"title"_s, u"Just in"_s}, {u"message"_s, u"A new one"_s}, {u"source"_s, u"worker.join"_s}});
        QQuickItem *header = nullptr;
        QQuickItem *row = nullptr;
        QVERIFY(waitFor([&] {
            header = rowTitled(u"Just in"_s);
            row = header ? rowOfHeader(header) : nullptr;
            return row && row->property("group").toString() == u"today"_s && row->property("heading").toString() == u"today"_s;
        }));
        QCOMPARE(row->property("heading").toString(), u"today"_s);
        QCOMPARE(visibleText(m_win->contentItem(), u"Today"_s).size(), 1);
        QQuickItem *label = byObjectName(row, u"groupHeading"_s);
        QVERIFY(label && label->isVisible());
        QVERIFY(label->mapToItem(row, 0, 0).y() < header->mapToItem(row, 0, 0).y());
    }

    void the_first_row_of_a_group_goes()
    {
        openLoaded();
        QVERIFY(waitFor([&] { return rowItems().size() == 6; }));
        addNote({{u"id"_s, 801}, {u"title"_s, u"Older today"_s}, {u"source"_s, u"notes"_s}});
        addNote({{u"id"_s, 802}, {u"title"_s, u"Newer today"_s}, {u"source"_s, u"notes"_s}});
        QQuickItem *first = nullptr;
        QVERIFY(waitFor([&] { return (first = rowOfHeader(rowTitled(u"Newer today"_s))) != nullptr && first->property("heading").toString() == u"today"_s; }));
        QMetaObject::invokeMethod(m_feed, "dismiss", Q_ARG(qint64, 802));
        QVERIFY(waitFor([&] { return rowTitled(u"Newer today"_s) == nullptr; }));
        QQuickItem *next = nullptr;
        QVERIFY(waitFor([&] {
            next = rowOfHeader(rowTitled(u"Older today"_s));
            return next && next->property("heading").toString() == u"today"_s;
        }));
        QCOMPARE(visibleText(m_win->contentItem(), u"Today"_s).size(), 1);
        QQuickItem *label = byObjectName(next, u"groupHeading"_s);
        QVERIFY(label && label->isVisible());
        QCOMPARE(label->property("text").toString(), u"Today"_s);
    }

    void headings_with_a_filter_on()
    {
        openLoaded();
        QVERIFY(waitFor([&] { return visibleText(m_win->contentItem(), u"Waiting for you"_s).size() == 1; }));
        m_feed->setProperty("levelFilter", u"error"_s);
        QTRY_COMPARE(rows(m_feed), 1);
        QVERIFY(waitFor([&] { return rowItems().size() == 1 && !rowItems().first()->property("heading").toString().isEmpty(); }));
        const auto one = rowItems().first();
        const QString group = expectGroup(false, roleAt(m_feed, one->property("index").toInt(), "timestamp").toDouble(), QDateTime::currentMSecsSinceEpoch());
        QCOMPARE(one->property("heading").toString(), group);
        QCOMPARE(one->property("group").toString(), group);
        QCOMPARE(visibleText(m_win->contentItem(), headingWords(group)).size(), 1);
        QCOMPARE(visibleText(m_win->contentItem(), u"Waiting for you"_s).size(), 0);
        QVERIFY(group == u"today"_s || group == u"earlier"_s);

        m_feed->setProperty("levelFilter", u""_s);
        m_feed->setProperty("unreadOnly", true);
        QTRY_COMPARE(rows(m_feed), 4);
        QVERIFY(waitFor([&] { return visibleText(m_win->contentItem(), u"Waiting for you"_s).size() == 1; }));
        const auto unread = rowItems();
        QCOMPARE(unread.size(), 4);
        QString last;
        for (QQuickItem *row : unread) {
            const QString g = expectGroup(row->property("pinned").toBool(), roleAt(m_feed, row->property("index").toInt(), "timestamp").toDouble(),
                                           QDateTime::currentMSecsSinceEpoch());
            QCOMPARE(row->property("group").toString(), g);
            QCOMPARE(row->property("heading").toString(), g == last ? QString() : g);
            last = g;
        }
    }

    void the_groups_at_midnight()
    {
        const qint64 now = QDateTime(QDate(2026, 12, 24), QTime(0, 5), Qt::LocalTime).toMSecsSinceEpoch();
        const qint64 late = QDateTime(QDate(2026, 12, 23), QTime(23, 50), Qt::LocalTime).toMSecsSinceEpoch();
        const qint64 same = QDateTime(QDate(2026, 12, 24), QTime(0, 2), Qt::LocalTime).toMSecsSinceEpoch();
        const qint64 older = QDateTime(QDate(2026, 12, 3), QTime(15, 0), Qt::LocalTime).toMSecsSinceEpoch();
        QCOMPARE(js(u"L.notificationGroup(false, %1, %2)"_s.arg(late).arg(now)).toString(), u"earlier"_s);
        QCOMPARE(js(u"L.notificationGroup(true, %1, %2)"_s.arg(late).arg(now)).toString(), u"waiting"_s);
        QCOMPARE(js(u"L.notificationGroup(false, %1, %2)"_s.arg(same).arg(now)).toString(), u"today"_s);
        QCOMPARE(js(u"L.notificationGroup(false, %1, %2)"_s.arg(now).arg(now)).toString(), u"today"_s);
        const QVariantMap yest = js(u"L.clockTime(%1, %2)"_s.arg(late).arg(now)).toMap();
        QCOMPARE(yest.value(u"form"_s).toString(), u"yesterday"_s);
        QCOMPARE(yest.value(u"text"_s).toString(), u"Yesterday"_s);
        const QVariantMap clock = js(u"L.clockTime(%1, %2)"_s.arg(same).arg(now)).toMap();
        QCOMPARE(clock.value(u"form"_s).toString(), u"clock"_s);
        const QVariantMap fresh = js(u"L.clockTime(%1, %2)"_s.arg(now - 10000).arg(now)).toMap();
        QCOMPARE(fresh.value(u"form"_s).toString(), u"now"_s);
        QCOMPARE(fresh.value(u"text"_s).toString(), u"now"_s);
        const QVariantMap date = js(u"L.clockTime(%1, %2)"_s.arg(older).arg(now)).toMap();
        QCOMPARE(date.value(u"form"_s).toString(), u"date"_s);
        QCOMPARE(date.value(u"text"_s).toString(), u"3 Dec"_s);
        // a minute is the line: 59 s is "now", 60 s on the same day is the clock
        QCOMPARE(js(u"L.clockTime(%1, %2).form"_s.arg(now - 59000).arg(now)).toString(), u"now"_s);
        QCOMPARE(js(u"L.clockTime(%1, %2).form"_s.arg(now - 60000).arg(now)).toString(), u"clock"_s);
    }

    void agent_rows_are_round_and_others_square()
    {
        QCOMPARE(js(u"L.notificationAgent({data:{from_agent:'@Ada'}})"_s).toString(), u"Ada"_s);
        QCOMPARE(js(u"L.notificationAgent({data:{from_agent:'', identity_claim:'bea'}})"_s).toString(), u"bea"_s);
        QCOMPARE(js(u"L.notificationAgent({data:{canonical_id:'cee'}})"_s).toString(), u"cee"_s);
        QCOMPARE(js(u"L.notificationAgent({data:{agent:'dee'}})"_s).toString(), u"dee"_s);
        QCOMPARE(js(u"L.notificationAgent({data:{from_agent:12, agent:'eff'}})"_s).toString(), u"eff"_s);
        QCOMPARE(js(u"L.notificationAgent({})"_s).toString(), QString());
        QCOMPARE(js(u"L.notificationAgent(null)"_s).toString(), QString());
        QCOMPARE(js(u"L.notificationAgent({data:null})"_s).toString(), QString());

        openLoaded();
        QVERIFY(waitFor([&] { return rowItems().size() == 6; }));
        for (QQuickItem *row : rowItems()) {
            const int index = row->property("index").toInt();
            const int id = roleAt(m_feed, index, "id").toInt();
            QQuickItem *pic = pictureOf(row);
            QVERIFY2(pic, qPrintable(u"no picture on row %1"_s.arg(id)));
            QCOMPARE(pic->width(), 44);
            QCOMPARE(pic->height(), 44);
            const bool agent = id == 1 || id == 2 || id == 3;
            if (agent) {
                QVERIFY(pic->property("filled").toBool());
                QCOMPARE(pic->property("radius").toReal(), 22);
                QCOMPARE(pic->property("glyph").toString(), u"bot"_s);
                QQuickItem *g = glyphIn(pic);
                QVERIFY(g);
                QCOMPARE(g->property("name").toString(), u"bot"_s);
            } else {
                QVERIFY(!pic->property("filled").isValid());
                QCOMPARE(pic->property("radius").toReal(), 12);
            }
        }
    }

    void the_picture_for_every_source_in_the_list()
    {
        const QList<QStringList> cases = {
            {u"err"_s, u"system.update"_s, u"error"_s, u"alert"_s, u"red"_s},
            {u"warn"_s, u"disk_quota"_s, u"warning"_s, u"alert"_s, u"orange"_s},
            {u"upd"_s, u"system.update"_s, u"info"_s, u"refresh"_s, u"purple"_s},
            {u"got"_s, u"app.installed"_s, u"success"_s, u"download"_s, u"blue"_s},
            {u"miss"_s, u"app.failed"_s, u"info"_s, u"download"_s, u"blue"_s},
            {u"join"_s, u"worker.join"_s, u"info"_s, u"server"_s, u"teal"_s},
            {u"up"_s, u"backend.up"_s, u"info"_s, u"server"_s, u"teal"_s},
            {u"disk"_s, u"disk_quota"_s, u"info"_s, u"hard-drive"_s, u"orange"_s},
            {u"ok"_s, u"notes.saved"_s, u"success"_s, u"check"_s, u"green"_s},
            {u"bell"_s, u"misc.thing"_s, u"info"_s, u"bell"_s, u"grey"_s},
            {u"blank"_s, u""_s, u""_s, u"bell"_s, u"grey"_s},
        };
        for (const QStringList &c : cases) {
            const QVariantMap tile = js(u"L.notificationTile(%1, %2)"_s.arg(c.at(1).isEmpty() ? u"''"_s : u"'%1'"_s.arg(c.at(1)),
                                                                              c.at(2).isEmpty() ? u"''"_s : u"'%1'"_s.arg(c.at(2))))
                                          .toMap();
            QCOMPARE(tile.value(u"glyph"_s).toString(), c.at(3));
            QCOMPARE(tile.value(u"hue"_s).toString(), c.at(4));
        }
        QVERIFY(js(u"L.notificationTile().hue"_s).toString() == u"grey"_s);
        QVERIFY(!js(u"L.notificationTile('', '').glyph"_s).toString().isEmpty());

        openLoaded();
        for (const QStringList &c : cases) {
            addNote({{u"title"_s, u"Tile %1"_s.arg(c.at(0))},
                     {u"source"_s, c.at(1)},
                     {u"level"_s, c.at(2).isEmpty() ? u"info"_s : c.at(2)},
                     {u"message"_s, u"body"_s}});
            QQuickItem *header = nullptr;
            QVERIFY(waitFor([&] { return (header = rowTitled(u"Tile %1"_s.arg(c.at(0)))) != nullptr; }));
            QQuickItem *row = rowOfHeader(header);
            QVERIFY(row);
            QQuickItem *pic = pictureOf(row);
            QVERIFY2(pic, qPrintable(c.at(0)));
            QCOMPARE(pic->property("radius").toReal(), 12);
            QCOMPARE(pic->property("color").value<QColor>(), look(u"Look.fillHue(\"%1\")"_s.arg(c.at(4))));
            QQuickItem *g = glyphIn(pic);
            QVERIFY(g);
            QCOMPARE(g->property("name").toString(), c.at(3));
            QCOMPARE(g->property("size").toReal(), 22);
            QCOMPARE(g->property("color").value<QColor>(), look(u"Look.avatarInk"_s));
        }
    }

    void read_and_unread_differ_by_the_dot()
    {
        openLoaded();
        QVERIFY(waitFor([&] { return rowItems().size() == 6; }));
        const QColor card = look(u"Look.card"_s);
        const QColor accent = look(u"Look.accent"_s);
        bool sawRead = false, sawUnread = false;
        for (QQuickItem *row : rowItems()) {
            const bool unread = row->property("unread").toBool();
            QQuickItem *face = findItem(row, [](QQuickItem *i) {
                return i->isVisible() && qFuzzyCompare(i->property("radius").toReal() + 1, 23) && i->width() > 100;
            });
            QVERIFY(face);
            QCOMPARE(face->property("color").value<QColor>(), card);
            const auto dots = findItems(row, [](QQuickItem *i) {
                return i->isVisible() && qFuzzyCompare(i->width() + 1, 9) && qFuzzyCompare(i->height() + 1, 9);
            });
            if (unread) {
                sawUnread = true;
                QCOMPARE(dots.size(), 1);
                QCOMPARE(dots.first()->property("color").value<QColor>(), accent);
                QCOMPARE(dots.first()->property("radius").toReal(), 4);
            } else {
                sawRead = true;
                QCOMPARE(dots.size(), 0);
            }
            QQuickItem *title = findItem(row, [&](QQuickItem *i) {
                return i->property("text").toString() == roleAt(m_feed, row->property("index").toInt(), "title").toString()
                    && i->property("font").value<QFont>().pixelSize() == 15;
            });
            QVERIFY(title);
            QCOMPARE(title->property("font").value<QFont>().weight(), QFont::DemiBold);
            QQuickItem *time = findItem(row, [](QQuickItem *i) { return i->property("tabular").toBool() && i->isVisible(); });
            QVERIFY(time);
            QCOMPARE(time->property("font").value<QFont>().pixelSize(), 12);
            QCOMPARE(time->property("font").value<QFont>().weight(), QFont::Medium);
            QCOMPARE(time->property("color").value<QColor>(), look(u"Look.textTertiary"_s));
            const double ts = roleAt(m_feed, row->property("index").toInt(), "timestamp").toDouble();
            const QVariantMap when = js(u"L.clockTime(%1, Date.now())"_s.arg(ts, 0, 'f', 3)).toMap();
            QString want;
            if (when.value(u"form"_s).toString() == u"clock"_s) {
                const qint64 ms = ts < 1e12 ? qint64(ts * 1000.0) : qint64(ts);
                want = QDateTime::fromMSecsSinceEpoch(ms).toString(u"HH:mm"_s);
            } else if (when.value(u"form"_s).toString() == u"now"_s) {
                want = u"now"_s;
            } else if (when.value(u"form"_s).toString() == u"yesterday"_s) {
                want = u"Yesterday"_s;
            } else {
                want = when.value(u"text"_s).toString();
            }
            QCOMPARE(time->property("text").toString(), want);
        }
        QVERIFY(sawRead);
        QVERIFY(sawUnread);
        QQuickItem *header = rowTitled(u"Access request"_s);
        QVERIFY(header);
        const QString name = accName(header);
        QVERIFY2(name.contains(u"just now"_s) || name.contains(u"m ago"_s), qPrintable(name));
        QVERIFY(name.contains(u", auth_requests"_s));
        QVERIFY(name.contains(u", unread"_s));
    }

    void the_x_does_not_move_the_text()
    {
        openLoaded();
        QQuickItem *header = nullptr;
        QVERIFY(waitFor([&] { return (header = rowTitled(u"App installed"_s)) != nullptr; }));
        QQuickItem *row = rowOfHeader(header);
        QVERIFY(row);
        QQuickItem *title = findItem(row, [](QQuickItem *i) { return i->property("text").toString() == u"App installed"_s; });
        QQuickItem *btn = findItem(row, [](QQuickItem *i) { return i->property("accessibleName").toString().startsWith(u"Dismiss: "_s); });
        QVERIFY(title);
        QVERIFY(btn);
        QVERIFY(QByteArray(btn->metaObject()->className()).startsWith("RoundButton"));
        QCOMPARE(btn->property("glyph").toString(), u"x"_s);
        QCOMPARE(btn->property("accessibleName").toString(), u"Dismiss: App installed"_s);
        QVERIFY(btn->isVisible());
        QTest::mouseMove(m_win, QPoint(8, 8));
        QTest::qWait(40);
        QCOMPARE(btn->opacity(), 0);
        // The seeded consent rows push this one below the window. Scroll it into view
        // before the pointer moves, or the move lands outside the window and does nothing.
        QQuickItem *list = byObjectName(m_win, u"notificationList"_s);
        QQuickItem *stack = byObjectName(m_win, u"notificationStack"_s);
        QVERIFY(list && stack);
        list->setProperty("contentY", qMax(0.0, stack->y() + row->y() - 24));
        // The rows above finish laying out and slide this one. The slide slows down towards
        // its end, so two equal looks are not enough: it has stopped when it has stayed on
        // the same spot for longer than the whole slide takes (Look.base).
        QPointF parked;
        QElapsedTimer still;
        still.start();
        QVERIFY(waitFor([&] {
            const QPointF now = title->mapToScene(QPointF(0, 0));
            if (now != parked) {
                parked = now;
                still.restart();
            }
            return still.elapsed() > 500 && now.y() > 40 && now.y() < m_win->height() - 40;
        }));
        const QPointF before = title->mapToScene(QPointF(0, 0));
        const QPoint at = title->mapToScene(QPointF(qMin(8.0, title->width() / 2), title->height() / 2)).toPoint();
        QTest::mouseMove(m_win, at);
        QTest::qWait(40);
        QCOMPARE(btn->opacity(), 1);
        QCOMPARE(title->mapToScene(QPointF(0, 0)), before);
        QTest::mouseMove(m_win, QPoint(8, 8));
        QTest::qWait(40);
        QCOMPARE(btn->opacity(), 0);
        QCOMPARE(title->mapToScene(QPointF(0, 0)), before);
        header->forceActiveFocus(Qt::TabFocusReason);
        QVERIFY(waitFor([&] { return header->hasActiveFocus(); }));
        QCOMPARE(btn->opacity(), 1);
        QCOMPARE(title->mapToScene(QPointF(0, 0)), before);
    }

    void no_source_name_is_shown()
    {
        openLoaded();
        const QStringList sources = m_feed->property("sources").toStringList();
        QVERIFY(sources.contains(u"auth_requests"_s));
        QVERIFY(sources.contains(u"system.update"_s));
        for (const QString &s : sources) {
            const auto hits = visibleText(m_win->contentItem(), s);
            QVERIFY2(hits.isEmpty(), qPrintable(s));
        }
        QVERIFY(!containsText(m_win->contentItem(), u"auth_requests"_s));
        QVERIFY(!containsText(m_win->contentItem(), u"system.update"_s));
    }

    void the_error_says_what_to_do()
    {
        m_fake->reseed();
        m_fake->config({{u"fail"_s, QJsonObject{{u"path"_s, u"/api/notifications"_s}, {u"status"_s, 500},
                                                {u"message"_s, u"database is locked"_s}, {u"times"_s, 50}}}});
        m_win = m_host->load(u"qrc:/my.taos.notifications/Main.qml"_s);
        QVERIFY(m_win);
        QQuickItem *err = nullptr;
        QVERIFY(waitFor([&] { return (err = byObjectName(m_win, u"errorState"_s)) != nullptr && err->isVisible(); }));
        QVERIFY(containsText(m_win->contentItem(), u"Can't load notifications"_s));
        QVERIFY(containsText(m_win->contentItem(), u"Check that your home server is on and connected, then try again."_s));
        QVERIFY(!containsText(m_win->contentItem(), u"database is locked"_s));
        QQuickItem *again = buttonWithText(m_win->contentItem(), u"Try again"_s);
        QVERIFY(again && again->isVisible());
        QQuickItem *empty = byObjectName(m_win, u"emptyState"_s);
        QVERIFY(empty);
        QVERIFY(!empty->isVisible());
        QCOMPARE(empty->property("text").toString(), u"No new notifications"_s);
        QCOMPARE(empty->property("font").value<QFont>().pixelSize(), 14);
        QCOMPARE(empty->property("color").value<QColor>(), look(u"Look.textSecondary"_s));
        QVERIFY(findItems(empty, [](QQuickItem *i) { return QByteArray(i->metaObject()->className()).startsWith("Glyph"); }).isEmpty());
        m_fake->config({{u"fail"_s, QJsonValue()}});
    }

    void a_long_title_and_message_at_390()
    {
        openLoaded();
        const QString title = u"A very long notification title that must stay inside the row when the window is only 390 wide"_s;
        const QString message = u"This message is long enough to wrap onto two lines and must stay inside the card even when the picture and the dismiss button take their share of a narrow window."_s;
        addNote({{u"title"_s, title}, {u"message"_s, message}, {u"source"_s, u"misc.long"_s}});
        m_win->resize(390, 844);
        QVERIFY(QTest::qWaitForWindowExposed(m_win));
        QTest::qWait(80);
        QQuickItem *stack = byObjectName(m_win, u"notificationStack"_s);
        QVERIFY(stack);
        QVERIFY(waitFor([&] { return stack->width() > 0 && stack->width() <= 390 - 24 + 1; }));
        QQuickItem *header = nullptr;
        QVERIFY(waitFor([&] { return (header = rowTitled(title)) != nullptr; }));
        QQuickItem *row = rowOfHeader(header);
        QVERIFY(row);
        QQuickItem *titleItem = findItem(row, [&](QQuickItem *i) { return i->property("text").toString() == title; });
        QQuickItem *messageItem = findItem(row, [&](QQuickItem *i) { return i->property("text").toString() == message; });
        QVERIFY(titleItem);
        QVERIFY(messageItem);
        QCOMPARE(titleItem->property("maximumLineCount").toInt(), 1);
        QCOMPARE(messageItem->property("maximumLineCount").toInt(), 2);
        const auto spill = [&](QQuickItem *limit) {
            QStringList bad;
            std::function<void(QQuickItem *)> walk = [&](QQuickItem *i) {
                if (!i || !i->isVisible())
                    return;
                const QPointF p = i->mapToItem(limit, 0, 0);
                if (p.x() + i->width() > limit->width() + 1)
                    bad << u"%1 x=%2 w=%3 limit=%4"_s.arg(QString::fromLatin1(i->metaObject()->className())).arg(p.x()).arg(i->width()).arg(limit->width());
                for (QQuickItem *c : i->childItems())
                    walk(c);
            };
            walk(limit);
            return bad;
        };
        const QStringList bad = spill(row);
        QVERIFY2(bad.isEmpty(), qPrintable(bad.join(u"\n"_s)));
        QVERIFY(titleItem->width() <= row->width());
        QVERIFY(messageItem->width() <= row->width());

        const auto restore = qScopeGuard([] { qunsetenv("TAOS_PHONE_CHROME"); });
        qputenv("TAOS_PHONE_CHROME", "1");
        openLoaded();
        addNote({{u"title"_s, title}, {u"message"_s, message}, {u"source"_s, u"misc.long"_s}});
        m_win->resize(390, 844);
        QTest::qWait(80);
        QVERIFY(waitFor([&] { return (header = rowTitled(title)) != nullptr; }));
        row = rowOfHeader(header);
        titleItem = findItem(row, [&](QQuickItem *i) { return i->property("text").toString() == title; });
        QVERIFY(titleItem);
        QCOMPARE(titleItem->property("maximumLineCount").toInt(), 2);
        QQuickItem *btn = findItem(row, [](QQuickItem *i) { return i->property("accessibleName").toString().startsWith(u"Dismiss: "_s); });
        QVERIFY(btn);
        QCOMPARE(btn->opacity(), 1);
        const QStringList badPhone = spill(row);
        QVERIFY2(badPhone.isEmpty(), qPrintable(badPhone.join(u"\n"_s)));
    }

    void after_the_time_they_are_gone_on_the_controller()
    {
        openLoaded();
        m_feed->setProperty("clearDelayMs", 200);
        QSignalSpy finished(m_feed, SIGNAL(clearFinished()));
        QMetaObject::invokeMethod(m_feed, "clearAll");
        QVERIFY(waitFor([&] { return m_feed->property("clearPending").toInt() == 3; }));
        QVERIFY(waitFor([&] { return rows(m_feed) == 3; }));
        QTest::qWait(300);                    // past the delay
        QVERIFY(waitFor([&] { return finished.size() == 1; }));   // all archives answered
        QMetaObject::invokeMethod(m_feed, "refresh");
        QVERIFY(waitFor([&] { return rowWithId(m_feed, 4).isEmpty(); }));
        QVERIFY(waitFor([&] { return rowWithId(m_feed, 5).isEmpty(); }));
        QVERIFY(waitFor([&] { return rowWithId(m_feed, 6).isEmpty(); }));
        QCOMPARE(rows(m_feed), 3);   // 4, 5, 6 are gone from the controller's list
    }

    void flush_sends_at_once_and_says_when_it_is_done()
    {
        openLoaded();
        m_feed->setProperty("clearDelayMs", 60000);
        QMetaObject::invokeMethod(m_feed, "clearAll");
        QVERIFY(waitFor([&] { return m_feed->property("clearPending").toInt() == 3; }));
        QSignalSpy finished(m_feed, SIGNAL(clearFinished()));
        QMetaObject::invokeMethod(m_feed, "flushClear");
        QVERIFY(waitFor([&] { return finished.size() == 1; }));
        QMetaObject::invokeMethod(m_feed, "refresh");
        QVERIFY(waitFor([&] { return rowWithId(m_feed, 4).isEmpty(); }));
        QVERIFY(waitFor([&] { return rowWithId(m_feed, 5).isEmpty(); }));
        QVERIFY(waitFor([&] { return rowWithId(m_feed, 6).isEmpty(); }));
        QCOMPARE(rows(m_feed), 3);
        QSignalSpy again(m_feed, SIGNAL(clearFinished()));
        QMetaObject::invokeMethod(m_feed, "flushClear");
        QCOMPARE(again.size(), 1);   // nothing pending: emitted at once
    }

    void closing_the_window_sends_it()
    {
        openLoaded();
        m_feed->setProperty("clearDelayMs", 60000);
        QMetaObject::invokeMethod(m_feed, "clearAll");
        QVERIFY(waitFor([&] { return m_feed->property("clearPending").toInt() == 3; }));
        QSignalSpy finished(m_feed, SIGNAL(clearFinished()));
        m_win->close();
        QVERIFY(!m_win->isVisible());
        QCOMPARE(m_feed->property("clearPending").toInt(), 0);
        QVERIFY(waitFor([&] { return finished.size() == 1; }));
        QMetaObject::invokeMethod(m_feed, "refresh");
        QVERIFY(waitFor([&] { return rowWithId(m_feed, 4).isEmpty(); }));
        QCOMPARE(rows(m_feed), 3);   // sent on the controller, not lost
    }

    void a_refresh_inside_the_time_does_not_bring_them_back()
    {
        openLoaded();
        m_feed->setProperty("clearDelayMs", 60000);
        QMetaObject::invokeMethod(m_feed, "clearAll");
        QVERIFY(waitFor([&] { return m_feed->property("clearPending").toInt() == 3; }));
        QVERIFY(waitFor([&] { return rows(m_feed) == 3; }));
        QMetaObject::invokeMethod(m_feed, "refresh");
        QVERIFY(waitFor([&] { return rows(m_feed) == 3; }));   // the unsettled hide survives the refetch
        QVERIFY(m_fake->callsTo(u"/api/notifications/4/archive"_s).isEmpty());
        QMetaObject::invokeMethod(m_feed, "flushClear");
        QVERIFY(waitFor([&] { return m_feed->property("clearPending").toInt() == 0; }));
    }

    void clearing_keeps_what_waits()
    {
        openLoaded();
        m_feed->setProperty("clearDelayMs", 60000);
        m_fake->config({{u"add_notification"_s, QJsonObject{{u"title"_s, u"Pair it"_s}, {u"source"_s, u"pair_requests"_s}}}});
        QVERIFY(waitFor([&] { return rows(m_feed) == 7; }));
        m_fake->config({{u"add_notification"_s, QJsonObject{{u"title"_s, u"Decide"_s}, {u"source"_s, u"decisions"_s}}}});
        QVERIFY(waitFor([&] { return rows(m_feed) == 8; }));
        QMetaObject::invokeMethod(m_feed, "clearAll");
        QVERIFY(waitFor([&] { return m_feed->property("clearPending").toInt() == 3; }));
        QVERIFY(waitFor([&] { return rows(m_feed) == 5; }));
    }

    void clearing_with_a_filter_leaves_the_others()
    {
        openLoaded();
        m_feed->setProperty("clearDelayMs", 60000);
        m_feed->setProperty("sourceFilter", u"app.installed"_s);
        QTRY_COMPARE(rows(m_feed), 1);
        QMetaObject::invokeMethod(m_feed, "clearAll");
        QVERIFY(waitFor([&] { return m_feed->property("clearPending").toInt() == 1; }));
        QVERIFY(waitFor([&] { return rows(m_feed) == 0; }));
        QMetaObject::invokeMethod(m_feed, "undoClear");
        QVERIFY(waitFor([&] { return rows(m_feed) == 1; }));
        m_feed->setProperty("sourceFilter", u""_s);
        QTRY_COMPARE(rows(m_feed), 6);
    }

    void two_clears_one_after_the_other()
    {
        openLoaded();
        m_feed->setProperty("clearDelayMs", 60000);
        QMetaObject::invokeMethod(m_feed, "clearAll");
        QVERIFY(waitFor([&] { return m_feed->property("clearPending").toInt() == 3; }));
        QVERIFY(waitFor([&] { return rows(m_feed) == 3; }));
        m_fake->config({{u"add_notification"_s, QJsonObject{{u"title"_s, u"Later one"_s}, {u"source"_s, u"misc.thing"_s}}}});
        QVERIFY(waitFor([&] { return rows(m_feed) == 4; }));   // the new row shows
        QMetaObject::invokeMethod(m_feed, "clearAll");
        QVERIFY(waitFor([&] { return m_feed->property("clearPending").toInt() == 4; }));  // the second clear adds its row and restarts the time
        QSignalSpy finished(m_feed, SIGNAL(clearFinished()));
        QMetaObject::invokeMethod(m_feed, "flushClear");
        QVERIFY(waitFor([&] { return finished.size() == 1; }));
        QMetaObject::invokeMethod(m_feed, "refresh");
        QVERIFY(waitFor([&] { return rowWithId(m_feed, 4).isEmpty(); }));
        QVERIFY(waitFor([&] { return rowWithId(m_feed, 6).isEmpty(); }));
        QVERIFY(waitFor([&] { return rowWithId(m_feed, 7).isEmpty(); }));
        QCOMPARE(rows(m_feed), 3);   // both clears archived, nothing twice
    }

    void a_failed_archive_comes_back_with_one_message()
    {
        openLoaded();
        m_feed->setProperty("clearDelayMs", 100);
        QMetaObject::invokeMethod(m_feed, "clearAll");
        QVERIFY(waitFor([&] { return m_feed->property("clearPending").toInt() == 3; }));
        m_fake->config({{u"fail"_s, QJsonObject{{u"path"_s, u"/api/notifications/5/archive"_s}, {u"status"_s, 500},
                                                 {u"message"_s, u"locked"_s}, {u"times"_s, 1}}}});
        QSignalSpy failed(m_feed, SIGNAL(actionFailed(QString)));
        QSignalSpy finished(m_feed, SIGNAL(clearFinished()));
        QMetaObject::invokeMethod(m_feed, "flushClear");
        QVERIFY(waitFor([&] { return finished.size() == 1; }));
        QCOMPARE(failed.size(), 1);
        QVERIFY(failed.first().first().toString().startsWith(u"Could not clear notifications"_s));
        QVERIFY(waitFor([&] { return rows(m_feed) == 4; }));   // 5 comes back
        QMetaObject::invokeMethod(m_feed, "refresh");
        QVERIFY(waitFor([&] { return rowWithId(m_feed, 4).isEmpty(); }));
        QVERIFY(waitFor([&] { return rowWithId(m_feed, 6).isEmpty(); }));
        QVERIFY(!rowWithId(m_feed, 5).isEmpty());
        QCOMPARE(rows(m_feed), 4);
    }

    void no_qml_warnings_on_the_page()
    {
        g_warnings.clear();
        openLoaded();
        QTest::qWait(200);
        QStringList bad;
        for (const QString &w : g_warnings) {
            if (w.contains(u"ReferenceError"_s) || w.contains(u"TypeError"_s) || w.contains(u"Cannot read property"_s)
                || w.contains(u"Binding loop"_s) || w.contains(u"notifications/Main.qml"_s) || w.contains(u"NotificationRow.qml"_s)
                || w.contains(u"[syntax]"_s))
                bad << w;
        }
        QVERIFY2(bad.isEmpty(), qPrintable(bad.join(u"\n"_s)));
    }

    void clearable_count_follows_rows_and_filters()
    {
        openLoaded();
        const auto count = [this] { return m_feed->property("clearableCount").toInt(); };
        QCOMPARE(count(), 3);
        QSignalSpy changed(m_feed, SIGNAL(clearableCountChanged()));
        m_fake->config({{u"add_notification"_s, QJsonObject{{u"title"_s, u"Later one"_s}, {u"source"_s, u"misc.thing"_s}}}});
        QVERIFY(waitFor([&] { return rows(m_feed) == 7; }));
        QVERIFY(changed.size() > 0);
        QCOMPARE(count(), 4);
        m_fake->config({{u"add_notification"_s, QJsonObject{{u"title"_s, u"Pair it"_s}, {u"source"_s, u"pair_requests"_s}}}});
        QVERIFY(waitFor([&] { return rows(m_feed) == 8; }));
        QCOMPARE(count(), 4);   // it waits for an answer, so a clear leaves it
        changed.clear();
        m_feed->setProperty("sourceFilter", u"app.installed"_s);
        QTRY_COMPARE(rows(m_feed), 1);
        QVERIFY(changed.size() > 0);
        QCOMPARE(count(), 1);
        changed.clear();
        m_feed->setProperty("sourceFilter", u""_s);
        QTRY_COMPARE(rows(m_feed), 8);
        QVERIFY(changed.size() > 0);
        QCOMPARE(count(), 4);
    }

    void a_row_the_server_kept_comes_back()
    {
        openLoaded();
        m_feed->setProperty("clearDelayMs", 60000);
        m_fake->config({{u"add_notification"_s, QJsonObject{{u"title"_s, u"Kept one"_s}, {u"source"_s, u"misc.thing"_s}}}});
        QVERIFY(waitFor([&] { return rows(m_feed) == 7; }));
        const int kept = 7;   // the stand-in has rows 1 to 6
        QCOMPARE(rowWithId(m_feed, kept).value(u"title"_s).toString(), u"Kept one"_s);
        // It starts to wait for an answer without the page knowing: the server then keeps it.
        m_fake->config({{u"mutate_notification"_s, QJsonObject{{u"id"_s, kept}, {u"pinned"_s, true}}}});
        QMetaObject::invokeMethod(m_feed, "clearAll");
        QCOMPARE(m_feed->property("clearPending").toInt(), 4);
        QVERIFY(waitFor([&] { return rows(m_feed) == 3; }));
        QSignalSpy finished(m_feed, SIGNAL(clearFinished()));
        QMetaObject::invokeMethod(m_feed, "flushClear");
        QVERIFY(waitFor([&] { return finished.size() == 1; }));
        QVERIFY(waitFor([&] { return rows(m_feed) == 4; }));
        QVERIFY(waitFor([&] { return rowWithId(m_feed, 4).isEmpty(); }));   // the list was read again without being asked
        QCOMPARE(rows(m_feed), 4);
        QCOMPARE(rowWithId(m_feed, kept).value(u"read"_s).toBool(), true);
    }

    void undo_brings_all_back_and_nothing_was_sent()
    {
        openLoaded();
        m_feed->setProperty("clearDelayMs", 1000);
        QMetaObject::invokeMethod(m_feed, "clearAll");
        QVERIFY(waitFor([&] { return m_feed->property("clearPending").toInt() == 3; }));
        QVERIFY(waitFor([&] { return rows(m_feed) == 3; }));
        QMetaObject::invokeMethod(m_feed, "undoClear");
        QVERIFY(waitFor([&] { return rows(m_feed) == 6; }));
        QMetaObject::invokeMethod(m_feed, "refresh");
        QVERIFY(waitFor([&] { return rows(m_feed) == 6; }));   // the stand-in still has every row
        QVERIFY(!rowWithId(m_feed, 4).isEmpty());
        QVERIFY(!rowWithId(m_feed, 5).isEmpty());
        QVERIFY(!rowWithId(m_feed, 6).isEmpty());
        QCOMPARE(m_fake->callsTo(u"/api/notifications/4/archive"_s).size(), 0);
        QCOMPARE(m_fake->callsTo(u"/api/notifications/5/archive"_s).size(), 0);
        QCOMPARE(m_fake->callsTo(u"/api/notifications/6/archive"_s).size(), 0);
    }

    void the_program_ends_after_closing_with_a_clear_pending()
    {
        openLoaded();
        m_feed->setProperty("clearDelayMs", 60000);
        QMetaObject::invokeMethod(m_feed, "clearAll");
        QCOMPARE(m_feed->property("clearPending").toInt(), 3);
        QSignalSpy quit(qmlEngine(m_win), SIGNAL(quit()));
        int sentAtQuit = -1;
        QObject scope;
        connect(qmlEngine(m_win), &QQmlEngine::quit, &scope, [&] {
            sentAtQuit = 0;
            for (int id : {4, 5, 6})
                sentAtQuit += m_fake->callsTo(u"/api/notifications/%1/archive"_s.arg(id)).size();
        });
        m_win->close();
        QVERIFY(!m_win->isVisible());
        QCOMPARE(quit.size(), 0);
        m_win->close();   // a second close must not end it before the answers are in
        QCOMPARE(quit.size(), 0);
        QVERIFY(waitFor([&] { return quit.size() == 1; }, 2500));   // before the 3 second limit
        QCOMPARE(sentAtQuit, 3);
    }

    // ---------------------------------------------------------------- the head of the page

    void the_head_stands_on_the_page()
    {
        openLoaded();
        QQuickItem *head = shown(u"filterColumn"_s);
        QVERIFY(head);
        QVERIFY2(qAbs(head->width() - 680) < 1, qPrintable(QString::number(head->width())));
        QQuickItem *title = shown(u"pageTitle"_s);
        QVERIFY(title);
        QCOMPARE(title->property("text").toString(), u"Notifications"_s);
        QCOMPARE(title->property("font").value<QFont>().pixelSize(), 26);
        QCOMPARE(title->property("font").value<QFont>().weight(), QFont::Bold);
        QCOMPARE(QQmlProperty(title, u"Accessible.role"_s, qmlContext(title)).read().toInt(), int(QAccessible::Heading));
        QQuickItem *clear = shown(u"clearAll"_s);
        QQuickItem *filter = shown(u"filterButton"_s);
        QVERIFY(clear && filter);
        QVERIFY(clear->property("big").toBool());
        QCOMPARE(clear->property("text").toString(), u"Clear all"_s);
        QCOMPARE(filter->property("glyph").toString(), u"filter"_s);
        QVERIFY(clear->mapToScene({}).x() < filter->mapToScene({}).x());
        for (const QString &gone : {u"viewHistory"_s, u"footerRow"_s, u"filterAll"_s, u"sourceFilter"_s, u"markAllRead"_s})
            QVERIFY2(!shown(gone), qPrintable(gone));
    }

    void the_undo_bar_comes_and_goes()
    {
        openLoaded();
        QVERIFY(!shown(u"undoBar"_s));
        m_feed->setProperty("clearDelayMs", 1200);
        mouse(shown(u"clearAll"_s));
        QVERIFY(waitFor([&] { return shown(u"undoBar"_s) && shown(u"undoClear"_s); }));
        QCOMPARE(shown(u"undoText"_s)->property("text").toString(), u"3 cleared"_s);
        QVERIFY(waitFor([&] { return !shown(u"undoBar"_s); }));
        // one row, and with a filter on the button says "these"
        m_fake->reseed();
        openLoaded();
        m_feed->setProperty("levelFilter", u"error"_s);
        QTRY_COMPARE(rows(m_feed), 1);
        QCOMPARE(shown(u"clearAll"_s)->property("text").toString(), u"Clear these"_s);
        m_feed->setProperty("clearDelayMs", 60000);
        mouse(shown(u"clearAll"_s));
        QVERIFY(waitFor([&] { return shown(u"undoText"_s) != nullptr; }));
        QCOMPARE(shown(u"undoText"_s)->property("text").toString(), u"1 cleared"_s);
        QMetaObject::invokeMethod(m_feed, "undoClear");
    }

    void undo_by_keyboard()
    {
        openLoaded();
        m_feed->setProperty("clearDelayMs", 60000);
        QQuickItem *clear = shown(u"clearAll"_s);
        clear->forceActiveFocus(Qt::TabFocusReason);
        QTest::keyClick(m_win, Qt::Key_Return);
        QVERIFY(waitFor([&] { return shown(u"undoClear"_s) && rows(m_feed) == 3; }));
        QQuickItem *undo = shown(u"undoClear"_s);
        for (int i = 0; i < 60 && !undo->hasActiveFocus(); ++i)
            QTest::keyClick(m_win, Qt::Key_Tab);
        QVERIFY2(undo->hasActiveFocus(), "Tab never reached Undo");
        QTest::keyClick(m_win, Qt::Key_Space);
        QVERIFY(waitFor([&] { return rows(m_feed) == 6 && !shown(u"undoBar"_s); }));
    }

    void clear_all_is_off_when_all_waits()
    {
        openLoaded();
        m_feed->setProperty("clearDelayMs", 60000);
        QQuickItem *clear = shown(u"clearAll"_s);
        QVERIFY(clear->isEnabled());
        m_feed->setProperty("sourceFilter", u"auth_broker"_s);
        QTRY_COMPARE(rows(m_feed), 1);
        QVERIFY(!clear->isEnabled());
        mouse(clear);
        QCOMPARE(m_feed->property("clearPending").toInt(), 0);
        QCOMPARE(rows(m_feed), 1);
    }

    void the_menu_by_keyboard_alone()
    {
        openLoaded();
        QQuickItem *button = shown(u"filterButton"_s);
        QVERIFY(button);
        button->forceActiveFocus(Qt::TabFocusReason);
        QTest::keyClick(m_win, Qt::Key_Return);
        QVERIFY(menuIsOpen(true));
        QStringList want{u"Everything"_s, u"New only"_s, u"Information"_s, u"Good news"_s, u"Warnings"_s, u"Problems"_s,
                         u"Access requests"_s, u"Sign-ins"_s, u"Apps"_s, u"Cluster"_s, u"Updates"_s, u"Mark all as read"_s};
        QStringList got = menuWords();
        want.sort();
        got.sort();
        QCOMPARE(got, want);
        QCOMPARE(menuWords().first(), u"Everything"_s);
        QCOMPARE(menuWords().last(), u"Mark all as read"_s);
        QVERIFY(checked(u"Everything"_s));
        // beside the button on a desktop
        QQuickItem *panel = shown(u"filterList"_s);
        QVERIFY(panel);
        QVERIFY(panel->mapToScene({}).y() >= button->mapToScene({}).y() + button->height());
        QVERIFY(qAbs(panel->mapToScene(QPointF(panel->width(), 0)).x() - button->mapToScene(QPointF(button->width(), 0)).x()) < 10);
        QTest::keyClick(m_win, Qt::Key_Down);
        QTest::keyClick(m_win, Qt::Key_Down);
        QTest::keyClick(m_win, Qt::Key_Up);
        QTest::keyClick(m_win, Qt::Key_Return);   // New only
        QVERIFY(menuIsOpen(false));
        QCOMPARE(m_feed->property("unreadOnly").toBool(), true);
        QVERIFY(waitFor([&] { return button->hasActiveFocus(); }));
        QTest::keyClick(m_win, Qt::Key_Return);
        QVERIFY(menuIsOpen(true));
        QVERIFY(checked(u"New only"_s));
        QVERIFY(!checked(u"Everything"_s));
        QTest::keyClick(m_win, Qt::Key_Escape);
        QVERIFY(menuIsOpen(false));
        QVERIFY(waitFor([&] { return button->hasActiveFocus(); }));
    }

    void a_menu_opened_by_mouse_shows_no_ring()
    {
        openLoaded();
        openMenu();
        for (QQuickItem *i : menuLines())
            QVERIFY2(!i->property("visualFocus").toBool(), qPrintable(i->property("words").toString()));
        QTest::keyClick(m_win, Qt::Key_Down);   // the keys show it from here on
        QVERIFY(line(u"New only"_s)->property("visualFocus").toBool());
        QTest::keyClick(m_win, Qt::Key_Escape);
        QVERIFY(menuIsOpen(false));
        QQuickItem *button = shown(u"filterButton"_s);
        button->setFocus(false);
        button->forceActiveFocus(Qt::TabFocusReason);
        QTest::keyClick(m_win, Qt::Key_Return);
        QVERIFY(menuIsOpen(true));
        QVERIFY(line(u"Everything"_s)->property("visualFocus").toBool());
    }

    void a_choice_in_the_menu_filters()
    {
        openLoaded();
        choose(u"Problems"_s);
        QCOMPARE(m_feed->property("levelFilter").toString(), u"error"_s);
        QTRY_COMPARE(rows(m_feed), 1);
        choose(u"Good news"_s);
        QCOMPARE(m_feed->property("levelFilter").toString(), u"success"_s);
        choose(u"Warnings"_s);
        QCOMPARE(m_feed->property("levelFilter").toString(), u"warning"_s);
        choose(u"Information"_s);
        QCOMPARE(m_feed->property("levelFilter").toString(), u"info"_s);
        choose(u"Information"_s);   // once more takes it off, as the pill did
        QCOMPARE(m_feed->property("levelFilter").toString(), QString());
        choose(u"Updates"_s);
        QCOMPARE(m_feed->property("sourceFilter").toString(), u"system.update"_s);
        QTRY_COMPARE(rows(m_feed), 1);
        choose(u"New only"_s);
        QCOMPARE(m_feed->property("unreadOnly").toBool(), true);
        choose(u"Everything"_s);
        QCOMPARE(m_feed->property("sourceFilter").toString(), QString());
        QCOMPARE(m_feed->property("unreadOnly").toBool(), false);
        QTRY_COMPARE(rows(m_feed), 6);
    }

    void two_sources_with_one_name_are_one_line()
    {
        openLoaded();   // the list has both auth_requests and agent_scope_requests
        openMenu();
        QCOMPARE(menuWords().count(u"Access requests"_s), 1);
        mouse(line(u"Access requests"_s));
        const QStringList ids = m_feed->property("sourceFilter").toString().split(u',');
        QCOMPARE(ids.size(), 2);
        QVERIFY(ids.contains(u"auth_requests"_s) && ids.contains(u"agent_scope_requests"_s));
        QTRY_COMPARE(rows(m_feed), 2);
        openMenu();
        QVERIFY(checked(u"Access requests"_s));
        mouse(line(u"Access requests"_s));
        QCOMPARE(m_feed->property("sourceFilter").toString(), QString());
    }

    void plain_words_for_every_source()
    {
        const QList<std::pair<QString, QString>> cases = {
            {u"auth_requests"_s, u"Access requests"_s}, {u"agent_scope_requests"_s, u"Access requests"_s},
            {u"decisions"_s, u"Questions from agents"_s}, {u"pair_requests"_s, u"New devices"_s},
            {u"auth_broker"_s, u"Sign-ins"_s}, {u"system.update"_s, u"Updates"_s},
            {u"app.installed"_s, u"Apps"_s}, {u"os:files"_s, u"Apps"_s}, {u"installed"_s, u"Apps"_s}, {u"downloaded"_s, u"Apps"_s},
            {u"agent"_s, u"Agents"_s}, {u"agent.message"_s, u"Agents"_s}, {u"agent:ada"_s, u"Agents"_s},
            {u"agent_stalled"_s, u"Agents"_s}, {u"agents.health"_s, u"Agents"_s}, {u"taos-agent"_s, u"Agents"_s},
            {u"worker.join"_s, u"Cluster"_s}, {u"worker:pi"_s, u"Cluster"_s}, {u"backend.down"_s, u"Cluster"_s},
            {u"placement"_s, u"Cluster"_s}, {u"cluster"_s, u"Cluster"_s}, {u"devices"_s, u"Devices"_s},
            {u"device-link"_s, u"Devices"_s}, {u"disk_quota"_s, u"Storage"_s}, {u"system"_s, u"taOS"_s},
            {u"system.health"_s, u"taOS"_s}, {u"notes.saved_file"_s, u"Notes saved file"_s}, {u"all"_s, u"All"_s},
        };
        for (const auto &[source, words] : cases)
            QCOMPARE(js(u"L.sourceName('%1')"_s.arg(source)).toString(), words);
    }

    void the_button_says_that_a_filter_is_on()
    {
        openLoaded();
        QQuickItem *button = shown(u"filterButton"_s);
        QVERIFY(button);
        QCOMPARE(button->property("accessibleName").toString(), u"Show only some"_s);
        QVERIFY(!button->property("primary").toBool());
        for (const auto &[property, value] : {std::pair<const char *, QVariant>{"levelFilter", u"error"_s},
                                              {"sourceFilter", u"app.installed"_s}, {"unreadOnly", true}}) {
            const QVariant before = m_feed->property(property);
            m_feed->setProperty(property, value);
            QCOMPARE(button->property("accessibleName").toString(), u"Show only some, on"_s);
            QVERIFY(button->property("primary").toBool());
            m_feed->setProperty(property, before);
            QVERIFY(!button->property("primary").toBool());
        }
    }

    void mark_all_as_read_from_the_menu()
    {
        openLoaded();
        openMenu();
        QVERIFY(line(u"Mark all as read"_s));
        QVERIFY(line(u"Mark all as read"_s)->isEnabled());
        QCOMPARE(line(u"Mark all as read"_s)->objectName(), u"markAllRead"_s);
        mouse(line(u"Mark all as read"_s));
        QVERIFY(waitFor([&] { return m_feed->property("unreadCount").toInt() == 0; }));
        openMenu();
        QVERIFY(!line(u"Mark all as read"_s)->isEnabled());
    }

    void the_empty_filter_says_so_and_shows_everything()
    {
        openLoaded();
        m_feed->setProperty("levelFilter", u"error"_s);
        m_feed->setProperty("unreadOnly", true);
        QTRY_COMPARE(rows(m_feed), 0);
        QVERIFY(waitFor([&] { return visibleText(m_win->contentItem(), u"Nothing here with this filter"_s).size() == 1; }));
        QQuickItem *all = shown(u"showEverything"_s);
        QVERIFY(all);
        QCOMPARE(all->property("text").toString(), u"Show everything"_s);
        mouse(all);
        QTRY_COMPARE(rows(m_feed), 6);
        QCOMPARE(m_feed->property("levelFilter").toString(), QString());
        QCOMPARE(m_feed->property("unreadOnly").toBool(), false);
    }

    void the_head_at_390()
    {
        const auto restore = qScopeGuard([] { qunsetenv("TAOS_PHONE_CHROME"); });
        qputenv("TAOS_PHONE_CHROME", "1");
        openLoaded();
        m_win->resize(390, 844);
        QTest::qWait(200);
        m_feed->setProperty("levelFilter", u"error"_s);
        QQuickItem *title = shown(u"pageTitle"_s);
        QQuickItem *button = shown(u"filterButton"_s);
        QVERIFY(title && button);
        QCOMPARE(title->property("font").value<QFont>().pixelSize(), 30);
        QVERIFY(!shown(u"clearAll"_s));
        QVERIFY2(!title->property("truncated").toBool(), "the title is cut");
        const QRectF t = title->mapRectToScene(QRectF(0, 0, title->property("contentWidth").toReal(), title->height()));
        const QRectF b = button->mapRectToScene(QRectF(0, 0, button->width(), button->height()));
        QVERIFY(!t.intersects(b));
        QVERIFY(t.left() >= 0 && b.right() <= 390 - 8);
        openMenu();
        QQuickItem *clear = shown(u"clearAll"_s);
        QVERIFY2(clear, "a phone has Clear all in the menu");
        QVERIFY(menuWords().contains(u"Clear these"_s));
        // a sheet from the bottom
        QQuickItem *list = shown(u"filterList"_s);
        QVERIFY(list->mapToScene(QPointF(0, list->height())).y() > 844 - 40);
        QVERIFY(list->width() > 350);
        m_feed->setProperty("clearDelayMs", 60000);
        mouse(clear);
        QVERIFY(waitFor([&] { return shown(u"undoClear"_s) != nullptr; }));
        QQuickItem *bar = shown(u"undoBar"_s);
        const QRectF r = bar->mapRectToScene(QRectF(0, 0, bar->width(), bar->height()));
        QVERIFY(r.left() >= 0 && r.right() <= 390 && r.bottom() <= 844);
        QMetaObject::invokeMethod(m_feed, "undoClear");
    }

    void the_head_in_a_narrow_desktop_window()
    {
        openLoaded();
        m_win->resize(360, 600);
        QTest::qWait(200);
        m_feed->setProperty("levelFilter", u"error"_s);
        QTest::qWait(50);
        QQuickItem *title = shown(u"pageTitle"_s);
        QQuickItem *clear = shown(u"clearAll"_s);
        QQuickItem *button = shown(u"filterButton"_s);
        QVERIFY(title && clear && button);
        QVERIFY2(!title->property("truncated").toBool(), "the title is cut");
        QVERIFY(title->mapToScene(QPointF(title->property("contentWidth").toReal(), 0)).x() <= clear->mapToScene({}).x());
        QVERIFY(button->mapToScene(QPointF(button->width(), 0)).x() <= 360);
    }

    // whatever the font or the language makes of the title, at the narrowest window nothing in the head
    // overlaps, leaves the window or runs into the list
    void nothing_in_the_head_overlaps_at_360_data()
    {
        QTest::addColumn<QString>("word");
        QTest::addColumn<bool>("paused");
        QTest::newRow("as it is") << QString() << false;
        QTest::newRow("a longer word") << u"Benachrichtigungen"_s << false;
        QTest::newRow("paused") << QString() << true;
        QTest::newRow("a longer word, paused") << u"Benachrichtigungen"_s << true;
    }

    void nothing_in_the_head_overlaps_at_360()
    {
        QFETCH(QString, word);
        QFETCH(bool, paused);
        openLoaded();
        m_win->resize(360, 600);
        m_feed->setProperty("levelFilter", u"error"_s);
        QQuickItem *title = shown(u"pageTitle"_s);
        QVERIFY(title);
        if (!word.isEmpty())
            title->setProperty("text", word);
        if (paused)
            byObjectName(m_win, u"pausedChip"_s)->setProperty("visible", true);
        QStringList names{u"pageTitle"_s, u"clearAll"_s, u"earlierButton"_s, u"filterButton"_s};
        if (paused)
            names << u"pausedChip"_s;
        const auto wrong = [&]() -> QString {
            QList<QRectF> rects;
            for (const QString &name : names) {
                QQuickItem *i = shown(name);
                if (!i)
                    return name + u" is not shown"_s;
                const qreal w = name == u"pageTitle"_s ? i->property("contentWidth").toReal() : i->width();
                const QRectF r = i->mapRectToScene(QRectF(0, 0, w, i->height()));
                if (r.left() < 0 || r.right() > 360)
                    return name + u" leaves the window, right edge %1"_s.arg(r.right());
                for (int k = 0; k < rects.size(); ++k)
                    if (r.intersects(rects[k]))
                        return name + u" overlaps "_s + names[k];
                QQuickItem *list = shown(u"notificationList"_s);
                if (list && r.bottom() > list->mapToScene({}).y())
                    return name + u" runs into the list"_s;
                rects << r;
            }
            return title->property("truncated").toBool() ? u"the title is cut"_s : QString();
        };
        QTRY_VERIFY2_WITH_TIMEOUT(wrong().isEmpty(), qPrintable(wrong()), 2000);
    }

    void no_qml_warnings_with_the_menu_and_the_bar()
    {
        g_warnings.clear();
        openLoaded();
        openMenu();
        mouse(line(u"Apps"_s));
        m_feed->setProperty("sourceFilter", u""_s);
        m_feed->setProperty("clearDelayMs", 60000);
        mouse(shown(u"clearAll"_s));
        QTest::qWait(200);
        QVERIFY2(g_warnings.isEmpty(), qPrintable(g_warnings.join(u"\n"_s)));
        QMetaObject::invokeMethod(m_feed, "undoClear");
    }

    // ---------------------------------------------------------------- undo and the focus

    bool hasKeys(const QString &name)
    {
        QQuickItem *i = shown(name);
        return i && i->hasActiveFocus() && i->property("visualFocus").toBool();
    }
    // Keyboard only: the pill on a desktop, the menu line on a phone.
    void clearByKeys(bool phone)
    {
        QQuickItem *start = shown(phone ? u"filterButton"_s : u"clearAll"_s);
        QVERIFY(start);
        start->forceActiveFocus(Qt::TabFocusReason);
        QTest::keyClick(m_win, Qt::Key_Return);
        if (!phone)
            return;
        QVERIFY(menuIsOpen(true));
        for (int i = 0; i < 30 && !hasKeys(u"clearAll"_s); ++i)
            QTest::keyClick(m_win, Qt::Key_Down);
        QVERIFY(hasKeys(u"clearAll"_s));
        QTest::keyClick(m_win, Qt::Key_Return);
        QVERIFY(menuIsOpen(false));
    }

    void a_keyboard_clear_hands_the_focus_to_undo_data()
    {
        QTest::addColumn<bool>("phone");
        QTest::newRow("desktop") << false;
        QTest::newRow("phone") << true;
    }
    void a_keyboard_clear_hands_the_focus_to_undo()
    {
        QFETCH(bool, phone);
        const auto restore = qScopeGuard([] { qunsetenv("TAOS_PHONE_CHROME"); });
        if (phone)
            qputenv("TAOS_PHONE_CHROME", "1");
        openLoaded();
        if (phone)
            m_win->resize(390, 844);
        QTest::qWait(150);
        m_feed->setProperty("clearDelayMs", 60000);
        clearByKeys(phone);
        QVERIFY2(waitFor([&] { return hasKeys(u"undoClear"_s); }), "Undo did not get the focus");
        QTest::qWait(400);   // the menu has closed for good and has not taken it back
        QVERIFY(hasKeys(u"undoClear"_s));
        QTest::keyClick(m_win, Qt::Key_Return);
        QVERIFY(waitFor([&] { return rows(m_feed) == 6 && !shown(u"undoBar"_s); }));
        QVERIFY2(hasKeys(u"filterButton"_s), "after undo the focus is not on the filter button");
        // and when the time runs out instead
        m_feed->setProperty("clearDelayMs", 900);
        clearByKeys(phone);
        QVERIFY(waitFor([&] { return hasKeys(u"undoClear"_s); }));
        QVERIFY(waitFor([&] { return !shown(u"undoBar"_s); }));
        QVERIFY2(hasKeys(u"filterButton"_s), "after the time the focus is not on the filter button");
    }

    void a_clear_by_mouse_moves_no_focus_data() { a_keyboard_clear_hands_the_focus_to_undo_data(); }
    void a_clear_by_mouse_moves_no_focus()
    {
        QFETCH(bool, phone);
        const auto restore = qScopeGuard([] { qunsetenv("TAOS_PHONE_CHROME"); });
        if (phone)
            qputenv("TAOS_PHONE_CHROME", "1");
        openLoaded();
        if (phone)
            m_win->resize(390, 844);
        QTest::qWait(150);
        m_feed->setProperty("clearDelayMs", 60000);
        if (phone) {
            openMenu();
            mouse(shown(u"clearAll"_s));
            QVERIFY(menuIsOpen(false));
        } else {
            mouse(shown(u"clearAll"_s));
        }
        QVERIFY(waitFor([&] { return shown(u"undoClear"_s) != nullptr; }));
        QTest::qWait(300);
        QVERIFY(!shown(u"undoClear"_s)->hasActiveFocus());
        QVERIFY(!hasKeys(u"filterButton"_s));
        // clicking Undo gives it the focus; it must not be left nowhere, and no ring appears
        mouse(shown(u"undoClear"_s));
        QVERIFY(waitFor([&] { return !shown(u"undoBar"_s); }));
        QVERIFY(shown(u"filterButton"_s)->hasActiveFocus());
        QVERIFY(!hasKeys(u"filterButton"_s));
    }

    void undo_is_the_tab_stop_after_clear_all()
    {
        openLoaded();
        m_feed->setProperty("clearDelayMs", 60000);
        mouse(shown(u"clearAll"_s));
        // something new to clear, so that the pill is on while the bar is shown
        addNote({{u"title"_s, u"Just in"_s}, {u"source"_s, u"misc.thing"_s}});
        QQuickItem *pill = shown(u"clearAll"_s);
        QVERIFY(pill && waitFor([&] { return pill->isEnabled(); }));
        pill->forceActiveFocus(Qt::TabFocusReason);
        QTest::keyClick(m_win, Qt::Key_Tab);
        QVERIFY2(hasKeys(u"undoClear"_s), "Undo is not the stop after Clear all");
        QTest::keyClick(m_win, Qt::Key_Backtab);
        QVERIFY(hasKeys(u"clearAll"_s));
        QTest::keyClick(m_win, Qt::Key_Tab);
        QTest::keyClick(m_win, Qt::Key_Tab);
        QVERIFY2(hasKeys(u"earlierButton"_s), "after Undo comes the clock");
        QTest::keyClick(m_win, Qt::Key_Tab);
        QVERIFY2(hasKeys(u"filterButton"_s), "then the filter button");
        // Tab goes all the way round: no two stops that hold each other
        int back = 0;
        for (int i = 1; i <= 60 && !back; ++i) {
            QTest::keyClick(m_win, Qt::Key_Tab);
            if (hasKeys(u"clearAll"_s))
                back = i;
        }
        QVERIFY2(back > 3, qPrintable(u"back at Clear all after %1 presses"_s.arg(back)));
        // without the bar the order is as it was
        QMetaObject::invokeMethod(m_feed, "undoClear");
        QVERIFY(waitFor([&] { return !shown(u"undoBar"_s); }));
        pill->forceActiveFocus(Qt::TabFocusReason);
        QTest::keyClick(m_win, Qt::Key_Tab);
        QVERIFY(hasKeys(u"earlierButton"_s));
        QTest::keyClick(m_win, Qt::Key_Tab);
        QVERIFY(hasKeys(u"filterButton"_s));
    }

    void a_new_source_of_a_chosen_name_is_shown_too()
    {
        openLoaded();
        choose(u"Apps"_s);
        QCOMPARE(m_feed->property("sourceFilter").toString(), u"app.installed"_s);
        QTRY_COMPARE(rows(m_feed), 1);
        m_fake->config({{u"add_notification"_s, QJsonObject{{u"title"_s, u"Another app"_s}, {u"source"_s, u"installed"_s}}}});
        QTRY_COMPARE(rows(m_feed), 2);
        QStringList ids = m_feed->property("sourceFilter").toString().split(u',');
        ids.sort();
        QCOMPARE(ids, (QStringList{u"app.installed"_s, u"installed"_s}));
        // a source with other words does not join
        m_fake->config({{u"add_notification"_s, QJsonObject{{u"title"_s, u"A worker"_s}, {u"source"_s, u"worker.join"_s}}}});
        QVERIFY(waitFor([&] { return m_feed->property("sources").toStringList().contains(u"worker.join"_s); }));
        QCOMPARE(rows(m_feed), 2);
        QVERIFY(!m_feed->property("sourceFilter").toString().contains(u"worker.join"_s));
    }

    // ---- the history ------------------------------------------------------

    // Open it with the clock and wait until the controller has answered.
    bool openHistory()
    {
        QQuickItem *clock = shown(u"earlierButton"_s);
        if (!clock) {
            QTest::qFail("there is no clock button", __FILE__, __LINE__);
            return false;
        }
        click(clock);
        return waitFor([&] { return shown(u"historyPage"_s) && historyRows() > 0; });
    }
    QAbstractItemModel *historyModel() { return m_win->findChild<QAbstractItemModel *>(u"historyModel"_s); }
    int historyRows()
    {
        auto *m = historyModel();
        return m ? m->rowCount() : -1;
    }
    QStringList history(const char *role = "title")
    {
        QStringList out;
        if (auto *m = historyModel()) {
            const int key = m->roleNames().key(QByteArray(role));
            for (int i = 0; i < m->rowCount(); ++i)
                out << m->index(i, 0).data(key).toString();
        }
        return out;
    }
    int asks() { return int(m_fake->callsTo(u"/api/notifications/history"_s).size()); }
    QJsonObject lastAsk()
    {
        const QJsonArray a = m_fake->callsTo(u"/api/notifications/history"_s);
        return a.isEmpty() ? QJsonObject() : a.last().toObject().value(u"body"_s).toObject();
    }
    static QJsonObject entry(int id, qint64 ts, const QString &title, bool archived = false)
    {
        return {{u"id"_s, id}, {u"timestamp"_s, ts}, {u"level"_s, u"info"_s}, {u"title"_s, title},
                {u"message"_s, u"old words"_s}, {u"read"_s, true}, {u"source"_s, u"misc.old"_s},
                {u"data"_s, QJsonValue()}, {u"user_id"_s, QJsonValue()}, {u"archived"_s, archived}};
    }
    // `n` older entries, a minute apart, three days back; the last of them is the very first.
    void addOlder(int n)
    {
        const qint64 from = QDateTime::currentSecsSinceEpoch() - 3 * 86400;
        QJsonArray a;
        for (int i = 0; i < n; ++i)
            a.append(entry(1000 + n - i, from - i * 60,
                           i == n - 1 ? u"The very first"_s : u"Old %1"_s.arg(i), i % 2 == 0));
        m_fake->config({{u"older"_s, a}});
    }
    QQuickItem *showMore() { return shown(u"showMore"_s); }
    void type(const QString &text)
    {
        for (const QChar c : text)
            QTest::keyClick(m_win, c.toLatin1());
    }
    QQuickItem *historyRow(const QString &title)
    {
        return findItem(m_win->contentItem(), [&](QQuickItem *i) {
            return i->objectName() == u"historyRow"_s && i->isVisible() && accName(i).startsWith(title + u". "_s);
        });
    }
    static QString textOf(QQuickItem *i) { return i ? i->property("text").toString() : QString(); }

    void the_clock_opens_it_and_back_returns_the_focus()
    {
        openLoaded();
        QQuickItem *clock = shown(u"earlierButton"_s);
        QVERIFY2(clock, "there is no clock button");
        QCOMPARE(clock->property("glyph").toString(), u"clock"_s);
        QCOMPARE(accName(clock), u"History"_s);
        // between Clear all and the filter
        auto x = [&](const QString &n) { QQuickItem *i = shown(n); return i ? i->mapToScene(QPointF()).x() : -1.0; };
        QVERIFY(x(u"clearAll"_s) < x(u"earlierButton"_s));
        QVERIFY(x(u"earlierButton"_s) < x(u"filterButton"_s));

        clock->forceActiveFocus(Qt::TabFocusReason);
        QTest::keyClick(m_win, Qt::Key_Space);
        QVERIFY(waitFor([&] { return shown(u"historyPage"_s) != nullptr; }));
        QVERIFY(!shown(u"notificationList"_s) && !shown(u"pageTitle"_s) && !shown(u"filterButton"_s));
        QCOMPARE(textOf(shown(u"historyTitle"_s)), u"History"_s);
        QCOMPARE(accName(shown(u"backButton"_s)), u"Back to Notifications"_s);
        QCOMPARE(shown(u"earlierSearch"_s)->property("placeholderText").toString(), u"Search"_s);
        QCOMPARE(accName(shown(u"earlierSearch"_s)), u"Search"_s);
        QVERIFY2(waitFor([&] { return hasKeys(u"backButton"_s); }), "the focus did not come to the page");

        // Escape empties the search first, then goes back
        shown(u"earlierSearch"_s)->forceActiveFocus(Qt::TabFocusReason);
        type(u"zz"_s);
        QTest::keyClick(m_win, Qt::Key_Escape);
        QVERIFY(shown(u"historyPage"_s));
        QCOMPARE(textOf(shown(u"earlierSearch"_s)), QString());
        QTest::keyClick(m_win, Qt::Key_Escape);
        QVERIFY(waitFor([&] { return !shown(u"historyPage"_s); }));
        QVERIFY(shown(u"notificationList"_s));
        QVERIFY(hasKeys(u"earlierButton"_s));
        // and the Back button
        click(shown(u"earlierButton"_s));
        QVERIFY(waitFor([&] { return shown(u"backButton"_s) != nullptr; }));
        click(shown(u"backButton"_s));
        QVERIFY(waitFor([&] { return !shown(u"historyPage"_s) && hasKeys(u"earlierButton"_s); }));
    }

    void a_cleared_row_is_there()
    {
        openLoaded();
        const QString title = roleAt(m_feed, 3, "title").toString();
        QVERIFY(!title.isEmpty());
        m_feed->setProperty("clearDelayMs", 0);
        QMetaObject::invokeMethod(m_feed, "clearAll");
        QVERIFY(waitFor([&] { return rows(m_feed) == 3 && m_feed->property("clearPending").toInt() == 0; }));
        QTest::qWait(200);
        QVERIFY(openHistory());
        QCOMPARE(historyRows(), 6);
        QVERIFY2(history().contains(title), qPrintable(history().join(u", "_s)));
        QCOMPARE(lastAsk().value(u"state"_s).toString(), u"all"_s);
        QCOMPARE(lastAsk().value(u"limit"_s).toString(), u"50"_s);
        QVERIFY(!lastAsk().contains(u"q"_s) && !lastAsk().contains(u"before"_s));
    }

    void an_old_entry_that_was_never_cleared_is_there()
    {
        openLoaded();
        const qint64 old = QDateTime::currentSecsSinceEpoch() - 400 * 86400;
        m_fake->config({{u"older"_s, QJsonArray{entry(900, old, u"Old never cleared"_s),
                                                  entry(901, old - 60, u"Old cleared"_s, true)}}});
        QVERIFY(openHistory());
        QVERIFY(history().contains(u"Old never cleared"_s));
        QVERIFY(history().contains(u"Old cleared"_s));
        QCOMPARE(historyRows(), 8);
    }

    void show_more_gets_the_next_page_once()
    {
        openLoaded();
        addOlder(114);
        QVERIFY(openHistory());
        QCOMPARE(historyRows(), 50);
        QVERIFY(showMore());
        QCOMPARE(textOf(showMore()), u"Show more"_s);
        const QString cursor = u"%1:%2"_s.arg(history("ts").last(), history("nid").last());
        const int before = asks();
        click(showMore());
        click(showMore());   // a second press while it is on its way asks nothing
        QVERIFY(waitFor([&] { return historyRows() == 100; }));
        QTest::qWait(150);
        QCOMPARE(asks(), before + 1);
        QCOMPARE(lastAsk().value(u"before"_s).toString(), cursor);
        QCOMPARE(lastAsk().value(u"state"_s).toString(), u"all"_s);
        click(showMore());
        QVERIFY(waitFor([&] { return historyRows() == 120; }));
        QVERIFY(waitFor([&] { return !showMore(); }));
        const QStringList ids = history("nid");
        QCOMPARE(QSet<QString>(ids.begin(), ids.end()).size(), 120);
        QCOMPARE(history().last(), u"The very first"_s);
    }

    void the_very_first_entry_can_be_reached()
    {
        openLoaded();
        addOlder(94);   // 100 in all: the last page is full, the one after it is empty
        QVERIFY(openHistory());
        click(showMore());
        QVERIFY(waitFor([&] { return historyRows() == 100 && showMore(); }));
        QCOMPARE(history().last(), u"The very first"_s);
        const int before = asks();
        click(showMore());
        QVERIFY(waitFor([&] { return asks() == before + 1 && !showMore(); }));
        QCOMPARE(historyRows(), 100);
        QVERIFY(!shown(u"historyEmpty"_s));
    }

    void searching_asks_the_controller()
    {
        openLoaded();
        addOlder(114);
        const qint64 old = QDateTime::currentSecsSinceEpoch() - 500 * 86400;
        m_fake->config({{u"older"_s, QJsonArray{entry(5, old, u"Disk 50% full"_s)}}});
        QVERIFY(openHistory());
        const int before = asks();
        shown(u"earlierSearch"_s)->forceActiveFocus(Qt::TabFocusReason);
        type(u"50% f"_s);
        QCOMPARE(asks(), before);   // not on every key
        QVERIFY(waitFor([&] { return historyRows() == 1; }));
        QCOMPARE(asks(), before + 1);
        QCOMPARE(lastAsk().value(u"q"_s).toString(), u"50% f"_s);
        QCOMPARE(lastAsk().value(u"state"_s).toString(), u"all"_s);
        QCOMPARE(history(), QStringList{u"Disk 50% full"_s});   // far past the first page
    }

    void a_late_answer_is_thrown_away()
    {
        openLoaded();
        m_fake->config({{u"history_delay"_s, QJsonObject{{u"a"_s, 900}}}});
        QVERIFY(openHistory());
        const int before = asks();
        shown(u"earlierSearch"_s)->forceActiveFocus(Qt::TabFocusReason);
        type(u"a"_s);
        QVERIFY(waitFor([&] { return asks() == before + 1; }));
        type(u"pp"_s);
        QVERIFY(waitFor([&] { return lastAsk().value(u"q"_s).toString() == u"app"_s; }));
        QVERIFY(waitFor([&] { return historyRows() > 0 && historyRows() < 6; }));
        const QStringList answer = history();
        QTest::qWait(1200);
        QCOMPARE(history(), answer);
    }

    void the_days_have_headings()
    {
        openLoaded();
        const QDateTime now = QDateTime::currentDateTime();
        auto at = [&](const QDate &d) { return QDateTime(d, QTime(12, 0)).toSecsSinceEpoch(); };
        const QDate far(now.date().year() - 2, 12, 3);
        m_fake->config({{u"seed"_s, true}});
        QJsonArray older{entry(901, at(now.date().addDays(-1)), u"From yesterday"_s),
                         entry(902, at(far), u"From long ago"_s)};
        m_fake->config({{u"older"_s, older}});
        QVERIFY(openHistory());
        QQuickItem *list = shown(u"historyList"_s);
        QVERIFY(list);
        list->setHeight(4000);   // every row and heading exists
        QStringList headings;
        QVERIFY(waitFor([&] {
            headings.clear();
            auto items = findItems(m_win->contentItem(), [](QQuickItem *i) { return i->objectName() == u"dayHeading"_s && i->isVisible(); });
            std::sort(items.begin(), items.end(), [](QQuickItem *a, QQuickItem *b) { return a->mapToScene({}).y() < b->mapToScene({}).y(); });
            for (QQuickItem *i : items)
                headings << textOf(i);
            return headings.size() == 3;
        }));
        QCOMPARE(headings, (QStringList{u"Today"_s, u"Yesterday"_s, u"3 December %1"_s.arg(far.year())}));
    }

    void a_row_with_a_target_opens_it_and_others_are_no_buttons()
    {
        openLoaded();
        QVERIFY(openHistory());
        QSignalSpy opened(m_feed, SIGNAL(openAppRequested(QString,QVariantMap)));
        QQuickItem *to = nullptr, *none = nullptr;
        const int key = historyModel()->roleNames().key("source");
        QString targeted, plain;
        for (int i = 0; i < historyRows(); ++i) {
            const QString source = historyModel()->index(i, 0).data(key).toString();
            if (source == u"app.installed"_s)
                targeted = history().at(i);
            if (source == u"auth_broker"_s)
                plain = history().at(i);
        }
        QVERIFY(!targeted.isEmpty() && !plain.isEmpty());
        QVERIFY(waitFor([&] { return (to = historyRow(targeted)) && (none = historyRow(plain)); }));
        auto role = [](QQuickItem *i) { return QQmlProperty(i, u"Accessible.role"_s, qmlContext(i)).read().toInt(); };
        QCOMPARE(role(to), int(QAccessible::Button));
        QVERIFY(role(none) != int(QAccessible::Button));
        mouse(none);
        QCOMPARE(opened.count(), 0);
        mouse(to);
        QCOMPARE(opened.count(), 1);
        QCOMPARE(opened.at(0).at(0).toString(), u"my.taos.store"_s);
    }

    void rows_are_walked_with_the_keys()
    {
        openLoaded();
        QVERIFY(openHistory());
        QQuickItem *first = nullptr, *second = nullptr;
        QVERIFY(waitFor([&] { return (first = historyRow(history().at(0))) && (second = historyRow(history().at(1))); }));
        first->forceActiveFocus(Qt::TabFocusReason);
        QTest::keyClick(m_win, Qt::Key_Down);
        QVERIFY(waitFor([&] { return second->hasActiveFocus(); }));
        QTest::keyClick(m_win, Qt::Key_Up);
        QVERIFY(waitFor([&] { return first->hasActiveFocus(); }));
        QTest::keyClick(m_win, Qt::Key_End);
        QVERIFY(waitFor([&] { QQuickItem *f = m_win->activeFocusItem(); return f && accName(f).startsWith(history().last()); }));
        QTest::keyClick(m_win, Qt::Key_Home);
        QVERIFY(waitFor([&] { QQuickItem *f = m_win->activeFocusItem(); return f && accName(f).startsWith(history().first()); }));
        // one stop: Tab leaves the list
        QTest::keyClick(m_win, Qt::Key_Tab);
        QVERIFY2(hasKeys(u"backButton"_s), "after the list the round starts again");
        QTest::keyClick(m_win, Qt::Key_Backtab);
        QVERIFY(m_win->activeFocusItem()->objectName() == u"historyRow"_s);
    }

    // Pressed while a search is still waiting to be sent: the next page is of the rows on screen.
    void show_more_asks_about_the_rows_on_screen()
    {
        openLoaded();
        addOlder(60);
        QVERIFY(openHistory());
        shown(u"earlierSearch"_s)->forceActiveFocus(Qt::TabFocusReason);
        type(u"zz"_s);
        const int before = asks();
        click(showMore());
        QVERIFY(waitFor([&] { return asks() > before; }));
        const QJsonObject more = m_fake->callsTo(u"/api/notifications/history"_s).at(before).toObject().value(u"body"_s).toObject();
        QVERIFY(more.contains(u"before"_s));
        QVERIFY2(!more.contains(u"q"_s), qPrintable(more.value(u"q"_s).toString()));
    }

    void tab_goes_search_list_show_more()
    {
        openLoaded();
        addOlder(60);
        QVERIFY(openHistory());
        QVERIFY(waitFor([&] { return historyRow(history().first()) != nullptr; }));
        shown(u"earlierSearch"_s)->forceActiveFocus(Qt::TabFocusReason);
        QTest::keyClick(m_win, Qt::Key_Tab);
        QQuickItem *row = historyRow(history().first());
        QVERIFY2(row && row->hasActiveFocus(), "after the search comes the list");
        QTest::keyClick(m_win, Qt::Key_Tab);
        QVERIFY2(hasKeys(u"showMore"_s), "after the list comes Show more");
        QTest::keyClick(m_win, Qt::Key_Backtab);
        QVERIFY(row->hasActiveFocus());
        // scrolled away with the pointer: Tab brings the row back into view
        shown(u"earlierSearch"_s)->forceActiveFocus(Qt::TabFocusReason);
        QQuickItem *list = shown(u"historyList"_s);
        list->setProperty("contentY", list->property("contentHeight").toReal() - list->height());
        QTest::qWait(100);
        QTest::keyClick(m_win, Qt::Key_Tab);
        QVERIFY(waitFor([&] {
            const qreal y = row->mapToItem(list, QPointF()).y();
            return row->hasActiveFocus() && y >= 0 && y + row->height() <= list->height();
        }));
    }

    // A button that goes away with the focus on it must not leave the keyboard nowhere.
    bool keysAreSomewhere()
    {
        QQuickItem *f = m_win->activeFocusItem();
        return f && f->isVisible() && !f->objectName().isEmpty();
    }
    void the_focus_goes_to_the_new_rows_when_show_more_goes()
    {
        openLoaded();
        addOlder(60);
        QVERIFY(openHistory());
        const QString firstNew = u"Old 44"_s;   // the 51st row
        showMore()->forceActiveFocus(Qt::TabFocusReason);
        QTest::keyClick(m_win, Qt::Key_Space);
        QVERIFY(waitFor([&] { return historyRows() == 66 && !showMore(); }));
        QCOMPARE(history().at(50), firstNew);
        QVERIFY2(waitFor([&] { QQuickItem *f = m_win->activeFocusItem(); return f && accName(f).startsWith(firstNew + u". "_s); }, 1000),
                 keysAreSomewhere() ? qPrintable(m_win->activeFocusItem()->objectName()) : "nowhere");
    }
    void the_focus_stays_on_a_row_after_an_empty_last_page()
    {
        openLoaded();
        addOlder(94);
        QVERIFY(openHistory());
        click(showMore());
        QVERIFY(waitFor([&] { return historyRows() == 100 && showMore(); }));
        showMore()->forceActiveFocus(Qt::TabFocusReason);
        QTest::keyClick(m_win, Qt::Key_Space);
        QVERIFY(waitFor([&] { return !showMore(); }));
        QVERIFY2(waitFor([&] { QQuickItem *f = m_win->activeFocusItem(); return f && accName(f).startsWith(u"The very first. "_s); }, 1000),
                 "the focus is not on the last row");
    }
    void try_again_does_not_drop_the_focus()
    {
        openLoaded();
        m_fake->config({{u"fail"_s, QJsonObject{{u"path"_s, u"/api/notifications/history"_s}, {u"status"_s, 500}, {u"times"_s, 1}}}});
        click(shown(u"earlierButton"_s));
        QVERIFY(waitFor([&] { return shown(u"historyRetry"_s) != nullptr; }));
        shown(u"historyRetry"_s)->forceActiveFocus(Qt::TabFocusReason);
        QTest::keyClick(m_win, Qt::Key_Return);
        if (historyRows() == 0 && shown(u"historyRetry"_s))
            QTest::keyClick(m_win, Qt::Key_Space);
        QVERIFY(waitFor([&] { return historyRows() == 6; }));
        QVERIFY2(hasKeys(u"backButton"_s), "the focus is nowhere");
    }

    void the_history_head_in_a_small_window()
    {
        openLoaded();
        m_win->resize(360, 640);
        QTest::qWait(200);
        QVERIFY(openHistory());
        QQuickItem *title = shown(u"historyTitle"_s);
        QQuickItem *search = shown(u"earlierSearch"_s);
        QVERIFY(title && search);
        QVERIFY(!title->property("truncated").toBool());
        QVERIFY2(title->property("contentWidth").toReal() <= title->width() + 0.5,
                 qPrintable(u"title %1 in %2"_s.arg(title->property("contentWidth").toReal()).arg(title->width())));
        QVERIFY(title->width() >= title->implicitWidth() - 0.5);   // not squeezed smaller
        QVERIFY(search->mapToScene({}).y() > title->mapToScene({}).y() + title->height() - 1);
        QVERIFY(search->mapToScene(QPointF(search->width(), 0)).x() <= 360.5);
    }

    // Scrolled, nothing of a row may be drawn over the head, and the end of the list is whole.
    void a_scrolled_history_keeps_to_its_place()
    {
        openLoaded();
        addOlder(60);
        QVERIFY(openHistory());
        QQuickItem *list = shown(u"historyList"_s);
        QVERIFY(list);
        QTest::qWait(300);
        // the pointer away from the window buttons: their tooltip is not what is looked at here
        QTest::mouseMove(m_win, QPoint(m_win->width() / 2, m_win->height() - 40));
        QTest::qWait(900);
        const int pageTop = int(shown(u"historyPage"_s)->mapToScene({}).y());
        const QRect head(0, pageTop, m_win->width(), int(list->mapToScene({}).y()) - pageTop);
        const QImage atTop = m_win->grabWindow().copy(head);
        QMetaObject::invokeMethod(list, "positionViewAtEnd");
        QTest::qWait(300);
        const QImage scrolled = m_win->grabWindow().copy(head);
        QVERIFY2(scrolled == atTop, "something of the list is drawn over the head");
        // a row half out: its picture is outside, its card still reaches in
        for (int by = 40; by <= 70; by += 10) {
            list->setProperty("contentY", list->property("originY").toReal() + 600 + by);
            QTest::qWait(150);
            QVERIFY2(m_win->grabWindow().copy(head) == atTop, qPrintable(u"drawn over the head at %1"_s.arg(by)));
        }
        QMetaObject::invokeMethod(list, "positionViewAtEnd");
        QTest::qWait(300);
        QQuickItem *more = showMore();
        QVERIFY(more);
        const qreal bottom = more->mapToItem(list, QPointF(0, more->height())).y();
        QVERIFY2(bottom <= list->height() + 0.5, qPrintable(u"Show more ends at %1 of %2"_s.arg(bottom).arg(list->height())));
        // half out, its icon gone but its tile still reaching in: the tile is still painted
        for (const QString &title : {u"App installed"_s, u"Access request"_s}) {   // a tile, an agent's disc
            QMetaObject::invokeMethod(list, "positionViewAtBeginning");
            QTest::qWait(150);
            QQuickItem *row = historyRow(title);
            QVERIFY2(row, qPrintable(title));
            QQuickItem *content = list->property("contentItem").value<QQuickItem *>();
            list->setProperty("contentY", row->mapToItem(content, QPointF()).y() + 36);
            QTest::qWait(200);
            const QImage shot = m_win->grabWindow();
            const QPoint tile = row->mapToScene(QPointF(22, 39)).toPoint();
            const QPoint card = row->mapToScene(QPointF(-8, 39)).toPoint();
            QVERIFY2(shot.pixelColor(tile) != shot.pixelColor(card), qPrintable(u"no tile left for "_s + title));
        }

        // and with the wheel, as a person gets there: the button whole inside the window
        list->setProperty("contentY", list->property("originY").toReal());
        QTest::qWait(150);
        const QPointF mid = list->mapToScene(QPointF(list->width() / 2, list->height() / 2));
        for (int i = 0; i < 80; ++i) {
            QTest::wheelEvent(m_win, mid, QPoint(0, -480));
            QTest::qWait(20);
        }
        QTest::qWait(800);
        const qreal end = more->mapToScene(QPointF(0, more->height())).y();
        QVERIFY2(end <= m_win->height() + 0.5, qPrintable(u"Show more ends at %1, the window at %2 (atYEnd %3)"_s
                     .arg(end).arg(m_win->height()).arg(list->property("atYEnd").toBool())));
    }

    void nothing_is_asked_while_it_is_closed()
    {
        openLoaded();
        addNote({{u"title"_s, u"New one"_s}});
        QTest::qWait(500);
        QCOMPARE(asks(), 0);
        QVERIFY(openHistory());
        QCOMPARE(asks(), 1);
        click(shown(u"backButton"_s));
        addNote({{u"title"_s, u"Another one"_s}});
        QTest::qWait(500);
        QCOMPARE(asks(), 1);
    }

    void an_entry_cleared_or_arrived_is_there_when_opened_again()
    {
        openLoaded();
        QVERIFY(openHistory());
        QVERIFY(!history().contains(u"Just arrived"_s));
        click(shown(u"backButton"_s));
        addNote({{u"title"_s, u"Just arrived"_s}});
        QVERIFY(openHistory());
        QVERIFY(waitFor([&] { return history().contains(u"Just arrived"_s); }));
        click(shown(u"backButton"_s));
        const int before = asks();
        m_feed->setProperty("clearDelayMs", 0);
        QMetaObject::invokeMethod(m_feed, "clearAll");
        QVERIFY(waitFor([&] { return rows(m_feed) == 3 && m_feed->property("clearPending").toInt() == 0; }));
        QTest::qWait(200);
        QVERIFY(openHistory());
        QVERIFY(waitFor([&] { return asks() == before + 1 && historyRows() == 7; }));
    }

    void every_state_loading_only_the_first_time()
    {
        openLoaded();
        m_fake->config({{u"history_delay"_s, QJsonObject{{QString(), 600}}}});
        click(shown(u"earlierButton"_s));
        QVERIFY(waitFor([&] { return shown(u"historyLoading"_s) != nullptr; }, 500));
        QCOMPARE(textOf(shown(u"historyLoading"_s)), u"Loading..."_s);
        QVERIFY(waitFor([&] { return historyRows() == 6 && !shown(u"historyLoading"_s); }));
        click(shown(u"backButton"_s));
        click(shown(u"earlierButton"_s));
        QTest::qWait(150);
        QVERIFY(!shown(u"historyLoading"_s));
        QCOMPARE(historyRows(), 6);
    }

    void every_state_nothing_found()
    {
        openLoaded();
        QVERIFY(openHistory());
        shown(u"earlierSearch"_s)->forceActiveFocus(Qt::TabFocusReason);
        type(u"qqqq"_s);
        QVERIFY(waitFor([&] { return shown(u"historyNoMatch"_s) != nullptr; }));
        QCOMPARE(textOf(shown(u"historyNoMatch"_s)), u"Nothing found"_s);
        QVERIFY(!shown(u"historyEmpty"_s));
        QTest::keyClick(m_win, Qt::Key_Escape);
        QVERIFY(waitFor([&] { return historyRows() == 6 && !shown(u"historyNoMatch"_s); }));
    }

    void every_state_nothing_there()
    {
        openLoaded();
        m_fake->config({{u"history_empty"_s, true}});
        click(shown(u"earlierButton"_s));
        QVERIFY(waitFor([&] { return shown(u"historyEmpty"_s) != nullptr; }));
        QCOMPARE(textOf(shown(u"historyEmpty"_s)), u"No notifications yet"_s);
        QVERIFY(!showMore() && !shown(u"historyLoading"_s));
    }

    void every_state_failed_and_try_again()
    {
        openLoaded();
        QVERIFY(openHistory());
        click(shown(u"backButton"_s));
        m_fake->config({{u"fail"_s, QJsonObject{{u"path"_s, u"/api/notifications/history"_s}, {u"status"_s, 500}, {u"times"_s, 1}}}});
        click(shown(u"earlierButton"_s));
        QVERIFY(waitFor([&] { return shown(u"historyError"_s) != nullptr; }));
        QVERIFY(containsText(shown(u"historyError"_s), u"Can't load the history"_s));
        QQuickItem *again = shown(u"historyRetry"_s);
        QVERIFY(again);
        QCOMPARE(textOf(again), u"Try again"_s);
        m_fake->config({{u"history_delay"_s, QJsonObject{{QString(), 500}}}});
        click(again);
        // while it is asked again nothing is claimed about the history
        QVERIFY(waitFor([&] { return !shown(u"historyError"_s); }));
        QVERIFY(!shown(u"historyEmpty"_s));
        QVERIFY(shown(u"historyLoading"_s));
        QVERIFY(waitFor([&] { return historyRows() == 6 && !shown(u"historyError"_s); }));
    }

    void every_state_show_more_failed()
    {
        openLoaded();
        addOlder(60);
        QVERIFY(openHistory());
        m_fake->config({{u"fail"_s, QJsonObject{{u"path"_s, u"/api/notifications/history"_s}, {u"status"_s, 500}, {u"times"_s, 1}}}});
        click(showMore());
        QVERIFY(waitFor([&] { return showMore() && textOf(showMore()) == u"Try again"_s; }));
        QCOMPARE(historyRows(), 50);
        QVERIFY(!shown(u"historyError"_s));
        click(showMore());
        QVERIFY(waitFor([&] { return historyRows() == 66 && !showMore(); }));
    }

    void text_is_plain_text()
    {
        openLoaded();
        const QString title = u"<b>bold</b> & co"_s;
        const qint64 now = QDateTime::currentSecsSinceEpoch() + 5;
        QJsonObject row = entry(950, now, title);
        row.insert(u"message"_s, u"<img src=x>"_s);
        m_fake->config({{u"older"_s, QJsonArray{row}}});
        QVERIFY(openHistory());
        QQuickItem *item = nullptr;
        QVERIFY(waitFor([&] { return (item = historyRow(title)) != nullptr; }));
        for (const QString &words : {title, u"<img src=x>"_s}) {
            QQuickItem *t = findItem(item, [&](QQuickItem *i) { return i->property("text").toString() == words; });
            QVERIFY(t);
            QCOMPARE(t->property("textFormat").toInt(), int(Qt::PlainText));
        }
    }

    void the_page_at_390()
    {
        const auto restore = qScopeGuard([] { qunsetenv("TAOS_PHONE_CHROME"); });
        qputenv("TAOS_PHONE_CHROME", "1");
        openLoaded();
        m_win->resize(390, 844);
        QTest::qWait(200);
        addOlder(60);
        QVERIFY(openHistory());
        QTest::qWait(200);
        for (const QString &name : {u"backButton"_s, u"historyTitle"_s, u"earlierSearch"_s, u"historyList"_s}) {
            QQuickItem *i = shown(name);
            QVERIFY2(i, qPrintable(name));
            const QRectF r = i->mapRectToScene(QRectF(0, 0, i->width(), i->height()));
            QVERIFY2(r.left() >= 0 && r.right() <= 390.5, qPrintable(u"%1: %2..%3"_s.arg(name).arg(r.left()).arg(r.right())));
        }
        QCOMPARE(shown(u"backButton"_s)->height(), 44);
        // the search has a line of its own
        QVERIFY(shown(u"earlierSearch"_s)->mapToScene({}).y() >= shown(u"backButton"_s)->mapToScene({}).y() + 44);
        QVERIFY(shown(u"earlierSearch"_s)->width() > 340);
        QVERIFY(!shown(u"historyTitle"_s)->property("truncated").toBool());
    }

    void no_qml_warnings_on_the_history_page()
    {
        openLoaded();
        addOlder(120);
        QVERIFY(openHistory());
        click(showMore());
        QVERIFY(waitFor([&] { return historyRows() == 100; }));
        m_fake->config({{u"history_delay"_s, QJsonObject{{QString(), 300}}}});
        click(shown(u"backButton"_s));
        click(shown(u"earlierButton"_s));
        click(shown(u"backButton"_s));   // the answer lands on a closed page
        QTest::qWait(600);
        QVERIFY2(g_warnings.isEmpty(), qPrintable(g_warnings.join(u"\n"_s)));
    }

    void signing_out_forgets_the_history()
    {
        openLoaded();
        QVERIFY(openHistory());
        m_host->session().signOut();
        QVERIFY(waitFor([&] { return !shown(u"historyPage"_s) && historyRows() == 0; }));
        // signed in again for the tests after this one; the sign-out has to be over first
        QVERIFY(waitFor([&] { return m_host->session().state() == Taos::Session::SignedOut; }));
        QTest::qWait(500);
        m_host->session().signIn(u"alex"_s, u"hunter2-secret-pw"_s);
        QVERIFY(m_host->waitSignedIn());
        openLoaded();   // fails here, not in the next test, if signing in again did not take
    }

    // Stays last: every test after it would start signed out.
    void signing_out_drops_it()
    {
        openLoaded();
        m_feed->setProperty("clearDelayMs", 60000);
        QMetaObject::invokeMethod(m_feed, "clearAll");
        QVERIFY(waitFor([&] { return m_feed->property("clearPending").toInt() == 3; }));
        m_host->session().signOut();
        QVERIFY(waitFor([&] { return m_feed->property("running").toBool() == false; }));
        QVERIFY(waitFor([&] { return m_feed->property("clearPending").toInt() == 0; }));
        QVERIFY(waitFor([&] { return rows(m_feed) == 6; }));
        QVERIFY(m_fake->callsTo(u"/api/notifications/4/archive"_s).isEmpty());
    }

};

QTEST_MAIN(TstNotificationsLook)
#include "tst_notifications_look.moc"
