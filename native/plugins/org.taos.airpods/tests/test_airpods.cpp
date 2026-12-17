// SPDX-License-Identifier: AGPL-3.0-or-later
// The AirPods plugin's engine end to end, with no radio: a scripted BlueZ and media player on a private
// bus, an in-memory pair of AirPods, the real engine, the plugin host's face client (what the sound menu
// and Settings use, over the plugin engine contract) built from the plugin's own manifest, and the real
// taos-airpods command run as a program against the same bus.
#include <QDBusConnectionInterface>
#include <QJsonDocument>
#include <QJsonObject>
#include <QProcess>
#include <QtTest>

#include "airpodsservice.h"
#include "pluginfaces.h"
#include "fakeaap.h"
#include "fakeaudio.h"
#include "fakebluez.h"

static const QString UUID_AAP = QStringLiteral("74ec2172-0bad-4d01-8f77-997b2be0722a");  // the AirPods service

static QByteArray hx(const char *h) { return hexBytes(h); }

// A media player with the MPRIS interface: records Play and Pause.
class FakePlayer : public FakeTree {
public:
    explicit FakePlayer(const QDBusConnection &bus, bool playing) : FakeTree(bus) {
        const QString P = QStringLiteral("org.mpris.MediaPlayer2.Player");
        objs[QStringLiteral("/org/mpris/MediaPlayer2")][P] = {{"PlaybackStatus", playing ? "Playing" : "Paused"}};
        methods[P + ".Pause"] = [this, P](const QDBusMessage &m) { setProp(m.path(), P, "PlaybackStatus", "Paused"); reply(m); };
        methods[P + ".Play"] = [this, P](const QDBusMessage &m) { setProp(m.path(), P, "PlaybackStatus", "Playing"); reply(m); };
    }
};

class TestAirPods : public QObject {
    Q_OBJECT
    PrivateBus bus;
    QTemporaryDir dir;
    std::unique_ptr<FakeBluez> bz;
    std::unique_ptr<AirPodsService> svc;
    std::unique_ptr<PluginFace> client;
    static PluginManifest manifest() {
        QFile f(QStringLiteral(TAOS_AIRPODS_PKG "/manifest.json"));
        f.open(QIODevice::ReadOnly);
        return PluginManifest::parse(f.readAll());
    }
    QPointer<FakeAapTransport> pods_;
    int n = 0;
    bool failOpen = false;
    FakeAudioBackend sound;  // the sound server the engine asks "are the AirPods the output?"
    void podsAreOutput(bool yes) {
        sound.st.connected = true;
        sound.st.defaultSink = yes ? QStringLiteral("bluez_output.AA_BB_CC_00_00_03.1") : QStringLiteral("alsa_output.speakers");
    }

    void makeBluez() {
        auto c = bus.connect(QStringLiteral("bz%1").arg(n));
        bz.reset(new FakeBluez(c));
        QVERIFY(c.registerService(BZ));
    }
    void addPods(bool connected = true) {
        bz->addDevice("03", "Pods", true, connected, -40, 80);
        bz->setKind("03", "audio-headset", {UUID_A2DP_SINK, UUID_HFP, UUID_AAP});
    }
    void startService() {
        AirPodsService::Options o;
        o.system = bus.connect(QStringLiteral("sys%1").arg(n));
        o.session = bus.connect(QStringLiteral("ses%1").arg(n));
        o.settingsPath = dir.path() + QStringLiteral("/airpods%1.conf").arg(n);
        o.transport = [this]() -> AapTransport * {
            auto *t = new FakeAapTransport;
            t->failOpen = failOpen;
            pods_ = t;
            return t;
        };
        o.timeouts.handshake = 150; o.timeouts.features = 150; o.timeouts.renotify = 300; o.timeouts.confirm = 400;
        o.retryMs = 100; o.retries = 2;
        o.audio = &sound;
        svc.reset(new AirPodsService(o));
        QString err;
        QVERIFY2(svc->start(&err), qPrintable(err));
        const PluginManifest m = manifest();
        QVERIFY2(m.valid(), qPrintable(m.errors.join("; ")));
        client.reset(new PluginFace(m, bus.connect(QStringLiteral("cl%1").arg(n))));
    }
    QProcess *run(const QString &bin, const QStringList &args) {
        auto *p = new QProcess(this);
        QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
        env.insert(QStringLiteral("DBUS_SESSION_BUS_ADDRESS"), bus.address());
        env.insert(QStringLiteral("DBUS_SYSTEM_BUS_ADDRESS"), bus.address());
        env.insert(QStringLiteral("QT_QPA_PLATFORM"), QStringLiteral("offscreen"));
        env.insert(QStringLiteral("PULSE_SERVER"), QStringLiteral("unix:/nonexistent/taos-test-pulse"));  // never the real one
        p->setProcessEnvironment(env);
        p->start(bin, args);
        return p;
    }
    // Runs a command to the end while this process keeps serving the fakes.
    int finish(QProcess *p, QByteArray *out, QByteArray *errOut = nullptr) {
        QElapsedTimer t; t.start();
        while (p->state() != QProcess::NotRunning && t.elapsed() < 20000) QTest::qWait(20);
        *out = p->readAllStandardOutput();
        if (errOut) *errOut = p->readAllStandardError();
        return p->state() == QProcess::NotRunning ? p->exitCode() : -1;
    }

private slots:
    void initTestCase() { QVERIFY2(bus.start(), "dbus-daemon"); QVERIFY(dir.isValid()); }
    void init() { ++n; failOpen = false; podsAreOutput(true); }
    void cleanup() {
        client.reset();
        svc.reset();
        if (bz) bz->bus().unregisterService(BZ);
        bz.reset();
    }

