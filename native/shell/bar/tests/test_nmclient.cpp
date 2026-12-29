// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QDBusObjectPath>
#include <QtTest>

#include "nmclient.h"

#include "fakenm.h"

class TestNmClient : public QObject {
    Q_OBJECT
    PrivateBus bus;
    QDBusConnection clientBus{QStringLiteral("none")};
    std::unique_ptr<FakeNm> nm;
    std::unique_ptr<NmClient> client;
    int n = 0;

    void startClient() {
        client.reset(new NmClient(clientBus));
        client->start();
    }
    QStringList ssids() const {
        QStringList l;
        for (const WifiEntry &e : client->networks()->rows()) l << e.ssid;
        return l;
    }
    const WifiEntry *row(const QString &s) const {
        for (const WifiEntry &e : client->networks()->rows()) if (e.ssid == s) return &e;
        return nullptr;
    }
    QString failedJoinOfHome() {
        nm->addWifi();
        const QString ap = nm->addAp("Home", 70, true);
        nm->addSaved("Home");
        nm->methods[NM + ".ActivateConnection"] = [this](const QDBusMessage &m) { nm->error(m, NM + ".Failed"); };
        startClient();
        [this] { QTRY_VERIFY(row("Home") && row("Home")->known); }();
        client->connectTo("Home");
        [this] { QTRY_VERIFY(!client->errorText().isEmpty()); }();
        return ap;
    }
    void nmConnects(const QString &ap) {
        nm->setProp(WIFIDEV, WL, "ActiveAccessPoint", opath(ap));
        nm->emitSignal(WIFIDEV, DEV, "StateChanged", {100u, 40u, 0u});
        nm->setProp(WIFIDEV, DEV, "State", 100u);
    }
private slots:
    void initTestCase() {
        QVERIFY2(bus.start(), "dbus-daemon");
    }
    void init() {
        // A new connection pair per test so the fake and the client start clean.
        ++n;
        clientBus = bus.connect(QStringLiteral("client%1").arg(n));
        auto fake = bus.connect(QStringLiteral("fake%1").arg(n));
        nm.reset(new FakeNm(fake));
        QVERIFY(fake.registerService(NM));
    }
    void cleanup() {
        client.reset();
        if (nm) { nm->bus().unregisterService(NM); }
        nm.reset();
    }

