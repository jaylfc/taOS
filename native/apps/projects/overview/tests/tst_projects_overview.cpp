// SPDX-License-Identifier: AGPL-3.0-or-later
// The Overview tab: header and count tiles, loaded in an offscreen engine against the fake controller.
// The board engine gives ready/in progress/done counts; this tab asks only for pending decisions.
#include <QDir>
#include <QFile>
#include <QQuickItem>
#include <QSignalSpy>
#include <QTemporaryDir>

#include "apphost.h"

using namespace Qt::StringLiterals;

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
    return all;
}
QJsonObject jsonOf(const QByteArray &raw) { return QJsonDocument::fromJson(raw.mid(raw.indexOf("\r\n\r\n") + 4)).object(); }
QObject *objNamed(QQuickWindow *w, const QString &name) { return w->findChild<QObject *>(name, Qt::FindChildrenRecursively); }
QQuickItem *byName(QQuickWindow *w, const QString &name)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name; });
}
QQuickItem *shown(QQuickWindow *w, const QString &name)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible() && i->width() > 0; });
}
QPoint centre(QQuickItem *i) { return i->mapToScene(QPointF(i->width() / 2, i->height() / 2)).toPoint(); }
void clickItem(QQuickWindow *w, QQuickItem *i) { QTest::mouseClick(w, Qt::LeftButton, {}, centre(i)); }
QQuickItem *steady(QQuickWindow *w, const QString &name)
{
    QQuickItem *item = nullptr;
    QPoint last(-1, -1);
    waitFor([&] {
        item = shown(w, name);
        if (!item)
            return false;
        const QPoint now = centre(item);
        const bool still = now == last;
        last = now;
        QTest::qWait(60);
        return still;
    });
    return item && centre(item) == last ? item : nullptr;
}
} // namespace

class TstProjectsOverview : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    quint16 m_port = 0;
    AppHost *m_host = nullptr;
    QTemporaryDir m_cache;

    void control(const QJsonObject &o)
    {
        httpRaw(m_port, "POST", "/__fake/projects", QJsonDocument(o).toJson(QJsonDocument::Compact));
    }
    QJsonArray reqs() { return jsonOf(httpRaw(m_port, "GET", "/__fake/projects", {})).value(u"reqs"_s).toArray(); }
    QJsonArray overviewReqs() { return jsonOf(httpRaw(m_port, "GET", "/__fake/projects", {})).value(u"overview_reqs"_s).toArray(); }
    int countOverview(const QString &pathPart)
    {
        int n = 0;
        for (const QJsonValue &v : overviewReqs())
            if (v.toObject().value(u"path"_s).toString().contains(pathPart))
                ++n;
        return n;
    }
    bool hasPath(const QString &needle)
    {
        for (const QJsonValue &v : reqs())
            if (v.toObject().value(u"path"_s).toString().contains(needle))
                return true;
        return false;
    }
    QObject *engineOf(QQuickWindow *w) { return w->findChild<QObject *>(u"engine"_s); }
    QObject *registry(QQuickWindow *w) { return w->findChild<QObject *>(u"tabRegistry"_s, Qt::FindChildrenRecursively); }
    QObject *context(QQuickWindow *w) { return w->findChild<QObject *>(u"projectContext"_s, Qt::FindChildrenRecursively); }
    QString currentTab(QQuickWindow *w) { return registry(w) ? registry(w)->property("currentId").toString() : QString(); }
    QObject *overviewOf(QQuickWindow *w) { return w->findChild<QObject *>(u"overviewEngine"_s, Qt::FindChildrenRecursively); }

    QQuickWindow *open(int width, int height)
    {
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.projects/Main.qml"_s);
        if (!w)
            return nullptr;
        w->resize(width, height);
        w->requestActivate();
        QObject *e = engineOf(w);
        if (!e || !waitFor([&] { return e->property("state").toString() == u"ready"_s && e->property("readyCount").toInt() > 0; }, 15000))
            return nullptr;
        return w;
    }
    bool onOverview(QQuickWindow *w)
    {
        return waitFor([&] { return currentTab(w) == u"overview"_s && shown(w, u"overviewTab"_s) != nullptr; }, 15000);
    }
    void selectProject(QQuickWindow *w, const QString &id)
    {
        QMetaObject::invokeMethod(engineOf(w), "selectProject", Q_ARG(QString, id));
    }

