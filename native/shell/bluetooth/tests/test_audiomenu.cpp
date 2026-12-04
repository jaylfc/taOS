// SPDX-License-Identifier: AGPL-3.0-or-later
// The sound menu's Bluetooth and AirPods sections, driven like a person would: the real QML, the
// real BlueZ client and AirPods engine, a scripted BlueZ and an in-memory pair of AirPods.
#include <QQuickItem>
#include <QQuickView>
#include <QtQml>
#include <QtTest>

#include "airpodsclient.h"
#include "airpodsservice.h"
#include "audio.h"
#include "bluezclient.h"
#include "fakeaap.h"
#include "fakeaudio.h"
#include "fakebluez.h"
#include "menuhost.h"
#include "theme.h"

class TestAudioMenu : public QObject {
    Q_OBJECT
    PrivateBus bus;
    QTemporaryDir dir;
    Theme theme;
    std::unique_ptr<FakeBluez> bz;
    std::unique_ptr<BluezClient> bt;
    std::unique_ptr<AirPodsService> svc;
    std::unique_ptr<AirPodsClient> pods;
    FakeAudioBackend audioBackend;
    std::unique_ptr<Audio> audio;
    std::unique_ptr<MenuHost> host;
    std::unique_ptr<QQuickView> view;
    QPointer<FakeAapTransport> pods_;
    QString clientService;  // the bus name the menu's BlueZ client (and its pairing agent) has