    void missingBackendSaysSo() {
        nm->bus().unregisterService(NM);
        QTemporaryDir d;
        client.reset(new NmClient(clientBus, d.path()));
        client->start();
        QTRY_VERIFY(!client->wifiMessage().isEmpty());
        QVERIFY(!client->available());
        QCOMPARE(client->reason(), QStringLiteral("no_adapter"));
        QCOMPARE(client->wifiMessage(), QStringLiteral("This computer has no Wi-Fi adapter"));
        QVERIFY(!client->switchVisible());
        QCOMPARE(client->kind(), QString());

        QDir().mkpath(d.path() + "/sys/class/net/wlo1/wireless");
        client->setSysRoot(d.path());
        QCOMPARE(client->reason(), QStringLiteral("service_missing"));
        QCOMPARE(client->wifiMessage(), QStringLiteral("Wi-Fi is not set up on this computer yet. Run the taOS update to finish it."));
    }
    void noWifiAdapter() {
        nm->addEthernet(20, false, 0);
        startClient();
        QTRY_VERIFY(client->ethernetPresent());
        QCOMPARE(client->wifiMessage(), QStringLiteral("This computer has no Wi-Fi adapter"));
        QCOMPARE(client->ethernetText(), QStringLiteral("Cable unplugged"));
    }
    void ethernetConnectedShowsSpeed() {
        nm->addEthernet(100, true, 1000);
        startClient();
        QTRY_COMPARE(client->ethernetText(), QStringLiteral("Connected, 1 Gbit/s"));
        QCOMPARE(client->kind(), QStringLiteral("wired"));
    }
    void listSortedAndCurrentMarked() {
        nm->addWifi(100);
        const QString home = nm->addAp("Home", 62, true);
        nm->addAp("Neighbour", 90, true);
        nm->addAp("Neighbour", 30, true);  // second access point of the same network
        nm->addAp("Cafe", 45, false);
        nm->addAp("Weak", 8, false);
        nm->addAp("", 70, false);  // hidden network: not listed
        nm->objs[WIFIDEV][WL]["ActiveAccessPoint"] = opath(home);
        startClient();
        QTRY_COMPARE(client->networks()->rowCount(), 4);
        QCOMPARE(ssids(), (QStringList{"Home", "Neighbour", "Cafe", "Weak"}));  // current first, then by signal
        QVERIFY(row("Home")->active);
        QVERIFY(!row("Neighbour")->active);
        QCOMPARE(row("Neighbour")->strength, 90);
        QVERIFY(row("Home")->secured);
        QVERIFY(!row("Cafe")->secured);
        QCOMPARE(client->activeSsid(), QStringLiteral("Home"));
        QCOMPARE(client->kind(), QStringLiteral("wifi"));
        QCOMPARE(client->networks()->index(0).data(WifiModel::DescriptionRole).toString(),
                 QStringLiteral("Home, connected, signal fair, secured"));
        QCOMPARE(client->networks()->index(0).data(WifiModel::DetailRole).toString(), QStringLiteral("Connected, signal fair, secured"));
    }
    void listUpdatesFromSignals() {
        nm->addWifi();
        nm->addAp("Cafe", 45, false);
        startClient();
        QTRY_COMPARE(client->networks()->rowCount(), 1);
        const QString p = nm->addAp("Library", 80, false);
        nm->emitSignal(WIFIDEV, WL, "AccessPointAdded", {opath(p)});
        QTRY_COMPARE(ssids(), (QStringList{"Library", "Cafe"}));
        nm->setProp(p, APIF, "Strength", QVariant::fromValue(uchar(5)));
        QTRY_COMPARE(row("Library")->strength, 5);
        nm->emitSignal(WIFIDEV, WL, "AccessPointRemoved", {opath(p)});
        QTRY_COMPARE(ssids(), (QStringList{"Cafe"}));
    }
    void wifiSwitch() {
        nm->addWifi();
        nm->addAp("Cafe", 45, false);
        startClient();
        QTRY_COMPARE(client->networks()->rowCount(), 1);
        QVERIFY(client->switchVisible());
        QSignalSpy ann(client.get(), &NmClient::announcement);
        client->setWifiEnabled(false);
        QTRY_VERIFY(!client->wifiEnabled());
        QCOMPARE(client->wifiMessage(), QStringLiteral("Wi-Fi is off"));
        QTRY_COMPARE(client->networks()->rowCount(), 0);
        QVERIFY(ann.count() >= 1);
        QCOMPARE(ann.last().at(0).toString(), QStringLiteral("Wi-Fi turned off"));
        client->setWifiEnabled(true);
        QTRY_VERIFY(client->wifiEnabled());
        QVERIFY(client->wifiMessage().isEmpty());
    }
    void securedConnectAsksThenSendsSecretToDaemon() {
        nm->addWifi();
        nm->addAp("Neighbour", 90, true);
        startClient();
        QTRY_COMPARE(client->networks()->rowCount(), 1);
        QSignalSpy ann(client.get(), &NmClient::announcement);
        client->connectTo("Neighbour");
        QCOMPARE(client->passwordSsid(), QStringLiteral("Neighbour"));  // asks first
        QVERIFY(!nm->called(NM + ".AddAndActivateConnection"));
        client->submitPassword("Neighbour", SECRET);
        QTRY_COMPARE(client->kind(), QStringLiteral("wifi") );
        QVERIFY(client->passwordSsid().isEmpty());
        const QVariantMap sec = nm->lastAdd.value("802-11-wireless-security");
        QCOMPARE(sec.value("key-mgmt").toString(), QStringLiteral("wpa-psk"));
        QCOMPARE(sec.value("psk").toString(), SECRET);
        QCOMPARE(nm->lastAdd.value("802-11-wireless").value("ssid").toByteArray(), QByteArray("Neighbour"));
        QTRY_VERIFY(ann.count() >= 2);
        QCOMPARE(ann.last().at(0).toString(), QString::fromUtf8("Connected to “Neighbour”"));
        QVERIFY(client->errorText().isEmpty());
    }
    void wrongPasswordIsShownInPlainWords() {
        nm->addWifi();
        nm->addAp("Neighbour", 90, true);
        startClient();
        QTRY_COMPARE(client->networks()->rowCount(), 1);
        client->connectTo("Neighbour");
        client->submitPassword("Neighbour", "not-the-password");
        QTRY_VERIFY(!client->errorText().isEmpty());
        QCOMPARE(client->errorText(), QString::fromUtf8("The password for “Neighbour” was not accepted."));
        QVERIFY(!client->errorText().contains("not-the-password"));
        QCOMPARE(client->passwordSsid(), QStringLiteral("Neighbour"));  // asks again
        QVERIFY(client->passwordRetry());
        QTRY_VERIFY(nm->called(NM + ".Settings.Connection.Delete"));  // the failed profile is dropped
        QCOMPARE(client->kind(), QStringLiteral("offline"));
    }
    void openNetworkJoinsWithoutAsking() {
        nm->addWifi();
        nm->addAp("Cafe", 45, false);
        startClient();
        QTRY_COMPARE(client->networks()->rowCount(), 1);
        client->connectTo("Cafe");
        QTRY_COMPARE(client->kind(), QStringLiteral("wifi"));
        QVERIFY(client->passwordSsid().isEmpty());
        QVERIFY(!nm->lastAdd.contains("802-11-wireless-security"));
    }
    void savedNetworkActivatesWithoutAsking() {
        nm->addWifi();
        nm->addAp("Home", 70, true);
        nm->addSaved("Home");
        startClient();
        QTRY_VERIFY(client->networks()->rowCount() == 1 && row("Home")->known);
        client->connectTo("Home");
        QTRY_VERIFY(nm->called(NM + ".ActivateConnection"));
        QVERIFY(client->passwordSsid().isEmpty());
        QTRY_COMPARE(client->kind(), QStringLiteral("wifi"));
        client->forget("Home");
        QTRY_VERIFY(nm->called(NM + ".Settings.Connection.Delete"));
        QTRY_VERIFY(!row("Home")->known);
    }
    void notAllowedIsExplained() {
        nm->addWifi();
        nm->addAp("Cafe", 45, false);
        nm->denyAdd = true;
        startClient();
        QTRY_COMPARE(client->networks()->rowCount(), 1);
        client->connectTo("Cafe");
        QTRY_VERIFY(!client->errorText().isEmpty());
        QCOMPARE(client->errorText(), QStringLiteral("This account is not allowed to join Wi-Fi networks on this computer."));
    }
    // NetworkManager may join by itself after our own call failed: the message must go then.
    void errorClearsWhenThatNetworkConnectsLater() {
        const QString ap = failedJoinOfHome();
        nmConnects(ap);
        QTRY_COMPARE(client->kind(), QStringLiteral("wifi"));
        QTRY_VERIFY(client->errorText().isEmpty());
    }
    void errorStaysWhenAnotherNetworkConnects() {
        const QString other = nm->addAp("Cafe", 40, false);
        failedJoinOfHome();
        nmConnects(other);
        QTRY_COMPARE(client->activeSsid(), QStringLiteral("Cafe"));
        QTest::qWait(200);
        QCOMPARE(client->errorText(), QString::fromUtf8("Could not connect to “Home”."));
    }
    void hiddenNetwork() {
        nm->addWifi();
        startClient();
        QTRY_VERIFY(client->switchVisible());
        client->connectHidden("Backroom", "pw12345678");
        QTRY_VERIFY(nm->called(NM + ".AddAndActivateConnection"));
        QVERIFY(nm->lastAdd.value("802-11-wireless").value("hidden").toBool());
        QCOMPARE(nm->lastAdd.value("802-11-wireless-security").value("psk").toString(), QStringLiteral("pw12345678"));
    }
    void enterpriseNetworkIsRefusedPolitely() {
        nm->addWifi();
        const QString p = nm->addAp("Corp", 80, true);
        nm->objs[p][APIF]["RsnFlags"] = 0x200u;
        startClient();
        QTRY_COMPARE(client->networks()->rowCount(), 1);
        client->connectTo("Corp");
        QVERIFY(client->errorText().contains("work or school sign-in"));
        QVERIFY(client->passwordSsid().isEmpty());
    }
    void rowsKeepIdentityWhenOnlySignalChanges() {
        nm->addWifi();
        const QString a = nm->addAp("Alpha", 55, false);
        nm->addAp("Beta", 41, false);
        startClient();
        QTRY_COMPARE(client->networks()->rowCount(), 2);
        QSignalSpy reset(client->networks(), &QAbstractItemModel::modelReset);
        QSignalSpy data(client->networks(), &QAbstractItemModel::dataChanged);
        nm->setProp(a, APIF, "Strength", QVariant::fromValue(uchar(58)));  // same ten point bucket: same order
        QTRY_VERIFY(data.count() >= 1);
        QCOMPARE(reset.count(), 0);
    }
    void unmanagedCableStillReadsWired() {
        QTemporaryDir d;
        const QString base = d.path() + "/sys/class/net/enp6s0";
        QDir().mkpath(base + "/device");
        QFile f(base + "/operstate"); f.open(QIODevice::WriteOnly); f.write("up\n"); f.close();
        QFile sp(base + "/speed"); sp.open(QIODevice::WriteOnly); sp.write("1000\n"); sp.close();
        nm->addEthernet(10, true, 1000, QStringLiteral("enp6s0"));
        client.reset(new NmClient(clientBus, d.path()));
        client->start();
        QTRY_VERIFY(client->ethernetPresent());
        QCOMPARE(client->kind(), QStringLiteral("wired"));
    }
    void secondCablePortWins() {
        nm->addEthernet(20, false, 0, QStringLiteral("eno2"));
        const QString dev2 = nm->addEthernet(100, true, 2500, QStringLiteral("enp6s0"));
        startClient();
        QTRY_COMPARE(client->ethernetText(), QStringLiteral("Connected, 2.5 Gbit/s"));
        QCOMPARE(client->kind(), QStringLiteral("wired"));
        nm->removeDevice(dev2);
        QTRY_COMPARE(client->ethernetText(), QStringLiteral("Cable unplugged"));
        QCOMPARE(client->kind(), QStringLiteral("offline"));
    }
    void hardwareSwitchOffIsNotNoAdapter() {
        nm->objs[ROOT][NM]["WirelessHardwareEnabled"] = false;
        nm->objs[ROOT][NM]["WirelessEnabled"] = false;
        nm->addWifi(20);
        startClient();
        QTRY_COMPARE(client->reason(), QStringLiteral("hardware_off"));
        QVERIFY(client->switchVisible());
        QVERIFY(!client->switchEnabled());
        QCOMPARE(client->wifiMessage(), QStringLiteral("Wi-Fi is turned off by a switch on this computer"));
    }
    void wifiRunElsewhereSaysNothingAboutWho() {
        nm->addWifi(10);
        startClient();
        QTRY_COMPARE(client->reason(), QStringLiteral("external"));
        QVERIFY(!client->switchVisible());
    }
    QVariantMap port(const QString &iface) const {
        for (const QVariant &v : client->ethernetPorts())
            if (v.toMap().value("iface") == iface) return v.toMap();
        return {};
    }
    bool isOn(const QString &iface) const { return port(iface).value("on").toBool(); }
    bool autoconnect(const QString &conn) const {
        return nm->connSettings.value(conn).value("connection").value("autoconnect").toBool();
    }
    void everyPortHasItsOwnRow() {
        nm->addEthernet(100, true, 1000, QStringLiteral("enp6s0"));
        nm->addEthernet(20, false, 0, QStringLiteral("eno2"));
        startClient();
        QTRY_COMPARE(client->ethernetPorts().size(), 2);
        QCOMPARE(client->ethernetPorts().at(0).toMap().value("iface").toString(), QStringLiteral("eno2"));
        QCOMPARE(port("eno2").value("title").toString(), QStringLiteral("Ethernet 1"));
        QCOMPARE(port("eno2").value("text").toString(), QStringLiteral("Cable unplugged"));
        QVERIFY(isOn("eno2"));
        QCOMPARE(port("enp6s0").value("title").toString(), QStringLiteral("Ethernet 2"));
        QVERIFY(isOn("enp6s0"));
    }
    void offTouchesOnlyThatPortAndStaysOff() {
        nm->addWifi(100);
        nm->addEthernet(100, true, 1000, QStringLiteral("enp6s0"));
        nm->addEthernet(100, true, 1000, QStringLiteral("eno2"));
        const QString a = nm->addSavedEthernet(QStringLiteral("A"), QStringLiteral("enp6s0"), true);
        const QString b = nm->addSavedEthernet(QStringLiteral("B"), QStringLiteral("eno2"), true);
        startClient();
        QTRY_VERIFY(isOn("enp6s0"));
        QTRY_VERIFY(nm->called(NM + ".Settings.Connection.GetSettings"));
        QTest::qWait(100);
        client->setPortEnabled("enp6s0", false);
        QTRY_VERIFY(!isOn("enp6s0"));
        QCOMPARE(port("enp6s0").value("text").toString(), QStringLiteral("Off"));
        QTRY_VERIFY(!autoconnect(a));
        QVERIFY(autoconnect(b));
        QVERIFY(isOn("eno2"));
        client->setPortEnabled("enp6s0", true);
        QTRY_VERIFY(isOn("enp6s0"));
        QTRY_VERIFY(autoconnect(a));
    }
    void emptyPortWithoutAProfileGoesOffAndComesBack() {
        nm->addEthernet(20, false, 0, QStringLiteral("eno2"));
        startClient();
        QTRY_VERIFY(isOn("eno2"));
        client->setPortEnabled("eno2", false);
        QTRY_VERIFY(!isOn("eno2"));
        QTRY_VERIFY(nm->called(NM + ".Settings.AddConnection"));
        QTest::qWait(150);
        QVERIFY(!nm->called(DEV + ".Disconnect"));
        client->setPortEnabled("eno2", true);
        QTRY_VERIFY(isOn("eno2"));
        QVERIFY(!nm->called(NM + ".ActivateConnection"));
        QCOMPARE(client->errorText(), QString());
    }
    void portRunElsewhereUsesTheHelper() {
        QTemporaryDir d;
        const QString flags = d.path() + "/sys/class/net/enp6s0/flags";
        QDir().mkpath(d.path() + "/sys/class/net/enp6s0");
        const auto setUp = [flags](bool up) {
            QFile f(flags); f.open(QIODevice::WriteOnly); f.write(up ? "0x1003\n" : "0x1002\n");
        };
        setUp(true);
        nm->addWifi(100);
        nm->addEthernet(10, true, 1000, QStringLiteral("enp6s0"));
        client.reset(new NmClient(clientBus, d.path()));
        QStringList calls;
        client->setAddressReader([](const QString &) { return QString(); });
        client->setPortRunner([&calls, setUp](const QString &iface, bool on, std::function<void(bool)> done) {
            calls << iface + (on ? " on" : " off");
            setUp(on);
            done(true);
        });
        client->start();
        QTRY_VERIFY(isOn("enp6s0"));
        client->setPortEnabled("enp6s0", false);
        QTRY_VERIFY(!isOn("enp6s0"));
        client->setPortEnabled("enp6s0", true);
        QTRY_VERIFY(isOn("enp6s0"));
        QCOMPARE(calls, (QStringList{"enp6s0 off", "enp6s0 on"}));
        client->setPortRunner([](const QString &, bool, std::function<void(bool)> done) { done(false); });
        client->setPortEnabled("enp6s0", false);
        QCOMPARE(client->errorText(), QStringLiteral("Could not turn Ethernet off."));
    }
    void refusedSwitchGoesBack() {
        nm->addWifi(100);
        nm->addEthernet(100, true, 1000, QStringLiteral("enp6s0"));
        nm->addSavedEthernet(QStringLiteral("Wired connection 1"), QStringLiteral("enp6s0"), true);
        nm->denyEthernet = true;
        startClient();
        QTRY_VERIFY(isOn("enp6s0"));
        QTest::qWait(100);
        client->setPortEnabled("enp6s0", false);
        QTRY_VERIFY(!client->errorText().isEmpty());
        QVERIFY(isOn("enp6s0"));
    }
    void onlyTheOnlyConnectionAsksFirst() {
        nm->addEthernet(100, true, 1000, QStringLiteral("enp6s0"));
        nm->addEthernet(20, false, 0, QStringLiteral("eno2"));
        startClient();
        QTRY_VERIFY(isOn("enp6s0"));
        client->setPortEnabled("eno2", false);
        QVERIFY(!client->ethernetConfirmPending());
        client->setPortEnabled("enp6s0", false);
        QVERIFY(client->ethernetConfirmPending());
        QCOMPARE(client->ethernetConfirmIface(), QStringLiteral("enp6s0"));
        QCOMPARE(client->ethernetConfirmText(), QStringLiteral("This is your only connection. Turn it off?"));
        QVERIFY(!nm->called(DEV + ".Disconnect"));
        client->confirmEthernetOff();
        QTRY_VERIFY(!isOn("enp6s0"));
        QVERIFY(!client->ethernetConfirmPending());
    }
    // A cable that is in but gets no address ends disconnected; nobody switched it off.
    void aCableThatGetsNoAddressIsNotOff() {
        nm->addWifi(100);
        nm->addEthernet(30, true, 1000, QStringLiteral("enp6s0"));
        nm->addEthernet(30, true, 1000, QStringLiteral("eno2"));
        nm->addSavedEthernet(QStringLiteral("On"), QStringLiteral("enp6s0"), true);
        nm->addSavedEthernet(QStringLiteral("Off"), QStringLiteral("eno2"), false);
        startClient();
        QTRY_COMPARE(port("eno2").value("text").toString(), QStringLiteral("Off"));
        QVERIFY(!isOn("eno2"));
        QTRY_COMPARE(port("enp6s0").value("text").toString(), QStringLiteral("Not connected"));
        QVERIFY(isOn("enp6s0"));
    }
    // NetworkManager drops the link before it has answered about the profile: the switch must not flick back.
    void theSwitchStaysOffWhileNetworkManagerAnswers_data() {
        QTest::addColumn<bool>("saved");
        QTest::newRow("saved profile") << true;
        QTest::newRow("no profile yet") << false;
    }
    void theSwitchStaysOffWhileNetworkManagerAnswers() {
        QFETCH(bool, saved);
        nm->addWifi(100);
        const QString dev = nm->addEthernet(100, true, 1000, QStringLiteral("enp6s0"));
        if (saved) nm->addSavedEthernet(QStringLiteral("Wired connection 1"), QStringLiteral("enp6s0"), true);
        startClient();
        QTRY_VERIFY(isOn("enp6s0"));
        QTest::qWait(150);
        const auto silent = [](const QDBusMessage &) {};
        nm->methods[NM + ".Settings.Connection.Update"] = silent;
        nm->methods[NM + ".Settings.AddConnection"] = silent;
        client->setPortEnabled("enp6s0", false);
        QTRY_COMPARE(nm->objs[dev][DEV].value("State").toUInt(), 30u);
        QTest::qWait(150);
        QVERIFY(!isOn("enp6s0"));
        QCOMPARE(port("enp6s0").value("text").toString(), QStringLiteral("Off"));
    }
    // A profile can be bound to a port by name, by hardware address, or not at all.
    void aProfileBoundByAddressBelongsToThatPortOnly() {
        nm->addWifi(100);
        const QString a = nm->addEthernet(100, true, 1000, QStringLiteral("enp6s0"));
        const QString b = nm->addEthernet(30, false, 0, QStringLiteral("eno2"));
        nm->objs[a][DEV]["HwAddress"] = QStringLiteral("02:00:00:00:00:0A");
        nm->objs[b][DEV]["HwAddress"] = QStringLiteral("02:00:00:00:00:0B");
        const QString conn = nm->addSavedEthernet(QStringLiteral("Wired connection 1"), QString(), true);
        nm->connSettings[conn]["connection"].remove("interface-name");
        nm->connSettings[conn]["802-3-ethernet"]["mac-address"] = QByteArray::fromHex("02000000000a");
        startClient();
        QTRY_VERIFY(isOn("enp6s0"));
        QTest::qWait(150);
        client->setPortEnabled("eno2", false);
        QTest::qWait(150);
        QVERIFY2(autoconnect(conn), "switching the other port off left this profile alone");
        client->setPortEnabled("enp6s0", false);
        QTRY_VERIFY(!autoconnect(conn));
        nm->methods.remove(NM + ".AddAndActivateConnection");
        client->setPortEnabled("enp6s0", true);
        QTRY_VERIFY(autoconnect(conn));
        QTRY_VERIFY(nm->called(NM + ".ActivateConnection"));
    }
    void aProfileBoundToNothingStaysWithThePortThatRunsIt() {
        nm->addWifi(100);
        const QString a = nm->addEthernet(100, true, 1000, QStringLiteral("enp6s0"));
        nm->addEthernet(100, true, 1000, QStringLiteral("eno2"));
        const QString conn = nm->addSavedEthernet(QStringLiteral("Static"), QString(), true);
        nm->connSettings[conn]["connection"].remove("interface-name");
        nm->setActive(a, conn);
        startClient();
        QTRY_VERIFY(isOn("enp6s0"));
        QTest::qWait(150);
        client->setPortEnabled("eno2", false);
        QTRY_VERIFY(!isOn("eno2"));
        QTRY_COMPARE(nm->connSettings.value(conn).value("connection").value("interface-name").toString(), QStringLiteral("enp6s0"));
        QVERIFY2(autoconnect(conn), "the port that runs it keeps it");
    }
    void onAgainPrefersTheExistingProfileOfAOnlyPort() {
        nm->addWifi(100);
        nm->addEthernet(100, true, 1000, QStringLiteral("enp6s0"));
        const QString conn = nm->addSavedEthernet(QStringLiteral("Static"), QString(), true);
        nm->connSettings[conn]["connection"].remove("interface-name");
        startClient();
        QTRY_VERIFY(isOn("enp6s0"));
        QTest::qWait(150);
        client->setPortEnabled("enp6s0", false);
        QTRY_VERIFY(!autoconnect(conn));
        QVERIFY2(!nm->called(NM + ".Settings.AddConnection"), "no empty profile beside the real one");
        client->setPortEnabled("enp6s0", true);
        QTRY_VERIFY(autoconnect(conn));
        QVERIFY(!nm->called(NM + ".AddAndActivateConnection"));
    }
};
QTEST_MAIN(TestNmClient)
#include "test_nmclient.moc"
