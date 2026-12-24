// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QtTest>

#include <QDBusConnection>
#include <QDir>
#include <QElapsedTimer>
#include <QFile>
#include <QFileInfo>
#include <QProcess>
#include <QTemporaryDir>
#include <memory>

#include "audio.h"
#include "baripc.h"
#include "fakeaudio.h"

using namespace Fx;

namespace {
void writeFile(const QString &p, const QByteArray &b) {
    QDir().mkpath(QFileInfo(p).absolutePath());
    QFile f(p);
    QVERIFY2(f.open(QIODevice::WriteOnly), qPrintable(p));
    f.write(b);
}

// A minimal org.freedesktop.ScreenSaver exposed on a private session bus.
class FakeScreenSaver : public QObject {
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "org.freedesktop.ScreenSaver")
    bool m_locked;
public:
    explicit FakeScreenSaver(bool locked, QObject *parent = nullptr)
        : QObject(parent), m_locked(locked) {}
    Q_INVOKABLE bool GetActive() const { return m_locked; }
    Q_INVOKABLE void SetActive(bool active) {
        if (m_locked == active) return;
        m_locked = active;
        emit ActiveChanged(active);
    }
Q_SIGNALS:
    void ActiveChanged(bool active);
};

bool pulseAvailable() {
    QProcess p;
    p.start(QStringLiteral("pactl"), {QStringLiteral("info")});
    return p.waitForFinished(3000) && p.exitCode() == 0;
}

// Start a private session bus and return its address (the first line dbus-daemon prints).
void startPrivateBus(QString &address) {
    QProcess p;
    p.start(QStringLiteral("dbus-daemon"),
            {QStringLiteral("--session"), QStringLiteral("--print-address"),
             QStringLiteral("--print-pid"), QStringLiteral("--fork")});
    if (!p.waitForStarted(5000)) { QFAIL("dbus-daemon did not start"); return; }
    if (!p.waitForFinished(5000)) { QFAIL("dbus-daemon did not fork"); return; }
    const QStringList lines = QString::fromUtf8(p.readAllStandardOutput())
                                  .split(QStringLiteral("\n"), Qt::SkipEmptyParts);
    if (lines.isEmpty()) { QFAIL("dbus-daemon printed no address"); return; }
    address = lines.first();
}

// Poll until the bar answers something other than "no output" (the sound server is up).
void waitForBar(const QString &sock) {
    QElapsedTimer t;
    t.start();
    QString last;
    while (t.elapsed() < 10000) {
        QString msg;
        if (BarIpc::send(QStringList{QStringLiteral("sound"), QStringLiteral("notification")}, sock, &msg) == 0
            && !msg.startsWith(QStringLiteral("ok silent: no output")))
            return;
        last = msg;
        QTest::qWait(50);
    }
    QFAIL(qPrintable(QStringLiteral("taos-bar did not become ready (%1)").arg(last)));
}

// Play one event through the running bar and report the reply ("ok" or "ok silent: <reason>").
void barSound(const QString &sock, const QString &event, QString &msg) {
    msg.clear();
    if (BarIpc::send(QStringList{QStringLiteral("sound"), event}, sock, &msg) != 0) {
        QFAIL(qPrintable(msg));
        return;
    }
}

std::unique_ptr<QProcess> launchBar(const QTemporaryDir &dir, const QString &bus,
                                    const QString &themeRoot, const QString &toastsConfig) {
    QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
    env.insert(QStringLiteral("QT_QPA_PLATFORM"), QStringLiteral("offscreen"));
    env.insert(QStringLiteral("LC_ALL"), QStringLiteral("C"));
    env.insert(QStringLiteral("DBUS_SESSION_BUS_ADDRESS"), bus);
    env.insert(QStringLiteral("XDG_CONFIG_HOME"), dir.path());
    env.insert(QStringLiteral("TAOS_SOUNDS_ROOT"), themeRoot);
    env.insert(QStringLiteral("TAOS_BAR_SOCKET"), dir.filePath(QStringLiteral("bar.sock")));
    if (!toastsConfig.isEmpty())
        env.insert(QStringLiteral("TAOS_TOASTS_CONFIG"), toastsConfig);
    auto *proc = new QProcess;
    proc->setProcessEnvironment(env);
    proc->start(QStringLiteral(TAOS_BAR_BIN));
    return std::unique_ptr<QProcess>(proc);
}
}  // namespace

