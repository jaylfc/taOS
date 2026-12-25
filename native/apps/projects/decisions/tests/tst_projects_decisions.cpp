// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QCoreApplication>
#include <QDir>
#include <QPointer>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSignalSpy>
#include <QTcpSocket>
#include <QTemporaryDir>
#include <QtTest>
#include <QSize>
#include <QAccessible>
#include <algorithm>

#include "apphost.h"
#include "decisionsengine.h"

using namespace Qt::StringLiterals;
using namespace Taos::ProjectsApp;

namespace {
QByteArray httpRaw(quint16 port, const char *method, const QByteArray &path, const QByteArray &body)
{
    QTcpSocket s;
    s.connectToHost(u"127.0.0.1"_s, port);
    if (!s.waitForConnected(3000))
        return {};
    s.write(QByteArray(method) + " " + path + " HTTP/1.1\r\nHost: x\r\nConnection: close\r\nContent-Length: "
            + QByteArray::number(body.size()) + "\r\n\r\n" + body);
    s.waitForBytesWritten(3000);
    QByteArray all;
    while (s.waitForReadyRead(3000))
        all += s.readAll();
    all += s.readAll();
    return all.mid(all.indexOf("\r\n\r\n") + 4);
}
QJsonArray jsonArray(const QByteArray &raw) { return QJsonDocument::fromJson(raw).array(); }
QJsonObject jsonObject(const QByteArray &raw) { return QJsonDocument::fromJson(raw).object(); }
} // namespace


// ---- the tab in the real window -------------------------------------------------------------
#include <QQmlEngine>
#include <QQuickWindow>
#include <QQuickItem>
#include <QFile>

namespace {
QStringList g_log;
QtMessageHandler g_prevHandler = nullptr;
void logCatcher(QtMsgType type, const QMessageLogContext &ctx, const QString &msg)
{
    g_log << msg;
    if (g_prevHandler)
        g_prevHandler(type, ctx, msg);
}
QQuickItem *byName(QQuickWindow *w, const QString &name)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name; });
}
QQuickItem *shown(QQuickWindow *w, const QString &name)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible() && i->width() > 0; });
}
QList<QQuickItem *> shownRows(QQuickWindow *w)
{
    QList<QQuickItem *> rows;
    findItem(w->contentItem(), [&](QQuickItem *i) {
        if (i->objectName().startsWith(u"decisionRow-"_s) && i->isVisible() && i->width() > 0)
            rows << i;
        return false;
    });
    std::sort(rows.begin(), rows.end(), [](QQuickItem *a, QQuickItem *b) {
        return a->mapToScene(QPointF(0, 0)).y() < b->mapToScene(QPointF(0, 0)).y();
    });
    return rows;
}
QObject *decisionsEngineOf(QQuickWindow *w)
{
    QQuickItem *tab = byName(w, u"decisionsTab"_s);
    return tab ? tab->findChild<QObject *>(u"decisionsEngine"_s) : nullptr;
}
QPoint centre(QQuickItem *i) { return i->mapToScene(QPointF(i->width() / 2, i->height() / 2)).toPoint(); }
// The window may build a button anew while this waits (the tab buttons do when the tabs change): look it up again by name then.
void clickItem(QQuickWindow *w, QQuickItem *i)
{
    if (!i)
        return;
    const QString name = i->objectName();
    QPointer<QQuickItem> item(i);
    QPoint last(-1, -1);
    waitFor([&] {
        if (!item)
            item = shown(w, name);
        if (!item)
            return false;
        const QPoint now = centre(item);
        const bool still = now == last;
        last = now;
        QTest::qWait(60);
        return still && item;
    }, 3000);
    if (item)
        QTest::mouseClick(w, Qt::LeftButton, {}, centre(item));
}
QStringList badLogLines()
{
    QStringList bad;
    for (const QString &l : g_log)
        if (l.contains(u"Unable to assign"_s) || l.contains(u"no glyph named"_s))
            bad << l;
    return bad;
}
} // namespace

