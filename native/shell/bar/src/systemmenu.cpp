// SPDX-License-Identifier: AGPL-3.0-or-later
#include "systemmenu.h"

#include <QFileInfo>
#include <QLocalSocket>

SystemMenu::SystemMenu(QObject *parent) : SystemMenu(SystemIo::realDeps(), parent) {}

SystemMenu::SystemMenu(Deps deps, QObject *parent) : QObject(parent), m_deps(std::move(deps)) {}

bool SystemMenu::has(const char *program) const {
    return m_deps.programExists && m_deps.programExists(QString::fromLatin1(program));
}

void SystemMenu::fail(const QString &text) {
    m_busy = false;
    m_errorText = text;
    emit changed();
}

void SystemMenu::clearError() {
    if (m_errorText.isEmpty()) return;
    m_errorText.clear();
    emit changed();
}

void SystemMenu::refresh() {
    m_errorText.clear();
    m_closing.clear();  // a menu opened again starts with Quit, never straight with Force quit
    m_hasSettings = has("taos-settings");
    m_hasStore = has("taos-store");
    m_hasWindowTool = has("taos-window");
    m_hasActivity = has("taos-activity");
    m_hasSystemctl = has("systemctl");
    m_hasSwaylock = has("swaylock");
    m_hasLoginctl = has("loginctl");
    m_hasSwaymsg = has("swaymsg");
    m_hasKWinSession = has("taos-kwin-session");
    m_hasXdgOpen = has("xdg-open");
    // The updater is installed outside PATH (native/update); Settings runs it from there.
    m_updater.clear();
    for (const char *p : {"taos-desktop-update", "/usr/lib/taos/update/taos-desktop-update"})
        if (m_updater.isEmpty() && has(p)) m_updater = QString::fromLatin1(p);
    m_canOpenHomePanel = QFileInfo::exists(m_deps.dockSocketPath) || has("taos-dock");
    m_screenSaver = m_deps.sessionService && m_deps.sessionService(QStringLiteral("org.freedesktop.ScreenSaver"));
    m_kdeShutdown = m_deps.sessionService && m_deps.sessionService(QStringLiteral("org.kde.Shutdown"));
    askCan(QStringLiteral("CanSuspend"), &SystemMenu::m_suspend);
    askCan(QStringLiteral("CanReboot"), &SystemMenu::m_reboot);
    askCan(QStringLiteral("CanPowerOff"), &SystemMenu::m_powerOff);
    loadRecentItems();
    refreshUpdates();
    emit changed();
}

void SystemMenu::open(bool there, const QString &program, const QStringList &args, const QString &error) {
    if (!there) return;
    if (m_deps.launch && m_deps.launch(program, args))
        emit done();
    else
        fail(error);
}

void SystemMenu::openAbout() {
    open(m_hasSettings, QStringLiteral("taos-settings"), {QStringLiteral("--section"), QStringLiteral("about")},
         tr("Settings could not be opened."));
}

void SystemMenu::openSettings() {
    open(m_hasSettings, QStringLiteral("taos-settings"), {}, tr("Settings could not be opened."));
}

void SystemMenu::openUpdates() {
    open(m_hasSettings, QStringLiteral("taos-settings"), {QStringLiteral("--section"), QStringLiteral("updates")},
         tr("Settings could not be opened."));
}

void SystemMenu::openStore() {
    open(m_hasStore, QStringLiteral("taos-store"), {}, tr("The Store could not be opened."));
}

void SystemMenu::openActivity() {
    open(m_hasActivity, QStringLiteral("taos-activity"), {}, tr("Activity could not be opened."));
}

void SystemMenu::openRecent(const QString &target) {
    open(m_hasXdgOpen && !target.isEmpty(), QStringLiteral("xdg-open"), {target}, tr("That item could not be opened."));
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
    if (has("taos-dock") && m_deps.launch) {
        return m_deps.launch(QStringLiteral("taos-dock"), {QStringLiteral("activate"), QStringLiteral("system:status")});
    }
    return false;
}
