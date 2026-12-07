// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QtTest>
#include <QDBusConnection>
#include <QDBusInterface>
#include <QProcess>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <functional>

#include "fakesni.h"
#include "fakeexporter.h"

class TestStatusHost : public QObject {
    Q_OBJECT
private slots:
    void initTestCase() {
        QVERIFY(m_bus.start());
        m_conn = m_bus.connect(QStringLiteral("taos-test-host"));
        QVERIFY(m_conn.isConnected());
    }

    void cleanupTestCase() {
        m_conn.disconnect();
    }

    void statusMapping_passiveFolded_attentionMarked() {
        FakeSNIWatcher watcher(m_conn);
        watcher.start();
        QVERIFY(waitForWatcherReady(watcher));

        FakeStatusHost host(m_conn, &watcher);
        host.start();

        // Test Passive status - should be folded/hidden
        {
            FakeStatusNotifierItem item(m_conn, QStringLiteral("passive-app"));
            item.setTitle(QStringLiteral("Passive App"));
            item.setStatus(QStringLiteral("Passive"));
            QVERIFY(item.registerItem(QStringLiteral("org.test.passive")));
            QVERIFY(watcher.waitForItemRegistered(QStringLiteral("org.test.passive")));

            // Passive items should be folded in the overflow
            QVERIFY(host.isItemFolded(QStringLiteral("org.test.passive")));
            QVERIFY(!host.isItemVisible(QStringLiteral("org.test.passive")));
        }

        // Test Active status - should be shown
        {
            FakeStatusNotifierItem item(m_conn, QStringLiteral("active-app"));
            item.setTitle(QStringLiteral("Active App"));
            item.setStatus(QStringLiteral("Active"));
            QVERIFY(item.registerItem(QStringLiteral("org.test.active")));
            QVERIFY(watcher.waitForItemRegistered(QStringLiteral("org.test.active")));

            // Active items should be visible
            QVERIFY(host.isItemVisible(QStringLiteral("org.test.active")));
            QVERIFY(!host.isItemFolded(QStringLiteral("org.test.active")));
        }

        // Test NeedsAttention status - should be shown with attention mark
        {
            FakeStatusNotifierItem item(m_conn, QStringLiteral("attention-app"));
            item.setTitle(QStringLiteral("Attention App"));
            item.setStatus(QStringLiteral("NeedsAttention"));
            QVERIFY(item.registerItem(QStringLiteral("org.test.attention")));
            QVERIFY(watcher.waitForItemRegistered(QStringLiteral("org.test.attention")));

            // NeedsAttention items should be visible with attention mark
            QVERIFY(host.isItemVisible(QStringLiteral("org.test.attention")));
            QVERIFY(host.hasAttentionMark(QStringLiteral("org.test.attention")));
        }
    }

    void primaryActivates_unknownMethodOpensMenu_contextMenuOnlyWithoutMenuPath() {
        FakeSNIWatcher watcher(m_conn);
        watcher.start();
        QVERIFY(waitForWatcherReady(watcher));

        FakeStatusHost host(m_conn, &watcher);
        host.start();

        // Test 1: Primary click calls Activate, unknown method opens menu
        {
            FakeStatusNotifierItem item(m_conn, QStringLiteral("menu-app"));
            item.setTitle(QStringLiteral("Menu App"));
            item.setStatus(QStringLiteral("Active"));
            item.setMenu(QDBusObjectPath(QStringLiteral("/Menu")));
            QVERIFY(item.registerItem(QStringLiteral("org.test.menu")));
            QVERIFY(watcher.waitForItemRegistered(QStringLiteral("org.test.menu")));

            // Primary click should try Activate first
            QSignalSpy activateSpy(&item, &FakeStatusNotifierItem::activateCalled);
            host.activateItem(QStringLiteral("org.test.menu"));
            QVERIFY(activateSpy.wait(1000));
            QCOMPARE(activateSpy.count(), 1);

            // If Activate returns unknown method, open menu instead
            item.setActivateReturnsUnknownMethod(true);
            QSignalSpy menuSpy(&item, &FakeStatusNotifierItem::menuOpened);
            host.activateItem(QStringLiteral("org.test.menu"));
            QVERIFY(menuSpy.wait(1000));
            QCOMPARE(menuSpy.count(), 1);
        }

        // Test 2: ContextMenu only when no Menu path
        {
            FakeStatusNotifierItem item(m_conn, QStringLiteral("context-app"));
            item.setTitle(QStringLiteral("Context App"));
            item.setStatus(QStringLiteral("Active"));
            // No menu path set
            QVERIFY(item.registerItem(QStringLiteral("org.test.context")));
            QVERIFY(watcher.waitForItemRegistered(QStringLiteral("org.test.context")));

            QSignalSpy contextSpy(&item, &FakeStatusNotifierItem::contextMenuCalled);
            host.openContextMenu(QStringLiteral("org.test.context"));
            QVERIFY(contextSpy.wait(1000));
            QCOMPARE(contextSpy.count(), 1);
        }

        // Test 3: Item with Menu path - secondary click opens menu, not ContextMenu
        {
            FakeStatusNotifierItem item(m_conn, QStringLiteral("menu-app-2"));
            item.setTitle(QStringLiteral("Menu App 2"));
            item.setStatus(QStringLiteral("Active"));
            item.setMenu(QDBusObjectPath(QStringLiteral("/Menu")));
            QVERIFY(item.registerItem(QStringLiteral("org.test.menu2")));
            QVERIFY(watcher.waitForItemRegistered(QStringLiteral("org.test.menu2")));

            QSignalSpy menuSpy(&item, &FakeStatusNotifierItem::menuOpened);
            host.openContextMenu(QStringLiteral("org.test.menu2"));
            QVERIFY(menuSpy.wait(1000));
            QCOMPARE(menuSpy.count(), 1);

            // ContextMenu should NOT be called when Menu path exists
            QSignalSpy contextSpy(&item, &FakeStatusNotifierItem::contextMenuCalled);
            QVERIFY(!contextSpy.wait(500));
            QCOMPARE(contextSpy.count(), 0);
        }
    }

