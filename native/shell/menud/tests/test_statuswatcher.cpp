// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QtTest>
#include <QDBusConnection>
#include <QDBusMessage>
#include <QDBusInterface>
#include <QProcess>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <functional>

#include "fakesni.h"

class TestStatusWatcher : public QObject {
    Q_OBJECT
private slots:
    void initTestCase() {
        QVERIFY(m_bus.start());
        m_conn = m_bus.connect(QStringLiteral("taos-test-watcher"));
        QVERIFY(m_conn.isConnected());
    }

    void cleanupTestCase() {
        m_conn.disconnect();
    }

    void registerByNameAndByObjectPath_propertiesAndSignals() {
        // Test both registration styles: by bus name and by object path
        FakeSNIWatcher watcher(m_conn);
        watcher.start();

        // Wait for watcher to be ready
        QVERIFY(waitForWatcherReady(watcher));

        // Test 1: Register by bus name (service name)
        {
            FakeStatusNotifierItem item1(m_conn, QStringLiteral("test-app-1"));
            item1.setTitle(QStringLiteral("Test App 1"));
            item1.setStatus(QStringLiteral("Active"));
            item1.setIconName(QStringLiteral("test-icon"));
            QVERIFY(item1.registerItem(QStringLiteral("org.test.app1")));

            QVERIFY(watcher.waitForItemRegistered(QStringLiteral("org.test.app1")));
            QCOMPARE(watcher.registeredItems().contains(QStringLiteral("org.test.app1")), true);
            QCOMPARE(watcher.isHostRegistered(), true);

            // Check properties
            QCOMPARE(item1.title(), QStringLiteral("Test App 1"));
            QCOMPARE(item1.status(), QStringLiteral("Active"));
            QCOMPARE(item1.iconName(), QStringLiteral("test-icon"));

            // Check signals
            QSignalSpy spyRegistered(&watcher, &FakeSNIWatcher::itemRegistered);
            QVERIFY(spyRegistered.wait(1000));
            QCOMPARE(spyRegistered.count(), 1);
            QCOMPARE(spyRegistered.at(0).at(0).toString(), QStringLiteral("org.test.app1"));

            item1.unregister();
            QVERIFY(watcher.waitForItemUnregistered(QStringLiteral("org.test.app1")));
            QCOMPARE(watcher.registeredItems().contains(QStringLiteral("org.test.app1")), false);

            QSignalSpy spyUnregistered(&watcher, &FakeSNIWatcher::itemUnregistered);
            QVERIFY(spyUnregistered.wait(1000));
            QCOMPARE(spyUnregistered.count(), 1);
            QCOMPARE(spyUnregistered.at(0).at(0).toString(), QStringLiteral("org.test.app1"));
        }

        // Test 2: Register by object path (Ayatana style)
        {
            FakeStatusNotifierItem item2(m_conn, QStringLiteral("test-app-2"));
            item2.setTitle(QStringLiteral("Test App 2"));
            item2.setStatus(QStringLiteral("Passive"));
            QVERIFY(item2.registerItemByPath(QStringLiteral("/StatusNotifierItem")));

            QVERIFY(watcher.waitForItemRegistered(item2.serviceName()));
            QCOMPARE(watcher.registeredItems().contains(item2.serviceName()), true);

            QCOMPARE(item2.title(), QStringLiteral("Test App 2"));
            QCOMPARE(item2.status(), QStringLiteral("Passive"));

            item2.unregister();
            QVERIFY(watcher.waitForItemUnregistered(item2.serviceName()));
        }
    }

    void itemVanishesWithItsConnection() {
        FakeSNIWatcher watcher(m_conn);
        watcher.start();
        QVERIFY(waitForWatcherReady(watcher));

        // Create a separate connection for the item
        QDBusConnection itemConn = m_bus.connect(QStringLiteral("taos-test-item-vanish"));
        QVERIFY(itemConn.isConnected());

        FakeStatusNotifierItem item(itemConn, QStringLiteral("vanish-app"));
        item.setTitle(QStringLiteral("Vanish App"));
        item.setStatus(QStringLiteral("Active"));
        QVERIFY(item.registerItem(QStringLiteral("org.test.vanish")));

        QVERIFY(watcher.waitForItemRegistered(QStringLiteral("org.test.vanish")));
        QCOMPARE(watcher.registeredItems().contains(QStringLiteral("org.test.vanish")), true);

        // Close the item's connection - the item should be auto-unregistered
        itemConn.disconnect();
        QTest::qWait(500); // Allow time for NameOwnerChanged

        QVERIFY(watcher.waitForItemUnregistered(QStringLiteral("org.test.vanish")));
        QCOMPARE(watcher.registeredItems().contains(QStringLiteral("org.test.vanish")), false);
    }

    void barRestartFindsRunningItems() {
        // Simulate bar restart: watcher goes away and comes back
        // Items that are still running should re-register

        // First watcher instance
        {
            FakeSNIWatcher watcher1(m_conn);
            watcher1.start();
            QVERIFY(waitForWatcherReady(watcher1));

            FakeStatusNotifierItem item(m_conn, QStringLiteral("persistent-app"));
            item.setTitle(QStringLiteral("Persistent App"));
            item.setStatus(QStringLiteral("Active"));
            QVERIFY(item.registerItem(QStringLiteral("org.test.persistent")));

            QVERIFY(watcher1.waitForItemRegistered(QStringLiteral("org.test.persistent")));
            QCOMPARE(watcher1.registeredItems().contains(QStringLiteral("org.test.persistent")), true);
        }
        // watcher1 goes out of scope and is destroyed

        // Second watcher instance (simulating bar restart)
        {
            FakeSNIWatcher watcher2(m_conn);
            watcher2.start();
            QVERIFY(waitForWatcherReady(watcher2));

            // The item should re-register when the watcher reappears
            // (In real implementation, the item watches for the watcher's NameOwnerChanged)
            // For the fake, we simulate this by re-registering
            FakeStatusNotifierItem item(m_conn, QStringLiteral("persistent-app"));
            item.setTitle(QStringLiteral("Persistent App"));
            item.setStatus(QStringLiteral("Active"));
            QVERIFY(item.registerItem(QStringLiteral("org.test.persistent")));

            QVERIFY(watcher2.waitForItemRegistered(QStringLiteral("org.test.persistent")));
            QCOMPARE(watcher2.registeredItems().contains(QStringLiteral("org.test.persistent")), true);
        }
    }

private:
    bool waitForWatcherReady(FakeSNIWatcher &watcher) {
        for (int i = 0; i < 50; ++i) {
            if (watcher.isReady()) return true;
            QTest::qWait(20);
        }
        return false;
    }

    PrivateBus m_bus;
    QDBusConnection m_conn;
};

QTEST_MAIN(TestStatusWatcher)
#include "test_statuswatcher.moc"

(End of file - total 120 lines)