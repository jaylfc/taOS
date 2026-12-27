// SPDX-License-Identifier: AGPL-3.0-or-later
// Forms, tabs and feeds keep a reading width in the middle of a wide window; they do not stretch across it.
#include "apphost.h"

using namespace Qt::StringLiterals;

class TstAppsWide : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;

private Q_SLOTS:
    void initTestCase()
    {
        m_fake = new FakeHost;
        QVERIFY2(m_fake->ok(), "fake controller did not start");
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.test"_s);
        QVERIFY(m_host->waitSignedIn());
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }
    void cleanup() { m_host->unload(); }

    void a_wide_window_keeps_a_reading_width_data()
    {
        QTest::addColumn<QString>("app");
        QTest::addColumn<QString>("name");
        QTest::newRow("decisions question") << u"decisions"_s << u"pendingColumn"_s;
        QTest::newRow("notifications list") << u"notifications"_s << u"notificationStack"_s;
        QTest::newRow("notifications footer") << u"notifications"_s << u"footerRow"_s;
        QTest::newRow("notifications filters") << u"notifications"_s << u"filterColumn"_s;
    }
    void a_wide_window_keeps_a_reading_width()
    {
        QFETCH(QString, app);
        QFETCH(QString, name);
        m_fake->reseed();
        QQuickWindow *win = m_host->load(u"qrc:/my.taos.%1/Main.qml"_s.arg(app));
        QVERIFY(win);
        win->resize(1600, 900);
        auto find = [&] { return findItem(win->contentItem(), [&](QQuickItem *i) { return i->objectName() == name; }); };
        QVERIFY(waitFor([&] { return find() && find()->width() > 0; }));
        QTest::qWait(100);
        QQuickItem *part = find();
        if (name == u"pendingColumn"_s && app == u"decisions"_s) {
            QVERIFY2(part->width() <= 660, qPrintable(QString::number(part->width())));
            QQuickItem *side = findItem(win->contentItem(), [&](QQuickItem *i) { return i->objectName() == u"decisionSide"_s; });
            QVERIFY(side);
            const qreal sideRight = side->mapToScene(QPointF(side->width(), 0)).x();
            const qreal rightAreaLeft = sideRight;
            const qreal rightAreaWidth = 1600 - rightAreaLeft;
            const qreal centre = part->mapToScene(QPointF(part->width() / 2, 0)).x();
            const qreal expected = rightAreaLeft + rightAreaWidth / 2.0;
            QVERIFY2(qAbs(centre - expected) <= 2, qPrintable(u"centre=%1 expected=%2"_s.arg(centre).arg(expected)));
        } else {
            QVERIFY2(part->width() <= 720, qPrintable(QString::number(part->width())));
            const qreal centre = part->mapToScene(QPointF(part->width() / 2, 0)).x();
            QVERIFY2(qAbs(centre - 800) <= 1, qPrintable(QString::number(centre)));
        }
    }
};

QTEST_MAIN(TstAppsWide)
#include "tst_apps_wide.moc"
