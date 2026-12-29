// SPDX-License-Identifier: AGPL-3.0-or-later
#include "systemmenu.h"

#include <QDBusConnection>
#include <QDBusConnectionInterface>
#include <QDBusMessage>
#include <QDBusReply>
#include <QDir>
#include <QProcess>
#include <QProcessEnvironment>
#include <QStandardPaths>

namespace {

bool launchDetached(const QString &prog, const QStringList &args) {
    QProcess p;
    p.setProgram(prog);
    p.setArguments(args);
    QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
    env.remove(QStringLiteral("QT_WAYLAND_SHELL_INTEGRATION"));
    p.setProcessEnvironment(env);
    qint64 pid = 0;
    return p.startDetached(&pid);
}

bool queryLogin1Can(const QString &method) {
    QDBusConnection sys = QDBusConnection::systemBus();
    if (!sys.isConnected()) return false;
    QDBusMessage m = QDBusMessage::createMethodCall(
        QStringLiteral("org.freedesktop.login1"),
        QStringLiteral("/org/freedesktop/login1"),
        QStringLiteral("org.freedesktop.login1.Manager"),
        method);
    QDBusReply<QString> r = sys.call(m, QDBus::Block, 400);
    return r.isValid() && (r.value() == QLatin1String("yes") || r.value() == QLatin1String("challenge"));
}

bool callLogin1(const QString &method) {
    QDBusConnection sys = QDBusConnection::systemBus();
    if (sys.isConnected()) {
        QDBusMessage m = QDBusMessage::createMethodCall(
            QStringLiteral("org.freedesktop.login1"),
            QStringLiteral("/org/freedesktop/login1"),
            QStringLiteral("org.freedesktop.login1.Manager"),
            method);
        m << true;
        QDBusReply<void> r = sys.call(m, QDBus::Block, 2000);
        if (r.isValid()) return true;
    }
    const QString verb = method == QLatin1String("Suspend") ? QStringLiteral("suspend")
                       : method == QLatin1String("Reboot") ? QStringLiteral("reboot")
                       : QStringLiteral("poweroff");
    return launchDetached(QStringLiteral("systemctl"), {verb});
}

bool callLock() {
    QDBusConnection sess = QDBusConnection::sessionBus();
    if (sess.isConnected() && sess.interface()
        && sess.interface()->isServiceRegistered(QStringLiteral("org.freedesktop.ScreenSaver"))) {
        QDBusMessage m = QDBusMessage::createMethodCall(
            QStringLiteral("org.freedesktop.ScreenSaver"),
            QStringLiteral("/org/freedesktop/ScreenSaver"),
            QStringLiteral("org.freedesktop.ScreenSaver"),
            QStringLiteral("Lock"));
        sess.asyncCall(m);
        return true;
    }
    if (!QStandardPaths::findExecutable(QStringLiteral("swaylock")).isEmpty())
        return launchDetached(QStringLiteral("swaylock"), {QStringLiteral("-f")});
    if (!QStandardPaths::findExecutable(QStringLiteral("loginctl")).isEmpty())
        return launchDetached(QStringLiteral("loginctl"), {QStringLiteral("lock-session")});
    return false;
}

bool callLogout() {
    if (!QStandardPaths::findExecutable(QStringLiteral("taos-session")).isEmpty()) {
        QProcess::execute(QStringLiteral("taos-session"), {QStringLiteral("logout")});
    }
    QDBusConnection sess = QDBusConnection::sessionBus();
    if (sess.isConnected() && sess.interface()
        && sess.interface()->isServiceRegistered(QStringLiteral("org.kde.Shutdown"))) {
        QDBusMessage m = QDBusMessage::createMethodCall(
            QStringLiteral("org.kde.Shutdown"),
            QStringLiteral("/Shutdown"),
            QStringLiteral("org.kde.Shutdown"),
            QStringLiteral("logout"));
        sess.asyncCall(m);
        return true;
    }
    const QString sid = qEnvironmentVariable("XDG_SESSION_ID");
    if (!sid.isEmpty() && !QStandardPaths::findExecutable(QStringLiteral("loginctl")).isEmpty())
        return launchDetached(QStringLiteral("loginctl"), {QStringLiteral("terminate-session"), sid});
    if (!qEnvironmentVariableIsEmpty("SWAYSOCK") && !QStandardPaths::findExecutable(QStringLiteral("swaymsg")).isEmpty())
        return launchDetached(QStringLiteral("swaymsg"), {QStringLiteral("exit")});
    return false;
}

QString defaultRecentPath() {
    const QString data = QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation);
    return (data.isEmpty() ? QDir::homePath() + QStringLiteral("/.local/share") : data)
         + QStringLiteral("/recently-used.xbel");
}

QString defaultDockSocketPath() {
    const QString rt = qEnvironmentVariable("XDG_RUNTIME_DIR");
    return (rt.isEmpty() ? QStringLiteral("/tmp") : rt) + QStringLiteral("/taos-shell/dock.sock");
}

} // namespace

SystemMenu::Deps SystemMenu::defaultDeps() {
    Deps d;
    d.programExists = [](const QString &name) { return !QStandardPaths::findExecutable(name).isEmpty(); };
    d.launch = launchDetached;
    d.runCommand = [](const QString &prog, const QStringList &args, std::function<void(int, const QByteArray &)> done) {
        auto *p = new QProcess;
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
        p->start(prog, args);
    };
    d.probeServices = [](ServiceCaps *caps) {
        QDBusConnection sess = QDBusConnection::sessionBus();
        if (sess.isConnected() && sess.interface()) {
            caps->screenSaver = sess.interface()->isServiceRegistered(QStringLiteral("org.freedesktop.ScreenSaver"));
            caps->kwinShutdown = sess.interface()->isServiceRegistered(QStringLiteral("org.kde.Shutdown"));
        }
        caps->login1Suspend = queryLogin1Can(QStringLiteral("CanSuspend"));
        caps->login1Reboot = queryLogin1Can(QStringLiteral("CanReboot"));
        caps->login1PowerOff = queryLogin1Can(QStringLiteral("CanPowerOff"));
    };
    d.powerCall = callLogin1;
    d.lockCall = callLock;
    d.logoutCall = callLogout;
    d.recentXbelPath = defaultRecentPath();
    d.dockSocketPath = defaultDockSocketPath();
    return d;
}
