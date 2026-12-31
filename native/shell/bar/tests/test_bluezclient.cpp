// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QDBusObjectPath>
#include <QDBusPendingCallWatcher>
#include <QtTest>

#include "bluezclient.h"

#include "fakebluez.h"

class TestBluez : public QObject {
    Q_OBJECT
    PrivateBus bus;
    QDBusConnection clientBus{QStringLiteral("none")};
    std::unique_ptr<FakeBluez> bz;
    std::unique_ptr<BluezClient> client;
    int n = 0;

    void startClient() {
        client.reset(new BluezClient(clientBus));
        client->start();
    }
    static QStringList names(QAbstractItemModel *m) {
        QStringList l;
        for (int i = 0; i < m->rowCount(); ++i) l << m->index(i, 0).data(BtModel::NameRole).toString();
        return l;
    }
    void makeFake(bool adapter = true) {
        auto fake = bus.connect(QStringLiteral("fake%1").arg(n));
        bz.reset(new FakeBluez(fake, adapter));
        QVERIFY(fake.registerService(BZ));
    }
    QString pairedDevice() {
        bz->addDevice("05", "AirPods", true, false);
        startClient();
        [this] { QTRY_VERIFY(client->switchVisible()); }();
        return HCI + "/dev_05";
    }
    // Connect answers with an error; after connectsAfterMs (if given) the device connects all the same.
    void connectFails(int connectsAfterMs = -1) {
        bz->methods[DV + ".Connect"] = [this, connectsAfterMs](const QDBusMessage &m) {
            const QString p = m.path();
            bz->error(m, "org.bluez.Error.Failed");
            if (connectsAfterMs >= 0)
                QTimer::singleShot(connectsAfterMs, bz.get(), [this, p] { bz->setProp(p, DV, "Connected", true); });
        };
    }
    bool busy(const QString &p) const { return client->devices()->entry(p)->busy; }
private slots:
    void initTestCase() { QVERIFY2(bus.start(), "dbus-daemon"); }
    void init() { ++n; clientBus = bus.connect(QStringLiteral("client%1").arg(n)); }
    void cleanup() {
        client.reset();
        if (bz) bz->bus().unregisterService(BZ);
        bz.reset();
    }

    // A second press before the question is there must not take the question away.
    void askingTwiceKeepsTheQuestion() {
        makeFake();
        bz->addDevice("03", "Phone", false, false, -45);
        bz->addDevice("04", "Speaker", false, false, -70);
        startClient();
        QTRY_COMPARE(client->nearby()->rowCount(), 2);
        client->setActive(true);
        QTRY_VERIFY(!bz->agentPath.isEmpty());
        const QString phone = HCI + "/dev_03";
        client->pair(phone);
        client->pair(phone);
        QTRY_COMPARE(client->requestKind(), int(BluezAgent::Confirm));
        client->pair(phone);
        QTest::qWait(200);
        QCOMPARE(client->requestKind(), int(BluezAgent::Confirm));
        QCOMPARE(client->requestPath(), phone);
        QVERIFY2(client->errorText().isEmpty(), qPrintable(client->errorText()));
        // Another device's refusal leaves it alone too.
        bz->pairing.insert(HCI + "/dev_04");
        client->pair(HCI + "/dev_04");
        QTRY_VERIFY(!client->errorText().isEmpty());
        QCOMPARE(client->requestPath(), phone);
        QCOMPARE(client->requestKind(), int(BluezAgent::Confirm));
        bz->pairing.remove(HCI + "/dev_04");
        client->respond(false);
        QTRY_VERIFY(!busy(phone));
        // Answered: it can be asked again.
        client->pair(phone);
        QTRY_COMPARE(client->requestKind(), int(BluezAgent::Confirm));
        client->respond(true);
        QTRY_VERIFY(client->devices()->entry(phone)->paired);
    }

