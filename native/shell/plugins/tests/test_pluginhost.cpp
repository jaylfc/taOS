// SPDX-License-Identifier: AGPL-3.0-or-later
// The host end to end on a private bus: engines started on demand with their own data folder, the fixed
// engine contract, crash back-off then switch-off with a notice, stop on disable and on remove (nothing
// left running or on disk), the faces' client, and the taos-plugins command run as a program.
#include <QDBusConnectionInterface>
#include <QJsonArray>
#include <QJsonDocument>
#include <QProcess>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QtTest>
#include <signal.h>

#include "fakebus.h"
#include "pluginfaces.h"
#include "pluginfixture.h"
#include "pluginsupervisor.h"

class TestPluginHost : public QObject {
    Q_OBJECT
    PrivateBus bus;
    QTemporaryDir home;
    int n = 0;
    PluginRegistry::Paths paths() const {
        return {home.path() + "/data/taos/plugins", home.path() + "/data/taos/plugin-data", home.path() + "/config/taos/plugins.json"};
    }
    std::unique_ptr<PluginRegistry> reg;
    std::unique_ptr<PluginSupervisor> sup;
    std::unique_ptr<PluginHostService> svc;
    QDBusConnection hostBus{QStringLiteral("none")};

    void startHost(PluginSupervisor::Options o = {}) {
        reg.reset(new PluginRegistry(paths()));
        reg->watch();
        sup.reset(new PluginSupervisor(reg.get(), o));
        svc.reset(new PluginHostService(reg.get(), sup.get()));
        hostBus = bus.connect(QStringLiteral("host%1").arg(++n));
        QString err;
        QVERIFY2(svc->start(hostBus, &err), qPrintable(err));
    }
    void install(const QString &mode = QStringLiteral("ok")) {
        QString err;
        QVERIFY2(reg->install(Fixture::writePackage(home.path() + "/pkg", Fixture::demoManifest()), &err), qPrintable(err));
        QDir().mkpath(reg->dataDir("org.example.demo"));
        QFile m(reg->dataDir("org.example.demo") + "/mode");
        QVERIFY(m.open(QIODevice::WriteOnly | QIODevice::Truncate));
        m.write(mode.toUtf8());
    }
    bool engineOnBus(const QDBusConnection &c) const {
        return QDBusConnection(c).interface()->isServiceRegistered(PluginApi::engineBusName("org.example.demo"));
    }
    static int lines(const QString &file) {
        QFile f(file);
        return f.open(QIODevice::ReadOnly) ? f.readAll().count('\n') : 0;
    }
    QProcess *run(const QStringList &args) {
        auto *p = new QProcess(this);
        QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
        env.insert("DBUS_SESSION_BUS_ADDRESS", bus.address());
        env.insert("XDG_DATA_HOME", home.path() + "/data");
        env.insert("XDG_CONFIG_HOME", home.path() + "/config");
        env.insert("TAOS_PLUGIN_PACKAGES", home.path() + "/pkg");  // what counts as "comes with taOS" here
        p->setProcessEnvironment(env);
        p->start(QStringLiteral(TAOS_PLUGINS_BIN), args);
        return p;
    }
    int finish(QProcess *p, QByteArray *out, QByteArray *err = nullptr) {
        QElapsedTimer t; t.start();
        while (p->state() != QProcess::NotRunning && t.elapsed() < 20000) QTest::qWait(20);
        *out = p->readAllStandardOutput();
        if (err) *err = p->readAllStandardError();
        return p->state() == QProcess::NotRunning ? p->exitCode() : -1;
    }

private slots:
    void initTestCase() {
        QVERIFY(bus.start());
        qputenv("DBUS_SESSION_BUS_ADDRESS", bus.address().toUtf8());  // engines started here join the private bus
    }
    void init() {
        QDir(home.path()).removeRecursively();
        QDir().mkpath(home.path());
    }
    void cleanup() {
        svc.reset();
        sup.reset();  // stops every engine it started
        reg.reset();
        hostBus.unregisterService(PluginHostService::service());
    }

