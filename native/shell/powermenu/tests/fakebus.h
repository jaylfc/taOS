// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QDBusConnection>
#include <QDBusContext>
#include <QDBusMessage>
#include <QFileInfo>
#include <QProcess>
#include <QTemporaryDir>
#include <QTest>

// A session bus of our own: nothing in these tests may reach the bus, or the lock, of the machine they run on.
class PrivateBus {
public:
    bool start() {
        address = QStringLiteral("unix:path=") + m_dir.filePath(QStringLiteral("bus"));
        m_proc.setStandardOutputFile(QProcess::nullDevice());
        m_proc.start(QStringLiteral("dbus-daemon"), { QStringLiteral("--session"), QStringLiteral("--nofork"), QStringLiteral("--address=") + address });
        return m_proc.waitForStarted(5000) && QTest::qWaitFor([this] { return QFileInfo::exists(m_dir.filePath(QStringLiteral("bus"))); }, 5000);
    }
    ~PrivateBus() { m_proc.terminate(); m_proc.waitForFinished(3000); }
    QString address;
private:
    QTemporaryDir m_dir;
    QProcess m_proc;
};

// Stands in for KWin's org.freedesktop.ScreenSaver.
class FakeSaver : public QObject, protected QDBusContext {
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "org.freedesktop.ScreenSaver")
public:
    enum Mode { Unlocked, Locked, Silent };
    FakeSaver(const QString &address, Mode m) : mode(m), m_conn(QDBusConnection::connectToBus(address, QStringLiteral("saver"))) {
        ok = m_conn.registerObject(QStringLiteral("/org/freedesktop/ScreenSaver"), this, QDBusConnection::ExportAllContents)
            && m_conn.registerService(QStringLiteral("org.freedesktop.ScreenSaver"));
    }
    ~FakeSaver() override {
        m_conn.unregisterService(QStringLiteral("org.freedesktop.ScreenSaver"));
        QDBusConnection::disconnectFromBus(QStringLiteral("saver"));
    }
    void lock() { mode = Locked; emit ActiveChanged(true); }
    Mode mode;
    bool ok = false;
    int asked = 0;
public slots:
    bool GetActive() {
        ++asked;
        if (mode == Silent) setDelayedReply(true);
        return mode == Locked;
    }
signals:
    void ActiveChanged(bool active);
private:
    QDBusConnection m_conn;
};
