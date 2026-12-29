// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The focused app's menus of this bar: the window list, the menu registrar and the controller, and their ties
// to the lock screen, the menu windows and the bars. The phone session makes none of it.
#include <QObject>
#include <memory>

class AppMenuController;
class BarManager;
class MenuHost;
class MenuRegistrar;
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
    AppMenuController *appMenu() const { return m_menu.get(); }

private:
    void apply();
    MenuHost *m_host;
    BarManager *m_bars = nullptr;
    std::unique_ptr<WindowTracker> m_windows;
    std::unique_ptr<MenuRegistrar> m_registrar;
    std::unique_ptr<AppMenuController> m_menu;
};
