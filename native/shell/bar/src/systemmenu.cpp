// SPDX-License-Identifier: AGPL-3.0-or-later
#include "systemmenu.h"

#include <QDBusConnection>
#include <QDBusConnectionInterface>
#include <QDBusMessage>
#include <QDBusReply>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLocalSocket>
#include <QProcess>
#include <QProcessEnvironment>
#include <QStandardPaths>
#include <QUrl>
#include <QXmlStreamReader>
#include <algorithm>
#include <csignal>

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

SystemMenu::SystemMenu(QObject *parent) : SystemMenu(defaultDeps(), parent) {}

SystemMenu::SystemMenu(Deps deps, QObject *parent) : QObject(parent), m_deps(std::move(deps)) {
    m_confirmTimer.setSingleShot(true);
    m_confirmTimer.setInterval(5000);
    connect(&m_confirmTimer, &QTimer::timeout, this, &SystemMenu::cancelConfirm);
}

QString SystemMenu::updateBadge() const {
    return m_updateCount > 0 ? QString::number(m_updateCount) : QString();
}

void SystemMenu::refresh() {
    m_errorText.clear();
    if (m_deps.programExists) {
        m_hasSettings = m_deps.programExists(QStringLiteral("taos-settings"));
        m_hasStore = m_deps.programExists(QStringLiteral("taos-store"));
        m_hasUpdatesBin = m_deps.programExists(QStringLiteral("taos-desktop-update"));
        m_hasWindowTool = m_deps.programExists(QStringLiteral("taos-window"));
        m_hasActivity = m_deps.programExists(QStringLiteral("taos-activity"));
        m_hasSystemctl = m_deps.programExists(QStringLiteral("systemctl"));
        m_hasSwaylock = m_deps.programExists(QStringLiteral("swaylock"));
        m_hasLoginctl = m_deps.programExists(QStringLiteral("loginctl"));
        m_hasSwaymsg = m_deps.programExists(QStringLiteral("swaymsg"));
        m_hasXdgOpen = m_deps.programExists(QStringLiteral("xdg-open"));
        m_canOpenHomePanel = QFileInfo::exists(m_deps.dockSocketPath)
                          || m_deps.programExists(QStringLiteral("taos-dock"));
    }
    m_caps = ServiceCaps{};
    if (m_deps.probeServices) m_deps.probeServices(&m_caps);
    loadRecentItems();
    refreshUpdates();
    emit changed();
}

void SystemMenu::refreshUpdates() {
    if (!m_hasUpdatesBin || !m_deps.runCommand) {
        m_updateCount = 0;
        return;
    }
    m_deps.runCommand(QStringLiteral("taos-desktop-update"), {QStringLiteral("status")},
                      [this](int code, const QByteArray &out) {
        int next = 0;
        if (code == 0) {
            const QJsonObject o = QJsonDocument::fromJson(out).object();
            if (o.value(QStringLiteral("updates_count")).isDouble()) {
                next = qMax(0, o.value(QStringLiteral("updates_count")).toInt());
            } else if (o.value(QStringLiteral("available")).toBool()) {
                next = 1;
            }
        }
        if (next != m_updateCount) {
            m_updateCount = next;
            emit changed();
        }
    });
}

void SystemMenu::loadRecentItems() {
    m_recentItems.clear();
    if (m_deps.recentXbelPath.isEmpty() || !m_hasXdgOpen) return;
    QFile f(m_deps.recentXbelPath);
    if (!f.open(QIODevice::ReadOnly)) return;

    struct Entry {
        QString title;
        QString subtitle;
        QString target;
        QString modified;
    };
    QList<Entry> entries;
    QXmlStreamReader xml(&f);
    while (!xml.atEnd()) {
        if (xml.readNext() == QXmlStreamReader::StartElement && xml.name() == QLatin1String("bookmark")) {
            const QString href = xml.attributes().value(QLatin1String("href")).toString();
            const QString mod = xml.attributes().value(QLatin1String("modified")).toString();
            QString title;
            while (!xml.atEnd()) {
                const auto tok = xml.readNext();
                if (tok == QXmlStreamReader::EndElement && xml.name() == QLatin1String("bookmark")) break;
                if (tok == QXmlStreamReader::StartElement && xml.name() == QLatin1String("title"))
                    title = xml.readElementText().trimmed();
            }
            if (href.isEmpty()) continue;
            const QUrl url(href);
            const QString local = url.isLocalFile() ? url.toLocalFile() : href;
            if (title.isEmpty()) title = QFileInfo(local).fileName();
            if (title.isEmpty()) title = local;
            entries.append({title, QFileInfo(local).dir().dirName(), local, mod});
        }
    }
    std::sort(entries.begin(), entries.end(), [](const Entry &a, const Entry &b) {
        return a.modified > b.modified;
    });
    const int limit = qMin(8, int(entries.size()));
    for (int i = 0; i < limit; ++i) {
        m_recentItems.append(QVariantMap{
            {QStringLiteral("title"), entries[i].title},
            {QStringLiteral("subtitle"), entries[i].subtitle},
            {QStringLiteral("target"), entries[i].target},
        });
    }
}

void SystemMenu::openAbout() {
    if (m_hasSettings && m_deps.launch)
        m_deps.launch(QStringLiteral("taos-settings"), {QStringLiteral("--section"), QStringLiteral("about")});
}

