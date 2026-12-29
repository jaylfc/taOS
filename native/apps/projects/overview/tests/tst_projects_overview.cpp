// SPDX-License-Identifier: AGPL-3.0-or-later
// The Overview tab: header and count tiles, loaded in an offscreen engine against the fake controller.
// The board engine gives ready/in progress/done counts; this tab asks only for pending decisions.
#include <QDir>
#include <QFile>
#include <QQuickItem>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <functional>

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
    QObject *overviewOf(QQuickWindow *w)
    {
        // the tab pages are lent to the layout on screen, so the engine is found under the page, not as a child of the window
        QQuickItem *tab = byName(w, u"overviewTab"_s);
        if (QObject *o = tab ? tab->findChild<QObject *>(u"overviewEngine"_s) : nullptr)
            return o;
        return w->findChild<QObject *>(u"overviewEngine"_s, Qt::FindChildrenRecursively);
    }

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


    // ---- tsk-yswt3z ----
    QList<QQuickItem *> allNamed(QQuickWindow *w, const QString &name)
    {
        QList<QQuickItem *> out;
        std::function<void(QQuickItem *)> walk = [&](QQuickItem *i) {
            if (i->objectName() == name)
                out << i;
            for (QQuickItem *c : i->childItems())
                walk(c);
        };
        walk(w->contentItem());
        return out;
    }
    QList<QQuickItem *> visibleNamed(QQuickWindow *w, const QString &name)
    {
        QList<QQuickItem *> out;
        for (QQuickItem *i : allNamed(w, name))
            if (i->isVisible() && i->width() > 0 && i->height() > 0)
                out << i;
        return out;
    }
    QQuickWindow *openOverview(int width, int height)
    {
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.projects/Main.qml"_s);
        if (!w)
            return nullptr;
        w->resize(width, height);
        QTest::qWait(300);
        w->requestActivate();
        QObject *e = engineOf(w);
        if (!e || !waitFor([&] { return e->property("state").toString() == u"ready"_s && e->property("readyCount").toInt() > 0; }, 15000))
            return nullptr;
        if (!waitFor([&] { return currentTab(w) == u"overview"_s; }, 10000))
            return nullptr;
        return w;
    }
    bool decisionsReady(QQuickWindow *w)
    {
        QObject *d = registry(w) ? registry(w)->property("decisions").value<QObject *>() : nullptr;
        return d && d->property("ready").toBool();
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
        QCOMPARE(shown(w, u"statTile-ready"_s)->property("value").toInt(), e->property("readyCount").toInt());
        QCOMPARE(shown(w, u"statTile-progress"_s)->property("value").toInt(), e->property("progressCount").toInt());
        QCOMPARE(shown(w, u"statTile-done"_s)->property("value").toInt(), e->property("doneCount").toInt());
        QCOMPARE(shown(w, u"statTile-waiting"_s)->property("value").toInt(), 2);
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
        // The waiting tile asks for Decisions when that tab is ready; the shell ignores a tab that is not
        // ready, so otherwise it asks for the board.
        const QString want = decisionsReady(w) ? u"decisions"_s : u"board"_s;
        QVERIFY2(waitFor([&] { return currentTab(w) == want; }), qPrintable(u"went to %1, expected %2"_s.arg(currentTab(w), want)));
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
        // the decisions answer can come after the project answer that makes the state ready
        QVERIFY(waitFor([&] { return !o->property("countsError").toString().isEmpty(); }, 10000));
        // board counts still show (from board engine, not this request)
        QVERIFY(shown(w, u"statTile-ready"_s)->property("value").toInt() > 0);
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
    void the_page_loads_in_all_three_widths()
    {
        const QList<QPair<int, int>> sizes{{1280, 820}, {800, 900}, {390, 844}};
        for (const auto &s : sizes) {
            m_host->unload();
            QQuickWindow *w = openOverview(s.first, s.second);
            QVERIFY2(w, qPrintable(u"the app did not open at %1 wide"_s.arg(s.first)));
            QVERIFY2(waitFor([&] { return shown(w, u"overviewTab"_s) != nullptr; }, 10000),
                     qPrintable(u"the Overview page did not load at %1 wide"_s.arg(s.first)));
            QVERIFY2(waitFor([&] { return visibleNamed(w, u"overviewTiles"_s).size() == 1; }, 10000),
                     qPrintable(u"%1 overviewTiles objects shown at %2 wide, expected one"_s
                                    .arg(visibleNamed(w, u"overviewTiles"_s).size()).arg(s.first)));
            QCOMPARE(allNamed(w, u"overviewTiles"_s).size(), 1);
            QCOMPARE(allNamed(w, u"overviewHeader"_s).size(), 1);
            QVERIFY(waitFor([&] { return shown(w, u"overviewName"_s) && shown(w, u"overviewName"_s)->property("text").toString() == u"taOS"_s; }, 10000));
            for (const QString &t : {u"ready"_s, u"progress"_s, u"done"_s, u"waiting"_s})
                QCOMPARE(visibleNamed(w, u"statTile-"_s + t).size(), 1);
            // two columns only on a wide window; one column on a phone and in the middle width
            QQuickItem *grid = allNamed(w, u"overviewGrid"_s).value(0);
            QVERIFY2(grid, "no overviewGrid");
            QCOMPARE(grid->property("columns").toInt(), s.first >= 900 ? 2 : 1);
            // nothing runs past the right edge
            QQuickItem *tiles = visibleNamed(w, u"overviewTiles"_s).first();
            const qreal right = tiles->mapToScene(QPointF(tiles->width(), 0)).x();
            QVERIFY(right <= w->width() + 0.5);
            // On a wide window the side column is the people card, not an empty hole.
            // The outer margin on that card matches the tiles' left margin. One column keeps the tiles full width.
            QQuickItem *page = shown(w, u"overviewTab"_s);
            QQuickItem *edge = tiles;
            if (grid->property("columns").toInt() == 2) {
                QVERIFY2(waitFor([&] { return shown(w, u"peopleCard"_s) != nullptr; }, 5000),
                         "the wide page has an empty column beside the tiles");
                edge = shown(w, u"peopleCard"_s);
            }
            const qreal left = tiles->mapToItem(page, QPointF(0, 0)).x();
            const qreal gap = page->width() - edge->mapToItem(page, QPointF(edge->width(), 0)).x();
            QVERIFY2(qAbs(gap - left) < 1.0, qPrintable(u"gap %1 on the left, %2 on the right"_s.arg(left).arg(gap)));
        }
    }

    void a_filter_on_the_board_is_said()
    {
        QQuickWindow *w = openOverview(1280, 820);
        QVERIFY(w);
        QVERIFY(waitFor([&] { return shown(w, u"overviewTiles"_s) != nullptr; }, 10000));
        QObject *e = engineOf(w);
        QCOMPARE(e->property("activeFilterCount").toInt(), 0);
        QVERIFY(shown(w, u"overviewFiltered"_s) == nullptr);
        QMetaObject::invokeMethod(e, "setSearch", Q_ARG(QString, u"spec"_s));
        QVERIFY(waitFor([&] { return e->property("activeFilterCount").toInt() > 0; }));
        QVERIFY2(waitFor([&] { return shown(w, u"overviewFiltered"_s) != nullptr; }), "the filtered line is not shown");
        QCOMPARE(shown(w, u"overviewFiltered"_s)->property("text").toString(), u"The board is filtered, so these numbers are too."_s);
        // under the tiles
        QQuickItem *tiles = shown(w, u"overviewTiles"_s);
        // the layout places a line that has just become visible on its next polish
        QQuickItem *lastTile = shown(w, u"statTile-waiting"_s);
        QVERIFY(lastTile);
        waitFor([&] {
            QQuickItem *line = shown(w, u"overviewFiltered"_s);
            QQuickItem *tile = shown(w, u"statTile-waiting"_s);
            return line && tile && line->mapToScene(QPointF(0, 0)).y() >= tile->mapToScene(QPointF(0, tile->height())).y() - 0.5;
        }, 3000);
        const qreal lineTop = shown(w, u"overviewFiltered"_s)->mapToScene(QPointF(0, 0)).y();
        for (const QString &t : {u"ready"_s, u"progress"_s, u"done"_s, u"waiting"_s}) {
            QQuickItem *tile = shown(w, u"statTile-"_s + t);
            QVERIFY(tile);
            QVERIFY2(lineTop >= tile->mapToScene(QPointF(0, tile->height())).y() - 0.5, qPrintable(u"the filtered line is not under the %1 tile"_s.arg(t)));
        }
        QMetaObject::invokeMethod(e, "clearFilters");
        QVERIFY(waitFor([&] { return e->property("activeFilterCount").toInt() == 0; }));
        QVERIFY(waitFor([&] { return shown(w, u"overviewFiltered"_s) == nullptr; }));
    }

    void a_failed_refresh_keeps_the_page()
    {
        QQuickWindow *w = openOverview(1280, 820);
        QVERIFY(w);
        QObject *o = overviewOf(w);
        QVERIFY(o);
        QVERIFY(waitFor([&] { return o->property("state").toString() == u"ready"_s && o->property("waitingKnown").toBool(); }, 10000));
        QVERIFY(waitFor([&] { return shown(w, u"overviewTiles"_s) != nullptr; }, 10000));
        QVERIFY(shown(w, u"overviewStale"_s) == nullptr);
        control({{u"fail_next"_s, QJsonObject{{u"status"_s, 500}, {u"error"_s, u"boom"_s}, {u"path"_s, u"/api/projects/prj-taos"_s}, {u"times"_s, 50}}}});
        QMetaObject::invokeMethod(o, "refresh");
        // A loaded page never goes back to "loading", so wait for the line itself. The refusal stays on, because a
        // request of another tab under the same path could use up a single one.
        QVERIFY2(waitFor([&] { return shown(w, u"overviewStale"_s) != nullptr; }, 10000), "no Last updated line after a failed refresh");
        QVERIFY2(shown(w, u"overviewTiles"_s) != nullptr, "the tiles went away after a failed refresh");
        QVERIFY2(shown(w, u"overviewHeader"_s) != nullptr, "the header went away after a failed refresh");
        QCOMPARE(shown(w, u"overviewName"_s)->property("text").toString(), u"taOS"_s);
        QVERIFY2(shown(w, u"overviewError"_s) == nullptr, "the big error page shows over the loaded page");
        QVERIFY(shown(w, u"overviewStale"_s)->property("text").toString().startsWith(u"Last updated"_s));
    }

    void a_failed_members_request_keeps_the_members_and_is_said()
    {
        QQuickWindow *w = openOverview(1280, 820);
        QVERIFY(w);
        QObject *o = overviewOf(w);
        QVERIFY(o);
        QVERIFY(waitFor([&] { return o->property("members").toList().size() > 0; }, 10000));
        const int before = o->property("members").toList().size();
        QVERIFY(o->property("countsError").toString().isEmpty());
        control({{u"members"_s, QJsonObject{{u"owner"_s, QJsonObject{{u"prj-taos"_s, u"usr_2"_s}}}, {u"admin"_s, false}}}});
        QMetaObject::invokeMethod(o, "refresh");
        QVERIFY2(waitFor([&] { return !o->property("countsError").toString().isEmpty(); }, 10000), "a failed members request is not counted");
        QTest::qWait(300);
        QCOMPARE(o->property("members").toList().size(), before);
        QVERIFY(shown(w, u"overviewCountsError"_s) != nullptr);
    }

    void board_counts_are_unknown_until_the_board_is_ready()
    {
        control({{u"delay_ms"_s, 4000}});
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.projects/Main.qml"_s);
        QVERIFY(w);
        w->resize(1280, 820);
        QObject *e = engineOf(w);
        QVERIFY(e);
        QVERIFY(waitFor([&] { return currentTab(w) == u"overview"_s && shown(w, u"overviewTiles"_s) != nullptr; }, 15000));
        QQuickItem *tile = shown(w, u"statTile-ready"_s);
        QVERIFY(tile);
        if (e->property("state").toString() != u"ready"_s) {
            QVERIFY2(!tile->property("known").toBool(), "a board count shows as known before the board is ready");
            QCOMPARE(shown(w, u"stat-ready"_s)->property("text").toString(), u"Unknown"_s);
        }
        QVERIFY(waitFor([&] { return e->property("state").toString() == u"ready"_s; }, 15000));
        QVERIFY(waitFor([&] { return shown(w, u"statTile-ready"_s) && shown(w, u"statTile-ready"_s)->property("known").toBool(); }));
    }

    void loading_shows_a_skeleton()
    {
        control({{u"delay_ms"_s, 4000}});
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.projects/Main.qml"_s);
        QVERIFY(w);
        w->resize(1280, 820);
        QVERIFY(waitFor([&] { return currentTab(w) == u"overview"_s; }, 15000));
        QObject *o = overviewOf(w);
        QVERIFY(waitFor([&] { return o != nullptr || (o = overviewOf(w)) != nullptr; }, 5000));
        if (o->property("name").toString().isEmpty())
            QVERIFY2(waitFor([&] { return shown(w, u"overviewSkeleton"_s) != nullptr; }, 3000), "no skeleton while loading");
        QVERIFY(waitFor([&] { return o->property("name").toString() == u"taOS"_s; }, 15000));
        QVERIFY(waitFor([&] { return shown(w, u"overviewSkeleton"_s) == nullptr; }));
    }

    void the_waiting_tile_asks_for_decisions_or_the_board()
    {
        QQuickWindow *w = openOverview(390, 844);
        QVERIFY(w);
        QObject *o = overviewOf(w);
        QVERIFY(waitFor([&] { return o && o->property("waitingKnown").toBool(); }, 10000));
        QQuickItem *tile = steady(w, u"statTile-waiting"_s);
        QVERIFY(tile);
        QVERIFY(tile->property("known").toBool());
        clickItem(w, tile);
        const QString want = decisionsReady(w) ? u"decisions"_s : u"board"_s;
        QVERIFY2(waitFor([&] { return currentTab(w) == want; }), qPrintable(u"waiting tile went to %1, expected %2"_s.arg(currentTab(w), want)));
    }

    void the_lead_and_the_members_are_shown_by_name()
    {
        QQuickWindow *w = openOverview(1280, 820);
        QVERIFY(w);
        QVERIFY(waitFor([&] { return shown(w, u"overviewLead"_s) && shown(w, u"overviewLead"_s)->property("text").toString() == u"Lead: taOS dev"_s; }, 10000));
        QStringList names;
        for (const QVariant &v : overviewOf(w)->property("members").toList())
            names << v.toMap().value(u"name"_s).toString();
        QCOMPARE(names, (QStringList{u"taOS dev"_s, u"hognek"_s, u"Member"_s, u"Member"_s}));
    }

    void errors_are_plain_sentences()
    {
        control({{u"overview"_s, QJsonObject{{u"fail_decisions"_s, true}}}});
        QQuickWindow *w = openOverview(390, 844);
        QVERIFY(w);
        QVERIFY(waitFor([&] { return shown(w, u"overviewCountsError"_s) != nullptr; }, 10000));
        const QString t = shown(w, u"overviewCountsError"_s)->property("text").toString();
        QVERIFY2(!t.contains(u"unavailable"_s) && !t.contains(u"Internal"_s), qPrintable(t));
        QCOMPARE(shown(w, u"overviewCountsError"_s)->property("truncated").toBool(), false);
    }
};

QTEST_MAIN(TstProjectsOverview)
#include "tst_projects_overview.moc"