    // Walks the visual tree: Repeater rows have no QObject parent, so findChildren misses them.
    static void walk(QQuickItem *i, QList<QQuickItem *> &all) {
        all << i;
        for (QQuickItem *c : i->childItems()) walk(c, all);
    }
    QList<QQuickItem *> all() {
        QList<QQuickItem *> a;
        walk(view->rootObject(), a);
        return a;
    }
    QQuickItem *item(const QString &name) {
        for (QQuickItem *i : all()) if (i->objectName() == name) return i;
        return nullptr;
    }
    QList<QQuickItem *> items(const QString &name) {
        QList<QQuickItem *> out;
        for (QQuickItem *i : all()) if (i->objectName() == name && i->isVisible()) out << i;
        return out;
    }
    void click(QQuickItem *i) {
        QVERIFY(i);
        QVERIFY(i->isVisible());
        const QPointF c = i->mapToScene(QPointF(i->width() / 2, i->height() / 2));
        QTest::mouseClick(view.get(), Qt::LeftButton, {}, c.toPoint());
    }

private slots:
    void initTestCase() {
        QVERIFY(bus.start());
        qputenv("XDG_CONFIG_HOME", dir.path().toUtf8());
        auto bzc = bus.connect("bz");
        bz.reset(new FakeBluez(bzc));
        bz->addDevice("01", "Keyboard", true, true);
        bz->setKind("01", "input-keyboard", {UUID_HID});
        bz->addDevice("02", "Studio Headphones", true, false, -50, 70);
        bz->setKind("02", "audio-headphones", {UUID_A2DP_SINK});
        bz->addDevice("03", "Pods", true, true, -40);
        bz->setKind("03", "audio-headset", {UUID_A2DP_SINK, UUID_HFP, UUID_AAP});
        bz->addDevice("04", "Speaker", false, false, -60);
        bz->setKind("04", "audio-card", {UUID_A2DP_SINK});
        QVERIFY(bzc.registerService(BZ));

        AirPodsService::Options o;
        o.system = bus.connect("sys");
        o.session = bus.connect("ses");
        o.settingsPath = dir.path() + "/airpods.conf";
        o.transport = [this]() -> AapTransport * { auto *t = new FakeAapTransport; pods_ = t; return t; };
        o.timeouts.handshake = 100; o.timeouts.features = 100;
        o.audio = &audioBackend;  // never the person's sound server
        svc.reset(new AirPodsService(o));
        QVERIFY(svc->start());

        auto cl = bus.connect("client");
        clientService = cl.baseService();
        bt.reset(new BluezClient(cl));
        bt->start();
        pods.reset(new AirPodsClient(bus.connect("podsclient")));
        pods->start();
        audioBackend.st.connected = true;
        // The AirPods are the sound output: a Bluetooth card with music and headset profiles.
        AudioCard card; card.index = 7; card.name = "bluez_card.AA_BB_CC_00_00_03"; card.description = "Pods"; card.bus = "bluetooth";
        card.bluetooth = true; card.activeProfile = "a2dp-sink";
        card.profiles << Fx::prof("a2dp-sink", "High Fidelity Playback (A2DP Sink)", 1, 0, 40) << Fx::prof("headset-head-unit", "Headset Head Unit (HSP/HFP)", 1, 1, 30);
        audioBackend.st.cards << card;
        AudioDevice podsSink = Fx::sink(3, "bluez_output.AA_BB_CC_00_00_03.1", "Pods", 7);
        podsSink.bus = "bluetooth";
        audioBackend.st.sinks << Fx::sink(1, "a", "Speakers") << podsSink;
        audioBackend.st.defaultSink = "bluez_output.AA_BB_CC_00_00_03.1";
        audio.reset(new Audio(&audioBackend));
        host.reset(new MenuHost(nullptr, bt.get(), audio.get()));
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Theme", &theme);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Bluetooth", bt.get());
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Audio", audio.get());
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "MenuHost", host.get());
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "AirPods", pods.get());
        QTRY_COMPARE(bt->pairedAudioCount(), 2);
        QTRY_COMPARE(pods->phase(), QStringLiteral("ready"));
        pods_->inject(fakeMetadata("A3048", "Test Pods"));
        QTRY_COMPARE(pods->modelName(), QStringLiteral("AirPods Pro 2"));

        view.reset(new QQuickView);
        view->setResizeMode(QQuickView::SizeRootObjectToView);
        view->resize(900, 1800);
        view->setInitialProperties({{"barHeight", 40}, {"anchorRight", 880.0}});
        view->setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_BAR_QML_DIR "/AudioMenu.qml")));
        for (const auto &e : view->errors()) qWarning() << e.toString();
        QCOMPARE(view->status(), QQuickView::Ready);
        host->setOpen(true, QStringLiteral("audio"));
        view->show();
        QVERIFY(QTest::qWaitForWindowExposed(view.get()));
    }
    void cleanupTestCase() {
        view.reset();
        host.reset();
        pods.reset();
        bt.reset();
        svc.reset();
        bz.reset();
    }

    void listsPairedAudioDevicesOnly() {
        QTRY_COMPARE(items("btDevice").size(), 2);
        QStringList titles;
        for (QQuickItem *i : items("btDevice")) titles << i->property("title").toString();
        QCOMPARE(titles, (QStringList{"Pods", "Studio Headphones"}));
        QVERIFY(item("btHeading")->isVisible());
    }
    // The menu answers pairing questions while it is open, but does not search until asked.
    // The AirPods appear once: no second row in the outputs, no separate "Mode for" list; the music or
    // calls choice and the AirPods settings open under the one device row.
    void airPodsShownOnce() {
        int rows = 0;
        for (QQuickItem *i : all())
            if (i->isVisible() && i->property("accessibleHint").isValid() && i->property("title").toString().contains("Pods")) ++rows;
        QCOMPARE(rows, 1);
        QVERIFY(item("profile_a2dp-sink") && item("profile_a2dp-sink")->isVisible());
        QVERIFY(item("profile_a2dp-sink")->property("checked").toBool());
        for (QQuickItem *i : all())
            if (i->isVisible()) QVERIFY2(!i->property("text").toString().startsWith("Mode for"), "a separate Mode list is shown");
    }
    // Opening the menu does not make the bar the pairing agent; only "Pair new device" does, until Done.
    void agentOnlyWhilePairing() {
        QTest::qWait(200);
        QVERIFY(!bz->called(AM + ".RegisterAgent"));
        QVERIFY(!bt->discovering());
        click(item("btPairNew"));
        QTRY_VERIFY_WITH_TIMEOUT(bz->called(AM + ".RegisterAgent"), 15000);
        QTRY_VERIFY(bt->discovering());
        QTRY_COMPARE(items("btNearby").size(), 1);
        QCOMPARE(items("btNearby").first()->property("title").toString(), QStringLiteral("Speaker"));
        click(item("btPairDone"));
        QTRY_VERIFY(!bt->discovering());
        QTRY_VERIFY(bz->called(AM + ".UnregisterAgent"));
    }
    // A question while pairing: the safe answer has the focus, so Return never pairs by accident.
    void requestFocusesCancel() {
        click(item("btPairNew"));
        QTRY_VERIFY_WITH_TIMEOUT(bz->count(AM + ".RegisterAgent") >= 2, 15000);
        QQuickItem *card = item("btRequest");
        QVERIFY(card);
        QDBusMessage ask = QDBusMessage::createMethodCall(clientService, "/org/taos/bar/Agent", "org.bluez.Agent1", "RequestAuthorization");
        ask.setArguments({opath(HCI + "/dev_04")});
        QDBusPendingCall answer = bz->bus().asyncCall(ask, 5000);
        QTRY_VERIFY(card->isVisible());
        QTRY_VERIFY(item("btRequestCancel")->hasActiveFocus());
        QTest::keyClick(view.get(), Qt::Key_Return);
        QTRY_VERIFY(answer.isFinished());
        QVERIFY(answer.isError());  // refused
        QTRY_VERIFY(!card->isVisible());
        click(item("btPairDone"));
        QTRY_VERIFY(!bt->discovering());
    }
    void connectsADevice() {
        QQuickItem *row = nullptr;
        for (QQuickItem *i : items("btDevice")) if (i->property("title").toString() == "Studio Headphones") row = i;
        click(row);
        QTRY_VERIFY(bz->objs[HCI + "/dev_02"][DV]["Connected"].toBool());
    }
    void airPodsPanelShowsBatteryAndModes() {
        QQuickItem *panel = item("airpodsPanel");
        QVERIFY(panel);
        QTRY_VERIFY(panel->isVisible());
        QCOMPARE(item("airpodsLeft")->property("level").toInt(), 80);
        QCOMPARE(item("airpodsRight")->property("charging").toBool(), true);
        QCOMPARE(item("airpodsCase")->property("level").toInt(), 45);
        QCOMPARE(items("chargingGlyph").size(), 1);  // the right pod is charging: one bolt, as in Settings
        int chips = 0;
        for (QQuickItem *i : all())
            if (i->objectName().startsWith("mode_") && i->isVisible()) ++chips;
        QCOMPARE(chips, 4);
        QTRY_VERIFY(item("mode_transparency")->property("checked").toBool());
    }
    void pickingAModeReachesTheAirPods() {
        click(item("mode_anc"));
        QTRY_VERIFY(pods_->written.contains(Aap::noiseMode(Aap::NoiseMode::Anc)));
        QTRY_VERIFY(item("mode_anc")->property("checked").toBool());
        QVERIFY(!item("mode_transparency")->property("checked").toBool());
    }
    void conversationSwitch() {
        QQuickItem *sw = item("airpodsConversation");
        QVERIFY(sw && sw->isVisible());
        QVERIFY(sw->property("checked").toBool());
        click(sw);
        QTRY_VERIFY(pods_->written.contains(Aap::conversationalAwareness(false)));
        QTRY_VERIFY(!sw->property("checked").toBool());
    }
    void panelGoesWhenAirPodsDisconnect() {
        QVERIFY(item("airpodsPanel"));
        bz->setProp(HCI + "/dev_03", DV, "Connected", false);
        QTRY_VERIFY(!item("airpodsPanel")->isVisible());
    }
    void closingTheMenuLetsGoOfTheAgent() {
        click(item("btPairNew"));
        QTRY_VERIFY(bt->discovering());
        const int before = bz->count(AM + ".UnregisterAgent");
        host->setOpen(false, QStringLiteral("audio"));
        QTRY_VERIFY(bz->count(AM + ".UnregisterAgent") > before);
        QTRY_VERIFY(!bt->discovering());
    }
};
QTEST_MAIN(TestAudioMenu)
#include "test_audiomenu.moc"
