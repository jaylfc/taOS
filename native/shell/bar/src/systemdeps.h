// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once

#include <QDBusConnection>
#include <QDBusError>
#include <QString>
#include <QStringList>
#include <QVariantList>
#include <functional>

class QObject;

// Everything the system menu does to the machine. SystemMenu only talks to these, so a test hands it fakes and
// nothing is really run, asked or ended. A primitive that is not set refuses; it never falls back to the real one.
struct Login1Reply {
    bool reachable = false;  // false: login1 is not there at all. Only then is another way tried.
    bool ok = false;         // the call was answered without an error
    QString value;           // the answer of a CanX call
    QString error;           // D-Bus error name
};

struct ProcessInfo {
    bool exists = false;
    quint64 startTime = 0;   // clock ticks since boot: tells a reused pid apart
    qint64 uid = -1;
    QStringList names;       // comm, executable and script names
};

struct SystemDeps {
    std::function<bool(const QString &)> programExists;
    std::function<bool(const QString &, const QStringList &)> launch;
    std::function<void(const QString &, const QStringList &, std::function<void(int, const QByteArray &)>)> runCommand;
    std::function<bool(const QString &)> sessionService;  // is this name on the session bus
    std::function<void(const QString &service, const QString &path, const QString &iface, const QString &method,
                       std::function<void(bool)>)> sessionCall;
    std::function<void(const QString &method, const QVariantList &args, int timeoutMs,
                       std::function<void(const Login1Reply &)>)> login1Call;
    std::function<ProcessInfo(qint64)> processInfo;
    std::function<bool(qint64)> killProcess;  // SIGKILL
    std::function<qint64()> now;              // ms since the epoch
    qint64 ownUid = -1;
    qint64 ownPid = -1;
    QString sessionId;                        // XDG_SESSION_ID
    bool hasSwaySocket = false;
    QString recentXbelPath;
    QString dockSocketPath;
    QString updateCachePath;
    int relistMs = 600;                       // after a close: look at the windows again
    int hungAfterMs = 3000;                   // a window still there after this can be force quit
    int accountWaitMs = 5000;                 // sign out goes on without the account answer after this
};

namespace SystemIo {
// True only when the error says that login1 is not there. A refusal or a time out is not that.
bool login1Unreachable(const QDBusError &error);
void askLogin1(const QDBusConnection &bus, const QString &method, const QVariantList &args, int timeoutMs,
               QObject *context, std::function<void(const Login1Reply &)> done);
ProcessInfo readProcess(qint64 pid);
SystemDeps realDeps();
}
