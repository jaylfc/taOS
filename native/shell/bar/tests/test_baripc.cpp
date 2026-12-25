// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QtTest>

#include <QDBusConnection>
#include <QDBusMessage>
#include <QDBusPendingCallWatcher>
#include <QDBusPendingReply>
#include <QDir>
#include <QElapsedTimer>
#include <QEventLoop>
#include <QFile>
#include <QFileInfo>
#include <QProcess>
#include <QStandardPaths>
#include <QTemporaryDir>
#include <QTimer>
#include <memory>

#include "audio.h"
#include "baripc.h"
#include "fakeaudio.h"
#include "paharness.h"

using namespace Fx;

namespace {
void writeFile(const QString &p, const QByteArray &b) {
    QDir().mkpath(QFileInfo(p).absolutePath());
    QFile f(p);
    QVERIFY2(f.open(QIODevice::WriteOnly), qPrintable(p));
    f.write(b);
}

// Name the first program these tests need that is not installed, or empty.
QString missingProgram() {
    for (const char *t : {"pulseaudio", "pactl", "dbus-daemon"})
        if (QStandardPaths::findExecutable(QString::fromLatin1(t)).isEmpty())
            return QString::fromLatin1(t);
    return QString();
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

// A private session bus, run with --nofork and ended by the destructor, even when a check fails.
// Each instance listens on its own socket (a fixed address inside its temporary dir) so several
// PrivateBus objects can coexist in one test process without fighting over the shared session socket.
class PrivateBus {
public:
    PrivateBus() {
        m_proc = std::make_unique<QProcess>();
        QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
        env.remove(QStringLiteral("DBUS_SESSION_BUS_ADDRESS"));  // dbus-daemon starts its own bus
        m_proc->setProcessEnvironment(env);
        const QString address = QStringLiteral("unix:path=") + m_dir.filePath(QStringLiteral("dbus.sock"));
        m_address = address;
        m_proc->setStandardOutputFile(m_dir.filePath(QStringLiteral("bus.log")), QIODevice::Append);
        m_proc->setStandardErrorFile(m_dir.filePath(QStringLiteral("bus.log")), QIODevice::Append);
        m_proc->start(QStringLiteral("dbus-daemon"),
                      {QStringLiteral("--session"), QStringLiteral("--nofork"),
                       QStringLiteral("--address=") + address,
                       QStringLiteral("--print-address"), QStringLiteral("--print-pid")});
        QVERIFY2(m_proc->waitForStarted(5000), "dbus-daemon did not start");
        QElapsedTimer t;
        t.start();
        while (t.elapsed() < 5000) {
            if (QFileInfo::exists(m_dir.filePath(QStringLiteral("dbus.sock")))) return;
            QTest::qWait(50);
        }
        QVERIFY2(false, "dbus-daemon did not create its socket");
    }
    ~PrivateBus() {
        if (m_proc) {
            m_proc->terminate();
            if (!m_proc->waitForFinished(3000)) { m_proc->kill(); m_proc->waitForFinished(2000); }
        }
    }
    QString address() const { return m_address; }
private:
    QTemporaryDir m_dir{QStringLiteral("/tmp/taos-bustest-XXXXXX")};
    std::unique_ptr<QProcess> m_proc;
    QString m_address;
};

// Ask the ScreenSaver on the private bus whether it is active, without blocking this thread
// (the fake lives in this thread, so its reply needs the event loop), and compare with expected.
void checkGetActive(const QString &bus, const QString &conn, bool expected) {
    QDBusConnection c = QDBusConnection::connectToBus(bus, conn);
    QVERIFY2(c.isConnected(), "could not connect to the private bus");
    QDBusMessage call = QDBusMessage::createMethodCall(
        QStringLiteral("org.freedesktop.ScreenSaver"), QStringLiteral("/org/freedesktop/ScreenSaver"),
        QStringLiteral("org.freedesktop.ScreenSaver"), QStringLiteral("GetActive"));
    QDBusPendingCallWatcher *w = new QDBusPendingCallWatcher(c.asyncCall(call));
    QEventLoop loop;
    QObject::connect(w, &QDBusPendingCallWatcher::finished, &loop, &QEventLoop::quit);
    QTimer::singleShot(5000, &loop, &QEventLoop::quit);
    loop.exec();
    QDBusPendingReply<bool> reply = *w;
    QVERIFY2(!reply.isError(), qPrintable(reply.error().message()));
    QCOMPARE(reply.value(), expected);
    w->deleteLater();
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

// The bar's reply to one sound event, or empty when the bar did not answer.
QString barReply(const QString &sock, const QString &event) {
    QString msg;
    if (BarIpc::send(QStringList{QStringLiteral("sound"), event}, sock, &msg) != 0)
        return QString();
    return msg;
}

std::unique_ptr<QProcess> launchBar(const QTemporaryDir &dir, const QString &bus,
                                    const QString &toastsConfig, const QString &pulseServer) {
    // Our own sounds, laid out as installed (<root>/sounds/taos): without them the bar takes a theme of the
    // machine, and the test then depends on that package and on the sound decoder.
    if (!QDir(dir.path()).mkpath(QStringLiteral("sounds"))
        || !QFile::link(QStringLiteral(TAOS_TEST_SOUNDS_ROOT "/theme/taos"), dir.filePath(QStringLiteral("sounds/taos"))))
        return nullptr;
    QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
    env.insert(QStringLiteral("QT_QPA_PLATFORM"), QStringLiteral("offscreen"));
    env.insert(QStringLiteral("LC_ALL"), QStringLiteral("C"));
    env.insert(QStringLiteral("DBUS_SESSION_BUS_ADDRESS"), bus);
    env.insert(QStringLiteral("XDG_CONFIG_HOME"), dir.path());
    env.insert(QStringLiteral("TAOS_SOUNDS_ROOT"), dir.path());
    env.insert(QStringLiteral("TAOS_BAR_SOCKET"), dir.filePath(QStringLiteral("bar.sock")));
    if (!pulseServer.isEmpty())
        env.insert(QStringLiteral("TAOS_BAR_PULSE_SERVER"), pulseServer);
    if (!toastsConfig.isEmpty())
        env.insert(QStringLiteral("TAOS_TOASTS_CONFIG"), toastsConfig);
    auto *proc = new QProcess;
    proc->setProcessEnvironment(env);
    proc->start(QStringLiteral(TAOS_BAR_BIN));
    return std::unique_ptr<QProcess>(proc);
}

// A taos-bar ended by the destructor, even when a check fails.
struct BarEnd {
    explicit BarEnd(std::unique_ptr<QProcess> p) : p(std::move(p)) {}
    std::unique_ptr<QProcess> p;
    ~BarEnd() {
        if (p) {
            p->terminate();
            if (!p->waitForFinished(3000)) { p->kill(); p->waitForFinished(2000); }
        }
    }
};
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
        const QString missing = missingProgram();
        if (!missing.isEmpty()) QSKIP(qPrintable(QStringLiteral("%1 is not installed").arg(missing)));
        QTemporaryDir dir;
        const QString conf = dir.path() + QStringLiteral("/taos");
        QDir().mkpath(conf);
        writeFile(conf + QStringLiteral("/notifications.json"), QByteArrayLiteral("{\"dnd\": true}"));
        writeFile(conf + QStringLiteral("/sounds.json"), QByteArrayLiteral("{\"respectDnd\": true}"));
        PrivateBus bus;
        QDBusConnection busConn = QDBusConnection::connectToBus(bus.address(), QStringLiteral("taos-dnd-test"));
        QVERIFY2(busConn.isConnected(), "could not connect to the private bus");
        FakeScreenSaver fakeDnd(false);
        QVERIFY2(busConn.registerObject(QStringLiteral("/org/freedesktop/ScreenSaver"), &fakeDnd,
                                        QDBusConnection::ExportAllContents),
                 "could not export the fake ScreenSaver");
        QVERIFY2(busConn.registerService(QStringLiteral("org.freedesktop.ScreenSaver")),
                 "could not register the fake ScreenSaver service");
        // The fake really answers before the bar relies on it: the desktop is not locked.
        checkGetActive(bus.address(), QStringLiteral("taos-dnd-check"), false);
        PrivatePulse pulse;
        QVERIFY2(pulse.start(), "private pulseaudio did not start");
        const QString sock = dir.filePath(QStringLiteral("bar.sock"));
        BarEnd bar{launchBar(dir, bus.address(), conf + QStringLiteral("/notifications.json"), pulse.server())};
        QVERIFY2(bar.p, "the sound theme could not be linked");
        waitForBar(sock);
        // The bar counts the desktop as locked until the ScreenSaver has answered it.
        QTRY_COMPARE_WITH_TIMEOUT(barReply(sock, QStringLiteral("notification")), QStringLiteral("ok silent: do not disturb"), 5000);
        writeFile(conf + QStringLiteral("/sounds.json"), QByteArrayLiteral("{\"respectDnd\": false}"));
        QTRY_COMPARE_WITH_TIMEOUT(barReply(sock, QStringLiteral("notification")), QStringLiteral("ok"), 5000);
        writeFile(conf + QStringLiteral("/notifications.json"), QByteArrayLiteral("{\"dnd\": false}"));
        QTRY_COMPARE_WITH_TIMEOUT(barReply(sock, QStringLiteral("notification")), QStringLiteral("ok"), 5000);
        writeFile(conf + QStringLiteral("/sounds.json"), QByteArrayLiteral("{\"respectDnd\": true}"));
        writeFile(conf + QStringLiteral("/notifications.json"), QByteArrayLiteral("{\"dnd\": true}"));
        QTRY_COMPARE_WITH_TIMEOUT(barReply(sock, QStringLiteral("notification")), QStringLiteral("ok silent: do not disturb"), 5000);
    }
    // The lock screen: a fake org.freedesktop.ScreenSaver answers on a private bus.
    void lockScreenSilencesUnlessAllowed() {
        const QString missing = missingProgram();
        if (!missing.isEmpty()) QSKIP(qPrintable(QStringLiteral("%1 is not installed").arg(missing)));
        QTemporaryDir dir;
        const QString conf = dir.path() + QStringLiteral("/taos");
        QDir().mkpath(conf);
        writeFile(conf + QStringLiteral("/notifications.json"), QByteArrayLiteral("{\"dnd\": false}"));
        writeFile(conf + QStringLiteral("/sounds.json"), QByteArrayLiteral("{\"allowOnLock\": false}"));
        PrivateBus bus;
        QDBusConnection busConn = QDBusConnection::connectToBus(bus.address(), QStringLiteral("taos-lock-test"));
        QVERIFY2(busConn.isConnected(), qPrintable(QStringLiteral("could not connect to the private bus at %1").arg(bus.address())));
        FakeScreenSaver fake(false);
        QVERIFY2(busConn.registerObject(QStringLiteral("/org/freedesktop/ScreenSaver"), &fake,
                                        QDBusConnection::ExportAllContents),
                 "could not export the fake ScreenSaver");
        QVERIFY2(busConn.registerService(QStringLiteral("org.freedesktop.ScreenSaver")),
                 "could not register the fake ScreenSaver service");
        checkGetActive(bus.address(), QStringLiteral("taos-lock-check"), false);
        PrivatePulse pulse;
        QVERIFY2(pulse.start(), "private pulseaudio did not start");
        const QString sock = dir.filePath(QStringLiteral("bar.sock"));
        BarEnd bar{launchBar(dir, bus.address(), QString(), pulse.server())};
        QVERIFY2(bar.p, "the sound theme could not be linked");
        waitForBar(sock);
        // The bar counts the desktop as locked until the ScreenSaver has answered it.
        QTRY_COMPARE_WITH_TIMEOUT(barReply(sock, QStringLiteral("notification")), QStringLiteral("ok"), 5000);
        fake.SetActive(true);
        QTRY_COMPARE_WITH_TIMEOUT(barReply(sock, QStringLiteral("notification")), QStringLiteral("ok silent: lock screen"), 5000);
        writeFile(conf + QStringLiteral("/sounds.json"), QByteArrayLiteral("{\"allowOnLock\": true}"));
        QTRY_COMPARE_WITH_TIMEOUT(barReply(sock, QStringLiteral("notification")), QStringLiteral("ok"), 5000);
        fake.SetActive(false);
        QTRY_COMPARE_WITH_TIMEOUT(barReply(sock, QStringLiteral("notification")), QStringLiteral("ok"), 5000);
    }
};
QTEST_MAIN(TestBarIpc)
#include "test_baripc.moc"