class TestBarIpc : public QObject {
    Q_OBJECT
private slots:
    void commandsReachTheAudioController() {
        FakeAudioBackend b;
        b.st.connected = true; b.st.defaultSink = "a"; b.st.defaultSource = "m";
        b.st.sinks << sink(1, "a", "A"); b.st.sources << source(2, "m", "M");
        Audio audio(&b);
        QSignalSpy flash(&audio, &Audio::flash);
        QTemporaryDir d;
        const QString sock = d.filePath("bar.sock");
        BarIpc ipc(&audio);
        QVERIFY(ipc.listen(sock));
        // The client blocks on the reply, so it runs in a thread while this one serves it.
        auto run = [&](const QStringList &args) {
            int rc = -1;
            QString msg;
            QThread *t = QThread::create([&] { rc = BarIpc::send(args, sock, &msg); });
            t->start();
            while (!t->isFinished()) QCoreApplication::processEvents(QEventLoop::AllEvents, 20);
            t->wait();
            delete t;
            return qMakePair(rc, msg);
        };
        QCOMPARE(run({"volume", "up"}).first, 0);
        QCOMPARE(b.st.sinks[0].volume, 55);
        QCOMPARE(flash.last().at(0).toString(), QStringLiteral("volume"));
        QCOMPARE(flash.last().at(1).toInt(), 55);
        QCOMPARE(run({"volume", "down"}).first, 0);
        QCOMPARE(b.st.sinks[0].volume, 50);
        QCOMPARE(run({"volume", "mute"}).first, 0);
        QVERIFY(b.st.sinks[0].mute);
        QCOMPARE(run({"volume", "mic-mute"}).first, 0);
        QVERIFY(b.st.sources[0].mute);
        QCOMPARE(run({"mic-mute"}).first, 0);
        QVERIFY(!b.st.sources[0].mute);
        const auto bad = run({"volume", "sideways"});
        QCOMPARE(bad.first, 1);
        QVERIFY(bad.second.startsWith("error:"));
    }
    void notRunningIsReportedPlainly() {
        QTemporaryDir d;
        QString msg;
        QCOMPARE(BarIpc::send({"volume", "up"}, d.filePath("none.sock"), &msg), 1);
        QCOMPARE(msg, QStringLiteral("taos-bar is not running"));
    }
    // Do Not Disturb: the `dnd` key of the toast settings, followed live by the running bar.
    void dndSilencesThroughTheBar() {
        if (!pulseAvailable()) QSKIP("pulseaudio is not running");
        QTemporaryDir dir;
        const QString conf = dir.path() + QStringLiteral("/taos");
        QDir().mkpath(conf);
        writeFile(conf + QStringLiteral("/notifications.json"), QByteArrayLiteral("{\"dnd\": true}"));
        writeFile(conf + QStringLiteral("/sounds.json"), QByteArrayLiteral("{\"respectDnd\": true}"));
        QString bus;
        startPrivateBus(bus);
        // The bar counts the desktop as locked until a ScreenSaver answers; keep it unlocked so
        // Do Not Disturb is not masked by the lock screen.
        QDBusConnection busConn = QDBusConnection::connectToBus(bus, QStringLiteral("taos-dnd-test"));
        QVERIFY2(busConn.isConnected(), "could not connect to the private bus");
        FakeScreenSaver fakeDnd(false);
        QVERIFY2(busConn.registerObject(QStringLiteral("/org/freedesktop/ScreenSaver"), &fakeDnd,
                                        QDBusConnection::ExportScriptableContents),
                 "could not export the fake ScreenSaver");
        QVERIFY2(busConn.registerService(QStringLiteral("org.freedesktop.ScreenSaver")),
                 "could not register the fake ScreenSaver service");
        const QString sock = dir.filePath(QStringLiteral("bar.sock"));
        auto bar = launchBar(dir, bus, QStringLiteral(TAOS_TEST_SOUNDS_ROOT),
                             conf + QStringLiteral("/notifications.json"));
        waitForBar(sock);
        QString msg;
        barSound(sock, QStringLiteral("notification"), msg);
        QCOMPARE(msg, QStringLiteral("ok silent: do not disturb"));
        writeFile(conf + QStringLiteral("/sounds.json"), QByteArrayLiteral("{\"respectDnd\": false}"));
        QTest::qWait(150);
        barSound(sock, QStringLiteral("notification"), msg);
        QCOMPARE(msg, QStringLiteral("ok"));
        writeFile(conf + QStringLiteral("/notifications.json"), QByteArrayLiteral("{\"dnd\": false}"));
        QTest::qWait(150);
        barSound(sock, QStringLiteral("notification"), msg);
        QCOMPARE(msg, QStringLiteral("ok"));
        writeFile(conf + QStringLiteral("/notifications.json"), QByteArrayLiteral("{\"dnd\": true}"));
        QTest::qWait(150);
        barSound(sock, QStringLiteral("notification"), msg);
        QCOMPARE(msg, QStringLiteral("ok silent: do not disturb"));
        bar->terminate();
        QVERIFY(bar->waitForFinished(3000));
    }
    // The lock screen: a fake org.freedesktop.ScreenSaver answers on a private bus.
    void lockScreenSilencesUnlessAllowed() {
        if (!pulseAvailable()) QSKIP("pulseaudio is not running");
        QTemporaryDir dir;
        const QString conf = dir.path() + QStringLiteral("/taos");
        QDir().mkpath(conf);
        writeFile(conf + QStringLiteral("/notifications.json"), QByteArrayLiteral("{\"dnd\": false}"));
        writeFile(conf + QStringLiteral("/sounds.json"), QByteArrayLiteral("{\"allowOnLock\": false}"));
        QString bus;
        startPrivateBus(bus);
        const QString sock = dir.filePath(QStringLiteral("bar.sock"));
        QDBusConnection busConn = QDBusConnection::connectToBus(bus, QStringLiteral("taos-lock-test"));
        QVERIFY2(busConn.isConnected(), "could not connect to the private bus");
        FakeScreenSaver fake(false);
        QVERIFY2(busConn.registerObject(QStringLiteral("/org/freedesktop/ScreenSaver"), &fake,
                                        QDBusConnection::ExportScriptableContents),
                 "could not export the fake ScreenSaver");
        QVERIFY2(busConn.registerService(QStringLiteral("org.freedesktop.ScreenSaver")),
                 "could not register the fake ScreenSaver service");
        auto bar = launchBar(dir, bus, QStringLiteral(TAOS_TEST_SOUNDS_ROOT), QString());
        waitForBar(sock);
        QString msg;
        barSound(sock, QStringLiteral("notification"), msg);
        QCOMPARE(msg, QStringLiteral("ok"));
        fake.SetActive(true);
        QTest::qWait(200);
        barSound(sock, QStringLiteral("notification"), msg);
        QCOMPARE(msg, QStringLiteral("ok silent: lock screen"));
        writeFile(conf + QStringLiteral("/sounds.json"), QByteArrayLiteral("{\"allowOnLock\": true}"));
        QTest::qWait(150);
        barSound(sock, QStringLiteral("notification"), msg);
        QCOMPARE(msg, QStringLiteral("ok"));
        fake.SetActive(false);
        QTest::qWait(150);
        barSound(sock, QStringLiteral("notification"), msg);
        QCOMPARE(msg, QStringLiteral("ok"));
        bar->terminate();
        QVERIFY(bar->waitForFinished(3000));
    }
};
QTEST_MAIN(TestBarIpc)
#include "test_baripc.moc"
