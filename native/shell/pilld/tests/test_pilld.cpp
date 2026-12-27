// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QDBusConnection>
#include <QDBusInterface>
#include <QDBusReply>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QProcess>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QtTest>

#include "pillitem.h"
#include "pillservice.h"
#include "pillstore.h"
#include "presenter.h"

using namespace Taos::Pilld;
using namespace Qt::StringLiterals;

class PilldTest : public QObject {
    Q_OBJECT
private slots:
    void priorityOrderingMatchesDesign() {
        PillStore store;
        store.setLocked(false);
        store.setVolumeTtlMs(0);
        store.setCodeTtlMs(0);

        store.pushTimer(u"t1"_s, u"Tea"_s, 30000, false);
        store.pushPrivacy(u"mic"_s, true);
        store.pushMedia(u"mpv"_s, u"Track"_s, u"Artist"_s, QString(), true, true);
        store.ingestNotification(1, u"Mail"_s, u"Hello"_s, u"Plain message"_s, {}, false);
        store.pushTimer(u"t2"_s, u"Pasta"_s, 0, true);
        store.pushVolume(65, false);
        store.ingestNotification(2, u"Auth"_s, u"Sign in"_s, u"Your login code is 482910"_s, {}, false);
        store.ingestNotification(3, u"Agent"_s, u"Deploy?"_s, u"Approve release?"_s, {u"approve"_s, u"deny"_s}, true);

        const auto items = store.orderedItems();
        QStringList kinds;
        for (const auto &it : items) kinds << kindName(it.kind);
        QCOMPARE(kinds, (QStringList{
            u"question"_s,
            u"code"_s,
            u"volume"_s,
            u"timer_end"_s,
            u"notification"_s,
            u"notification"_s,
            u"media"_s,
            u"privacy"_s,
            u"timer"_s,
        }));
    }

    void lockedScreenShowsOnlyVolumeAndRedactedMedia() {
        PillStore store;
        // Fails closed by default.
        QVERIFY(store.locked());
        store.setVolumeTtlMs(0);
        store.setCodeTtlMs(0);

        store.pushVolume(42, true);
        store.pushBrightness(80);
        store.pushMedia(u"p1"_s, u"Private Podcast"_s, u"Host Name"_s, u"data:image/png;base64,iVBORw0KGgo="_s, true, true);
        store.ingestNotification(10, u"Bank"_s, u"Verification code"_s, u"Your OTP is 918273"_s, {}, false);
        store.ingestNotification(11, u"Agent"_s, u"Secret question"_s, u"Approve?"_s, {u"yes"_s}, true);
        store.pushPrivacy(u"camera"_s, true);

        const QJsonArray lockedArr = QJsonDocument::fromJson(store.toJson().toUtf8()).array();
        QCOMPARE(lockedArr.size(), 2);
        QCOMPARE(lockedArr[0].toObject().value(u"kind"_s).toString(), u"volume"_s);
        QCOMPARE(lockedArr[0].toObject().value(u"percent"_s).toInt(), 42);
        QCOMPARE(lockedArr[0].toObject().value(u"muted"_s).toBool(), true);
        QCOMPARE(lockedArr[1].toObject().value(u"kind"_s).toString(), u"media"_s);
        QCOMPARE(lockedArr[1].toObject().value(u"playing"_s).toBool(), true);
        // No names, texts, art, codes, or questions on the locked screen.
        QVERIFY(!lockedArr[1].toObject().contains(u"title"_s));
        QVERIFY(!lockedArr[1].toObject().contains(u"artist"_s));
        QVERIFY(!lockedArr[1].toObject().contains(u"artUrl"_s));
        QCOMPARE(store.consumeCode(u"code:10"_s), QString());

        // Unlock: all items appear, and code is redacted from BOTH Code and companion Notification items.
        store.setLocked(false);
        const QJsonArray unlockedArr = QJsonDocument::fromJson(store.toJson().toUtf8()).array();
        QVERIFY(unlockedArr.size() >= 6);
        QVERIFY(!store.toJson().contains(u"918273"_s));
        QCOMPARE(store.consumeCode(u"code:10"_s), u"918273"_s);
        // Consumed code is immediately gone.
        QCOMPARE(store.consumeCode(u"code:10"_s), QString());

        // Dismiss is also refused while locked (same rule as InvokeAction and Reply).
        PillService svc(&store);
        store.setLocked(true);
        svc.dismiss(u"notify:11"_s);
        store.setLocked(false);
        QVERIFY(store.toJson().contains(u"Secret question"_s));
        svc.dismiss(u"notify:11"_s);
        QVERIFY(!store.toJson().contains(u"Secret question"_s));
    }

