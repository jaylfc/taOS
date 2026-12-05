// SPDX-License-Identifier: AGPL-3.0-or-later
// The Cluster window loaded in a QML engine against the fake cluster controller:
// spec test 4 (width classes compact / expanded / wide / xwide, the stated
// panes exist at each, no width comparison in QML) and test 5 (poll only while
// visible, newest-response guard, selection kept across refreshes).
#include "apphost.h"

using namespace Qt::StringLiterals;

namespace {
QQuickItem *byName(QQuickWindow *w, const QString &name)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name; });
}
QQuickItem *visibleByName(QQuickWindow *w, const QString &name)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); });
}
void click(QQuickItem *b) { QMetaObject::invokeMethod(b, "clicked"); }
QObject *engineOf(QQuickWindow *w) { return w->findChild<QObject *>(u"engine"_s); }
QString callsTo(AppHost *host, const QString &path)
{
    return QJsonDocument(host->m_fake->callsTo(path)).toJson(QJsonDocument::Compact);
}
} // namespace

class TstClusterUi : public QObject
{
    Q_OBJECT

    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    QQuickWindow *m_win = nullptr;

    void open(const QString &scenario = u"seed"_s, int listFail = 0)
    {
        delete m_host;
        m_host = nullptr;
        m_fake->config({{u"workers"_s, scenario}, {u"admin"_s, false}, {u"list_fail"_s, listFail}});
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.cluster"_s);
        QVERIFY(m_host->waitSignedIn());
        m_win = m_host->load(u"qrc:/my.taos.cluster/Main.qml"_s);
        QVERIFY(m_win);
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"overviewPane"_s) != nullptr; }));
    }
    int workerCalls() { return m_fake->callsTo(u"/api/cluster/workers"_s).size(); }
    void setWidth(int w) { m_win->setWidth(w); QTest::qWait(30); }

private Q_SLOTS:
    void initTestCase()
    {
        m_fake = new FakeHost;
        QVERIFY(m_fake->ok());
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }

    // ---- test 4: width classes -------------------------------------------
    void widthClasses_showTheStatedPanesAtEach()
    {
        open();
        // default 1180 -> expanded: sidebar present, no phone bar
        QCOMPARE(m_win->property(u"widthClass"_s).toString(), u"expanded"_s);
        QVERIFY(visibleByName(m_win, u"sidebar"_s));
        QVERIFY(!visibleByName(m_win, u"bottomTabs"_s));
        QVERIFY(byName(m_win, u"overviewPane"_s));

        setWidth(400); // compact: phone bar, no sidebar
        QVERIFY(waitFor([this] { return m_win->property(u"widthClass"_s).toString() == u"compact"_s; }));
        QVERIFY(visibleByName(m_win, u"bottomTabs"_s));
        QVERIFY(!visibleByName(m_win, u"sidebar"_s));

        setWidth(1100); // expanded
        QVERIFY(waitFor([this] { return m_win->property(u"widthClass"_s).toString() == u"expanded"_s; }));
        QVERIFY(visibleByName(m_win, u"sidebar"_s));
        QVERIFY(!visibleByName(m_win, u"bottomTabs"_s));

        setWidth(1920); // wide: sidebar + list, detail when a machine is chosen
        QVERIFY(waitFor([this] { return m_win->property(u"widthClass"_s).toString() == u"wide"_s; }));
        QVERIFY(visibleByName(m_win, u"sidebar"_s));
        QVERIFY(byName(m_win, u"machinesPane"_s));

        setWidth(3840); // xwide: persistent inspector
        QVERIFY(waitFor([this] { return m_win->property(u"widthClass"_s).toString() == u"xwide"_s; }));
        QVERIFY(visibleByName(m_win, u"inspectorPane"_s));
    }

    // ---- test 5: polling -------------------------------------------------
    void pollOnlyRunsWhileVisible()
    {
        open();
        QVERIFY(waitFor([this] { return workerCalls() >= 1; }));
        const int before = workerCalls();
        m_win->setVisibility(QWindow::Hidden);
        QTest::qWait(800);
        QCOMPARE(workerCalls(), before); // no poll while hidden
        m_win->setVisibility(QWindow::Shown);
        QVERIFY(waitFor([this] { return workerCalls() > before; })); // refresh on show
    }

    void newestResponseWins()
    {
        open();
        m_fake->config({{u"delay_ms"_s, 800}, {u"delay_path"_s, u"/api/cluster/workers"_s}});
        QObject *eng = engineOf(m_win);
        QVERIFY(eng);
        QSignalSpy spy(eng, SIGNAL(loaded()));
        const int before = spy.size();
        QMetaObject::invokeMethod(eng, "refresh");
        QMetaObject::invokeMethod(eng, "refresh");
        QVERIFY(waitFor([&] { return spy.size() >= before + 1; }, 10000));
        QTest::qWait(1200); // let both delayed answers arrive
        QCOMPARE(spy.size(), before + 1); // only the newest response committed
    }

    void selectionKeptAcrossRefresh()
    {
        open();
        m_win->setProperty(u"section"_s, QVariant(u"machines"_s));
        QVERIFY(waitFor([this] { return visibleByName(m_win, u"machinesList"_s) != nullptr; }));
        QVERIFY(waitFor([this] { return m_fake->callsTo(u"/api/cluster/workers"_s).size() >= 1; }));
        auto *row = findItem(m_win->contentItem(), [&](QQuickItem *i) {
            return i->property(u"title"_s).toString() == u"pc"_s && i->isVisible();
        });
        QVERIFY(row);
        click(row);
        QVERIFY(waitFor([this] { return m_win->property(u"selectedMachine"_s).toString() == u"pc"_s; }));
        QMetaObject::invokeMethod(engineOf(m_win), "refresh");
        QVERIFY(waitFor([this] { return engineOf(m_win)->property(u"loaded"_s).toBool(); }));
        QCOMPARE(m_win->property(u"selectedMachine"_s).toString(), u"pc"_s);
    }
};

QTEST_MAIN(TstClusterUi)
#include "tst_cluster_ui.moc"
