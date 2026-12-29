// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QDBusConnection>
#include <QDBusInterface>
#include <QDBusPendingCall>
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
#include "shellcaller.h"
#include "toastsettings.h"
#include <sys/stat.h>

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
        store.ingestNotification(3, u"Agent"_s, u"Deploy?"_s, u"Approve release?"_s,
                                 {u"approve\tApprove"_s, u"deny\tDeny"_s}, true);

        const auto items = store.orderedItems();
        QStringList kinds;
        for (const auto &it : items) kinds << kindName(it.kind);
        QCOMPARE(kinds, (QStringList{
            u"code"_s,
            u"volume"_s,
            u"question"_s,     // the newest of the three that share a place
            u"notification"_s,
            u"timer_end"_s,
            u"notification"_s,
            u"media"_s,
            u"privacy"_s,
            u"timer"_s,
        }));
        // Action labels preserved as {key, label}.
        const QJsonArray arr = QJsonDocument::fromJson(store.toJson().toUtf8()).array();
        const QJsonArray acts = arr[2].toObject().value(u"actions"_s).toArray();
        QCOMPARE(acts.size(), 2);
        QCOMPARE(acts[0].toObject().value(u"key"_s).toString(), u"approve"_s);
        QCOMPARE(acts[0].toObject().value(u"label"_s).toString(), u"Approve"_s);
    }

    void aWaitingQuestionHidesNothingThatComesAfterIt() {
        PillStore store;
        store.setLocked(false);
        const auto top = [&store] { return store.orderedItems().constFirst(); };
        const QStringList answers{u"approve\tApprove"_s, u"deny\tDeny"_s};
        store.ingestNotification(1, u"Agent"_s, u"Deploy?"_s, u"Approve release?"_s, answers, true);
        store.ingestNotification(2, u"Mail"_s, u"Hello"_s, u"Plain message"_s, {}, false);
        QCOMPARE(kindName(top().kind), u"notification"_s);
        store.expireNotification(2);
        QCOMPARE(kindName(top().kind), u"question"_s);
        store.pushTimer(u"t"_s, u"Pasta"_s, 0, true);
        QCOMPARE(kindName(top().kind), u"timer_end"_s);
        store.ingestNotification(3, u"Agent"_s, u"Another?"_s, u"Approve that?"_s, answers, true);
        QCOMPARE(top().notifyId, 3u); // a new question is seen at once too
        store.pushMedia(u"mpv"_s, u"Track"_s, u"Artist"_s, QString(), true, true);
        QCOMPARE(top().notifyId, 3u); // music lasts: it stays behind
    }

    void lockedScreenShowsOnlyVolumeAndRedactedMedia() {
        PillStore store;
        QVERIFY(store.locked());  // fail closed by default
        store.setVolumeTtlMs(0);
        store.setCodeTtlMs(0);

        store.pushVolume(42, true);
        store.pushBrightness(80);
        store.pushMedia(u"p1"_s, u"Private Podcast"_s, u"Host Name"_s, u"data:image/png;base64,iVBORw0KGgo="_s, true, true);
        store.ingestNotification(10, u"Bank"_s, u"Verification code"_s, u"Your OTP is 918273"_s, {}, false);
        store.ingestNotification(11, u"Agent"_s, u"Secret question"_s, u"Approve?"_s, {u"yes\tYes"_s}, true);
        store.pushPrivacy(u"camera"_s, true);

        const QJsonArray lockedArr = QJsonDocument::fromJson(store.toJson().toUtf8()).array();
        QCOMPARE(lockedArr.size(), 2);
        QCOMPARE(lockedArr[0].toObject().value(u"kind"_s).toString(), u"volume"_s);
        QCOMPARE(lockedArr[0].toObject().value(u"percent"_s).toInt(), 42);
        QCOMPARE(lockedArr[0].toObject().value(u"muted"_s).toBool(), true);
        QCOMPARE(lockedArr[1].toObject().value(u"kind"_s).toString(), u"media"_s);
        QCOMPARE(lockedArr[1].toObject().value(u"playing"_s).toBool(), true);
        QVERIFY(!lockedArr[1].toObject().contains(u"title"_s));
        QVERIFY(!lockedArr[1].toObject().contains(u"artist"_s));
        QVERIFY(!lockedArr[1].toObject().contains(u"artUrl"_s));
        QCOMPARE(store.consumeCode(u"code:10"_s), QString());

        // Unlock: all items appear, and code is redacted from BOTH Code and companion Notification items.
        store.setLocked(false);
        QVERIFY(!store.toJson().contains(u"918273"_s));
        QCOMPARE(store.consumeCode(u"code:10"_s), u"918273"_s);
        QCOMPARE(store.consumeCode(u"code:10"_s), QString());

        // Dismiss is also refused while locked.
        PillService svc(&store);
        store.setLocked(true);
        svc.dismiss(u"notify:11"_s);
        store.setLocked(false);
        QVERIFY(store.toJson().contains(u"Secret question"_s));
        svc.dismiss(u"notify:11"_s);
        QVERIFY(!store.toJson().contains(u"Secret question"_s));
    }

    void loginCodeExtractionRedactionAndReplacement() {
        QCOMPARE(extractLoginCode(u"Verification"_s, u"Your code is 123456"_s), u"123456"_s);
        QCOMPARE(extractLoginCode(u"2FA"_s, u"Use 739-204 to sign in"_s), u"739204"_s);
        QCOMPARE(extractLoginCode(u"Auth"_s, u"OTP: 482910"_s), u"482910"_s);
        // False positives.
        QCOMPARE(extractLoginCode(u"Security"_s, u"New sign-in from London in 2026"_s), QString());
        QCOMPARE(extractLoginCode(u"Security"_s, u"Security update 2026 is ready"_s), QString());
        QCOMPARE(extractLoginCode(u"Server"_s, u"error code 5021"_s), QString());
        QCOMPARE(extractLoginCode(u"Shop"_s, u"Use discount code 2025 at checkout"_s), QString());
        QCOMPARE(extractLoginCode(u"Login alert"_s, u"Order 4812 shipped today"_s), QString());
        QCOMPARE(extractLoginCode(u"Sign-in"_s, u"Connected on port 8080"_s), QString());
        QCOMPARE(extractLoginCode(u"Receipt"_s, u"Total $1234 on 2026-12-27"_s), QString());
        QCOMPARE(extractLoginCode(u"Calendar"_s, u"Meeting at 1400 in room 2026"_s), QString());

        // Newline/tab split code is masked using exact matched substring.
        PillStore store;
        store.setLocked(false);
        store.setVolumeTtlMs(60);
        store.setCodeTtlMs(100);
        store.ingestNotification(42, u"Auth"_s, u"Login"_s, u"OTP code 654\n321"_s, {}, false);
        QVERIFY(!store.toJson().contains(u"654"_s));
        QVERIFY(!store.toJson().contains(u"321"_s));
        QCOMPARE(store.orderedItems().size(), 2);  // code + notification

        // Replacing the notification without a code immediately drops the old code item.
        store.ingestNotification(42, u"Auth"_s, u"Login"_s, u"Signed in successfully"_s, {}, false);
        QCOMPARE(store.orderedItems().size(), 1);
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
        QCOMPARE(sanitizeArtUrl(u"data:image/png;base64,"_s + QString(100000, QLatin1Char('A'))), QString());
    }

    void dbusEndToEndWithRealPresenterHubAndAuth() {
        const QString dbusBin = QStringLiteral(TAOS_DBUS_DAEMON);
        if (dbusBin.isEmpty() || !QFile::exists(dbusBin)) QSKIP("dbus-daemon not available");

        QProcess busProc;
        busProc.start(dbusBin, {u"--session"_s, u"--print-address=1"_s, u"--nofork"_s});
        QVERIFY(busProc.waitForStarted(3000));
        QVERIFY(busProc.waitForReadyRead(3000));
        const QString addr = QString::fromUtf8(busProc.readLine()).trimmed();
        QVERIFY(!addr.isEmpty());

        {
            QDBusConnection notifyBus = QDBusConnection::connectToBus(addr, u"pilld-notifyd"_s);
            QDBusConnection toastsBus = QDBusConnection::connectToBus(addr, u"pilld-toasts"_s);
            QDBusConnection srvBus = QDBusConnection::connectToBus(addr, u"pilld-srv"_s);
            QDBusConnection faceBus = QDBusConnection::connectToBus(addr, u"pilld-face"_s);
            QDBusConnection strangerBus = QDBusConnection::connectToBus(addr, u"pilld-stranger"_s);
            QVERIFY(notifyBus.isConnected() && toastsBus.isConnected() && srvBus.isConnected()
                    && faceBus.isConnected() && strangerBus.isConnected());

            auto callDbus = [](QDBusConnection &bus, const QString &svc, const QString &path,
                               const QString &iface, const QString &method, const QVariantList &args = {}) {
                QDBusMessage m = QDBusMessage::createMethodCall(svc, path, iface, method);
                m.setArguments(args);
                return bus.asyncCall(m);
            };

            // 1. Start notifyd BEFORE pilld and register taos-toasts as presenter.
            QVERIFY(notifyBus.registerService(u"org.freedesktop.Notifications"_s));
            Taos::Notifyd::PresenterHub hub;
            QVERIFY(hub.attach(notifyBus));
            auto regToast = callDbus(toastsBus, u"org.freedesktop.Notifications"_s, u"/my/taos/Notifyd"_s,
                                     u"my.taos.Notifyd.Presenter1"_s, u"Register"_s);
            QTRY_VERIFY_WITH_TIMEOUT(regToast.isFinished(), 2000);
            QVERIFY(hub.hasPresenter());

            // Show a clickable default-only notification BEFORE pilld starts.
            Taos::Notifyd::Notification preNotif;
            preNotif.fdId = 50;
            preNotif.appName = u"MailApp"_s;
            preNotif.summary = u"Inbox"_s;
            preNotif.body = u"New message"_s;
            preNotif.actions = {{u"default"_s, u"Open"_s}, {u"archive"_s, u"Archive"_s}};
            hub.show(u":1.900"_s, preNotif, {});

            // 2. Now start taos-pilld -> notifyd replays live list automatically.
            PillStore store;
            store.setLocked(false);
            store.setVolumeTtlMs(0);
            PillService service(&store);
            QVERIFY(service.attach(srvBus));

            QTRY_COMPARE_WITH_TIMEOUT(store.orderedItems().size(), 1, 2000);
            const PillItem replayed = store.orderedItems().first();
            QCOMPARE(replayed.appName, u"MailApp"_s);
            QCOMPARE(replayed.kind, PillKind::Notification);  // default + plain button is NOT a question!
            QCOMPARE(replayed.actions.size(), 1);
            QCOMPARE(replayed.actions[0].key, u"archive"_s);
            QCOMPARE(replayed.actions[0].label, u"Archive"_s);

            // 3. Unregistered caller gets AccessDenied on GetItems, ConsumeCode, Dismiss, PushNotification.
            auto badGet = callDbus(strangerBus, QLatin1String(kServiceName), QLatin1String(kObjectPath),
                                   QLatin1String(kInterface), u"GetItems"_s);
            auto badPush = callDbus(strangerBus, QLatin1String(kServiceName), QLatin1String(kObjectPath),
                                    QLatin1String(kInterface), u"PushNotification"_s,
                                    {quint32(99), u"Evil"_s, u"Fake"_s, u"Body"_s, QStringList{}, true, u"evil"_s, u"normal"_s});
            QTRY_VERIFY_WITH_TIMEOUT(badGet.isFinished() && badPush.isFinished(), 2000);
            QVERIFY(badGet.isError());
            QVERIFY(badPush.isError());

            // Untrusted executable directory is rejected by RegisterFace and PushPrivacy.
            service.pushPrivacy(u"camera"_s, true);
            QTRY_VERIFY_WITH_TIMEOUT(store.toJson().contains(u"privacy:camera"_s), 2000);
            service.setTrustedDirs({u"/nonexistent/taos/shell/bin"_s});
            auto badReg = callDbus(strangerBus, QLatin1String(kServiceName), QLatin1String(kObjectPath),
                                   QLatin1String(kInterface), u"RegisterFace"_s);
            auto badPriv = callDbus(strangerBus, QLatin1String(kServiceName), QLatin1String(kObjectPath),
                                    QLatin1String(kInterface), u"PushPrivacy"_s, {u"camera"_s, false});
            QTRY_VERIFY_WITH_TIMEOUT(badReg.isFinished() && badPriv.isFinished(), 2000);
            QVERIFY(badReg.isError());
            QVERIFY(badPriv.isError());
            QVERIFY(store.toJson().contains(u"privacy:camera"_s));
            service.pushPrivacy(u"camera"_s, false);
            QTRY_VERIFY_WITH_TIMEOUT(!store.toJson().contains(u"privacy:camera"_s), 2000);

            // 4. Register trusted face and test InvokeAction, Reply, and Dismiss through REAL PresenterHub
            //    while taos-toasts is registered as presenter!
            service.setTrustedDirs(Taos::ShellCaller::defaultTrustedDirs());
            auto okReg = callDbus(faceBus, QLatin1String(kServiceName), QLatin1String(kObjectPath),
                                  QLatin1String(kInterface), u"RegisterFace"_s);
            QTRY_VERIFY_WITH_TIMEOUT(okReg.isFinished(), 2000);
            QVERIFY(!okReg.isError());

            // External decision question + inline reply.
            QSignalSpy extActSpy(&hub, &Taos::Notifyd::PresenterHub::externalAction);
            QSignalSpy extRepSpy(&hub, &Taos::Notifyd::PresenterHub::externalReply);
            QJsonObject extJson{
                {u"id"_s, 60},
                {u"app"_s, u"Decisions"_s},
                {u"summary"_s, u"Deploy?"_s},
                {u"body"_s, u"Approve deploy"_s},
                {u"inline_reply"_s, true},
                {u"actions"_s, QJsonArray{QJsonObject{{u"key"_s, u"approve"_s}, {u"label"_s, u"Approve"_s}}}},
            };
            hub.showExternal(60, extJson);
            QTRY_COMPARE_WITH_TIMEOUT(store.orderedItems().size(), 2, 2000);
            QCOMPARE(store.orderedItems().first().kind, PillKind::Question);
            QCOMPARE(store.orderedItems().first().appName, u"Decisions"_s);

            // InvokeAction and Reply through pilld reach PresenterHub even with toasts registered!
            auto actCall = callDbus(faceBus, QLatin1String(kServiceName), QLatin1String(kObjectPath),
                                    QLatin1String(kInterface), u"InvokeAction"_s, {quint32(60), u"approve"_s});
            auto repCall = callDbus(faceBus, QLatin1String(kServiceName), QLatin1String(kObjectPath),
                                    QLatin1String(kInterface), u"Reply"_s, {quint32(60), u"Ship it"_s});
            QTRY_VERIFY_WITH_TIMEOUT(actCall.isFinished() && repCall.isFinished(), 2000);
            QTRY_COMPARE_WITH_TIMEOUT(extActSpy.count(), 1, 2000);
            QTRY_COMPARE_WITH_TIMEOUT(extRepSpy.count(), 1, 2000);

            // Dismiss through pilld closes in PresenterHub and removes from PillStore.
            auto disCall = callDbus(faceBus, QLatin1String(kServiceName), QLatin1String(kObjectPath),
                                    QLatin1String(kInterface), u"Dismiss"_s, {u"notify:50"_s});
            QTRY_VERIFY_WITH_TIMEOUT(disCall.isFinished(), 2000);
            QTRY_VERIFY_WITH_TIMEOUT(!hub.isLive(50), 2000);
            QTRY_COMPARE_WITH_TIMEOUT(store.orderedItems().size(), 1, 2000);
            hub.closeExternal(60, 2);
            QTRY_COMPARE_WITH_TIMEOUT(store.orderedItems().size(), 0, 2000);

            // 5. Well-known name released does NOT drop items; unique connection disconnect DOES.
            {
                QDBusConnection playerBus = QDBusConnection::connectToBus(addr, u"pilld-player"_s);
                QVERIFY(playerBus.isConnected());
                QVERIFY(playerBus.registerService(u"org.mpris.MediaPlayer2.testplayer"_s));
                auto mCall = callDbus(playerBus, QLatin1String(kServiceName), QLatin1String(kObjectPath),
                                      QLatin1String(kInterface), u"PushMedia"_s,
                                      {u"p1"_s, u"Song"_s, u"Artist"_s, QString(), true, true});
                QTRY_VERIFY_WITH_TIMEOUT(mCall.isFinished(), 2000);
                QTRY_COMPARE_WITH_TIMEOUT(store.orderedItems().size(), 1, 2000);

                // Releasing the well-known name must keep the item alive while the process stays connected.
                QVERIFY(playerBus.unregisterService(u"org.mpris.MediaPlayer2.testplayer"_s));
                QTest::qWait(80);
                QCOMPARE(store.orderedItems().size(), 1);
            }
            QDBusConnection::disconnectFromBus(u"pilld-player"_s);
            QTRY_COMPARE_WITH_TIMEOUT(store.orderedItems().size(), 0, 2000);

            // 6. kMaxLive (256) eviction closes the evicted notification in pilld.
            for (quint32 i = 100; i <= 100 + Taos::Notifyd::kMaxLive; ++i) {
                Taos::Notifyd::Notification bn;
                bn.fdId = i;
                bn.appName = u"Burst"_s;
                bn.summary = u"Msg %1"_s.arg(i);
                hub.show(u":1.901"_s, bn, {});
            }
            const QString lastSummary = u"Msg %1\""_s.arg(100 + Taos::Notifyd::kMaxLive);
            QTRY_VERIFY_WITH_TIMEOUT(store.toJson().contains(lastSummary) && !store.toJson().contains(u"Msg 100\""_s), 5000);
            QCOMPARE(store.orderedItems().size(), Taos::Notifyd::kMaxLive);

            // 7. After pilld is verified, an on-disk update (which would fail a fresh exe check)
            //    must NOT break answers from the already-verified unique name.
            hub.setTrustedDirs({u"/nonexistent/after-update"_s});
            Taos::Notifyd::Notification afterUpd;
            afterUpd.fdId = 500;
            afterUpd.appName = u"Mail"_s;
            afterUpd.summary = u"After update"_s;
            hub.show(u":1.902"_s, afterUpd, {});
            QTRY_VERIFY_WITH_TIMEOUT(hub.isLive(500), 2000);
            auto updDismiss = callDbus(faceBus, QLatin1String(kServiceName), QLatin1String(kObjectPath),
                                       QLatin1String(kInterface), u"Dismiss"_s, {u"notify:500"_s});
            QTRY_VERIFY_WITH_TIMEOUT(updDismiss.isFinished(), 2000);
            QTRY_VERIFY_WITH_TIMEOUT(!hub.isLive(500), 2000);

            // 7b. Privacy sender-set rules: (a) two trusted senders set camera, one clears -> stays,
            //     second clears -> goes; (b) one disconnects -> stays, second clears -> goes;
            //     (c) a third trusted sender that never set it cannot clear it;
            //     (d) after trusted dirs no longer fit (on-disk update), clearing still works via remembered unique name.
            service.setTrustedDirs(Taos::ShellCaller::defaultTrustedDirs());
            {
                QDBusConnection p1 = QDBusConnection::connectToBus(addr, u"pilld-priv-1"_s);
                QDBusConnection p2 = QDBusConnection::connectToBus(addr, u"pilld-priv-2"_s);
                QDBusConnection p3 = QDBusConnection::connectToBus(addr, u"pilld-priv-3"_s);
                QVERIFY(p1.isConnected() && p2.isConnected() && p3.isConnected());

                // (a) p1 and p2 both set camera; p1 clears -> stays; (c) p3 (never set) tries to clear -> stays; p2 clears -> goes.
                auto s1 = callDbus(p1, QLatin1String(kServiceName), QLatin1String(kObjectPath), QLatin1String(kInterface), u"PushPrivacy"_s, {u"camera"_s, true});
                auto s2 = callDbus(p2, QLatin1String(kServiceName), QLatin1String(kObjectPath), QLatin1String(kInterface), u"PushPrivacy"_s, {u"camera"_s, true});
                QTRY_VERIFY_WITH_TIMEOUT(s1.isFinished() && s2.isFinished(), 2000);
                QVERIFY(!s1.isError() && !s2.isError());
                QTRY_VERIFY_WITH_TIMEOUT(store.toJson().contains(u"privacy:camera"_s), 2000);

                auto c1 = callDbus(p1, QLatin1String(kServiceName), QLatin1String(kObjectPath), QLatin1String(kInterface), u"PushPrivacy"_s, {u"camera"_s, false});
                QTRY_VERIFY_WITH_TIMEOUT(c1.isFinished(), 2000);
                QVERIFY(!c1.isError());
                QTest::qWait(50);
                QVERIFY(store.toJson().contains(u"privacy:camera"_s));

                auto c3 = callDbus(p3, QLatin1String(kServiceName), QLatin1String(kObjectPath), QLatin1String(kInterface), u"PushPrivacy"_s, {u"camera"_s, false});
                QTRY_VERIFY_WITH_TIMEOUT(c3.isFinished(), 2000);
                QVERIFY(!c3.isError());
                QTest::qWait(50);
                QVERIFY(store.toJson().contains(u"privacy:camera"_s));

                auto c2 = callDbus(p2, QLatin1String(kServiceName), QLatin1String(kObjectPath), QLatin1String(kInterface), u"PushPrivacy"_s, {u"camera"_s, false});
                QTRY_VERIFY_WITH_TIMEOUT(c2.isFinished(), 2000);
                QVERIFY(!c2.isError());
                QTRY_VERIFY_WITH_TIMEOUT(!store.toJson().contains(u"privacy:camera"_s), 2000);

                // (b) p1 and p2 both set mic; p2 disconnects -> stays; (d) trusted dirs change (update) -> p1 clears -> goes.
                auto m1 = callDbus(p1, QLatin1String(kServiceName), QLatin1String(kObjectPath), QLatin1String(kInterface), u"PushPrivacy"_s, {u"mic"_s, true});
                {
                    QDBusConnection p2b = QDBusConnection::connectToBus(addr, u"pilld-priv-2b"_s);
                    QVERIFY(p2b.isConnected());
                    auto m2 = callDbus(p2b, QLatin1String(kServiceName), QLatin1String(kObjectPath), QLatin1String(kInterface), u"PushPrivacy"_s, {u"mic"_s, true});
                    QTRY_VERIFY_WITH_TIMEOUT(m1.isFinished() && m2.isFinished(), 2000);
                    QTRY_VERIFY_WITH_TIMEOUT(store.toJson().contains(u"privacy:mic"_s), 2000);
                }
                QDBusConnection::disconnectFromBus(u"pilld-priv-2b"_s);
                QTest::qWait(80);
                QVERIFY(store.toJson().contains(u"privacy:mic"_s));

                service.setTrustedDirs({u"/nonexistent/after-update"_s});
                auto mc1 = callDbus(p1, QLatin1String(kServiceName), QLatin1String(kObjectPath), QLatin1String(kInterface), u"PushPrivacy"_s, {u"mic"_s, false});
                QTRY_VERIFY_WITH_TIMEOUT(mc1.isFinished(), 2000);
                QVERIFY(!mc1.isError());
                QTRY_VERIFY_WITH_TIMEOUT(!store.toJson().contains(u"privacy:mic"_s), 2000);
            }
            QDBusConnection::disconnectFromBus(u"pilld-priv-1"_s);
            QDBusConnection::disconnectFromBus(u"pilld-priv-2"_s);
            QDBusConnection::disconnectFromBus(u"pilld-priv-3"_s);
        }
        QDBusConnection::disconnectFromBus(u"pilld-notifyd"_s);
        QDBusConnection::disconnectFromBus(u"pilld-toasts"_s);
        QDBusConnection::disconnectFromBus(u"pilld-srv"_s);
        QDBusConnection::disconnectFromBus(u"pilld-face"_s);
        QDBusConnection::disconnectFromBus(u"pilld-stranger"_s);

        // 8. Untrusted owner of my.taos.Pilld must NOT receive PushNotification or replay.
        {
            QDBusConnection notifydBus2 = QDBusConnection::connectToBus(addr, u"pilld-notifyd-untrusted"_s);
            QDBusConnection fakePilldBus = QDBusConnection::connectToBus(addr, u"pilld-fake"_s);
            QVERIFY(notifydBus2.isConnected() && fakePilldBus.isConnected());
            QVERIFY(notifydBus2.registerService(u"org.freedesktop.Notifications"_s));

            Taos::Notifyd::PresenterHub hub2;
            hub2.setTrustedDirs({u"/nonexistent/trusted"_s});
            QVERIFY(hub2.attach(notifydBus2));

            PillStore untrustedStore;
            PillService untrustedSvc(&untrustedStore);
            QVERIFY(untrustedSvc.attach(fakePilldBus));

            Taos::Notifyd::Notification un;
            un.fdId = 601;
            un.appName = u"SecretApp"_s;
            un.summary = u"Private text"_s;
            hub2.show(u":1.903"_s, un, {});
            QTest::qWait(150);
            QCOMPARE(untrustedStore.orderedItems().size(), 0);
        }
        QDBusConnection::disconnectFromBus(u"pilld-notifyd-untrusted"_s);
        QDBusConnection::disconnectFromBus(u"pilld-fake"_s);
        busProc.terminate();
        busProc.waitForFinished(3000);
    }

    void codeInAppNameRedacted() {
        PillStore store;
        store.setLocked(false);
        store.ingestNotification(99, u"Auth 482910"_s, u"Your login code is 482910"_s, u""_s, {}, false, u":1.9"_s);
        const auto items = store.orderedItems();
        QCOMPARE(items.size(), 2);
        for (const PillItem &it : items) {
            QVERIFY2(!it.appName.contains(u"482910"_s), qPrintable(it.appName));
        }
    }

    void spoofedExePathWithDifferentInodeRefused() {
        QTemporaryDir dir;
        QVERIFY(dir.isValid());
        const QString trustedBin = dir.path() + u"/taos-dock"_s;
        const QString otherBin = dir.path() + u"/other-bin"_s;
        {
            QFile f(trustedBin);
            QVERIFY(f.open(QIODevice::WriteOnly));
            f.write("trusted");
        }
        {
            QFile f(otherBin);
            QVERIFY(f.open(QIODevice::WriteOnly));
            f.write("spoofed");
        }
        struct stat trustedSt {}, otherSt {};
        QCOMPARE(::stat(QFile::encodeName(trustedBin).constData(), &trustedSt), 0);
        QCOMPARE(::stat(QFile::encodeName(otherBin).constData(), &otherSt), 0);
        QVERIFY(trustedSt.st_ino != otherSt.st_ino);

        // Matching path AND matching (st_dev, st_ino) is accepted.
        QVERIFY(Taos::ShellCaller::isTrustedExeIdentity(trustedBin, trustedSt.st_dev, trustedSt.st_ino, {dir.path()}));
        // Same trusted path text, but different inode (mount-namespace bind mount spoof) is REFUSED.
        QVERIFY(!Taos::ShellCaller::isTrustedExeIdentity(trustedBin, otherSt.st_dev, otherSt.st_ino, {dir.path()}));
    }

    void dndAndMutedAppFiltering() {
        QTemporaryDir tmp;
        QVERIFY(tmp.isValid());
        ToastSettings settings(tmp.path() + u"/notifications.json"_s, false);

        PillStore store;
        store.setLocked(false);
        store.setVolumeTtlMs(0);
        store.setCodeTtlMs(0);
        store.setToastSettings(&settings);

        // 1. DND on + normal notification (even with login code) -> no notification item, no code item.
        QVERIFY(settings.set(u"dnd"_s, true));
        store.ingestNotification(101, u"Auth"_s, u"Sign in"_s, u"Your login code is 482910"_s, {}, false,
                                 QString(), u"auth"_s, u"normal"_s);
        QCOMPARE(store.orderedItems().size(), 0);

        // Volume, media, privacy, and timer are untouched by DND.
        store.pushVolume(55, false);
        store.pushMedia(u"mpv"_s, u"Track"_s, u"Artist"_s, QString(), true, true);
        store.pushPrivacy(u"mic"_s, true);
        store.pushTimer(u"t1"_s, u"Tea"_s, 15000, false);
        QCOMPARE(store.orderedItems().size(), 4);
        store.remove(u"volume"_s);
        store.clearMedia(u"mpv"_s);
        store.pushPrivacy(u"mic"_s, false);
        store.clearTimer(u"t1"_s);
        QCOMPARE(store.orderedItems().size(), 0);

        // 2. DND on + critical notification -> shown.
        store.ingestNotification(102, u"Battery"_s, u"Low battery"_s, u"5% remaining"_s, {}, false,
                                 QString(), u"battery"_s, u"critical"_s);
        QCOMPARE(store.orderedItems().size(), 1);
        QCOMPARE(store.orderedItems().first().id, u"notify:102"_s);

        // 3. Muted app + critical notification -> suppressed (decide() mutes even critical).
        settings.setMuted(u"chat"_s, true);
        store.ingestNotification(103, u"Chat"_s, u"Urgent ping"_s, u"Hello"_s, {}, false,
                                 QString(), u"chat"_s, u"critical"_s);
        QCOMPARE(store.orderedItems().size(), 1);

        // 4. Replace after muting -> old item (and any login code) is removed immediately.
        settings.setMuted(u"battery"_s, true);
        store.ingestNotification(102, u"Battery"_s, u"Low battery"_s, u"4% remaining"_s, {}, false,
                                 QString(), u"battery"_s, u"critical"_s);
        QCOMPARE(store.orderedItems().size(), 0);

        // 5. DND off -> normal notification from unmuted app shows again.
        QVERIFY(settings.set(u"dnd"_s, false));
        store.ingestNotification(104, u"Mail"_s, u"Inbox"_s, u"New message"_s, {}, false,
                                 QString(), u"mail"_s, u"normal"_s);
        QCOMPARE(store.orderedItems().size(), 1);
        QCOMPARE(store.orderedItems().first().id, u"notify:104"_s);
    }
};

QTEST_MAIN(PilldTest)
#include "test_pilld.moc"