class TstProjectsDecisions : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    quint16 m_port = 0;
    AppHost *m_host = nullptr;
    QTemporaryDir m_cache;

    QJsonObject control(const QJsonObject &o)
    {
        return jsonObject(httpRaw(m_port, "POST", "/__fake/projects", QJsonDocument(o).toJson(QJsonDocument::Compact)));
    }
    QJsonArray reqs() { return jsonObject(httpRaw(m_port, "GET", "/__fake/projects", {})).value(u"decisions_reqs"_s).toArray(); }
    QString queryString(const QJsonObject &o) const
    {
        const QJsonValue qv = o.value(u"query"_s);
        if (qv.isString())
            return qv.toString();
        if (qv.isObject()) {
            const QJsonObject q = qv.toObject();
            QStringList parts;
            for (auto it = q.begin(); it != q.end(); ++it)
                parts << it.key() + u"="_s + it.value().toVariant().toString();
            parts.sort();
            return parts.join(u"&"_s);
        }
        return {};
    }
    int countReqs(const QString &method, const QString &pathContains, const QString &queryContains = {})
    {
        int n = 0;
        for (const QJsonValue &v : reqs()) {
            const QJsonObject o = v.toObject();
            if (o.value(u"method"_s).toString() != method)
                continue;
            const QString path = o.value(u"path"_s).toString();
            const QString query = queryString(o);
            if (path.contains(pathContains) && (queryContains.isEmpty() || query.contains(queryContains)))
                ++n;
        }
        return n;
    }
    bool waitLoaded(DecisionsEngine &e)
    {
        return waitFor([&] { return !e.loading() && (e.state() == u"ready"_s || e.state() == u"empty"_s || e.state() == u"error"_s || e.state() == u"refused"_s); }, 8000);
    }
    QVariantMap rowAt(DecisionsEngine &e, int i)
    {
        return e.model()->get(i);
    }
    int rowCount(DecisionsEngine &e) { return e.model()->rowCount(); }


    QQuickWindow *openTab(int width, int height, const QString &tab)
    {
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.projects/Main.qml"_s);
        if (!w)
            return nullptr;
        w->resize(width, height);
        w->requestActivate();
        QObject *e = w->findChild<QObject *>(u"engine"_s);
        if (!e || !waitFor([&] { return e->property("state").toString() == u"ready"_s && e->property("readyCount").toInt() > 0; }, 15000))
            return nullptr;
        if (tab != u"board"_s) {
            QQuickItem *tabBtn = nullptr;
            const QString name = width < 700 ? u"pill-"_s + tab : u"tab-"_s + tab;
            if (!waitFor([&] { tabBtn = shown(w, name); return tabBtn != nullptr; }, 8000))
                return w;
            clickItem(w, tabBtn);
        }
        QTest::qWait(400);
        return w;
    }
    QQuickWindow *openDecisions(int width, int height)
    {
        QQuickWindow *w = openTab(width, height, u"decisions"_s);
        if (!w)
            return nullptr;
        waitFor([&] { auto *eng = decisionsEngineOf(w); return eng && eng->property("state").toString() == u"ready"_s; }, 10000);
        QTest::qWait(300);
        return w;
    }
    void pickTab(QQuickWindow *w, const QString &tab)
    {
        QObject *registry = w->findChild<QObject *>(u"tabRegistry"_s);
        if (registry)
            QMetaObject::invokeMethod(registry, "pick", Q_ARG(QVariant, tab));
        QTest::qWait(500);
    }
    int decisionsReqs()
    {
        int n = 0;
        const QJsonArray all = jsonObject(httpRaw(m_port, "GET", "/__fake/projects", {})).value(u"decisions_reqs"_s).toArray();
        for (const QJsonValue &v : all)
            if (v.toObject().value(u"path"_s).toString() == u"/api/decisions"_s)
                ++n;
        return n;
    }
    void shot(QQuickWindow *w, const QString &name)
    {
        const QString dir = qEnvironmentVariable("TAOS_DECISIONS_SHOTS");
        if (dir.isEmpty() || !w)
            return;
        QTest::qWait(350);
        QDir().mkpath(dir);
        const QString variant = qEnvironmentVariable("TAOS_THEME_VARIANT", u"dark"_s);
        const QSize was = w->size();
        const QList<QSize> sizes = name == u"list"_s ? QList<QSize>{was} : QList<QSize>{QSize(1280, 820), QSize(800, 900), QSize(390, 844)};
        for (const QSize &sz : sizes) {
            w->resize(sz);
            QTest::qWait(500);
            w->grabWindow().save(dir + u'/' + name + u"-%1x%2-%3.png"_s.arg(w->width()).arg(w->height()).arg(variant));
        }
        w->resize(was);
        QTest::qWait(300);
    }
    // the row that is chosen now: the one whose "selected" is true
    QString chosenId(QQuickWindow *w)
    {
        QQuickItem *tab = byName(w, u"decisionsTab"_s);
        return tab ? tab->property("selectedId").toString() : QString();
    }

