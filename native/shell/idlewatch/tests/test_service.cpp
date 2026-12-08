// SPDX-License-Identifier: AGPL-3.0-or-later
// The card's test contract, on a PRIVATE bus (the notifyd pattern): a mock inhibitor
// client makes the status report it with its app id; removing it clears it; the
// 'ignore app' setting stops it blocking; the logind inhibitor is listed. The test
// starts its own dbus-daemon on a socket inside its temp directory and refuses to
// connect anywhere else.
#include <QDBusConnection>
#include <QDBusInterface>
#include <QDBusMessage>
#include <QDBusReply>
#include <QJsonArray>
#include <QJsonObject>
#include <QProcess>
#include <QTemporaryDir>
#include <QtTest>

#include "blockers.h"
#include "idlestate.h"
#include "logindsource.h"
#include "service.h"

using namespace Taos::IdleWatch;
using namespace Qt::StringLiterals;

class TestService : public QObject
{
    Q_OBJECT
    QTemporaryDir m_dir;
    QProcess m_daemon;
    QString m_addr;

    QDBusConnection connectBus()
    {
        Q_ASSERT(m_addr.startsWith(u"unix:path="_s + m_dir.path()));
        return QDBusConnection::connectToBus(m_addr, u"taos-idlewatch-test"_s);
    }

    static QDBusMessage call(QDBusConnection &c, const QString &method, const QVariantList &args = {})
    {
        QDBusMessage m = QDBusMessage::createMethodCall(u"org.taos.IdleWatch"_s, u"/org/taos/IdleWatch"_s,
                                                        u"org.taos.IdleWatch"_s, method);
        m.setArguments(args);
        return c.call(m, QDBus::BlockWithGui, 5000);
    }

    struct Rig
    {
        BlockerList list;
        IdleState idle;
        LogindSource logind;
        Service svc;
        Rig() : svc(&list, &idle, &logind) {}
    };

private Q_SLOTS:
    void initTestCase()
    {
        const QString sock = m_dir.path() + u"/bus.sock"_s;
        m_addr = u"unix:path="_s + sock;
        m_daemon.setProgram(u"dbus-daemon"_s);
        m_daemon.setArguments({u"--session"_s, u"--nofork"_s, u"--address="_s + m_addr});
        m_daemon.start();
        QVERIFY2(m_daemon.waitForStarted(5000), "dbus-daemon not found");
        QTRY_VERIFY_WITH_TIMEOUT(QFile::exists(sock), 5000);
    }
    void cleanupTestCase()
    {
        QDBusConnection::disconnectFromBus(u"taos-idlewatch-test"_s);
        m_daemon.terminate();
        m_daemon.waitForFinished(3000);
    }

    // The card's first test: a mock inhibitor client makes the status report it
    // WITH ITS APP ID.
    void mockInhibitorClientIsReportedWithAppId()
    {
        Rig r;
        QDBusConnection bus = connectBus();
        QVERIFY(r.svc.start(bus, nullptr));

        // The mock inhibitor client (the KWin bridge's push in production).
        QVariantList rows;
        QVariantMap inh;
        inh.insert(u"id"_s, u"inh-1"_s);
        inh.insert(u"appId"_s, u"org.chromium.Chromium"_s);
        inh.insert(u"appGroup"_s, u"Internet apps"_s);
        inh.insert(u"title"_s, u"video playing"_s);
        rows.append(inh);
        r.svc.feedInhibitors(rows);

        // The status report names the app.
        QVariantMap status = r.svc.status();
        QVERIFY(status.contains(u"blockers"_s));
        const QVariantList blockers = status.value(u"blockers"_s).toList();
        QCOMPARE(blockers.size(), 1);
        const QVariantMap b = blockers.first().toMap();
        QCOMPARE(b.value(u"appId"_s).toString(), u"org.chromium.Chromium"_s);
        QCOMPARE(b.value(u"appGroup"_s).toString(), u"Internet apps"_s);
        QVERIFY(r.svc.screenStaysOn());

        QDBusConnection::disconnectFromBus(u"taos-idlewatch-test"_s);
    }

