// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The focused app's menus of this bar: the window list, the menu registrar and the controller, and their ties
// to the lock screen, the menu windows and the bars. The phone session makes none of it.
#include <QObject>
#include <memory>

class AppMenuController;
class BarPrefs;
class StatusIcons;
class BarManager;
class MenuHost;
class MenuRegistrar;
class PlasmaWindows;
class WindowTracker;
namespace Taos::Pairing { class LockWatch; }

class BarShell : public QObject {
    Q_OBJECT
public:
    BarShell(Taos::Pairing::LockWatch *lock, MenuHost *host, QObject *parent = nullptr);
    ~BarShell() override;
    // Before the bars load: the QML singletons. After: what follows the bars.
    void registerQml();
    void attach(BarManager *bars);
    // `menu list|press <serial> <id>|focus`, `status list|menu <id>|press <id> <row>|activate <id>|secondary <id>`,
    // `prefs [set global-menu|foreign-menus|status-icons on|off | set status-order a,b]`. One line: "ok ..." or "error: ...".
    QString command(const QStringList &words);

private:
    void apply();
    void remember();
    MenuHost *m_host;
    BarManager *m_bars = nullptr;
    std::unique_ptr<WindowTracker> m_windows;
    std::unique_ptr<MenuRegistrar> m_registrar;
    std::unique_ptr<PlasmaWindows> m_actions;  // before m_menu: it outlives it
    std::unique_ptr<AppMenuController> m_menu;
    std::unique_ptr<StatusIcons> m_status;
    std::unique_ptr<BarPrefs> m_prefs;
    Taos::Pairing::LockWatch *m_lock;
};