    // The package the Store installs passes the host's checks, and its matcher takes AirPods only (by
    // the AirPods service, not by Apple's vendor id, which other Apple-made headphones share).
    void packageIsAValidPlugin() {
        const PluginManifest m = PluginManifest::load(QStringLiteral(TAOS_AIRPODS_PKG));
        QVERIFY2(m.valid(), qPrintable(m.errors.join("; ")));
        QVERIFY(m.apiSupported());
        QCOMPARE(m.id, QStringLiteral("org.taos.airpods"));
        QVERIFY(m.match.matches({UUID_A2DP_SINK, UUID_AAP}, QString()));
        QVERIFY(!m.match.matches({UUID_A2DP_SINK, UUID_HFP}, QStringLiteral("bluetooth:v004Cp2014d0B21")));
        QCOMPARE(m.engineExec, QStringLiteral("bin/taos-airpods"));
    }
    void connectedAirPodsAreFoundAndRead() {
        makeBluez();
        addPods();
        startService();
        QTRY_VERIFY(client->available());
        QTRY_VERIFY(client->flag("present"));
        QTRY_COMPARE(client->str("phase"), QStringLiteral("ready"));
        QCOMPARE(pods_->openedAddress, QStringLiteral("AA:BB:CC:00:00:03"));
        QTRY_COMPARE(client->num("left"), 80);
        QCOMPARE(client->num("right"), 75);
        QCOMPARE(client->flag("rightCharging"), true);
        QCOMPARE(client->num("case"), 45);
        QCOMPARE(client->str("mode"), QStringLiteral("transparency"));
        QCOMPARE(client->str("name"), QStringLiteral("Pods"));  // BlueZ's name until the AirPods tell theirs
        pods_->inject(fakeMetadata("A3048", "Test Pods"));
        QTRY_COMPARE(client->str("modelName"), QStringLiteral("AirPods Pro 2"));
        QCOMPARE(client->list("modes"), (QStringList{"off", "anc", "transparency", "adaptive"}));
        QVERIFY(client->flag("conversationSupported"));
        QVERIFY(client->flag("conversation"));
        QCOMPARE(client->str("earLeft"), QStringLiteral("in-ear"));
        QVERIFY(!client->flag("autoPause"));  // off until the person turns it on
    }
    void noAirPodsNoSession() {
        makeBluez();
        bz->addDevice("02", "Headphones", true, true);
        bz->setKind("02", "audio-headphones", {UUID_A2DP_SINK});
        startService();
        QTRY_VERIFY(client->available());
        QTest::qWait(200);
        QVERIFY(!client->flag("present"));
        QVERIFY(pods_.isNull());
    }
    void airPodsConnectingLaterAndLeaving() {
        makeBluez();
        addPods(false);
        startService();
        QTRY_VERIFY(client->available());
        QTest::qWait(100);
        QVERIFY(!client->flag("present"));
        bz->setProp(HCI + "/dev_03", DV, "Connected", true);
        QTRY_COMPARE(client->str("phase"), QStringLiteral("ready"));
        bz->setProp(HCI + "/dev_03", DV, "Connected", false);
        QTRY_VERIFY(!client->flag("present"));
        QCOMPARE(client->num("left"), -1);
    }
    void modeFromTheFaceReachesTheAirPods() {
        makeBluez();
        addPods();
        startService();
        QTRY_COMPARE(client->str("phase"), QStringLiteral("ready"));
        pods_->inject(fakeMetadata("A3048"));
        QTRY_VERIFY(client->list("modes").contains("adaptive"));
        client->invoke("setMode", QStringLiteral("anc"));
        QTRY_COMPARE(client->str("mode"), QStringLiteral("anc"));
        QVERIFY(pods_->written.contains(Aap::noiseMode(Aap::NoiseMode::Anc)));
        client->invoke("setConversation", false);
        QTRY_VERIFY(!client->flag("conversation"));
        QVERIFY(pods_->written.contains(Aap::conversationalAwareness(false)));
        QVERIFY(client->errorText().isEmpty());
    }
    void unsupportedModeIsAnError() {
        makeBluez();
        addPods();
        startService();
        QTRY_COMPARE(client->str("phase"), QStringLiteral("ready"));
        pods_->inject(fakeMetadata("A2084"));
        QTRY_COMPARE(client->str("modelName"), QStringLiteral("AirPods Pro"));
        QCOMPARE(client->list("modes"), (QStringList{"off", "anc", "transparency"}));
        QVERIFY(!client->flag("conversationSupported"));
        client->invoke("setMode", QStringLiteral("adaptive"));
        QTRY_VERIFY(!client->errorText().isEmpty());
    }
    void renameSetsTheAliasToo() {
        makeBluez();
        addPods();
        startService();
        QTRY_COMPARE(client->str("phase"), QStringLiteral("ready"));
        client->invoke("rename", QStringLiteral("Desk Pods"));
        QTRY_COMPARE(client->str("name"), QStringLiteral("Desk Pods"));
        QVERIFY(pods_->written.contains(Aap::rename(QStringLiteral("Desk Pods"))));
        QTRY_VERIFY(bz->called("Properties.Set org.bluez.Device1.Alias"));
        QCOMPARE(bz->lastArgs["Set.Alias"].value(0).toString(), QStringLiteral("Desk Pods"));
    }
    void earOutPausesAndInResumes() {
        makeBluez();
        addPods();
        auto pc = bus.connect(QStringLiteral("player%1").arg(n));
        FakePlayer player(pc, true);
        QVERIFY(pc.registerService(QStringLiteral("org.mpris.MediaPlayer2.fake%1").arg(n)));
        auto pc2 = bus.connect(QStringLiteral("idle%1").arg(n));
        FakePlayer idle(pc2, false);
        QVERIFY(pc2.registerService(QStringLiteral("org.mpris.MediaPlayer2.idle%1").arg(n)));
        startService();
        QTRY_COMPARE(client->str("phase"), QStringLiteral("ready"));
        QTRY_COMPARE(client->str("earLeft"), QStringLiteral("in-ear"));
        client->invoke("setAutoPause", true);
        QTRY_VERIFY(client->flag("autoPause"));
        pods_->inject(hx("04 00 04 00 06 00 01 00"));  // one pod out
        QTRY_VERIFY(player.called("org.mpris.MediaPlayer2.Player.Pause"));
        QVERIFY(!idle.called("org.mpris.MediaPlayer2.Player.Pause"));
        pods_->inject(hx("04 00 04 00 06 00 00 00"));  // back in
        QTRY_VERIFY(player.called("org.mpris.MediaPlayer2.Player.Play"));
        QVERIFY(!idle.called("org.mpris.MediaPlayer2.Player.Play"));  // only what we paused
        // Turned off: nothing is paused.
        client->invoke("setAutoPause", false);
        QTRY_VERIFY(!client->flag("autoPause"));
        const int before = player.count("org.mpris.MediaPlayer2.Player.Pause");
        pods_->inject(hx("04 00 04 00 06 00 01 00"));
        QTest::qWait(300);
        QCOMPARE(player.count("org.mpris.MediaPlayer2.Player.Pause"), before);
        pc.unregisterService(QStringLiteral("org.mpris.MediaPlayer2.fake%1").arg(n));
        pc2.unregisterService(QStringLiteral("org.mpris.MediaPlayer2.idle%1").arg(n));
    }
    // Pods put back in the case: what was paused is never started again later.
    void podsToCaseNeverResume() {
        makeBluez();
        addPods();
        auto pc = bus.connect(QStringLiteral("player%1").arg(n));
        FakePlayer player(pc, true);
        QVERIFY(pc.registerService(QStringLiteral("org.mpris.MediaPlayer2.case%1").arg(n)));
        startService();
        QTRY_COMPARE(client->str("earLeft"), QStringLiteral("in-ear"));
        client->invoke("setAutoPause", true);
        QTRY_VERIFY(client->flag("autoPause"));
        pods_->inject(hx("04 00 04 00 06 00 01 00"));
        QTRY_VERIFY(player.called("org.mpris.MediaPlayer2.Player.Pause"));
        pods_->inject(hx("04 00 04 00 06 00 02 02"));  // both in the case
        QTRY_COMPARE(client->str("earLeft"), QStringLiteral("case"));
        pods_->inject(hx("04 00 04 00 06 00 00 00"));  // worn again
        QTest::qWait(300);
        QVERIFY(!player.called("org.mpris.MediaPlayer2.Player.Play"));
        pc.unregisterService(QStringLiteral("org.mpris.MediaPlayer2.case%1").arg(n));
    }
    // Music on the speakers is not paused because a pod came out.
    void noPauseWhenAirPodsAreNotTheOutput() {
        makeBluez();
        addPods();
        podsAreOutput(false);
        auto pc = bus.connect(QStringLiteral("player%1").arg(n));
        FakePlayer player(pc, true);
        QVERIFY(pc.registerService(QStringLiteral("org.mpris.MediaPlayer2.spk%1").arg(n)));
        startService();
        QTRY_COMPARE(client->str("earLeft"), QStringLiteral("in-ear"));
        client->invoke("setAutoPause", true);
        QTRY_VERIFY(client->flag("autoPause"));
        pods_->inject(hx("04 00 04 00 06 00 01 00"));
        QTest::qWait(300);
        QVERIFY(!player.called("org.mpris.MediaPlayer2.Player.Pause"));
        pc.unregisterService(QStringLiteral("org.mpris.MediaPlayer2.spk%1").arg(n));
    }
    void autoPauseIsRemembered() {
        makeBluez();
        startService();
        QTRY_VERIFY(client->available());
        QVERIFY(!client->flag("autoPause"));
        client->invoke("setAutoPause", true);
        QTRY_VERIFY(client->flag("autoPause"));
        client.reset();
        svc.reset();
        startService();  // same n: same settings file
        QTRY_VERIFY(client->available());
        QVERIFY(client->flag("autoPause"));
    }
    // Connected but never paired with this computer: the AirPods link is not opened.
    void unpairedAirPodsAreLeftAlone() {
        makeBluez();
        bz->addDevice("07", "Someone's Pods", false, true, -40);
        bz->setKind("07", "audio-headset", {UUID_A2DP_SINK, UUID_AAP});
        startService();
        QTRY_VERIFY(client->available());
        QTest::qWait(200);
        QVERIFY(!client->flag("present"));
        QVERIFY(pods_.isNull());
    }
    void linkThatWillNotOpenIsRetriedThenReported() {
        makeBluez();
        addPods();
        failOpen = true;
        startService();
        QTRY_COMPARE(client->str("phase"), QStringLiteral("failed"));
        QVERIFY(client->flag("present"));
        QVERIFY(!client->errorText().isEmpty() || !svc->state().value("error").toString().isEmpty());
        // Retry (the panel's button, `taos-airpods reconnect`): starts again, and works once the AirPods answer.
        QTest::qWait(1000);  // past the doubling retries
        pods_->failOpen = false;
        client->invoke("retry");
        QTRY_COMPARE(client->str("phase"), QStringLiteral("ready"));
    }
    void secondEngineRefusesToStart() {
        makeBluez();
        startService();
        AirPodsService::Options o;
        o.system = bus.connect(QStringLiteral("sysB%1").arg(n));
        o.session = bus.connect(QStringLiteral("sesB%1").arg(n));
        o.settingsPath = dir.path() + "/b.conf";
        AirPodsService other(o);
        QString err;
        QVERIFY(!other.start(&err));
        QVERIFY(!err.isEmpty());
    }