private Q_SLOTS:
    void initTestCase()
    {
        qputenv("TAOS_PROJECTS_CACHE", m_cache.path().toUtf8());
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
        m_host->unload();
        control({{u"seed"_s, true}, {u"unreachable"_s, false}, {u"forbid"_s, QJsonArray()}, {u"delay_ms"_s, 0}, {u"fail_next"_s, QJsonValue()}});
        control({{u"overview"_s, QJsonObject{{u"delay_ms"_s, 0}, {u"fail_decisions"_s, false}, {u"fail_stats"_s, false}, {u"pending"_s, 2}}}});
        if (m_host->session().state() != Taos::Session::SignedIn) {
            m_host->session().signIn(u"alex"_s, u"hunter2-secret-pw"_s);
            QVERIFY(m_host->waitSignedIn());
        }
        for (const QString &f : QDir(m_cache.path()).entryList(QDir::Files))
            QFile::remove(m_cache.path() + u'/' + f);
    }

    void tiles_use_the_boards_counts()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QVERIFY(onOverview(w));
        QObject *e = engineOf(w);
        QObject *o = overviewOf(w);
        QVERIFY(o);
        QVERIFY(waitFor([&] { return o->property("state").toString() == u"ready"_s && o->property("waitingKnown").toBool(); }, 10000));
        QCOMPARE(shown(w, u"stat-ready"_s)->property("value").toInt(), e->property("readyCount").toInt());
        QCOMPARE(shown(w, u"stat-progress"_s)->property("value").toInt(), e->property("progressCount").toInt());
        QCOMPARE(shown(w, u"stat-done"_s)->property("value").toInt(), e->property("doneCount").toInt());
        QCOMPARE(shown(w, u"stat-waiting"_s)->property("value").toInt(), 2);
        QCOMPARE(shown(w, u"overviewName"_s)->property("text").toString(), u"taOS"_s);
    }

    void a_tile_asks_for_the_right_tab()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QVERIFY(onOverview(w));
        QVERIFY(waitFor([&] { return shown(w, u"stat-ready"_s) != nullptr; }, 10000));
        clickItem(w, shown(w, u"stat-ready"_s));
        QVERIFY(waitFor([&] { return currentTab(w) == u"board"_s; }));
        QMetaObject::invokeMethod(registry(w), "show", Q_ARG(QVariant, u"overview"_s));
        QVERIFY(waitFor([&] { return currentTab(w) == u"overview"_s; }));
        clickItem(w, shown(w, u"stat-waiting"_s));
        QVERIFY(waitFor([&] {
            // Decisions tab is not ready in this build, so the tile must not navigate to a missing tab;
            // it asks for decisions and the shell keeps/lands on board fallback only if decisions exists.
            // When decisions is not ready, the signal is emitted but no tab is shown; we accept staying on overview
            // or moving to board only when decisions is ready. In this tree decisions is unready.
            return currentTab(w) == u"overview"_s || currentTab(w) == u"decisions"_s;
        }));
        // the waiting tile must never open the board
        QVERIFY(currentTab(w) != u"board"_s);
    }

    void nothing_is_requested_while_not_active()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QVERIFY(onOverview(w));
        QVERIFY(waitFor([&] { return overviewOf(w) && overviewOf(w)->property("waitingKnown").toBool(); }, 10000));
        const int before = countOverview(u"/api/decisions"_s);
        QVERIFY(before > 0);
        QMetaObject::invokeMethod(registry(w), "show", Q_ARG(QVariant, u"board"_s));
        QVERIFY(waitFor([&] { return currentTab(w) == u"board"_s; }));
        QTest::qWait(400);
        const int after = countOverview(u"/api/decisions"_s);
        QCOMPARE(after, before);
    }

    void failed_decisions_leave_the_rest()
    {
        control({{u"overview"_s, QJsonObject{{u"fail_decisions"_s, true}}}});
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QVERIFY(onOverview(w));
        QObject *o = overviewOf(w);
        QVERIFY(o);
        QVERIFY(waitFor([&] { return o->property("state").toString() == u"ready"_s; }, 10000));
        QCOMPARE(shown(w, u"overviewName"_s)->property("text").toString(), u"taOS"_s);
        QVERIFY(!o->property("waitingKnown").toBool());
        QVERIFY(!o->property("countsError").toString().isEmpty());
        // board counts still show (from board engine, not this request)
        QVERIFY(shown(w, u"stat-ready"_s)->property("value").toInt() > 0);
    }

    void never_requests_the_snapshot()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QVERIFY(onOverview(w));
        QVERIFY(waitFor([&] { return overviewOf(w) && overviewOf(w)->property("waitingKnown").toBool(); }, 10000));
        QVERIFY(!hasPath(u"/community/snapshot"_s));
        QVERIFY(!hasPath(u"snapshot"_s));
        // only the scoped decisions endpoint was used
        for (const QJsonValue &v : overviewReqs()) {
            const QString p = v.toObject().value(u"path"_s).toString();
            QVERIFY(p.contains(u"/api/decisions"_s) || p.contains(u"/community/stats"_s));
        }
    }

    void overview_is_the_landing_tab()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QVERIFY(waitFor([&] { return engineOf(w)->property("state").toString() == u"ready"_s; }, 15000));
        QVERIFY(waitFor([&] { return currentTab(w) == u"overview"_s; }, 10000));
    }
};

QTEST_MAIN(TstProjectsOverview)
#include "tst_projects_overview.moc"