    // Removing the inhibitor clears the report.
    void removingInhibitorClearsReport()
    {
        Rig r;
        QDBusConnection bus = connectBus();
        QVERIFY(r.svc.start(bus, nullptr));

        QVariantList rows;
        QVariantMap inh;
        inh.insert(u"id"_s, u"inh-1"_s);
        inh.insert(u"appId"_s, u"org.chromium.Chromium"_s);
        inh.insert(u"title"_s, u"video playing"_s);
        rows.append(inh);
        r.svc.feedInhibitors(rows);
        QVERIFY(r.svc.screenStaysOn());

        // The inhibitor goes away (window closed, playback stopped).
        r.svc.feedInhibitors({});
        QVERIFY(!r.svc.screenStaysOn());
        QCOMPARE(r.svc.blockers().size(), 0);

        QDBusConnection::disconnectFromBus(u"taos-idlewatch-test"_s);
    }

    // The 'ignore app' setting stops it blocking.
    void ignoreAppStopsItBlocking()
    {
        Rig r;
        QDBusConnection bus = connectBus();
        QVERIFY(r.svc.start(bus, nullptr));

        QVariantList rows;
        QVariantMap inh;
        inh.insert(u"id"_s, u"inh-1"_s);
        inh.insert(u"appId"_s, u"org.chromium.Chromium"_s);
        inh.insert(u"title"_s, u"video playing"_s);
        rows.append(inh);
        r.svc.feedInhibitors(rows);
        QVERIFY(r.svc.screenStaysOn());

        // "Ignore this app" on Chromium (the feed names it org.chromium.Chromium).
        r.svc.ignoreApp(u"org.chromium.Chromium"_s);
        QVERIFY(!r.svc.screenStaysOn());
        // It is still LISTED (Settings shows ignored blockers struck through).
        const QVariantList all = r.svc.status().value(u"allBlockers"_s).toList();
        QCOMPARE(all.size(), 1);

        // Un-ignore brings it back.
        r.svc.removeIgnoredApp(u"org.chromium.Chromium"_s);
        QVERIFY(r.svc.screenStaysOn());

        QDBusConnection::disconnectFromBus(u"taos-idlewatch-test"_s);
    }

    // The logind inhibitor is listed.
    void logindInhibitorIsListed()
    {
        Rig r;
        QDBusConnection bus = connectBus();
        QVERIFY(r.svc.start(bus, nullptr));

        // The real logind feed (a real systemd-inhibit handle on taosdesktop).
        QVariantList rows;
        QVariantMap inh;
        inh.insert(u"id"_s, u"logind:UPower:800"_s);
        inh.insert(u"appId"_s, u"upowerd"_s);
        inh.insert(u"title"_s, u"UPower inhibits idle"_s);
        rows.append(inh);
        r.list.setLogindInhibitors(rows);

        const QVariantList blockers = r.svc.blockers();
        QCOMPARE(blockers.size(), 1);
        QCOMPARE(blockers.first().toMap().value(u"id"_s).toString(), u"logind:UPower:800"_s);
        QVERIFY(r.svc.screenStaysOn());

        QDBusConnection::disconnectFromBus(u"taos-idlewatch-test"_s);
    }

    // The master switch gates app inhibitors only.
    void masterSwitchGatesAppsOnly()
    {
        Rig r;
        QDBusConnection bus = connectBus();
        QVERIFY(r.svc.start(bus, nullptr));

        QVariantList rows;
        QVariantMap inh;
        inh.insert(u"id"_s, u"inh-1"_s);
        inh.insert(u"appId"_s, u"org.chromium.Chromium"_s);
        rows.append(inh);
        r.svc.feedInhibitors(rows);
        QVERIFY(r.svc.appsAllowed());

        r.svc.setAppsAllowed(false);
        QVERIFY(!r.svc.screenStaysOn());
        QVERIFY(!r.svc.appsAllowed());

        r.svc.setAppsAllowed(true);
        QVERIFY(r.svc.screenStaysOn());

        QDBusConnection::disconnectFromBus(u"taos-idlewatch-test"_s);
    }

    // The JSON CLI shape: statusJson is valid JSON with the report keys.
    void statusJsonIsValid()
    {
        Rig r;
        QDBusConnection bus = connectBus();
        QVERIFY(r.svc.start(bus, nullptr));
        const QString json = r.svc.statusJson();
        const QJsonDocument doc = QJsonDocument::fromJson(json.toUtf8());
        QVERIFY(doc.isObject());
        const QJsonObject o = doc.object();
        QVERIFY(o.contains(u"blockers"_s));
        QVERIFY(o.contains(u"screenStaysOn"_s));
        QVERIFY(o.contains(u"timers"_s));
        QDBusConnection::disconnectFromBus(u"taos-idlewatch-test"_s);
    }
};

QTEST_MAIN(TestService)
#include "test_service.moc"