    void missingBackendSaysSo() {
        startClient();
        QTRY_VERIFY(!client->message().isEmpty());
        QVERIFY(!client->available());
        QCOMPARE(client->message(), QStringLiteral("Bluetooth is not available on this computer"));
        QVERIFY(!client->switchVisible());
    }
    void noAdapter() {
        makeFake(false);
        startClient();
        QTRY_VERIFY(client->available());
        QCOMPARE(client->message(), QStringLiteral("This computer has no Bluetooth adapter"));
    }
    void listsPairedAndNearby() {
        makeFake();
        bz->addDevice("01", "Keyboard", true, false);
        bz->addDevice("02", "Headphones", true, true, -50, 80);
        bz->addDevice("03", "Phone", false, false, -45);
        bz->addDevice("04", "Speaker", false, false, -70);
        bz->addDevice("05", "00-11-22", false, false, -30, -1, false);  // never gave a name: not worth listing
        startClient();
        QTRY_COMPARE(client->paired()->rowCount(), 2);
        QCOMPARE(names(client->paired()), (QStringList{"Headphones", "Keyboard"}));  // connected first
        QCOMPARE(names(client->nearby()), (QStringList{"Phone", "Speaker"}));        // by signal
        QCOMPARE(client->paired()->index(0, 0).data(BtModel::BatteryRole).toInt(), 80);
        QCOMPARE(client->paired()->index(1, 0).data(BtModel::BatteryRole).toInt(), -1);
        QCOMPARE(client->paired()->index(0, 0).data(BtModel::DescriptionRole).toString(),
                 QStringLiteral("Headphones, connected, battery 80 percent"));
        QCOMPARE(client->paired()->index(0, 0).data(BtModel::DetailRole).toString(), QStringLiteral("Connected, battery 80 %"));
        QVERIFY(client->message().isEmpty());
        QCOMPARE(client->pairedCount(), 2);
    }
    void powerSwitch() {
        makeFake();
        startClient();
        QTRY_VERIFY(client->switchVisible());
        client->setPowered(false);
        QTRY_VERIFY(!client->powered());
        QCOMPARE(client->message(), QStringLiteral("Bluetooth is off"));
        QVERIFY(bz->called("Properties.Set org.bluez.Adapter1.Powered"));
    }
    void discoveryAndAgentOnlyWhileOpen() {
        makeFake();
        startClient();
        QTRY_VERIFY(client->switchVisible());
        client->setActive(true);
        QTRY_VERIFY(client->discovering());
        QVERIFY(bz->called(AM + ".RegisterAgent"));
        QTRY_VERIFY(bz->called(AM + ".RequestDefaultAgent"));
        QCOMPARE(bz->lastArgs[AM + ".RegisterAgent"].value(1).toString(), QStringLiteral("KeyboardDisplay"));
        client->setActive(false);
        QTRY_VERIFY(!client->discovering());
        QTRY_VERIFY(bz->called(AM + ".UnregisterAgent"));
    }
    void pairWithPasskeyConfirm() {
        makeFake();
        bz->addDevice("03", "Phone", false, false, -45);
        startClient();
        QTRY_COMPARE(client->nearby()->rowCount(), 1);
        client->setActive(true);
        QTRY_VERIFY(!bz->agentPath.isEmpty());
        QSignalSpy ann(client.get(), &BluezClient::announcement);
        const QString path = client->nearby()->index(0, 0).data(BtModel::PathRole).toString();
        client->pair(path);
        QTRY_COMPARE(client->requestKind(), int(BluezAgent::Confirm));
        QCOMPARE(client->requestCode(), QStringLiteral("123456"));
        QCOMPARE(client->requestDevice(), QStringLiteral("Phone"));
        client->respond(true);
        QTRY_COMPARE(client->paired()->rowCount(), 1);
        QCOMPARE(client->requestKind(), 0);
        QTRY_VERIFY(bz->called(DV + ".Connect"));
        QVERIFY(bz->called("Properties.Set org.bluez.Device1.Trusted"));
        QTRY_VERIFY(client->paired()->index(0, 0).data(BtModel::ConnectedRole).toBool());
        QStringList said;
        for (const auto &a : ann) said << a.at(0).toString();
        QVERIFY2(said.contains(QString::fromUtf8("Paired with “Phone”")), qPrintable(said.join("|")));
        QVERIFY(client->errorText().isEmpty());
    }
    void pairRefusedIsExplained() {
        makeFake();
        bz->addDevice("03", "Phone", false, false);
        startClient();
        QTRY_COMPARE(client->nearby()->rowCount(), 1);
        client->setActive(true);
        QTRY_VERIFY(!bz->agentPath.isEmpty());
        client->pair(client->nearby()->index(0, 0).data(BtModel::PathRole).toString());
        QTRY_COMPARE(client->requestKind(), int(BluezAgent::Confirm));
        client->respond(false);  // the person says the codes do not match
        QTRY_VERIFY(!client->errorText().isEmpty());
        QCOMPARE(client->errorText(), QString::fromUtf8("“Phone” did not accept the pairing."));
        QCOMPARE(client->paired()->rowCount(), 0);
        QVERIFY(!bz->called(DV + ".Connect"));
    }
    void requestWhileClosedAsksForAttention() {
        makeFake();
        bz->addDevice("03", "Phone", false, false);
        startClient();
        QTRY_VERIFY(client->switchVisible());
        client->setActive(true);
        QTRY_VERIFY(!bz->agentPath.isEmpty());
        client->setActive(false);  // closed again, agent kept by the fake: simulate a stray request
        QSignalSpy att(client.get(), &BluezClient::attention);
        QDBusMessage ask = QDBusMessage::createMethodCall(clientBus.baseService(), "/org/taos/bar/Agent", "org.bluez.Agent1", "RequestAuthorization");
        ask.setArguments({opath(HCI + "/dev_03")});
        bz->bus().asyncCall(ask, 5000);
        QTRY_COMPARE(att.count(), 1);
        QCOMPARE(client->requestKind(), int(BluezAgent::Authorize));
        client->respond(false);
    }
    void connectDisconnectForget() {
        makeFake();
        bz->addDevice("01", "Keyboard", true, false);
        startClient();
        QTRY_COMPARE(client->paired()->rowCount(), 1);
        const QString p = client->paired()->index(0, 0).data(BtModel::PathRole).toString();
        client->connectDevice(p);
        QTRY_VERIFY(client->paired()->index(0, 0).data(BtModel::ConnectedRole).toBool());
        client->disconnectDevice(p);
        QTRY_VERIFY(!client->paired()->index(0, 0).data(BtModel::ConnectedRole).toBool());
        client->forget(p);
        QTRY_COMPARE(client->paired()->rowCount(), 0);
    }
    // BlueZ can answer Connect with an error while the device connects by itself a moment later.
    void failedConnectThatConnectsAnywayIsNeverAnError() {
        makeFake();
        const QString p = pairedDevice();
        connectFails(1000);
        QSignalSpy errors(client.get(), &BluezClient::errorChanged);
        QSignalSpy said(client.get(), &BluezClient::announcement);
        client->connectDevice(p);
        QTest::qWait(1700);
        QVERIFY(busy(p));  // still "Working"
        QTRY_VERIFY_WITH_TIMEOUT(!busy(p), 5000);
        QVERIFY(client->errorText().isEmpty());
        QCOMPARE(errors.count(), 0);
        QCOMPARE(said.count(), 1);
        QCOMPARE(said.at(0).at(0).toString(), QString::fromUtf8("Connected to “AirPods”"));
    }
    void errorClearsWhenThatDeviceConnectsLater() {
        makeFake();
        const QString p = pairedDevice();
        connectFails();
        client->connectDevice(p);
        QTRY_VERIFY_WITH_TIMEOUT(!client->errorText().isEmpty(), 6000);
        bz->setProp(p, DV, "Connected", true);
        QTRY_VERIFY(client->errorText().isEmpty());
    }
    void errorStaysWhenAnotherDeviceConnects() {
        makeFake();
        bz->addDevice("06", "Keyboard", true, false);
        const QString p = pairedDevice();
        connectFails();
        client->connectDevice(p);
        QTRY_VERIFY_WITH_TIMEOUT(!client->errorText().isEmpty(), 6000);
        bz->setProp(HCI + "/dev_06", DV, "Connected", true);
        QTRY_VERIFY(client->devices()->entry(HCI + "/dev_06")->connected);
        QCOMPARE(client->errorText(), QString::fromUtf8("Could not reach “AirPods”. Make sure it is on and close by."));
    }
    // Connected for a moment and dropped again before the second look: still a failure.
    void briefConnectionThenDropStillShowsTheError() {
        makeFake();
        const QString p = pairedDevice();
        connectFails(500);
        QTimer::singleShot(1500, bz.get(), [this, p] { bz->setProp(p, DV, "Connected", false); });
        client->connectDevice(p);
        QTRY_VERIFY_WITH_TIMEOUT(!client->errorText().isEmpty(), 6000);
        QVERIFY(!busy(p));
    }
    void alreadyConnectedIsNoError() {
        makeFake();
        const QString p = pairedDevice();
        bz->methods[DV + ".Connect"] = [this](const QDBusMessage &m) { bz->error(m, "org.bluez.Error.AlreadyConnected"); };
        QSignalSpy said(client.get(), &BluezClient::announcement);
        client->connectDevice(p);
        QTRY_COMPARE(said.count(), 1);
        QCOMPARE(said.at(0).at(0).toString(), QString::fromUtf8("Connected to “AirPods”"));
        QVERIFY(client->errorText().isEmpty());
        QVERIFY(!busy(p));
    }
    // Only a connect error goes on connect: a refused pairing is another kind (the link also comes up while pairing).
    void pairErrorStaysWhenTheLinkComesUp() {
        makeFake();
        const QString p = pairedDevice();
        bz->methods[DV + ".Pair"] = [this](const QDBusMessage &m) { bz->error(m, "org.bluez.Error.AuthenticationFailed"); };
        client->pair(p);
        QTRY_VERIFY(!client->errorText().isEmpty());
        bz->setProp(p, DV, "Connected", true);
        QTRY_VERIFY(client->devices()->entry(p)->connected);
        QVERIFY(!client->errorText().isEmpty());
    }
    void deviceGoneDuringTheWaitIsStillReported() {
        makeFake();
        const QString p = pairedDevice();
        connectFails();
        client->connectDevice(p);
        QTRY_VERIFY(bz->called(DV + ".Connect"));
        bz->emitSignal("/", "org.freedesktop.DBus.ObjectManager", "InterfacesRemoved", {opath(p), QVariant(QStringList{DV})});
        QTRY_COMPARE(client->paired()->rowCount(), 0);
        QTRY_VERIFY_WITH_TIMEOUT(!client->errorText().isEmpty(), 6000);
    }
    void forgottenDeviceLeavesNoError() {
        makeFake();
        const QString p = pairedDevice();
        connectFails();
        client->connectDevice(p);
        QTRY_VERIFY(bz->called(DV + ".Connect"));
        client->forget(p);
        QTRY_COMPARE(client->paired()->rowCount(), 0);
        QTest::qWait(3200);
        QVERIFY(client->errorText().isEmpty());
    }
    // A newer action on the same device: the older second look says nothing.
    void laterDisconnectDropsThePendingSecondLook() {
        makeFake();
        const QString p = pairedDevice();
        connectFails();
        client->connectDevice(p);
        QTRY_VERIFY(bz->called(DV + ".Connect"));
        QTest::qWait(300);
        client->disconnectDevice(p);
        QTest::qWait(3200);
        QVERIFY(client->errorText().isEmpty());
        QVERIFY(!busy(p));
    }
    void clientDestroyedDuringTheWait() {
        makeFake();
        const QString p = pairedDevice();
        connectFails();
        client->connectDevice(p);
        QTRY_VERIFY(bz->called(DV + ".Connect"));
        QTest::qWait(300);
        client.reset();
        QTest::qWait(3000);
    }
    void devicesAppearAndDisappearLive() {
        makeFake();
        startClient();
        QTRY_VERIFY(client->switchVisible());
        bz->addDevice("09", "Mouse", false, false, -40);
        bz->emitSignal("/", "org.freedesktop.DBus.ObjectManager", "InterfacesAdded", {opath(HCI + "/dev_09"), bz->added("09")});
        QTRY_COMPARE(names(client->nearby()), (QStringList{"Mouse"}));
        bz->emitSignal("/", "org.freedesktop.DBus.ObjectManager", "InterfacesRemoved", {opath(HCI + "/dev_09"), QVariant(QStringList{DV})});
        QTRY_COMPARE(client->nearby()->rowCount(), 0);
    }
    // The sound menu lists only paired audio devices; each row carries what a device matcher needs.
    void audioDevicesAndTheirData() {
        makeFake();
        bz->addDevice("01", "Keyboard", true, true);
        bz->setKind("01", "input-keyboard", {UUID_HID});
        bz->addDevice("02", "Headphones", true, false);
        bz->setKind("02", "audio-headphones", {UUID_A2DP_SINK});
        bz->addDevice("03", "Earbuds", true, true, -40, 80);
        bz->setKind("03", "audio-headset", {UUID_A2DP_SINK, UUID_HFP}, QStringLiteral("bluetooth:v004Cp2014d0B21"));
        bz->addDevice("04", "Speaker", true, false);
        bz->setKind("04", QString(), {UUID_A2DP_SINK});  // no icon: the UUIDs say it plays sound
        bz->addDevice("05", "Buds", false, false, -50);
        bz->setKind("05", "audio-headphones", {UUID_A2DP_SINK});
        startClient();
        QTRY_COMPARE(client->pairedAudio()->rowCount(), 3);
        QCOMPARE(client->pairedAudioCount(), 3);
        QCOMPARE(names(client->pairedAudio()), (QStringList{"Earbuds", "Headphones", "Speaker"}));
        const QModelIndex buds = client->pairedAudio()->index(0, 0);
        QVERIFY(buds.data(BtModel::AudioRole).toBool());
        QCOMPARE(buds.data(BtModel::AddressRole).toString(), QStringLiteral("AA:BB:CC:00:00:03"));
        QCOMPARE(buds.data(BtModel::UuidsRole).toStringList(), (QStringList{UUID_A2DP_SINK, UUID_HFP}));
        QCOMPARE(buds.data(BtModel::ModaliasRole).toString(), QStringLiteral("bluetooth:v004Cp2014d0B21"));
        QCOMPARE(client->paired()->rowCount(), 4);  // the network menu still shows everything paired
    }
    // The sound menu answers pairing questions while open, but looks for devices only when asked.
    void agentWithoutDiscovery() {
        makeFake();
        startClient();
        QTRY_VERIFY(client->switchVisible());
        client->setAgent(true);
        QTRY_VERIFY(bz->called(AM + ".RegisterAgent"));
        QTest::qWait(100);
        QVERIFY(!bz->called(AD + ".StartDiscovery"));
        client->setScan(true);
        QTRY_VERIFY(client->discovering());
        client->setScan(false);
        QTRY_VERIFY(!client->discovering());
        QVERIFY(!bz->called(AM + ".UnregisterAgent"));
        client->setAgent(false);
        QTRY_VERIFY(bz->called(AM + ".UnregisterAgent"));
    }
    void batteryUpdatesLive() {
        makeFake();
        bz->addDevice("02", "Headphones", true, true, -50, 80);
        startClient();
        QTRY_COMPARE(client->paired()->rowCount(), 1);
        bz->setProp(HCI + "/dev_02", BAT, "Percentage", QVariant::fromValue(uchar(35)));
        QTRY_COMPARE(client->paired()->index(0, 0).data(BtModel::BatteryRole).toInt(), 35);
    }
};
QTEST_MAIN(TestBluez)
#include "test_bluezclient.moc"