    // ---- the commands, run as programs ----------------------------------
    void cliStatusAndMode() {
        makeBluez();
        addPods();
        startService();
        QTRY_COMPARE(client->str("phase"), QStringLiteral("ready"));
        pods_->inject(fakeMetadata("A3048", "Test Pods"));
        QTRY_COMPARE(client->str("modelName"), QStringLiteral("AirPods Pro 2"));
        QByteArray out, err;
        QCOMPARE(finish(run(QStringLiteral(TAOS_AIRPODS_BIN), {"status", "--json"}), &out), 0);
        const QJsonObject j = QJsonDocument::fromJson(out).object();
        QCOMPARE(j.value("left").toInt(), 80);
        QCOMPARE(j.value("mode").toString(), QStringLiteral("transparency"));
        QCOMPARE(j.value("modelName").toString(), QStringLiteral("AirPods Pro 2"));
        // No Bluetooth address and no BlueZ path in what is printed: an opaque id instead.
        QVERIFY2(!out.contains("AA:BB:CC") && !out.contains("AA_BB_CC") && !out.contains("/org/bluez"), out.constData());
        QCOMPARE(j.value("id").toString().size(), 12);
        QCOMPARE(finish(run(QStringLiteral(TAOS_AIRPODS_BIN), {"status"}), &out), 0);
        QVERIFY2(out.contains("left 80%"), out.constData());
        QVERIFY2(out.contains("Noise control: Transparency"), out.constData());
        QCOMPARE(finish(run(QStringLiteral(TAOS_AIRPODS_BIN), {"mode", "anc"}), &out, &err), 0);
        QVERIFY2(out.contains("Noise cancellation"), (out + err).constData());
        QCOMPARE(client->str("mode"), QStringLiteral("anc"));
        QVERIFY(finish(run(QStringLiteral(TAOS_AIRPODS_BIN), {"mode", "loud"}), &out, &err) != 0);
        QVERIFY(err.contains("off, anc, transparency, adaptive"));
        QCOMPARE(finish(run(QStringLiteral(TAOS_AIRPODS_BIN), {"conversation", "off"}), &out, &err), 0);
        QTRY_VERIFY(!client->flag("conversation"));
        QCOMPARE(finish(run(QStringLiteral(TAOS_AIRPODS_BIN), {"auto-pause", "on"}), &out, &err), 0);
        QTRY_VERIFY(client->flag("autoPause"));
        QCOMPARE(finish(run(QStringLiteral(TAOS_AIRPODS_BIN), {"reconnect"}), &out, &err), 0);
        QCOMPARE(finish(run(QStringLiteral(TAOS_AIRPODS_BIN), {"rename", "Desk Pods"}), &out, &err), 0);
        QTRY_COMPARE(client->str("name"), QStringLiteral("Desk Pods"));
    }
    void cliWithoutAirPodsOrEngine() {
        QByteArray out, err;
        QCOMPARE(finish(run(QStringLiteral(TAOS_AIRPODS_BIN), {"status"}), &out, &err), 2);  // no engine on this bus
        QVERIFY2(err.contains("not running"), err.constData());
        makeBluez();
        startService();
        QTRY_VERIFY(client->available());
        QCOMPARE(finish(run(QStringLiteral(TAOS_AIRPODS_BIN), {"status"}), &out, &err), 3);
        QVERIFY2(out.contains("No AirPods"), out.constData());
    }
    // The engine as the session starts it: the real program, on the private bus, with no AirPods
    // connected (so it never opens a Bluetooth socket).
    // The whole real path: the real plugin host, the built package installed with the real command into a
    // temporary home, the engine started by the host from the installed folder on demand, read and removed.
    // BlueZ (scripted) has no AirPods, so no Bluetooth socket is ever opened; the sound server is unreachable.
    void packagedEngineThroughTheRealHost() {
        makeBluez();
        bz->addDevice("02", "Headphones", true, true);
        bz->setKind("02", "audio-headphones", {UUID_A2DP_SINK});
        QTemporaryDir h;
        auto prog = [&](const QStringList &args) {
            auto *p = run(QStringLiteral(TAOS_PLUGINS_BIN), args);
            QProcessEnvironment env = p->processEnvironment();
            p->kill();
            p->waitForFinished();
            p->deleteLater();
            auto *q = new QProcess(this);
            env.insert("XDG_DATA_HOME", h.path() + "/data");
            env.insert("XDG_CONFIG_HOME", h.path() + "/config");
            env.insert("HOME", h.path());
            env.insert("TAOS_PLUGIN_PACKAGES", QFileInfo(QStringLiteral(TAOS_AIRPODS_PKG)).absolutePath());  // the built packages count as "comes with taOS"
            q->setProcessEnvironment(env);
            q->start(QStringLiteral(TAOS_PLUGINS_BIN), args);
            return q;
        };
        QProcess *host = prog({"host"});
        QVERIFY(host->waitForStarted(5000));
        QDBusConnection watch = bus.connect(QStringLiteral("watch%1").arg(n));
        QTRY_VERIFY(watch.interface()->isServiceRegistered("org.taos.Plugins"));
        QByteArray out, err;
        QCOMPARE(finish(prog({"install", QStringLiteral(TAOS_AIRPODS_PKG), "--yes"}), &out, &err), 0);
        QVERIFY2(out.contains("Asks for") && out.contains("bluetooth.device"), out.constData());
        const QString installed = h.path() + "/data/taos/plugins/org.taos.airpods";
        QVERIFY(QFileInfo(installed + "/bin/taos-airpods").isExecutable());
        QVERIFY(!watch.interface()->isServiceRegistered("org.taos.plugin.org.taos.airpods"));  // nothing until asked
        QCOMPARE(finish(prog({"state", "org.taos.airpods", "--json"}), &out, &err), 0);  // the host starts the engine
        const QJsonObject s = QJsonDocument::fromJson(out).object();
        QVERIFY2(s.contains("present") && !s.value("present").toBool(), (out + err).constData());
        QVERIFY(watch.interface()->isServiceRegistered("org.taos.plugin.org.taos.airpods"));
        const uint pid = watch.interface()->servicePid("org.taos.plugin.org.taos.airpods");
        QVERIFY(pid > 0);
        QVERIFY(QFileInfo(QStringLiteral("/proc/%1/exe").arg(pid)).symLinkTarget().startsWith(installed));  // run from the installed folder
        QCOMPARE(finish(prog({"remove", "org.taos.airpods"}), &out, &err), 0);
        QTRY_VERIFY(!watch.interface()->isServiceRegistered("org.taos.plugin.org.taos.airpods"));
        QTRY_VERIFY(!QFileInfo::exists(QStringLiteral("/proc/%1").arg(pid)));
        QVERIFY(!QFileInfo::exists(installed));
        QVERIFY(!QFileInfo::exists(h.path() + "/data/taos/plugin-data/org.taos.airpods"));
        host->terminate();  // our own child, by its handle
        QVERIFY(host->waitForFinished(5000));
    }
    void daemonProgram() {
        makeBluez();
        bz->addDevice("02", "Headphones", true, true);
        bz->setKind("02", "audio-headphones", {UUID_A2DP_SINK});
        QProcess *d = run(QStringLiteral(TAOS_AIRPODS_BIN), {"daemon"});
        QVERIFY(d->waitForStarted(5000));
        QByteArray out, err;
        int rc = -1;
        QElapsedTimer t; t.start();
        while (t.elapsed() < 10000) {  // until the engine is on the bus
            rc = finish(run(QStringLiteral(TAOS_AIRPODS_BIN), {"status"}), &out, &err);
            if (rc != 2) break;
            QTest::qWait(100);
        }
        QCOMPARE(rc, 3);
        QVERIFY2(out.contains("No AirPods"), out.constData());
        QCOMPARE(finish(run(QStringLiteral(TAOS_AIRPODS_BIN), {"daemon"}), &out, &err), 0);  // a second copy
        QVERIFY2(out.contains("already running"), out.constData());
        QCOMPARE(d->state(), QProcess::Running);
        d->terminate();  // our own child, by its handle
        QVERIFY(d->waitForFinished(5000));
    }
};
QTEST_MAIN(TestAirPods)
#include "test_airpods.moc"
