// SPDX-License-Identifier: AGPL-3.0-or-later
// The sound menu's Bluetooth section, driven like a person would: the real QML, the real BlueZ
// client and sound controller, a scripted BlueZ and a scripted sound server.
#include <QQuickItem>
#include <QQuickView>
#include <QtQml>
#include <QtTest>

#include "audio.h"
#include "bluezclient.h"
#include "fakeaudio.h"
#include "fakebluez.h"
#include "menuhost.h"
#include "pluginfaces.h"
#include "theme.h"
#include <algorithm>
#include <functional>

class TestAudioMenu : public QObject {
    Q_OBJECT
    PrivateBus bus;
    QTemporaryDir dir;
    Theme theme;
    std::unique_ptr<FakeBluez> bz;
    std::unique_ptr<BluezClient> bt;
    FakeAudioBackend audioBackend;
    std::unique_ptr<Audio> audio;
    std::unique_ptr<MenuHost> host;
    std::unique_ptr<PluginFaces> plugins;  // none installed (a temporary, empty plugins folder)
    std::unique_ptr<QQuickView> view;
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
    // The item a press at this point would reach: the topmost one that takes the left button.
    static QQuickItem *pressTarget(QQuickItem *i, const QPointF &scene) {
        if (!i->isVisible() || !i->isEnabled() || (i->clip() && !i->contains(i->mapFromScene(scene)))) return nullptr;
        QList<QQuickItem *> kids = i->childItems();
        std::stable_sort(kids.begin(), kids.end(), [](QQuickItem *a, QQuickItem *b) { return a->z() < b->z(); });
        for (auto k = kids.crbegin(); k != kids.crend(); ++k) if (QQuickItem *hit = pressTarget(*k, scene)) return hit;
        return i->acceptedMouseButtons().testFlag(Qt::LeftButton) && i->contains(i->mapFromScene(scene)) ? i : nullptr;
    }
    // Clicks an item as a person would: laid out, at rest, and with nothing on top of it. A row that has just
    // been added lies over its neighbour until the next frame puts it in place, and would take the click.
    void click(const std::function<QQuickItem *()> &find) {
        QPointF last(-1, -1);
        QTRY_VERIFY_WITH_TIMEOUT([&] {
            view->grabWindow();  // runs the layout that is still waiting for a frame
            QQuickItem *i = find();
            const bool shown = i && i->isVisible();
            const QPointF now = shown ? i->mapToScene(QPointF(i->width() / 2, i->height() / 2)) : QPointF(-1, -1);
            const bool still = shown && now == last;
            last = now;
            if (!still) return false;
            QQuickItem *hit = pressTarget(view->rootObject(), now);
            return hit && (hit == i || i->isAncestorOf(hit));
        }(), 15000);
        QTest::mouseClick(view.get(), Qt::LeftButton, {}, last.toPoint());
    }
    void click(const QString &name) { click([this, name] { return item(name); }); }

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
        bz->addDevice("03", "Earbuds", true, true, -40);
        bz->setKind("03", "audio-headset", {UUID_A2DP_SINK, UUID_HFP});
        bz->addDevice("04", "Speaker", false, false, -60);
        bz->setKind("04", "audio-card", {UUID_A2DP_SINK});
        QVERIFY(bzc.registerService(BZ));

