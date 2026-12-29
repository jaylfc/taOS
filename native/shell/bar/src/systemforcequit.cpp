// SPDX-License-Identifier: AGPL-3.0-or-later
// Force quit. The first press asks the window to close. A window still there a few seconds later is offered
// "Force quit", which ends its process, after checking that it is still the same process, this person's, and not
// a piece of the desktop.
#include "systemmenu.h"

#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSet>
#include <QTimer>

namespace {
// Never ended from here: the compositor, the session and the shell's own pieces.
bool isShellPiece(const QStringList &names) {
    static const QSet<QString> pieces{
        "systemd", "dbus-daemon", "dbus-broker", "kwin_wayland", "kwin_wayland_wrapper", "kwin_x11", "Xwayland",
        "sway", "plasmashell", "taos-shell-session", "taos-kwin-session", "taos-kwin-session-inner",
        "taos-kwin-bridge", "taos-bar", "taos-dock", "taos-frame", "taos-overview", "taos-overview-desktop",
        "taos-desktop-icons", "taos-launcher", "taos-notifyd", "taos-toasts", "taos-pilld", "taos-search",
        "taos-power", "taos-power-menu", "taos-polkit-agent", "taos-session", "taos-greeter", "taos-saver-host",
        "taos-piece-host", "taos-plugins"};
    for (const QString &n : names)
        for (const QString &p : pieces)
            if (n == p || (n.size() == 15 && p.startsWith(n))) return true;  // comm is cut at 15 characters
    return false;
}

QVariantMap windowById(const QVariantList &list, int id) {
    for (const QVariant &v : list)
        if (v.toMap().value(QStringLiteral("id")).toInt() == id) return v.toMap();
    return {};
}
}

void SystemMenu::listWindows(std::function<void(bool, const QVariantList &)> then) {
    if (!m_hasWindowTool || !m_deps.runCommand) {
        then(false, {});
        return;
    }
    m_deps.runCommand(QStringLiteral("taos-window"), {QStringLiteral("list"), QStringLiteral("--json")},
                      [then](int code, const QByteArray &out) {
        const QJsonDocument doc = QJsonDocument::fromJson(out);
        QVariantList next;
        for (const QJsonValue &v : doc.array()) {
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
        then(code == 0 && doc.isArray(), next);
    });
}

void SystemMenu::showWindows(bool known, const QVariantList &windows) {
    m_windowsKnown = known;
    if (known) {
        for (auto it = m_closing.begin(); it != m_closing.end();) {
            if (windowById(windows, it.key()).isEmpty())
                it = m_closing.erase(it);
            else
                ++it;
        }
    }
    m_runningWindows = windows;
    publishWindows();
}

void SystemMenu::publishWindows() {
    for (QVariant &v : m_runningWindows) {
        QVariantMap w = v.toMap();
        w.insert(QStringLiteral("stuck"), m_closing.value(w.value(QStringLiteral("id")).toInt()).stuck);
        v = w;
    }
    emit windowsChanged();
}

void SystemMenu::refreshWindows() {
    listWindows([this](bool known, const QVariantList &windows) { showWindows(known, windows); });
}

void SystemMenu::quitWindow(int windowId) {
    const QVariantMap w = windowById(m_runningWindows, windowId);
    if (w.isEmpty() || !m_hasWindowTool || !m_deps.runCommand) return;
    const QString title = w.value(QStringLiteral("title")).toString();
    clearError();
    if (m_closing.contains(windowId)) {
        if (m_closing.value(windowId).stuck) forceQuit(windowId, title);
        return;  // still being asked to close
    }
    Closing c;
    const int press = c.press = ++m_presses;
    c.pid = w.value(QStringLiteral("pid")).toLongLong();
    if (c.pid > 1 && m_deps.processInfo) c.startTime = m_deps.processInfo(c.pid).startTime;
    m_closing.insert(windowId, c);
    m_deps.runCommand(QStringLiteral("taos-window"), {QStringLiteral("close"), QString::number(windowId)},
                      [this, windowId, title, press](int code, const QByteArray &) {
        if (code != 0) {
            fail(tr("Could not ask %1 to close.").arg(title));
            markStuck(windowId, press);
            return;
        }
        QTimer::singleShot(m_deps.relistMs, this, [this] { refreshWindows(); });
        QTimer::singleShot(m_deps.hungAfterMs, this, [this, windowId, press] { markStuck(windowId, press); });
    });
}

void SystemMenu::markStuck(int windowId, int press) {
    listWindows([this, windowId, press](bool known, const QVariantList &windows) {
        const auto it = m_closing.find(windowId);
        if (it != m_closing.end() && it->press == press && (!known || !windowById(windows, windowId).isEmpty())) it->stuck = true;
        showWindows(known, known ? windows : m_runningWindows);
    });
}

void SystemMenu::forceQuit(int windowId, const QString &title) {
    listWindows([this, windowId, title](bool known, const QVariantList &windows) {
        const Closing c = m_closing.value(windowId);
        const QVariantMap w = windowById(windows, windowId);
        if (known && w.isEmpty()) {  // it closed after all
            showWindows(known, windows);
            return;
        }
        const ProcessInfo p = m_deps.processInfo && c.pid > 1 ? m_deps.processInfo(c.pid) : ProcessInfo{};
        const bool same = known && w.value(QStringLiteral("pid")).toLongLong() == c.pid && p.exists
                          && c.startTime != 0 && p.startTime == c.startTime;
        if (!same || c.pid <= 1 || c.pid == m_deps.ownPid || p.uid != m_deps.ownUid || isShellPiece(p.names)) {
            fail(tr("%1 cannot be force quit from here.").arg(title));
            return;
        }
        if (!m_deps.killProcess || !m_deps.killProcess(c.pid)) {
            fail(tr("Could not force quit %1.").arg(title));
            return;
        }
        QTimer::singleShot(m_deps.relistMs, this, [this] { refreshWindows(); });
    });
}