void SystemMenu::openSettings() {
    if (m_hasSettings && m_deps.launch)
        m_deps.launch(QStringLiteral("taos-settings"), {});
}

void SystemMenu::openUpdates() {
    if (m_hasSettings && m_deps.launch)
        m_deps.launch(QStringLiteral("taos-settings"), {QStringLiteral("--section"), QStringLiteral("updates")});
}

void SystemMenu::openStore() {
    if (m_hasStore && m_deps.launch)
        m_deps.launch(QStringLiteral("taos-store"), {});
}

void SystemMenu::openRecent(const QString &target) {
    if (!target.isEmpty() && m_hasXdgOpen && m_deps.launch)
        m_deps.launch(QStringLiteral("xdg-open"), {target});
}

void SystemMenu::clearRecent() {
    if (!m_deps.recentXbelPath.isEmpty()) {
        QFile f(m_deps.recentXbelPath);
        if (f.open(QIODevice::WriteOnly | QIODevice::Truncate)) {
            f.write("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<xbel version=\"1.1\"/>\n");
            f.close();
        }
    }
    m_recentItems.clear();
    emit changed();
}

void SystemMenu::refreshWindows() {
    if (!m_hasWindowTool || !m_deps.runCommand) {
        m_runningWindows.clear();
        emit windowsChanged();
        return;
    }
    m_deps.runCommand(QStringLiteral("taos-window"), {QStringLiteral("list"), QStringLiteral("--json")},
                      [this](int code, const QByteArray &out) {
        QVariantList next;
        if (code == 0) {
            const QJsonArray arr = QJsonDocument::fromJson(out).array();
            for (const QJsonValue &v : arr) {
                const QJsonObject o = v.toObject();
                const QString title = o.value(QStringLiteral("title")).toString();
                const QString appId = o.value(QStringLiteral("app_id")).toString();
                next.append(QVariantMap{
                    {QStringLiteral("id"), o.value(QStringLiteral("id")).toInt()},
                    {QStringLiteral("title"), title.isEmpty() ? appId : title},
                    {QStringLiteral("appId"), appId},
                    {QStringLiteral("pid"), o.value(QStringLiteral("pid")).toInteger()},
                });
            }
        }
        m_runningWindows = next;
        emit windowsChanged();
    });
}

void SystemMenu::forceQuitWindow(int windowId, qint64 pid) {
    if (m_hasWindowTool && windowId > 0 && m_deps.launch) {
        m_deps.launch(QStringLiteral("taos-window"), {QStringLiteral("close"), QString::number(windowId)});
    } else if (pid > 1) {
        ::kill(static_cast<pid_t>(pid), SIGTERM);
    }
    refreshWindows();
}

void SystemMenu::openActivity() {
    if (m_hasActivity && m_deps.launch)
        m_deps.launch(QStringLiteral("taos-activity"), {});
}

void SystemMenu::sleep() {
    if (!canSleep() || !m_deps.powerCall) return;
    if (!m_deps.powerCall(QStringLiteral("Suspend"))) {
        m_errorText = tr("Could not put the computer to sleep.");
        emit changed();
    }
}

void SystemMenu::lockScreen() {
    if (!canLock() || !m_deps.lockCall) return;
    if (!m_deps.lockCall()) {
        m_errorText = tr("Could not lock the screen.");
        emit changed();
    }
}

void SystemMenu::requestConfirm(const QString &action) {
    if (action != QLatin1String("restart") && action != QLatin1String("shutdown")
        && action != QLatin1String("signout"))
        return;
    m_errorText.clear();
    m_armedAction = action;
    m_confirmTimer.start();
    emit changed();
}

void SystemMenu::cancelConfirm() {
    m_confirmTimer.stop();
    if (!m_armedAction.isEmpty()) {
        m_armedAction.clear();
        emit changed();
    }
}

void SystemMenu::confirmAction(const QString &action) {
    if (m_armedAction != action) return;
    m_confirmTimer.stop();
    m_armedAction.clear();
    bool ok = false;
    if (action == QLatin1String("restart") && canRestart() && m_deps.powerCall) {
        ok = m_deps.powerCall(QStringLiteral("Reboot"));
    } else if (action == QLatin1String("shutdown") && canShutdown() && m_deps.powerCall) {
        ok = m_deps.powerCall(QStringLiteral("PowerOff"));
    } else if (action == QLatin1String("signout") && canSignOut() && m_deps.logoutCall) {
        ok = m_deps.logoutCall();
    }
    if (!ok) m_errorText = tr("Could not complete that action.");
    emit changed();
}

bool SystemMenu::openHomePanel(const QString &outputName) {
    Q_UNUSED(outputName)
    if (!m_deps.dockSocketPath.isEmpty() && QFileInfo::exists(m_deps.dockSocketPath)) {
        QLocalSocket s;
        s.connectToServer(m_deps.dockSocketPath);
        if (s.waitForConnected(400)) {
            s.write("activate system:status\n");
            s.flush();
            s.waitForBytesWritten(400);
            s.waitForReadyRead(400);
            s.disconnectFromServer();
            return true;
        }
    }
    if (m_deps.programExists && m_deps.programExists(QStringLiteral("taos-dock")) && m_deps.launch) {
        return m_deps.launch(QStringLiteral("taos-dock"), {QStringLiteral("activate"), QStringLiteral("system:status")});
    }
    return false;
}
