// SPDX-License-Identifier: AGPL-3.0-or-later
#include "systemdeps.h"

#include <QCoreApplication>
#include <QDBusConnectionInterface>
#include <QDBusMessage>
#include <QDBusPendingCallWatcher>
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QProcess>
#include <QProcessEnvironment>
#include <QStandardPaths>
#include <QTimer>
#include <csignal>
#include <sys/stat.h>
#include <unistd.h>

namespace {

constexpr int kCommandTimeoutMs = 60000;

QProcessEnvironment childEnvironment() {
    QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
    env.remove(QStringLiteral("QT_WAYLAND_SHELL_INTEGRATION"));
    return env;
}

bool launchDetached(const QString &prog, const QStringList &args) {
    QProcess p;
    p.setProgram(prog);
    p.setArguments(args);
    p.setProcessEnvironment(childEnvironment());
    qint64 pid = 0;
    return p.startDetached(&pid);
}

// done(exit code, stdout); -1 when it could not start, crashed or took too long.
void runCommand(const QString &prog, const QStringList &args, std::function<void(int, const QByteArray &)> done) {
    auto *p = new QProcess;
    p->setProcessEnvironment(childEnvironment());
    QObject::connect(p, &QProcess::finished, p, [p, done](int code, QProcess::ExitStatus st) {
        const QByteArray out = p->readAllStandardOutput();
        p->deleteLater();
        done(st == QProcess::NormalExit ? code : -1, out);
    });
    QObject::connect(p, &QProcess::errorOccurred, p, [p, done](QProcess::ProcessError e) {
        if (e != QProcess::FailedToStart) return;
        p->deleteLater();
        done(-1, {});
    });
    QTimer::singleShot(kCommandTimeoutMs, p, [p] { p->kill(); });  // our own child only
    p->start(prog, args);
}

QString runtimeDir() {
    const QString rt = qEnvironmentVariable("XDG_RUNTIME_DIR");
    return rt.isEmpty() ? QStringLiteral("/tmp") : rt;
}

} // namespace

bool SystemIo::login1Unreachable(const QDBusError &error) {
    const QString n = error.name();
    return n == QLatin1String("org.freedesktop.DBus.Error.ServiceUnknown")
        || n == QLatin1String("org.freedesktop.DBus.Error.NameHasNoOwner")
        || n.startsWith(QLatin1String("org.freedesktop.DBus.Error.Spawn."));
}

void SystemIo::askLogin1(const QDBusConnection &bus, const QString &method, const QVariantList &args, int timeoutMs,
                         QObject *context, std::function<void(const Login1Reply &)> done) {
    if (!bus.isConnected()) {
        done(Login1Reply{});
        return;
    }
    QDBusMessage m = QDBusMessage::createMethodCall(
        QStringLiteral("org.freedesktop.login1"), QStringLiteral("/org/freedesktop/login1"),
        QStringLiteral("org.freedesktop.login1.Manager"), method);
    m.setArguments(args);
    m.setInteractiveAuthorizationAllowed(true);
    auto *w = new QDBusPendingCallWatcher(bus.asyncCall(m, timeoutMs), context);
    QObject::connect(w, &QDBusPendingCallWatcher::finished, context, [w, done] {
        w->deleteLater();
        Login1Reply r;
        r.reachable = true;
        if (w->isError()) {
            r.reachable = !login1Unreachable(w->error());
            r.error = w->error().name();
        } else {
            r.ok = true;
            r.value = w->reply().arguments().value(0).toString();
        }
        done(r);
    });
}

ProcessInfo SystemIo::readProcess(qint64 pid) {
    ProcessInfo info;
    const QString dir = QStringLiteral("/proc/%1").arg(pid);
    QFile stat(dir + QStringLiteral("/stat"));
    struct ::stat owner {};
    if (pid <= 0 || !stat.open(QIODevice::ReadOnly) || ::stat(QFile::encodeName(dir).constData(), &owner) != 0)
        return info;
    const QByteArray line = stat.readAll();
    // "pid (comm) state ...": the comm may hold spaces and brackets, so split after the last one.
    const int open = line.indexOf('('), close = line.lastIndexOf(')');
    if (open < 0 || close < open) return info;
    const QList<QByteArray> rest = line.mid(close + 2).split(' ');
    if (rest.size() < 20) return info;
    info.exists = true;
    info.startTime = rest.at(19).toULongLong();  // field 22
    info.uid = owner.st_uid;
    info.names << QString::fromLocal8Bit(line.mid(open + 1, close - open - 1));
    const QString exe = QFileInfo(dir + QStringLiteral("/exe")).symLinkTarget();
    if (!exe.isEmpty()) info.names << QFileInfo(exe).fileName();
    QFile cmd(dir + QStringLiteral("/cmdline"));
    if (cmd.open(QIODevice::ReadOnly)) {  // the first two words name a script run by an interpreter
        const QList<QByteArray> words = cmd.readAll().split('\0');
        for (int i = 0; i < qMin(2, int(words.size())); ++i)
            if (!words.at(i).isEmpty()) info.names << QFileInfo(QString::fromLocal8Bit(words.at(i))).fileName();
    }
    return info;
}

SystemDeps SystemIo::realDeps() {
    SystemDeps d;
    d.programExists = [](const QString &name) { return !QStandardPaths::findExecutable(name).isEmpty(); };
    d.launch = launchDetached;
    d.runCommand = runCommand;
    d.sessionService = [](const QString &name) {
        const QDBusConnection sess = QDBusConnection::sessionBus();
        return sess.isConnected() && sess.interface() && sess.interface()->isServiceRegistered(name);
    };
    d.sessionCall = [](const QString &service, const QString &path, const QString &iface, const QString &method,
                       std::function<void(bool)> done) {
        const QDBusMessage m = QDBusMessage::createMethodCall(service, path, iface, method);
        auto *w = new QDBusPendingCallWatcher(QDBusConnection::sessionBus().asyncCall(m, 10000), qApp);
        QObject::connect(w, &QDBusPendingCallWatcher::finished, qApp, [w, done] {
            w->deleteLater();
            done(!w->isError());
        });
    };
    d.login1Call = [](const QString &method, const QVariantList &args, int timeoutMs,
                      std::function<void(const Login1Reply &)> done) {
        askLogin1(QDBusConnection::systemBus(), method, args, timeoutMs, qApp, std::move(done));
    };
    d.processInfo = readProcess;
    d.killProcess = [](qint64 pid) { return pid > 1 && ::kill(static_cast<pid_t>(pid), SIGKILL) == 0; };
    d.now = [] { return QDateTime::currentMSecsSinceEpoch(); };
    d.ownUid = ::getuid();
    d.ownPid = ::getpid();
    d.sessionId = qEnvironmentVariable("XDG_SESSION_ID");
    d.hasSwaySocket = !qEnvironmentVariableIsEmpty("SWAYSOCK");
    const QString data = QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation);
    d.recentXbelPath = (data.isEmpty() ? QDir::homePath() + QStringLiteral("/.local/share") : data)
                       + QStringLiteral("/recently-used.xbel");
    d.dockSocketPath = runtimeDir() + QStringLiteral("/taos-shell/dock.sock");
    const QString cache = QStandardPaths::writableLocation(QStandardPaths::GenericCacheLocation);
    if (!cache.isEmpty()) d.updateCachePath = cache + QStringLiteral("/taos/bar-update-check.json");
    return d;
}
