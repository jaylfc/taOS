// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QDBusConnection>
#include <QProcess>
#include <QSignalSpy>
#include <QtTest>

#include "dockpresence.h"

class TestDockPresence : public QObject {
    Q_OBJECT
private:
    QProcess m_dbus;
    QString m_addr;

private slots:
    void initTestCase() {
        m_dbus.start(QStringLiteral("dbus-daemon"),
                     {QStringLiteral("--session"), QStringLiteral("--nofork"), QStringLiteral("--print-address")});
        if (!m_dbus.waitForStarted(3000) || !m_dbus.waitForReadyRead(3000)) {
            QSKIP("dbus-daemon not available");
        }
        m_addr = QString::fromUtf8(m_dbus.readLine()).trimmed();
        QVERIFY(!m_addr.isEmpty());
    }

    void cleanupTestCase() {
        if (m_dbus.state() != QProcess::NotRunning) {
            m_dbus.terminate();
            m_dbus.waitForFinished(2000);
        }
    }

    void publishesOutputsAndGracefullyFallsBackOnCrash() {
        auto srvBus = QDBusConnection::connectToBus(m_addr, QStringLiteral("srv1"));
        auto cliBus = QDBusConnection::connectToBus(m_addr, QStringLiteral("cli1"));
        QVERIFY(srvBus.isConnected());
        QVERIFY(cliBus.isConnected());

        DockPresenceServer server(srvBus);
        QVERIFY(server.start());
        server.setActiveOutputs({QStringLiteral("DP-1")});

        DockPresenceClient client(cliBus, 150);
        client.start();
        QTRY_VERIFY(client.presentOn(QStringLiteral("DP-1")));
        QVERIFY(!client.presentOn(QStringLiteral("HDMI-1")));

        // Switching dock to taskbar clears outputs immediately.
        server.setActiveOutputs({});
        QTRY_VERIFY(!client.presentOn(QStringLiteral("DP-1")));

        // Back to floating dock.
        server.setActiveOutputs({QStringLiteral("DP-1"), QStringLiteral("HDMI-1")});
        QTRY_VERIFY(client.presentOn(QStringLiteral("DP-1")));
        QVERIFY(client.presentOn(QStringLiteral("HDMI-1")));

        // Simulated dock crash: stays present during grace window, falls back after 150 ms.
        server.stop();
        QVERIFY(client.presentOn(QStringLiteral("DP-1")));
        QTRY_VERIFY_WITH_TIMEOUT(!client.presentOn(QStringLiteral("DP-1")), 1000);
        QVERIFY(!client.presentOn(QStringLiteral("HDMI-1")));

        QDBusConnection::disconnectFromBus(QStringLiteral("srv1"));
        QDBusConnection::disconnectFromBus(QStringLiteral("cli1"));
    }

    void restartWithinGraceWindowDoesNotFlicker() {
        auto srvBus = QDBusConnection::connectToBus(m_addr, QStringLiteral("srv2"));
        auto cliBus = QDBusConnection::connectToBus(m_addr, QStringLiteral("cli2"));
        QVERIFY(srvBus.isConnected());
        QVERIFY(cliBus.isConnected());

        DockPresenceServer server(srvBus);
        QVERIFY(server.start());
        server.setActiveOutputs({QStringLiteral("DP-1")});

        DockPresenceClient client(cliBus, 300);
        client.start();
        QTRY_VERIFY(client.presentOn(QStringLiteral("DP-1")));

        QSignalSpy spy(&client, &DockPresenceClient::changed);
        server.stop();
        QTest::qWait(50);
        QVERIFY(server.start());
        QTest::qWait(350);
        QVERIFY(client.presentOn(QStringLiteral("DP-1")));
        QCOMPARE(spy.count(), 0);

        QDBusConnection::disconnectFromBus(QStringLiteral("srv2"));
        QDBusConnection::disconnectFromBus(QStringLiteral("cli2"));
    }
};

QTEST_MAIN(TestDockPresence)
#include "test_dockpresence.moc"
