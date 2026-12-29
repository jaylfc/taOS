// SPDX-License-Identifier: AGPL-3.0-or-later
#include "systemmenu.h"

#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLocalSocket>
#include <csignal>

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