private Q_SLOTS:
    void initTestCase()
    {
        QVERIFY(m_cache.isValid());
        qputenv("TAOS_PROJECTS_CACHE", m_cache.path().toUtf8());
        g_prevHandler = qInstallMessageHandler(logCatcher);
        m_fake = new FakeHost;
        QVERIFY2(m_fake->ok(), "fake projects controller did not start");
        m_port = m_fake->url().port();
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.projects"_s);
        QVERIFY(m_host->waitSignedIn());
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }
    void init()
    {
        control({{u"seed"_s, true}, {u"unreachable"_s, false}, {u"forbid"_s, QJsonArray()}, {u"delay_ms"_s, 0}, {u"fail_next"_s, QJsonValue()}});
    }

    void the_request_carries_the_project_id()
    {
        DecisionsEngine e;
        e.setClient(m_host->session().client());
        e.setProjectId(u"prj-taos"_s);
        e.setActive(true);
        QVERIFY(waitLoaded(e));
        QVERIFY2(countReqs(u"GET"_s, u"/api/decisions"_s, u"project_id=prj-taos"_s) >= 1,
                 "decisions list must include project_id=prj-taos");
        // must not ask with status=pending (that belongs to Overview)
        const QJsonArray r = reqs();
        for (const QJsonValue &v : r) {
            const QJsonObject o = v.toObject();
            const QString path = o.value(u"path"_s).toString();
            const QString query = queryString(o);
            if (path == u"/api/decisions"_s && query.contains(u"project_id=prj-taos"_s))
                QVERIFY2(!query.contains(u"status="_s), "project decisions tab must not request by status");
        }
    }

    void open_ones_come_first()
    {
        DecisionsEngine e;
        e.setClient(m_host->session().client());
        e.setProjectId(u"prj-taos"_s);
        e.setActive(true);
        QVERIFY(waitLoaded(e));
        QCOMPARE(e.state(), u"ready"_s);
        QVERIFY(rowCount(e) >= 5);
        // order: pending, answered, expired, superseded, withdrawn
        QStringList statuses;
        for (int i = 0; i < rowCount(e); ++i)
            statuses << rowAt(e, i).value(u"status"_s).toString();
        auto rank = [](const QString &s) {
            if (s == u"pending"_s) return 0;
            if (s == u"answered"_s) return 1;
            if (s == u"expired"_s) return 2;
            if (s == u"superseded"_s) return 3;
            if (s == u"withdrawn"_s) return 4;
            return 9;
        };
        for (int i = 1; i < statuses.size(); ++i)
            QVERIFY2(rank(statuses.at(i - 1)) <= rank(statuses.at(i)),
                     qPrintable(u"bad order at %1: %2 then %3"_s.arg(i - 1).arg(statuses.at(i - 1), statuses.at(i))));
        QCOMPARE(statuses.first(), u"pending"_s);
        QVERIFY(statuses.contains(u"withdrawn"_s));
    }

    void answers_read_in_words_for_single_several_and_text()
    {
        DecisionsEngine e;
        e.setClient(m_host->session().client());
        e.setProjectId(u"prj-taos"_s);
        e.setActive(true);
        QVERIFY(waitLoaded(e));
        QMap<QString, QString> answers;
        for (int i = 0; i < rowCount(e); ++i) {
            const QVariantMap r = rowAt(e, i);
            answers.insert(r.value(u"id"_s).toString(), r.value(u"answerText"_s).toString());
        }
        QCOMPARE(answers.value(u"dec-answered-single"_s), u"Option A"_s);
        QCOMPARE(answers.value(u"dec-answered-multi"_s), u"Option A, Option B"_s);
        QCOMPARE(answers.value(u"dec-answered-text"_s), u"Ship it Friday"_s);
        // pending has no answer text
        QCOMPARE(answers.value(u"dec-pending"_s), QString());
    }

    void a_decision_event_refreshes()
    {
        DecisionsEngine e;
        e.setClient(m_host->session().client());
        e.setProjectId(u"prj-taos"_s);
        e.setActive(true);
        QVERIFY(waitLoaded(e));
        // Let the shared OS event stream connect before publishing.
        QTest::qWait(300);
        const int before = countReqs(u"GET"_s, u"/api/decisions"_s, u"project_id=prj-taos"_s);
        control({{u"act"_s, u"decision_event"_s}, {u"project_id"_s, u"prj-taos"_s}});
        QVERIFY(waitFor([&] { return countReqs(u"GET"_s, u"/api/decisions"_s, u"project_id=prj-taos"_s) > before; }, 8000));
    }

    void answer_asks_the_launcher_and_a_failure_is_said()
    {
        DecisionsEngine e;
        e.setClient(m_host->session().client());
        e.setProjectId(u"prj-taos"_s);
        e.setActive(true);
        QVERIFY(waitLoaded(e));

        QStringList seenProgram;
        QList<QStringList> seenArgs;
        e.setLauncher([&](const QString &program, const QStringList &args, QString *error) {
            seenProgram << program;
            seenArgs << args;
            if (error)
                error->clear();
            return true;
        });
        QVERIFY(e.openInDecisions());
        QCOMPARE(seenProgram.size(), 1);
        QVERIFY(seenProgram.first().contains(u"taos-decisions"_s));
        QCOMPARE(seenArgs.first(), (QStringList{u"--tab=pending"_s}));
        QVERIFY(e.actionError().isEmpty());

        e.setLauncher([&](const QString &, const QStringList &, QString *error) {
            if (error)
                *error = u"not found"_s;
            return false;
        });
        QVERIFY(!e.openInDecisions());
        QVERIFY2(!e.actionError().isEmpty(), "a failed launch must be reported plainly");
        QVERIFY(e.actionError().contains(u"Decisions"_s) || e.actionError().contains(u"open"_s) || e.actionError().contains(u"start"_s));
    }

    void rows_show_question_agent_and_state()
    {
        // the real page, not only the engine: the first row names the seeded question
        QQuickWindow *w = openDecisions(1280, 820);
        QVERIFY(w);
        QQuickItem *first = shown(w, u"decisionRow-dec-pending"_s);
        QVERIFY2(first, "the first decision row is not shown");
        QAccessibleInterface *iface = QAccessible::queryAccessibleInterface(first);
        const QString name = iface ? iface->text(QAccessible::Name) : QString();
        QVERIFY2(name.contains(u"Should we ship the export button"_s), qPrintable(u"first row accessible name: "_s + name));
        QVERIFY2(name.contains(u"@taOS-dev"_s), qPrintable(u"first row accessible name lacks who asked: "_s + name));
        QVERIFY2(name.contains(u"Open"_s), qPrintable(u"first row accessible name lacks the state: "_s + name));
    }

    void no_qml_warnings_on_the_page_data()
    {
        QTest::addColumn<int>("width");
        QTest::addColumn<int>("height");
        QTest::newRow("1280") << 1280 << 820;
        QTest::newRow("800") << 800 << 900;
        QTest::newRow("390") << 390 << 844;
    }
    void no_qml_warnings_on_the_page()
    {
        QFETCH(int, width);
        QFETCH(int, height);
        g_log.clear();
        QQuickWindow *w = openDecisions(width, height);
        QVERIFY(w);
        QVERIFY2(shown(w, u"decisionRow-dec-pending"_s), "the Decisions tab shows no rows");
        if (QQuickItem *row = shown(w, u"decisionRow-dec-answered-text"_s)) {
            clickItem(w, row);
            QTest::qWait(400);
        }
        const QStringList bad = badLogLines();
        QVERIFY2(bad.isEmpty(), qPrintable(bad.join(u"\n"_s)));
    }

    void arrows_move_through_the_list()
    {
        QQuickWindow *w = openDecisions(1280, 820);
        QVERIFY(w);
        QQuickItem *list = shown(w, u"decisionsListView"_s);
        QVERIFY(list);
        QQuickItem *first = shown(w, u"decisionRow-dec-pending"_s);
        QVERIFY(first);
        clickItem(w, first);
        QTRY_COMPARE(chosenId(w), u"dec-pending"_s);
        first->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_Down);
        QTRY_VERIFY(chosenId(w) != u"dec-pending"_s && !chosenId(w).isEmpty());
        const QString second = chosenId(w);
        QQuickItem *row = shown(w, u"decisionRow-"_s + second);
        QVERIFY(row);
        QVERIFY2(row->property("selected").toBool(), "the row Down moved to is not marked as chosen");
        QTest::keyClick(w, Qt::Key_Up);
        QTRY_COMPARE(chosenId(w), u"dec-pending"_s);
        // Up at the top stays at the top
        QTest::keyClick(w, Qt::Key_Up);
        QTest::qWait(200);
        QCOMPARE(chosenId(w), u"dec-pending"_s);
    }

    void opening_and_closing_ten_times_leaves_no_listener()
    {
        // with the default client, as in the app: no setClient
        // close the window an earlier test left open, so only this engine can ask
        m_host->unload();
        // the tab stays loaded while another tab is shown, so one engine is opened and closed ten times
        DecisionsEngine e;
        for (int i = 0; i < 10; ++i) {
            e.setProjectId(u"prj-taos"_s);
            e.setActive(true);
            QVERIFY(waitLoaded(e));
            e.setActive(false);
        }
        e.setProjectId(u"prj-taos"_s);
        e.setActive(true);
        QVERIFY(waitLoaded(e));
        QTest::qWait(300);
        const int before = decisionsReqs();
        QVERIFY(QMetaObject::invokeMethod(Taos::defaultClient(), "credentialsChanged"));
        QVERIFY(waitFor([&] { return decisionsReqs() > before; }, 8000));
        QTest::qWait(1500);
        QCOMPARE(decisionsReqs() - before, 1);
    }

    void a_withdrawn_one_shows_its_reason()
    {
        DecisionsEngine e;
        e.setClient(m_host->session().client());
        e.setProjectId(u"prj-taos"_s);
        e.setActive(true);
        QVERIFY(waitLoaded(e));
        QCOMPARE(rowCount(e), 7);
        int withdrawnIdx = -1;
        for (int i = 0; i < rowCount(e); ++i) {
            if (rowAt(e, i).value(u"status"_s).toString() == u"withdrawn"_s) {
                withdrawnIdx = i;
                break;
            }
        }
        QVERIFY2(withdrawnIdx >= 0, "seeded withdrawn decision must exist");
        const QVariantMap &row = rowAt(e, withdrawnIdx);
        QVERIFY2(row.value(u"withdrawReason"_s).toString().length() > 0, "withdrawn row must have withdrawReason");
    }

    void the_page_opens_and_shows_the_rows_data()
    {
        QTest::addColumn<int>("width");
        QTest::addColumn<int>("height");
        QTest::newRow("1280") << 1280 << 820;
        QTest::newRow("800") << 800 << 900;
        QTest::newRow("390") << 390 << 844;
    }
    void the_page_opens_and_shows_the_rows()
    {
        QFETCH(int, width);
        QFETCH(int, height);
        QQuickWindow *w = openDecisions(width, height);
        QVERIFY2(w, "the Projects window did not open");
        QQuickItem *tab = byName(w, u"decisionsTab"_s);
        QVERIFY2(tab, "the Decisions tab did not load");
        QVERIFY2(tab->isVisible(), "the Decisions tab is not shown");
        QObject *eng = decisionsEngineOf(w);
        QVERIFY2(eng, "the Decisions engine is missing");
        QCOMPARE(eng->property("state").toString(), u"ready"_s);
        QVERIFY2(waitFor([&] { return shownRows(w).size() >= 5; }, 5000),
                 qPrintable(u"the Decisions tab shows %1 rows, expected at least 5"_s.arg(shownRows(w).size())));
        QVERIFY2(shown(w, u"decisionRow-dec-pending"_s), "the open decision row is not shown");
        shot(w, u"list-%1x%2"_s.arg(width).arg(height));
    }

    void down_and_up_move_the_choice()
    {
        QQuickWindow *w = openDecisions(1280, 820);
        QVERIFY(w);
        QVERIFY2(shownRows(w).size() >= 5, "the Decisions tab shows no rows");
        QQuickItem *list = shown(w, u"decisionsListView"_s);
        QVERIFY(list);
        QQuickItem *first = shown(w, u"decisionRow-dec-pending"_s);
        QVERIFY(first);
        first->forceActiveFocus();
        QTRY_VERIFY(first->hasActiveFocus());
        const QList<QQuickItem *> rows = shownRows(w);
        QStringList order;
        for (QQuickItem *r : rows)
            order << r->objectName().mid(QString(u"decisionRow-"_s).size());
        // Down from the first row moves to the second, and the choice follows
        QTest::keyClick(w, Qt::Key_Down);
        QTest::qWait(300);
        QTRY_COMPARE(chosenId(w), order.at(1));
        QCOMPARE(list->property("currentIndex").toInt(), 1);
        QTest::keyClick(w, Qt::Key_Down);
        QTRY_COMPARE(chosenId(w), order.at(2));
        QCOMPARE(list->property("currentIndex").toInt(), 2);
        QTest::keyClick(w, Qt::Key_Up);
        QTRY_COMPARE(chosenId(w), order.at(1));
        QCOMPARE(list->property("currentIndex").toInt(), 1);
        // after a click on another row, Down carries on from that row
        QQuickItem *fourth = rows.at(3);
        clickItem(w, fourth);
        QTRY_COMPARE(chosenId(w), order.at(3));
        fourth->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_Down);
        QTRY_COMPARE(chosenId(w), order.at(4));
        QCOMPARE(list->property("currentIndex").toInt(), 4);
    }

    void a_refresh_keeps_the_place()
    {
        control({{u"decisions"_s, QJsonObject{{u"many"_s, 30}}}});
        QQuickWindow *w = openDecisions(1280, 820);
        QVERIFY(w);
        QVERIFY2(shownRows(w).size() >= 5, "the Decisions tab shows no rows");
        QQuickItem *list = shown(w, u"decisionsListView"_s);
        QVERIFY(list);
        // choose a row further down and scroll so that it is in view but not at the top
        QVERIFY2(byName(w, u"decisionRow-dec-more-04"_s), "the extra rows are not there");
        if (QQuickItem *target = byName(w, u"decisionRow-dec-more-04"_s))
            list->setProperty("contentY", list->property("contentY").toReal() + target->mapToItem(list, QPointF(0, 0)).y() - 150);
        QTest::qWait(300);
        QQuickItem *row = shown(w, u"decisionRow-dec-more-04"_s);
        QVERIFY2(row, "the extra row could not be brought into view");
        clickItem(w, row);
        QTRY_COMPARE(chosenId(w), u"dec-more-04"_s);
        row->forceActiveFocus();
        QTRY_VERIFY(row->hasActiveFocus());
        list->setProperty("contentY", 260.0);
        QTest::qWait(200);
        const qreal y = list->property("contentY").toReal();
        QVERIFY2(y > 100, qPrintable(u"the list did not scroll, contentY %1"_s.arg(y)));
        QQuickItem *focused = w->activeFocusItem();
        QVERIFY(focused);

        // the same rows again, as a notification brings them
        int before = decisionsReqs();
        control({{u"act"_s, u"decision_event"_s}, {u"project_id"_s, u"prj-taos"_s}});
        QVERIFY(waitFor([&] { return decisionsReqs() > before; }, 8000));
        QTest::qWait(800);
        QVERIFY2(qAbs(list->property("contentY").toReal() - y) < 1.0,
                 qPrintable(u"the same rows again moved the list from %1 to %2"_s.arg(y).arg(list->property("contentY").toReal())));
        QCOMPARE(chosenId(w), u"dec-more-04"_s);
        QVERIFY2(w->activeFocusItem() == focused && focused->hasActiveFocus(), "the same rows again lost the focus");

        // the rows change: one more open decision at the top
        before = decisionsReqs();
        control({{u"decisions"_s, QJsonObject{{u"add"_s, u"dec-newer"_s}}}, {u"act"_s, u"decision_event"_s}});
        QVERIFY(waitFor([&] { return decisionsReqs() > before; }, 8000));
        QTest::qWait(800);
        QTest::qWait(800);
        // the new row is above the view, so it may not be built: look in the tab's rows
        const auto hasNewer = [&] {
            for (const QVariant &v : byName(w, u"decisionsTab"_s)->property("visibleRowsCache").toList())
                if (v.toMap().value(u"id"_s).toString() == u"dec-newer"_s)
                    return true;
            return false;
        };
        QVERIFY2(waitFor(hasNewer, 5000), "the new decision did not arrive");
        QTRY_COMPARE(byName(w, u"decisionsTab"_s)->property("visibleRowsCache").toList().first().toMap().value(u"id"_s).toString(), u"dec-newer"_s);
        QCOMPARE(chosenId(w), u"dec-more-04"_s);
        QQuickItem *kept = byName(w, u"decisionRow-dec-more-04"_s);
        QVERIFY(kept);
        QVERIFY2(kept->hasActiveFocus(), "the focus left the chosen row when the rows changed");
        const qreal rowY = kept->mapToItem(list, QPointF(0, 0)).y();
        QVERIFY2(rowY >= -1 && rowY + kept->height() <= list->height() + 1,
                 qPrintable(u"the chosen row is out of view after the rows changed, y %1"_s.arg(rowY)));
    }

    void escape_is_left_alone_on_another_tab()
    {
        QQuickWindow *w = openDecisions(1280, 820);
        QVERIFY(w);
        QObject *eng = decisionsEngineOf(w);
        QVERIFY(eng);
        QQuickItem *search = shown(w, u"decisionsSearch"_s);
        QVERIFY2(search, "the Decisions search is not shown");

        // on the tab, Escape clears an action message
        QVERIFY(QMetaObject::invokeMethod(eng, "openInDecisions"));
        QVERIFY2(waitFor([&] { return shown(w, u"decisionsActionError"_s) != nullptr; }, 3000), "no action message to close");
        search->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_Escape);
        QVERIFY2(waitFor([&] { return eng->property("actionError").toString().isEmpty(); }, 3000), "Escape on the tab did not clear the message");

        // the same message, then another tab: Escape there must not reach the Decisions tab
        QVERIFY(QMetaObject::invokeMethod(eng, "openInDecisions"));
        QVERIFY(!eng->property("actionError").toString().isEmpty());
        pickTab(w, u"files"_s);
        QQuickItem *tab = byName(w, u"decisionsTab"_s);
        QVERIFY(tab);
        QVERIFY2(!tab->property("active").toBool(), "the Decisions tab is still active");
        QTest::keyClick(w, Qt::Key_Escape);
        QTest::qWait(400);
        QVERIFY2(!eng->property("actionError").toString().isEmpty(), "Escape on another tab was taken by the Decisions tab");

        // back on the tab, Escape with nothing to close is left alone: the search keeps its text
        pickTab(w, u"decisions"_s);
        QTest::keyClick(w, Qt::Key_Escape);
        QVERIFY2(waitFor([&] { return eng->property("actionError").toString().isEmpty(); }, 3000), "Escape on the tab did not clear the message");
        search = shown(w, u"decisionsSearch"_s);
        QVERIFY(search);
        search->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_Z);
        QTRY_COMPARE(search->property("text").toString(), u"z"_s);
        // move the focus away from the search, so Escape has nothing to close
        if (QQuickItem *refresh = shown(w, u"decisionsRefresh"_s))
            refresh->forceActiveFocus();
        QTest::keyClick(w, Qt::Key_Escape);
        QTest::qWait(300);
        QCOMPARE(search->property("text").toString(), u"z"_s);
    }

    void a_failed_refresh_keeps_the_rows()
    {
        QQuickWindow *w = openDecisions(1280, 820);
        QVERIFY(w);
        const int rowsBefore = shownRows(w).size();
        QVERIFY2(rowsBefore >= 5, "the Decisions tab shows no rows");
        control({{u"decisions"_s, QJsonObject{{u"fail_next"_s, QJsonObject{{u"status"_s, 500}, {u"error"_s, u"internal kaboom"_s}}}}}});
        QQuickItem *refresh = shown(w, u"decisionsRefresh"_s);
        QVERIFY(refresh);
        clickItem(w, refresh);
        QObject *eng = decisionsEngineOf(w);
        QVERIFY(eng);
        QVERIFY(waitFor([&] { return !eng->property("loading").toBool(); }, 8000));
        QTest::qWait(500);
        QCOMPARE(eng->property("state").toString(), u"ready"_s);
        QVERIFY2(shownRows(w).size() == rowsBefore, "a failed refresh took the rows away");
        QVERIFY2(!shown(w, u"decisionsRetry"_s), "a failed refresh showed the error page over the rows");
        QQuickItem *line = shown(w, u"decisionsRefreshNotice"_s);
        QVERIFY2(line, "a failed refresh shows no line above the rows");
        QVERIFY2(!line->property("text").toString().contains(u"kaboom"_s), "the line shows the controller's text");
        shot(w, u"refresh-failed"_s);

        // a refresh that works takes the line away again
        clickItem(w, refresh);
        QVERIFY(waitFor([&] { return !eng->property("loading").toBool(); }, 8000));
        QTRY_VERIFY(!shown(w, u"decisionsRefreshNotice"_s));

        // with no rows, a failed load shows the error page, in plain words that are not cut off
        control({{u"seed"_s, true}});
        for (const QString &f : QDir(m_cache.path()).entryList({u"*.json"_s}))
            QFile::remove(m_cache.path() + u'/' + f);
        control({{u"decisions"_s, QJsonObject{{u"fail_all"_s, QJsonObject{{u"status"_s, 500}, {u"error"_s, u"internal kaboom, and a long explanation of what went wrong on the controller side"_s}}}}}});
        w = openDecisions(390, 844);
        QVERIFY(w);
        eng = decisionsEngineOf(w);
        QVERIFY(eng);
        QTRY_COMPARE(eng->property("state").toString(), u"error"_s);
        QVERIFY(shown(w, u"decisionsRetry"_s));
        QQuickItem *tab = byName(w, u"decisionsTab"_s);
        QStringList texts;
        findItem(tab, [&](QQuickItem *i) {
            if (i->isVisible() && i->property("text").isValid())
                texts << i->property("text").toString();
            return false;
        });
        const QString all = texts.join(u" | "_s);
        QVERIFY2(!all.contains(u"kaboom"_s), qPrintable(u"the error page shows the controller's text: "_s + all));
        findItem(tab, [&](QQuickItem *i) {
            if (i->isVisible() && i->property("truncated").isValid() && i->property("text").toString().size() > 20)
                [&] { QVERIFY2(!i->property("truncated").toBool(), qPrintable(u"cut off: "_s + i->property("text").toString())); }();
            return false;
        });
        shot(w, u"error-empty"_s);
    }

    void a_new_project_ends_the_loading()
    {
        DecisionsEngine e;
        e.setClient(m_host->session().client());
        e.setProjectId(u"prj-taos"_s);
        control({{u"decisions"_s, QJsonObject{{u"delay_ms"_s, 1500}}}});
        e.setActive(true);
        QVERIFY(waitFor([&] { return decisionsReqs() >= 1; }, 5000));
        QVERIFY(e.loading());
        e.setActive(false);
        e.setProjectId(u"prj-site"_s);
        QTest::qWait(2500);
        QVERIFY2(!e.loading(), "loading stayed true after the project changed while the tab was not active");
    }

    void the_page_starts_clean_data()
    {
        QTest::addColumn<int>("width");
        QTest::addColumn<int>("height");
        QTest::newRow("1280") << 1280 << 820;
        QTest::newRow("800") << 800 << 900;
        QTest::newRow("390") << 390 << 844;
    }
    void the_page_starts_clean()
    {
        QFETCH(int, width);
        QFETCH(int, height);
        g_log.clear();
        QQuickWindow *w = openDecisions(width, height);
        QVERIFY(w);
        QVERIFY2(byName(w, u"decisionsTab"_s), "the Decisions tab did not load");
        // open a row so the detail pane is built too
        if (QQuickItem *row = shown(w, u"decisionRow-dec-pending"_s)) {
            clickItem(w, row);
            QTest::qWait(400);
        }
        QTest::qWait(300);
        const QStringList bad = badLogLines();
        QVERIFY2(bad.isEmpty(), qPrintable(bad.join(u"\n"_s)));
    }

    void an_agent_stored_as_an_id_is_shown_by_name()
    {
        control({{u"decisions"_s, QJsonObject{{u"askers"_s, true}}}});
        DecisionsEngine e;
        e.setClient(m_host->session().client());
        e.setProjectId(u"prj-taos"_s);
        e.setActive(true);
        QVERIFY(waitLoaded(e));
        QTRY_VERIFY_WITH_TIMEOUT([&] {
            for (int i = 0; i < rowCount(e); ++i) {
                const QVariantMap r = rowAt(e, i);
                if (r.value(u"id"_s).toString() == u"dec-asker-named"_s
                    && r.value(u"agentHandle"_s).toString() == u"taOS dev"_s)
                    return true;
            }
            return false;
        }(), 5000);
        QMap<QString, QVariantMap> rows;
        for (int i = 0; i < rowCount(e); ++i) {
            const QVariantMap r = rowAt(e, i);
            rows.insert(r.value(u"id"_s).toString(), r);
        }
        QVERIFY(rows.contains(u"dec-asker-unknown"_s));
        QCOMPARE(rows.value(u"dec-asker-named"_s).value(u"agentHandle"_s).toString(), u"taOS dev"_s);
        const QVariantList notes = rows.value(u"dec-asker-named"_s).value(u"notes"_s).toList();
        QCOMPARE(notes.size(), 1);
        QCOMPARE(notes.first().toMap().value(u"author"_s).toString(), u"hognek"_s);
        // an id the registry does not name is never shown as the id
        QCOMPARE(rows.value(u"dec-asker-unknown"_s).value(u"agentHandle"_s).toString(), u"Unknown"_s);
        QCOMPARE(rows.value(u"dec-asker-unknown"_s).value(u"withdrawnBy"_s).toString(), u"Unknown"_s);
        // handles stay as they were
        QCOMPARE(rows.value(u"dec-pending"_s).value(u"agentHandle"_s).toString(), u"@taOS-dev"_s);
        QCOMPARE(rows.value(u"dec-answered-single"_s).value(u"agentHandle"_s).toString(), u"@taos-agent"_s);
    }

    void an_answer_that_is_no_text_is_shown()

    {
        control({{u"decisions"_s, QJsonObject{{u"answers"_s, true}}}});
        DecisionsEngine e;
        e.setClient(m_host->session().client());
        e.setProjectId(u"prj-taos"_s);
        e.setActive(true);
        QVERIFY(waitLoaded(e));
        QMap<QString, QString> answers;
        for (int i = 0; i < rowCount(e); ++i) {
            const QVariantMap r = rowAt(e, i);
            answers.insert(r.value(u"id"_s).toString(), r.value(u"answerText"_s).toString());
        }
        QVERIFY(answers.contains(u"dec-answer-number"_s));
        QCOMPARE(answers.value(u"dec-answer-number"_s), u"3"_s);
        QCOMPARE(answers.value(u"dec-answer-true"_s), u"Yes"_s);
        QCOMPARE(answers.value(u"dec-answer-false"_s), u"No"_s);
        // the text answers stay as they were
        QCOMPARE(answers.value(u"dec-answered-single"_s), u"Option A"_s);

        QQuickWindow *w = openDecisions(1280, 820);
        QVERIFY(w);
        QQuickItem *row = shown(w, u"decisionRow-dec-answer-false"_s);
        if (!row)
            row = byName(w, u"decisionRow-dec-answer-false"_s);
        QVERIFY2(row, "the decision answered with false is not listed");
        if (QQuickItem *list = shown(w, u"decisionsListView"_s)) {
            QMetaObject::invokeMethod(list, "positionViewAtIndex", Q_ARG(int, 9), Q_ARG(int, 4));
            QTest::qWait(300);
        }
        row = shown(w, u"decisionRow-dec-answer-false"_s);
        QVERIFY2(row, "the decision answered with false is not in view");
        clickItem(w, row);
        QTest::qWait(300);
        QQuickItem *answer = shown(w, u"decisionAnswer"_s);
        QVERIFY(answer);
        QCOMPARE(answer->property("text").toString(), u"No"_s);
    }
};

QTEST_MAIN(TstProjectsDecisions)
#include "tst_projects_decisions.moc"