    void engineStartsOnDemandWithItsOwnData() {
        startHost();
        install();
        QVERIFY(!sup->running("org.example.demo"));  // nothing until asked
        QString err;
        QVERIFY2(sup->ensure("org.example.demo", &err), qPrintable(err));
        QTRY_VERIFY(engineOnBus(hostBus));
        QVERIFY(QFileInfo::exists(reg->dataDir("org.example.demo") + "/starts.log"));
        QVERIFY(sup->ensure("org.example.demo"));  // already running: not a second copy
        QTest::qWait(200);
        QCOMPARE(lines(reg->dataDir("org.example.demo") + "/starts.log"), 1);
    }
    void switchedOffPluginIsNotStarted() {
        startHost();
        install();
        QVERIFY(reg->setEnabled("org.example.demo", false));
        QString err;
        QVERIFY(!sup->ensure("org.example.demo", &err));
        QVERIFY(err.contains("switched off"));
    }
    // A crashing engine: started again after growing waits, then switched off with a notice; data kept.
    void crashBacksOffThenSwitchesOff() {
        PluginSupervisor::Options o;
        o.delaysMs = {100, 200, 400, 800};
        o.maxFails = 3;
        startHost(o);
        install(QStringLiteral("crash"));
        QElapsedTimer t; t.start();
        QVERIFY(sup->ensure("org.example.demo"));
        QTRY_VERIFY_WITH_TIMEOUT(!reg->find("org.example.demo")->enabled, 10000);
        const qint64 took = t.elapsed();
        QCOMPARE(lines(reg->dataDir("org.example.demo") + "/starts.log"), 3);
        QVERIFY2(took >= 300, qPrintable(QString::number(took)));  // waited 100 then 200 between the starts
        const QString notice = reg->find("org.example.demo")->notice;
        QVERIFY2(notice.contains("kept stopping") && notice.contains("Demo Buds"), qPrintable(notice));
        QVERIFY(QFileInfo::exists(reg->dataDir("org.example.demo")));  // its data is kept
        QTest::qWait(1000);
        QCOMPARE(lines(reg->dataDir("org.example.demo") + "/starts.log"), 3);  // and it is not started again
        QVERIFY(!sup->running("org.example.demo"));
        // Switched on again by the person: the notice goes.
        QVERIFY(reg->setEnabled("org.example.demo", true));
        QVERIFY(reg->find("org.example.demo")->notice.isEmpty());
    }
    void disableStopsTheEngine() {
        startHost();
        install();
        QVERIFY(sup->ensure("org.example.demo"));
        QTRY_VERIFY(engineOnBus(hostBus));
        const qint64 pid = sup->pid("org.example.demo");
        QVERIFY(pid > 0);
        PluginRegistry other(paths());  // switched off from another process (Settings, the command)
        QVERIFY(other.setEnabled("org.example.demo", false));
        QTRY_VERIFY(!engineOnBus(hostBus));
        QTRY_VERIFY(::kill(pid_t(pid), 0) != 0);
    }
    // Remove through the host: the engine stops before its files go; nothing is left running or on disk.
    void removeLeavesNoFilesOrServices() {
        startHost();
        install();
        QVERIFY(sup->ensure("org.example.demo"));
        QTRY_VERIFY(engineOnBus(hostBus));
        const qint64 pid = sup->pid("org.example.demo");
        QDBusMessage m = QDBusMessage::createMethodCall(PluginHostService::service(), PluginHostService::path(), PluginHostService::iface(), "Remove");
        m.setArguments({QStringLiteral("org.example.demo")});
        const QDBusMessage r = bus.connect(QStringLiteral("rm%1").arg(n)).call(m, QDBus::BlockWithGui, 15000);
        QVERIFY2(r.type() != QDBusMessage::ErrorMessage, qPrintable(r.errorMessage()));
        QTRY_VERIFY(!engineOnBus(hostBus));
        QTRY_VERIFY(::kill(pid_t(pid), 0) != 0);
        QTest::qWait(300);
        QVERIFY(!QFileInfo::exists(paths().root + "/org.example.demo"));
        QVERIFY(!QFileInfo::exists(reg->dataDir("org.example.demo")));  // the engine did not write it back
        QVERIFY(sup->runningIds().isEmpty());
    }
    // An engine that ignores the polite stop is killed before its files are deleted.
    void stubbornEngineIsKilledBeforeFilesGo() {
        PluginSupervisor::Options o;
        o.stopGraceMs = 300;
        startHost(o);
        install(QStringLiteral("stubborn"));
        QVERIFY(sup->ensure("org.example.demo"));
        QTRY_VERIFY(engineOnBus(hostBus));
        const qint64 pid = sup->pid("org.example.demo");
        QVERIFY(reg->remove("org.example.demo"));
        QVERIFY(::kill(pid_t(pid), 0) != 0);  // gone (killed and reaped) by the time remove returned
        QVERIFY(!QFileInfo::exists(paths().root + "/org.example.demo"));
    }
    // A new copy installed over a running plugin: its engine is restarted from the new copy.
    void updateInPlaceRestartsTheEngine() {
        startHost();
        install();
        QVERIFY(sup->ensure("org.example.demo"));
        QTRY_VERIFY(engineOnBus(hostBus));
        const qint64 before = sup->pid("org.example.demo");
        QJsonObject m = Fixture::demoManifest();
        m["version"] = "1.1.0";
        PluginRegistry other(paths());
        QVERIFY(other.install(Fixture::writePackage(home.path() + "/pkg2", m)));
        QTRY_VERIFY_WITH_TIMEOUT(sup->pid("org.example.demo") != before && sup->running("org.example.demo"), 10000);
        QCOMPARE(sup->starts("org.example.demo"), 2);
    }
    // The faces' client over the fixed contract: state arrives typed, actions reach the engine.
    void facesTalkToTheEngine() {
        startHost();
        install();
        PluginFaces faces(paths(), bus.connect(QStringLiteral("faces%1").arg(n)));
        QCOMPARE(faces.deviceFaces({Fixture::demoUuid()}, QString()).size(), 1);
        QVERIFY(faces.deviceFaces({QStringLiteral("0000110b-0000-1000-8000-00805f9b34fb")}, QStringLiteral("bluetooth:v004C")).isEmpty());
        QCOMPARE(faces.settingsFaces("network").size(), 1);
        PluginFace *f = faces.face("org.example.demo");
        QVERIFY(f);
        QVERIFY(!f->available());
        f->ensure();  // a face is showing: the host starts the engine
        QTRY_VERIFY(f->available());
        QCOMPARE(f->num("left"), 80);
        QCOMPARE(f->num("case"), -1);
        QVERIFY(f->flag("rightCharging"));
        QCOMPARE(f->list("modes"), (QStringList{"off", "on", "listen", "adaptive"}));
        QCOMPARE(f->fill("{model}, ready"), QStringLiteral("<b>Demo</b> Model, ready"));  // as text, never markup
        QVERIFY(f->test("ready") && !f->test("!ready") && f->test("mode==off") && f->test("mode!=on"));
        QCOMPARE(f->deviceSummary(), QStringLiteral("L 80%  R 75%"));
        f->invoke("setMode", "on");
        QTRY_COMPARE(f->str("mode"), QStringLiteral("on"));
        f->invoke("setOn", false);
        QTRY_VERIFY(!f->flag("on"));
        f->invoke("selfDestruct");  // not declared: refused here, never sent
        QVERIFY(!f->errorText().isEmpty());
        QFile log(reg->dataDir("org.example.demo") + "/invokes.log");
        QVERIFY(log.open(QIODevice::ReadOnly));
        const QByteArray l = log.readAll();
        QVERIFY(l.contains("setMode on") && l.contains("setOn false") && !l.contains("selfDestruct"));
    }
    // An engine that sends nonsense: every value read through the typed helpers stays sane.
    void garbageStateIsHarmless() {
        startHost();
        install(QStringLiteral("garbage"));
        PluginFaces faces(paths(), bus.connect(QStringLiteral("faces%1").arg(n)));
        PluginFace *f = faces.face("org.example.demo");
        f->ensure();
        QTRY_VERIFY(f->available());
        QCOMPARE(f->num("left"), -1);
        QVERIFY(!f->flag("present"));
        QVERIFY(!f->flag("on"));
        QVERIFY(f->list("modes").isEmpty());
        QVERIFY(f->str("name").isEmpty());
        QVERIFY(f->deviceSummary().isEmpty());
    }
    // Removed while a face holds it: the face object goes after the lists drop it; nothing dangles.
    void faceGoesLiveOnRemove() {
        startHost();
        install();
        PluginFaces faces(paths(), bus.connect(QStringLiteral("faces%1").arg(n)));
        QPointer<PluginFace> f = faces.face("org.example.demo");
        QVERIFY(f);
        PluginRegistry other(paths());
        QVERIFY(other.remove("org.example.demo"));
        QTRY_VERIFY(faces.faces().isEmpty());
        QTRY_VERIFY(f.isNull());
        QVERIFY(faces.deviceFaces({Fixture::demoUuid()}, QString()).isEmpty());
    }

