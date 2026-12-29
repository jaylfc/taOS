// SPDX-License-Identifier: AGPL-3.0-or-later
#include "barshell.h"

#include <QDBusConnection>
#include <QtQml>

#include "appmenu/appmenucontroller.h"
#include "barmanager.h"
#include "lockwatch.h"
#include "menuhost.h"

BarShell::BarShell(Taos::Pairing::LockWatch *lock, MenuHost *host, QObject *parent) : QObject(parent), m_host(host) {
    const QDBusConnection bus = QDBusConnection::sessionBus();
    const QString runtime = qEnvironmentVariable("XDG_RUNTIME_DIR");
    m_windows = std::make_unique<WindowTracker>(bus);
    m_registrar = std::make_unique<MenuRegistrar>(
        bus, runtime.isEmpty() ? QString() : runtime + QStringLiteral("/taos-bar-menus.json"));
    m_menu = std::make_unique<AppMenuController>(m_windows.get(), m_registrar.get(), bus);
    m_menu->setLockProbe([lock] { return lock->locked(); });
    connect(lock, &Taos::Pairing::LockWatch::lockedChanged, m_menu.get(), &AppMenuController::update);
    connect(host, &MenuHost::openChanged, this, [this] {
        m_menu->setOpen(m_host->isOpen() && m_host->menuKind() == QLatin1String("app"));
    });
    m_registrar->start();
    m_windows->start();
}

BarShell::~BarShell() = default;

void BarShell::registerQml() { qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "AppMenu", m_menu.get()); }

void BarShell::attach(BarManager *bars) {
    m_bars = bars;
    connect(bars, &BarManager::surfacesChanged, this, &BarShell::apply);
    // The window under an open menu changed or went: close it, never draw another app's rows under it.
    connect(m_menu.get(), &AppMenuController::targetLost, bars, [bars] {
        if (bars->openKind() == QLatin1String("app")) bars->closeMenu();
    });
    apply();
}

void BarShell::apply() { m_registrar->setActive(m_bars->showsAppMenus()); }
