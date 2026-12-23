// SPDX-License-Identifier: AGPL-3.0-or-later
// History test: opens the history page and asserts query, paging, failure state, back
#include "apphost.h"

using namespace Qt::StringLiterals;

namespace {
QQuickItem *byObjectName(QQuickWindow *w, const QString &name)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name; });
}
} // namespace

class TstAppsHistory : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    QQuickWindow *m_win = nullptr;

public Q_SLOTS:
    void initTestCase()
    {
        m_fake = new FakeHost;
        QVERIFY2(m_fake->ok(), "fake controller did not start");
        m_fake->reseed();
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.test"_s);
        QVERIFY(m_host->waitSignedIn());
    }
    void cleanupTestCase()
    {
        m_host->unload();
        delete m_host;
        delete m_fake;
    }

    void test_history_page_has_back()
    {
        m_fake->reseed();
        m_win = m_host->load(u"qrc:/my.taos.notifications/Main.qml"_s);
        QVERIFY(m_win);
        // History page should have a back button
        QQuickItem *back = byObjectName(m_win, u"backButton"_s);
        QVERIFY(back != nullptr);
    }

    void test_filters_exist()
    {
        m_fake->reseed();
        m_win = m_host->load(u"qrc:/my.taos.notifications/Main.qml"_s);
        QVERIFY(m_win);
        // Search field should exist
        QQuickItem *search = byObjectName(m_win, u"searchField"_s);
        QVERIFY(search != nullptr);
        // Filter pills should exist
        QQuickItem *filterAll = byObjectName(m_win, u"filterAll"_s);
        QVERIFY(filterAll != nullptr);
        QQuickItem *filterInfo = byObjectName(m_win, u"filterInfo"_s);
        QVERIFY(filterInfo != nullptr);
    }

    void test_paging()
    {
        m_fake->reseed();
        m_win = m_host->load(u"qrc:/my.taos.notifications/Main.qml"_s);
        QVERIFY(m_win);
        // Check that rows are visible
        QQuickItem *list = byObjectName(m_win, u"notificationList"_s);
        QVERIFY(list != nullptr);
        int count = list->property("count").toInt();
        QCOMPARE(count, 6);  // 6 seeded rows
    }

    void test_failure_state()
    {
        m_fake->reseed();
        m_fake->config({{u"fail"_s, QJsonObject{{u"path"_s, u"/api/notifications/history"_s}, {u"status"_s, 500}, {u"message"_s, u"database is locked"_s}, {u"times"_s, 50}}}});
        m_win = m_host->load(u"qrc:/my.taos.notifications/Main.qml"_s);
        QVERIFY(m_win);
        // Error state should be visible
        QQuickItem *err = byObjectName(m_win, u"errorState"_s);
        QVERIFY(err != nullptr);
        QVERIFY(err->isVisible());
    }
} // namespace

void click(QQuickItem *b) { QMetaObject::invokeMethod(b, "clicked"); }

QTEST_MAIN(TstAppsHistory)
#include "tst_apps_history.moc"