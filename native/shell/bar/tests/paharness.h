// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Test support: a private PulseAudio with a null sink, in its own throw-away home and runtime folder, on its own
// socket. It never touches the person's sound server. Needs pulseaudio, pactl and parec; otherwise the caller skips.
#include <QProcess>
#include <QStandardPaths>
#include <QTemporaryDir>
#include <QtTest>
#include <memory>

class PrivatePulse {
public:
    static bool toolsPresent() {
        for (const char *t : {"pulseaudio", "pactl", "parec"})
            if (QStandardPaths::findExecutable(QString::fromLatin1(t)).isEmpty()) return false;
        return true;
    }
    // Also points this process's libpulse at the private folders, so that no setting or cookie of the person is read.
    PrivatePulse() {
        const QByteArray d = m_dir.path().toLocal8Bit();
        for (const char *v : {"HOME", "XDG_RUNTIME_DIR", "XDG_CONFIG_HOME", "PULSE_RUNTIME_PATH", "PULSE_STATE_PATH"}) qputenv(v, d);
        qputenv("PULSE_COOKIE", d + "/cookie");
        qputenv("DBUS_SESSION_BUS_ADDRESS", "");
        for (const char *v : {"PULSE_SERVER", "PULSE_SINK", "PULSE_SOURCE", "DISPLAY"}) qunsetenv(v);
    }
    ~PrivatePulse() { stop(); }
    QString server() const { return QStringLiteral("unix:") + socket(); }
    // Like a desktop: the null sink goes to sleep after a second with nothing playing. norewinds=1: by default it
    // buffers 2 s and rewinds that for a new sound, and a sound played 300 ms after a cut one then never reaches the
    // monitor. What PulseAudio does on a sound card that rewinds is not covered by these tests.
    bool start() {
        m_daemon = std::make_unique<QProcess>();
        m_daemon->setStandardOutputFile(m_dir.filePath(QStringLiteral("pulseaudio.log")), QIODevice::Append);
        m_daemon->setStandardErrorFile(m_dir.filePath(QStringLiteral("pulseaudio.log")), QIODevice::Append);
        m_daemon->start(QStandardPaths::findExecutable(QStringLiteral("pulseaudio")),
                        {QStringLiteral("-n"), QStringLiteral("--daemonize=no"), QStringLiteral("--exit-idle-time=-1"),
                         QStringLiteral("--use-pid-file=no"), QStringLiteral("--disable-shm=yes"), QStringLiteral("--realtime=no"),
                         QStringLiteral("-L"), QStringLiteral("module-native-protocol-unix auth-anonymous=1 socket=%1").arg(socket()),
                         QStringLiteral("-L"), QStringLiteral("module-null-sink sink_name=tt-null norewinds=1"),
                         QStringLiteral("-L"), QStringLiteral("module-suspend-on-idle timeout=1")});
        if (!m_daemon->waitForStarted(5000)) return false;
        for (int i = 0; i < 200; ++i) {
            if (QFileInfo::exists(socket()) && run({QStringLiteral("info")}).contains("tt-null")) return true;
            QTest::qWait(50);
        }
        return false;
    }
    void stop() {  // only the process this object started
        if (!m_daemon) return;
        m_daemon->terminate();
        if (!m_daemon->waitForFinished(4000)) { m_daemon->kill(); m_daemon->waitForFinished(2000); }
        m_daemon.reset();
        QFile::remove(socket());
    }
    QByteArray run(const QStringList &args) {
        QProcess p;
        p.setProcessEnvironment(env());
        p.start(QStandardPaths::findExecutable(QStringLiteral("pactl")), args);
        p.waitForFinished(5000);
        return p.readAllStandardOutput();
    }
    // Records what the server says happens; streamsStarted() counts the playback streams it made.
    std::unique_ptr<QProcess> watch() {
        auto p = child(QStringLiteral("pactl"), {QStringLiteral("subscribe")});
        QTest::qWait(300);
        return p;
    }
    static int streamsStarted(QProcess *watch, QByteArray *seen) {
        *seen += watch->readAllStandardOutput();
        return int(seen->count("'new' on sink-input "));
    }
    // What comes out of the null sink, read from its monitor.
    std::unique_ptr<QProcess> recordMonitor() {
        auto p = child(QStringLiteral("parec"), {QStringLiteral("-d"), QStringLiteral("tt-null.monitor"), QStringLiteral("--raw"),
                                                 QStringLiteral("--format=s16le"), QStringLiteral("--rate=48000"),
                                                 QStringLiteral("--channels=1"), QStringLiteral("--latency-msec=20")});
        QTest::qWait(300);
        return p;
    }
    static int peak(QProcess *rec, QByteArray *all) {
        *all += rec->readAllStandardOutput();
        int top = 0;
        const auto *s = reinterpret_cast<const qint16 *>(all->constData());
        for (qsizetype i = 0; i < all->size() / 2; ++i) top = qMax(top, qAbs(int(s[i])));
        return top;
    }

private:
    QString socket() const { return m_dir.filePath(QStringLiteral("native")); }
    QProcessEnvironment env() const {
        QProcessEnvironment e = QProcessEnvironment::systemEnvironment();
        e.insert(QStringLiteral("PULSE_SERVER"), server());
        e.insert(QStringLiteral("LC_ALL"), QStringLiteral("C"));
        return e;
    }
    std::unique_ptr<QProcess> child(const QString &prog, const QStringList &args) {
        struct Ended : QProcess {
            ~Ended() override { terminate(); if (!waitForFinished(3000)) { kill(); waitForFinished(2000); } }
        };
        auto p = std::make_unique<Ended>();
        p->setProcessEnvironment(env());
        p->start(QStandardPaths::findExecutable(prog), args);
        p->waitForStarted(5000);
        return p;
    }
    QTemporaryDir m_dir{QStringLiteral("/tmp/taos-patest-XXXXXX")};
    std::unique_ptr<QProcess> m_daemon;
};