    void loginCodeExtractionAndExpiry() {
        QCOMPARE(extractLoginCode(u"Verification"_s, u"Your code is 123456"_s), u"123456"_s);
        QCOMPARE(extractLoginCode(u"2FA"_s, u"Use 739-204 to sign in"_s), u"739204"_s);
        QCOMPARE(extractLoginCode(u"Auth"_s, u"OTP: 482910"_s), u"482910"_s);
        // False positives: distant sign-in words, years, orders, ports, prices.
        QCOMPARE(extractLoginCode(u"Security"_s, u"New sign-in from London in 2026"_s), QString());
        QCOMPARE(extractLoginCode(u"Login alert"_s, u"Order 4812 shipped today"_s), QString());
        QCOMPARE(extractLoginCode(u"Sign-in"_s, u"Connected on port 8080"_s), QString());
        QCOMPARE(extractLoginCode(u"Receipt"_s, u"Total $1234 on 2026-12-27"_s), QString());
        QCOMPARE(extractLoginCode(u"Calendar"_s, u"Meeting at 1400 in room 2026"_s), QString());

        PillStore store;
        store.setLocked(false);
        store.setVolumeTtlMs(60);
        store.setCodeTtlMs(80);
        store.pushVolume(55, false);
        store.ingestNotification(42, u"Auth"_s, u"Login"_s, u"OTP code 654321"_s, {}, false);
        QCOMPARE(store.orderedItems().size(), 3);  // code, volume, notification
        QVERIFY(!store.toJson().contains(u"654321"_s));
        QTRY_COMPARE_WITH_TIMEOUT(store.orderedItems().size(), 1, 1000);  // volume and code expired, notification stays
        QCOMPARE(store.orderedItems().first().id, u"notify:42"_s);
    }

    void mediaArtUrlSanitization() {
        QTemporaryDir tmp;
        const QString okFile = tmp.path() + u"/cover.png"_s;
        {
            QFile f(okFile);
            QVERIFY(f.open(QIODevice::WriteOnly));
            f.write("PNGDATA");
        }
        QVERIFY(sanitizeArtUrl(QUrl::fromLocalFile(okFile).toString()).startsWith(u"file://"_s));
        QCOMPARE(sanitizeArtUrl(u"https://evil.example/track.jpg"_s), QString());
        QCOMPARE(sanitizeArtUrl(u"http://127.0.0.1/art.png"_s), QString());
        QCOMPARE(sanitizeArtUrl(u"data:image/png;base64,iVBORw0KGgo="_s), u"data:image/png;base64,iVBORw0KGgo="_s);
        QCOMPARE(sanitizeArtUrl(u"data:text/html,<script>alert(1)</script>"_s), QString());
        // Over 64 KB data: limit rejected.
        QCOMPARE(sanitizeArtUrl(u"data:image/png;base64,"_s + QString(100000, QLatin1Char('A'))), QString());
    }