    // ---- the command, run as a program -------------------------------
    // Until signing and sandboxing exist, only packages that come with taOS install.
    void cliRefusesPackagesFromElsewhere() {
        const QString pkg = Fixture::writePackage(home.path() + "/downloads", Fixture::demoManifest());
        QByteArray out, err;
        QVERIFY(finish(run({"install", pkg, "--yes"}), &out, &err) != 0);
        QVERIFY2(err.contains("only plugins that come with taOS"), err.constData());
        QVERIFY(!QFileInfo::exists(paths().root + "/org.example.demo"));
    }
    void cliInstallNeedsConsent() {
        const QString pkg = Fixture::writePackage(home.path() + "/pkg", Fixture::demoManifest());
        QByteArray out, err;
        QCOMPARE(finish(run({"install", pkg}), &out, &err), 1);  // no terminal, no --yes: not installed
        QVERIFY2(out.contains("Asks for") && out.contains("bluetooth.device: talk to the buds"), out.constData());
        QVERIFY2(out.contains("Signed: no"), out.constData());
        QVERIFY2(!out.contains("Signed: yes") && !out.contains("Signed by"), out.constData());
        QVERIFY(!QFileInfo::exists(paths().root + "/org.example.demo"));
        QCOMPARE(finish(run({"install", pkg, "--yes"}), &out, &err), 0);
        QVERIFY(QFileInfo::exists(paths().root + "/org.example.demo/manifest.json"));
        QCOMPARE(finish(run({"list", "--json"}), &out, &err), 0);
        const QJsonArray l = QJsonDocument::fromJson(out).array();
        QCOMPARE(l.size(), 1);
        QCOMPARE(l.at(0).toObject().value("id").toString(), QStringLiteral("org.example.demo"));
        QVERIFY(l.at(0).toObject().value("enabled").toBool());
    }
    void cliStateCallSwitchRemove() {
        startHost();
        install();
        QByteArray out, err;
        QCOMPARE(finish(run({"state", "org.example.demo", "--json"}), &out, &err), 0);  // the host starts the engine
        QVERIFY2(QJsonDocument::fromJson(out).object().value("left").toInt() == 80, (out + err).constData());
        QCOMPARE(finish(run({"call", "org.example.demo", "setMode", "on"}), &out, &err), 0);
        QCOMPARE(finish(run({"state", "org.example.demo", "--json"}), &out, &err), 0);
        QCOMPARE(QJsonDocument::fromJson(out).object().value("mode").toString(), QStringLiteral("on"));
        QVERIFY(finish(run({"call", "org.example.demo", "selfDestruct"}), &out, &err) != 0);
        QVERIFY2(err.contains("has no action"), err.constData());
        QCOMPARE(finish(run({"disable", "org.example.demo"}), &out, &err), 0);
        QTRY_VERIFY(!engineOnBus(hostBus));
        QVERIFY(finish(run({"call", "org.example.demo", "setMode", "off"}), &out, &err) != 0);
        QCOMPARE(finish(run({"enable", "org.example.demo"}), &out, &err), 0);
        QCOMPARE(finish(run({"remove", "org.example.demo"}), &out, &err), 0);
        QVERIFY(!QFileInfo::exists(paths().root + "/org.example.demo"));
        QVERIFY(!QFileInfo::exists(reg->dataDir("org.example.demo")));
        QVERIFY(finish(run({"remove", "../../etc"}), &out, &err) != 0);
    }
    void cliUnsupportedApiNotice() {
        QJsonObject m = Fixture::demoManifest();
        m["taos_api"] = "2.0";
        QByteArray out, err;
        QCOMPARE(finish(run({"install", Fixture::writePackage(home.path() + "/pkg", m), "--yes"}), &out, &err), 0);
        QCOMPARE(finish(run({"list"}), &out, &err), 0);
        QVERIFY2(out.contains("off") && out.contains("needs an update"), out.constData());
        QVERIFY(finish(run({"enable", "org.example.demo"}), &out, &err) != 0);
        QVERIFY2(err.contains("needs an update"), err.constData());
    }
};
QTEST_MAIN(TestPluginHost)
#include "test_pluginhost.moc"
