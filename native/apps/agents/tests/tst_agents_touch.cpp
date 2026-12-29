// SPDX-License-Identifier: AGPL-3.0-or-later
// Agents: every pressable must have a 44 px touch reach in a phone window (tests/touchwalk.h).
#include "apphost.h"
#include "touchwalk.h"

using namespace Qt::StringLiterals;

class TstAgentsTouch : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    QQuickWindow *m_win = nullptr;

    QQuickItem *visibleByName(const QString &name)
    {
        return findItem(m_win->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); });
    }
    void open(const QString &scenario = u"seed"_s, int listFail = 0)
    {
        delete m_host;
        m_fake->config({{u"agents"_s, scenario}, {u"admin"_s, false}, {u"list_fail"_s, listFail}});
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.agents"_s);
        QVERIFY(m_host->waitSignedIn());
        m_win = m_host->load(u"qrc:/my.taos.agents/Main.qml"_s);
        QVERIFY(m_win);
        touch::toPhone(m_win);
    }
    bool listed()
    {
        return waitFor([this] {
            QQuickItem *l = visibleByName(u"agentList"_s);
            return l && l->property("count").toInt() == 5;
        });
    }
    void select(const QString &agent)
    {
        QMetaObject::invokeMethod(m_win, "open", Q_ARG(QVariant, agent));
        QVERIFY(waitFor([this] { return visibleByName(u"detailState"_s) != nullptr; }));
    }

private Q_SLOTS:
    void initTestCase()
    {
        m_fake = new FakeHost;
        QVERIFY(m_fake->ok());
        open();
        const QString error = touch::controls(qmlEngine(m_win));
        QVERIFY2(error.isEmpty(), qPrintable(error));
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }

    void list()
    {
        open();
        QVERIFY(listed());
        TOUCH_PAGE(m_win, "agents", u"list"_s);
    }
    void detail_data()
    {
        QTest::addColumn<QString>("agent");
        QTest::newRow("running") << u"researcher"_s;
        QTest::newRow("paused") << u"scribe"_s;
        QTest::newRow("offline") << u"builder"_s;
    }
    void detail()
    {
        QFETCH(QString, agent);
        open();
        QVERIFY(listed());
        select(agent);
        TOUCH_PAGE(m_win, "agents", u"detail-"_s + QString::fromLatin1(QTest::currentDataTag()));
    }
    void stop_confirm()
    {
        open();
        QVERIFY(listed());
        select(u"researcher"_s);
        QQuickItem *stop = visibleByName(u"action_stop"_s);
        QVERIFY(stop);
        QMetaObject::invokeMethod(stop, "clicked");
        QVERIFY(waitFor([this] { return visibleByName(u"confirmYes"_s) != nullptr; }));
        TOUCH_PAGE(m_win, "agents", u"stop-confirm"_s);
    }
    void filter_menu()
    {
        open();
        QVERIFY(listed());
        QQuickItem *button = visibleByName(u"sideFilter"_s);
        QVERIFY(button);
        QMetaObject::invokeMethod(button, "clicked");
        QVERIFY(waitFor([this] { return visibleByName(u"filterMenu"_s) != nullptr; }));
        QTest::qWait(300);
        TOUCH_PAGE(m_win, "agents", u"filter-menu"_s);
    }
    void a_press_outside_closes_the_sheet()
    {
        open();
        QVERIFY(listed());
        QMetaObject::invokeMethod(visibleByName(u"sideFilter"_s), "clicked");
        QVERIFY(waitFor([this] { return visibleByName(u"filterMenu"_s) != nullptr; }));
        QTest::qWait(300);
        QTest::mouseClick(m_win, Qt::LeftButton, Qt::NoModifier, QPoint(m_win->width() / 2, 20));
        QVERIFY(waitFor([this] { return visibleByName(u"filterMenu"_s) == nullptr; }, 3000));
    }
    void grouped()
    {
        open();
        QVERIFY(listed());
        QObject *dir = m_win->findChild<QObject *>(u"directory"_s);
        QVERIFY(dir);
        dir->setProperty("groupByDevice", true);
        QVERIFY(waitFor([this] { return visibleByName(u"deviceGroup"_s) != nullptr; }));
        QTest::qWait(300);
        TOUCH_PAGE(m_win, "agents", u"grouped"_s);
    }
    void empty()
    {
        open(u"empty"_s);
        QTest::qWait(1000);
        TOUCH_PAGE(m_win, "agents", u"empty"_s);
    }
    void forbidden()
    {
        open(u"seed"_s, 403);
        QTest::qWait(1000);
        TOUCH_PAGE(m_win, "agents", u"forbidden"_s);
    }
    void signed_out()
    {
        open();
        m_host->session().signOut();
        QVERIFY(waitFor([this] { return m_host->session().state() == Taos::Session::SignedOut; }));
        QTest::qWait(300);
        TOUCH_PAGE(m_win, "agents", u"sign-in"_s);
    }
};

TOUCH_MAIN(TstAgentsTouch)
#include "tst_agents_touch.moc"
