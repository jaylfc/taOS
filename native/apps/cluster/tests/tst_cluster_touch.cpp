// SPDX-License-Identifier: AGPL-3.0-or-later
// Cluster: every pressable must have a 44 px touch reach in a phone window (tests/touchwalk.h).
#include "apphost.h"
#include "touchwalk.h"

using namespace Qt::StringLiterals;

class TstClusterTouch : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    QQuickWindow *m_win = nullptr;

    QQuickItem *visibleByName(const QString &name)
    {
        return findItem(m_win->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); });
    }
    void open(const QString &devices = u"seed"_s, bool rightsMissing = false, bool away = false)
    {
        delete m_host;
        m_host = nullptr;
        m_fake->config({{u"devices"_s, devices}, {u"rights_missing"_s, rightsMissing}, {u"list_fail"_s, 0},
                        {u"list_delay_ms"_s, 0}, {u"save_delay_ms"_s, 0}, {u"save_fail"_s, QJsonObject()}});
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.cluster"_s);
        QVERIFY(m_host->waitSignedIn());
        if (away)
            QVERIFY(m_host->session().client()->setBaseUrl(u"http://127.0.0.1:1"_s));
        m_win = m_host->load(u"qrc:/my.taos.cluster/Main.qml"_s);
        QVERIFY(m_win);
        touch::toPhone(m_win);
    }
    bool listed()
    {
        return waitFor([this] { return visibleByName(u"device_phone-1"_s) && visibleByName(u"device_pixel-1"_s); });
    }

    QQuickItem *machinesButton()
    {
        return findItem(m_win->contentItem(), [&](QQuickItem *i) {
            return i->isVisible()
                && QString::fromLatin1(i->metaObject()->className()).contains(u"AbstractButton"_s)
                && findItem(i, [](QQuickItem *c) { return c->property("text").toString() == u"Machines"_s; }) != nullptr;
        });
    }
    void tapMachinesButton()
    {
        QVERIFY(waitFor([this] { return machinesButton() != nullptr; }));
        auto *b = machinesButton();
        // Press at the button's lower edge, inside its touch reach but below its drawn box: without
        // Layout.bottomMargin on the Segmented the first row below takes that press, so the page
        // never switches and the test must fail.
        QTest::mouseClick(m_win, Qt::LeftButton, {},
                          b->mapToScene(QPointF(b->width() / 2, b->height() + 2)).toPoint());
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
        TOUCH_PAGE(m_win, "cluster", u"list"_s);
    }
    void detail()
    {
        open();
        QVERIFY(listed());
        QMetaObject::invokeMethod(m_win, "openDevice", Q_ARG(QVariant, QVariant(u"phone-1"_s)));
        QVERIFY(waitFor([this] { return visibleByName(u"right_agents-read"_s) != nullptr; }));
        TOUCH_PAGE(m_win, "cluster", u"detail"_s);
    }
    void machinesList()
    {
        open();
        tapMachinesButton();
        QVERIFY(waitFor([this] { return visibleByName(u"machine_local"_s); }));
        TOUCH_PAGE(m_win, "cluster", u"machines-list"_s);
    }
    void machinesDetail()
    {
        open();
        tapMachinesButton();
        QVERIFY(waitFor([this] { return visibleByName(u"machine_local"_s); }));
        QMetaObject::invokeMethod(visibleByName(u"machine_local"_s), "clicked");
        QVERIFY(waitFor([this] { return visibleByName(u"processorName"_s) != nullptr; }));
        TOUCH_PAGE(m_win, "cluster", u"machines-detail"_s);
    }
    void blocked()
    {
        open();
        QVERIFY(listed());
        QMetaObject::invokeMethod(m_win, "openDevice", Q_ARG(QVariant, QVariant(u"pixel-1"_s)));
        QVERIFY(waitFor([this] { return visibleByName(u"blockedDevice"_s) != nullptr; }));
        TOUCH_PAGE(m_win, "cluster", u"blocked"_s);
    }
    void old_controller()
    {
        open(u"seed"_s, true);
        QVERIFY(listed());
        QMetaObject::invokeMethod(m_win, "openDevice", Q_ARG(QVariant, QVariant(u"phone-1"_s)));
        QVERIFY(waitFor([this] { return visibleByName(u"oldController"_s) != nullptr; }));
        TOUCH_PAGE(m_win, "cluster", u"old"_s);
    }
    void empty()
    {
        open(u"empty"_s);
        QVERIFY(waitFor([this] { return visibleByName(u"emptyDevices"_s) != nullptr; }));
        TOUCH_PAGE(m_win, "cluster", u"empty"_s);
    }
    void away()
    {
        open(u"seed"_s, false, true);
        QVERIFY(waitFor([this] { return visibleByName(u"loadError"_s) != nullptr; }));
        TOUCH_PAGE(m_win, "cluster", u"away"_s);
    }
    void signed_out()
    {
        open();
        m_host->session().signOut();
        QVERIFY(waitFor([this] { return visibleByName(u"signIn"_s) != nullptr; }));
        QTest::qWait(300);
        TOUCH_PAGE(m_win, "cluster", u"sign-in"_s);
    }
};

TOUCH_MAIN(TstClusterTouch)
#include "tst_cluster_touch.moc"