    void dbusRoundTripOnPrivateSessionBus() {
        const QString dbusBin = QStringLiteral(TAOS_DBUS_DAEMON);
        if (dbusBin.isEmpty() || !QFile::exists(dbusBin)) QSKIP("dbus-daemon not available");

        QProcess busProc;
        busProc.start(dbusBin, {u"--session"_s, u"--print-address=1"_s, u"--nofork"_s});
        QVERIFY(busProc.waitForStarted(3000));
        QVERIFY(busProc.waitForReadyRead(3000));
        const QString addr = QString::fromUtf8(busProc.readLine()).trimmed();
        QVERIFY(!addr.isEmpty());

        {
            QDBusConnection srvBus = QDBusConnection::connectToBus(addr, u"pilld-srv"_s);
            QDBusConnection cliBus = QDBusConnection::connectToBus(addr, u"pilld-cli"_s);
            QVERIFY(srvBus.isConnected());
            QVERIFY(cliBus.isConnected());

            PillStore store;
            store.setLocked(false);
            store.setVolumeTtlMs(0);
            PillService service(&store);
            QVERIFY(service.attach(srvBus));

            QDBusInterface iface(QLatin1String(kServiceName), QLatin1String(kObjectPath),
                                 QLatin1String(kInterface), cliBus);
            QVERIFY(iface.isValid());

            QSignalSpy spy(&service, &PillService::itemsChanged);
            auto pushCall = iface.asyncCall(u"PushNotification"_s, quint32(77), u"Auth"_s, u"Sign in"_s,
                                            u"Your verification code is 551199"_s, QStringList{u"open"_s}, true);
            QTRY_VERIFY_WITH_TIMEOUT(pushCall.isFinished() && spy.count() >= 1, 2000);

            auto itemsCall = iface.asyncCall(u"GetItems"_s);
            QTRY_VERIFY_WITH_TIMEOUT(itemsCall.isFinished(), 2000);
            QDBusReply<QString> itemsReply(itemsCall.reply());
            QVERIFY(itemsReply.isValid());
            const QJsonArray arr = QJsonDocument::fromJson(itemsReply.value().toUtf8()).array();
            QCOMPARE(arr.size(), 2);
            QCOMPARE(arr[0].toObject().value(u"kind"_s).toString(), u"question"_s);
            QCOMPARE(arr[1].toObject().value(u"kind"_s).toString(), u"code"_s);

            auto codeCall = iface.asyncCall(u"ConsumeCode"_s, u"code:77"_s);
            QTRY_VERIFY_WITH_TIMEOUT(codeCall.isFinished(), 2000);
            QDBusReply<QString> codeReply(codeCall.reply());
            QVERIFY(codeReply.isValid());
            QCOMPARE(codeReply.value(), u"551199"_s);

            // Closing notification removes question everywhere.
            auto closeCall = iface.asyncCall(u"CloseNotification"_s, quint32(77));
            QTRY_VERIFY_WITH_TIMEOUT(closeCall.isFinished(), 2000);
            QTRY_COMPARE_WITH_TIMEOUT(store.orderedItems().size(), 0, 1000);

            // Real sender: Taos::Notifyd::PresenterHub pushes notification/question and closes it.
            {
                QDBusConnection notifyBus = QDBusConnection::connectToBus(addr, u"pilld-notifyd"_s);
                QVERIFY(notifyBus.isConnected());
                Taos::Notifyd::PresenterHub hub;
                QVERIFY(hub.attach(notifyBus));
                Taos::Notifyd::Notification n;
                n.fdId = 88;
                n.appName = u"Agent"_s;
                n.summary = u"Approve deploy?"_s;
                n.body = u"Click approve to continue"_s;
                n.actions = {{u"approve"_s, u"Approve"_s}};
                hub.show(u":1.999"_s, n, {});
                QTRY_COMPARE_WITH_TIMEOUT(store.orderedItems().size(), 1, 2000);
                QCOMPARE(store.orderedItems().first().kind, PillKind::Question);
                QCOMPARE(store.orderedItems().first().notifyId, quint32(88));
                hub.appClosed(u":1.999"_s, 88);
                QTRY_COMPARE_WITH_TIMEOUT(store.orderedItems().size(), 0, 2000);
            }
            QDBusConnection::disconnectFromBus(u"pilld-notifyd"_s);

            // Dead sender cleanup: items pushed by a client are removed when it leaves the bus.
            {
                QDBusConnection transientBus = QDBusConnection::connectToBus(addr, u"pilld-transient"_s);
                QVERIFY(transientBus.isConnected());
                QDBusInterface tIface(QLatin1String(kServiceName), QLatin1String(kObjectPath),
                                      QLatin1String(kInterface), transientBus);
                auto mCall = tIface.asyncCall(u"PushMedia"_s, u"player1"_s, u"Song"_s, u"Artist"_s,
                                              QString(), true, true);
                auto pCall = tIface.asyncCall(u"PushPrivacy"_s, u"mic"_s, true);
                QTRY_VERIFY_WITH_TIMEOUT(mCall.isFinished() && pCall.isFinished(), 2000);
                QTRY_COMPARE_WITH_TIMEOUT(store.orderedItems().size(), 2, 2000);
            }
            QDBusConnection::disconnectFromBus(u"pilld-transient"_s);
            QTRY_COMPARE_WITH_TIMEOUT(store.orderedItems().size(), 0, 2000);
        }
        QDBusConnection::disconnectFromBus(u"pilld-srv"_s);
        QDBusConnection::disconnectFromBus(u"pilld-cli"_s);
        busProc.terminate();
        busProc.waitForFinished(3000);
    }
};

QTEST_MAIN(PilldTest)
#include "test_pilld.moc"