        auto cl = bus.connect("client");
        clientService = cl.baseService();
        bt.reset(new BluezClient(cl));
        bt->start();
        audioBackend.st.connected = true;
        // The earbuds are the sound output: a Bluetooth card with music and headset profiles.
        AudioCard card; card.index = 7; card.name = "bluez_card.AA_BB_CC_00_00_03"; card.description = "Earbuds"; card.bus = "bluetooth";
        card.bluetooth = true; card.activeProfile = "a2dp-sink";
        card.profiles << Fx::prof("a2dp-sink", "High Fidelity Playback (A2DP Sink)", 1, 0, 40) << Fx::prof("headset-head-unit", "Headset Head Unit (HSP/HFP)", 1, 1, 30);
        audioBackend.st.cards << card;
        AudioDevice podsSink = Fx::sink(3, "bluez_output.AA_BB_CC_00_00_03.1", "Earbuds", 7);
        podsSink.bus = "bluetooth";
        audioBackend.st.sinks << Fx::sink(1, "a", "Speakers") << podsSink;
        audioBackend.st.defaultSink = "bluez_output.AA_BB_CC_00_00_03.1";
        audio.reset(new Audio(&audioBackend));
        host.reset(new MenuHost(nullptr, bt.get(), audio.get()));
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Theme", &theme);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Bluetooth", bt.get());
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Audio", audio.get());
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "MenuHost", host.get());
        plugins.reset(new PluginFaces({dir.path() + "/plugins", dir.path() + "/plugin-data", dir.path() + "/plugins.json"},
                                      QDBusConnection(QStringLiteral("none"))));
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Plugins", plugins.get());
        QTRY_COMPARE(bt->pairedAudioCount(), 2);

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
        bt.reset();
        bz.reset();
    }

    void listsPairedAudioDevicesOnly() {
        QTRY_COMPARE(items("btDevice").size(), 2);
        QStringList titles;
        for (QQuickItem *i : items("btDevice")) titles << i->property("title").toString();
        QCOMPARE(titles, (QStringList{"Earbuds", "Studio Headphones"}));
        QVERIFY(item("btHeading")->isVisible());
    }
    // A Bluetooth output appears once: no second row in the outputs, no separate "Mode for" list; the
    // music or calls choice opens under the one device row.
    void bluetoothOutputShownOnce() {
        int rows = 0;
        for (QQuickItem *i : all())
            if (i->isVisible() && i->property("accessibleHint").isValid() && i->property("title").toString().contains("Earbuds")) ++rows;
        QCOMPARE(rows, 1);
        QVERIFY(item("profile_a2dp-sink") && item("profile_a2dp-sink")->isVisible());
        QVERIFY(item("profile_a2dp-sink")->property("checked").toBool());
        // At the menu's own width, no segment label is cut short: each fits inside its segment.
        QList<QQuickItem *> labels;
        for (QQuickItem *seg : all())
            if (seg->objectName().startsWith(QStringLiteral("profile_")) && seg->isVisible())
                for (QQuickItem *c : seg->childItems()) if (c->inherits("QQuickText")) labels << c;
        QCOMPARE(labels.size(), 2);
        for (QQuickItem *l : labels)
            QVERIFY2(l->implicitWidth() <= l->width() + 0.5,
                     qPrintable(QStringLiteral("%1 needs %2, has %3").arg(l->property("text").toString()).arg(l->implicitWidth()).arg(l->width())));
        for (QQuickItem *i : all())
            if (i->isVisible()) QVERIFY2(!i->property("text").toString().startsWith("Mode for"), "a separate Mode list is shown");
    }
    // Opening the menu does not make the bar the pairing agent; only "Pair new device" does, until Done.
    void agentOnlyWhilePairing() {
        QTest::qWait(200);
        QVERIFY(!bz->called(AM + ".RegisterAgent"));
        QVERIFY(!bt->discovering());
        click(QStringLiteral("btPairNew"));
        QTRY_VERIFY_WITH_TIMEOUT(bz->called(AM + ".RegisterAgent"), 15000);
        QTRY_VERIFY(bt->discovering());
        QTRY_COMPARE(items("btNearby").size(), 1);
        QCOMPARE(items("btNearby").first()->property("title").toString(), QStringLiteral("Speaker"));
        click(QStringLiteral("btPairDone"));
        QTRY_VERIFY(!bt->discovering());
        QTRY_VERIFY(bz->called(AM + ".UnregisterAgent"));
    }
    // A question while pairing: the safe answer has the focus, so Return never pairs by accident.
    void requestFocusesCancel() {
        click(QStringLiteral("btPairNew"));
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
        click(QStringLiteral("btPairDone"));
        QTRY_VERIFY(!bt->discovering());
    }
    void connectsADevice() {
        click([this]() -> QQuickItem * {
            for (QQuickItem *i : items("btDevice")) if (i->property("title").toString() == "Studio Headphones") return i;
            return nullptr;
        });
        QTRY_VERIFY(bz->objs[HCI + "/dev_02"][DV]["Connected"].toBool());
    }
    void closingTheMenuLetsGoOfTheAgent() {
        click(QStringLiteral("btPairNew"));
        QTRY_VERIFY(bt->discovering());
        const int before = bz->count(AM + ".UnregisterAgent");
        host->setOpen(false, QStringLiteral("audio"));
        QTRY_VERIFY(bz->count(AM + ".UnregisterAgent") > before);
        QTRY_VERIFY(!bt->discovering());
    }
};
QTEST_MAIN(TestAudioMenu)
#include "test_audiomenu.moc"