    void hideKeyIsResolvedAppPlusId_notIdAlone() {
        FakeSNIWatcher watcher(m_conn);
        watcher.start();
        QVERIFY(waitForWatcherReady(watcher));

        FakeStatusHost host(m_conn, &watcher);
        host.start();

        // Two fake processes with the same Id
        // Process 1
        QDBusConnection conn1 = m_bus.connect(QStringLiteral("taos-test-proc1"));
        QVERIFY(conn1.isConnected());

        FakeStatusNotifierItem item1(conn1, QStringLiteral("proc1-app"));
        item1.setTitle(QStringLiteral("App One"));
        item1.setStatus(QStringLiteral("Active"));
        item1.setId(QStringLiteral("my-icon")); // Same Id
        QVERIFY(item1.registerItem(QStringLiteral("org.test.proc1")));
        QVERIFY(watcher.waitForItemRegistered(QStringLiteral("org.test.proc1")));

        // Process 2
        QDBusConnection conn2 = m_bus.connect(QStringLiteral("taos-test-proc2"));
        QVERIFY(conn2.isConnected());

        FakeStatusNotifierItem item2(conn2, QStringLiteral("proc2-app"));
        item2.setTitle(QStringLiteral("App Two"));
        item2.setStatus(QStringLiteral("Active"));
        item2.setId(QStringLiteral("my-icon")); // Same Id
        QVERIFY(item2.registerItem(QStringLiteral("org.test.proc2")));
        QVERIFY(watcher.waitForItemRegistered(QStringLiteral("org.test.proc2")));

        // Hide key should be resolved app + Id, not Id alone
        QString key1 = host.hideKeyForItem(QStringLiteral("org.test.proc1"));
        QString key2 = host.hideKeyForItem(QStringLiteral("org.test.proc2"));

        QVERIFY(!key1.isEmpty());
        QVERIFY(!key2.isEmpty());
        QVERIFY(key1 != key2); // Different keys for different apps
        QVERIFY(key1.contains(QStringLiteral("proc1-app")) || key1.contains(QStringLiteral("org.test.proc1")));
        QVERIFY(key2.contains(QStringLiteral("proc2-app")) || key2.contains(QStringLiteral("org.test.proc2")));

        // Hiding by key1 should not affect item2
        host.setItemHidden(key1, true);
        QVERIFY(host.isItemHidden(key1));
        QVERIFY(!host.isItemHidden(key2));
    }

    void fifthItemFromOneConnectionRefused_thirtyThirdRefused() {
        FakeSNIWatcher watcher(m_conn);
        watcher.start();
        QVERIFY(waitForWatcherReady(watcher));

        FakeStatusHost host(m_conn, &watcher);
        host.start();

        QDBusConnection itemConn = m_bus.connect(QStringLiteral("taos-test-limits"));
        QVERIFY(itemConn.isConnected());

        // Cap: 4 items per bus connection
        for (int i = 1; i <= 5; ++i) {
            FakeStatusNotifierItem item(itemConn, QStringLiteral("limit-app-%1").arg(i));
            item.setTitle(QStringLiteral("Limit App %1").arg(i));
            item.setStatus(QStringLiteral("Active"));
            bool ok = item.registerItem(QStringLiteral("org.test.limit%1").arg(i));
            if (i <= 4) {
                QVERIFY(ok);
                QVERIFY(watcher.waitForItemRegistered(QStringLiteral("org.test.limit%1").arg(i)));
            } else {
                // 5th item from same connection should be refused
                QVERIFY(!ok);
            }
        }

        // Cap: 32 items total
        // Register items from different connections up to 32
        QStringList registeredServices;
        for (int connIdx = 0; connIdx < 8; ++connIdx) {
            QDBusConnection c = m_bus.connect(QStringLiteral("taos-test-conn%1").arg(connIdx));
            if (!c.isConnected()) continue;

            for (int i = 1; i <= 4; ++i) {
                int total = connIdx * 4 + i;
                if (total > 32) break;

                FakeStatusNotifierItem item(c, QStringLiteral("total-app-%1").arg(total));
                item.setTitle(QStringLiteral("Total App %1").arg(total));
                item.setStatus(QStringLiteral("Active"));
                QString service = QStringLiteral("org.test.total%1").arg(total);
                bool ok = item.registerItem(service);
                if (total <= 32) {
                    QVERIFY(ok);
                    QVERIFY(watcher.waitForItemRegistered(service));
                    registeredServices.append(service);
                } else {
                    QVERIFY(!ok);
                }
            }
            if (registeredServices.size() >= 32) break;
        }

        // 33rd item should be refused
        if (registeredServices.size() >= 32) {
            QDBusConnection c = m_bus.connect(QStringLiteral("taos-test-33rd"));
            if (c.isConnected()) {
                FakeStatusNotifierItem item(c, QStringLiteral("app-33"));
                item.setTitle(QStringLiteral("App 33"));
                item.setStatus(QStringLiteral("Active"));
                bool ok = item.registerItem(QStringLiteral("org.test.33"));
                QVERIFY(!ok);
            }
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

QTEST_MAIN(TestStatusHost)
#include "test_statushost.moc"

(End of file - total 168 lines)