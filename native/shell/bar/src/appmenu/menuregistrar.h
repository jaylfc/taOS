// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// com.canonical.AppMenu.Registrar, the name Qt programs look for before they hand out their menu bar, and the
// one the taOS app window registers with. The bar owns the name only while it shows menus. What was registered
// is remembered in the runtime directory, so a restarted bar still has it.
#include <QDBusConnection>
#include <QDBusContext>
#include <QDBusObjectPath>
#include <QElapsedTimer>
#include <QObject>
#include <QTimer>

#include "menupairing.h"
#include "windowtracker.h"

class QDBusServiceWatcher;

class MenuRegistrar : public QObject, protected QDBusContext {
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "com.canonical.AppMenu.Registrar")
public:
    MenuRegistrar(const QDBusConnection &bus, const QString &stateFile, QObject *parent = nullptr);
    ~MenuRegistrar() override;
    void start();
    // taOS apps ask for org.taos.AppMenu.Registrar, a name of our own. Freed, their menus are forgotten: the
    // windows show them again.
    void setActive(bool active);
    // com.canonical.AppMenu.Registrar, the name other programs ask for. Only while this is on: Qt 6.10 and newer
    // drop their in-window menu as soon as the name has an owner, and on Wayland never tell that owner about it.
    void setForeign(bool foreign);
    bool active() const { return m_active; }
    // The windows of the session, so menus can be matched to them.
    void setWindows(const QList<TrackedWindow> &windows);
    // The menu of one window; empty service when there is none or it is not certain.
    MenuRegistration menuFor(const QString &uuid) const;
    const QList<MenuRegistration> &registrations() const { return m_regs; }
    // Menus of this process that other programs handed over and no window could be named for.
    QList<MenuRegistration> unmatched(qint64 pid) const;

public slots:
    Q_SCRIPTABLE void RegisterWindow(uint windowId, const QDBusObjectPath &menuObjectPath);
    Q_SCRIPTABLE void UnregisterWindow(uint windowId);
    // A taOS app takes back exactly the menu at this path (one window of several closes).
    Q_SCRIPTABLE void UnregisterMenu(const QDBusObjectPath &menuObjectPath);
    // A taOS app's own F10 / Alt: go to the first menu. Only the focused window's process is heard.
    Q_SCRIPTABLE void FocusMenu();

signals:
    void changed();
    void focusMenuRequested(qint64 pid);

private:
    qint64 pidOf(const QString &service) const;
    void forget(const QString &service);
    // Tells each taOS app whether the bar draws its menu: only then does the window hide its own.
    void tell();
    void match();
    void save() const;
    void load();

    QDBusConnection m_bus;
    QString m_stateFile;
    QList<MenuRegistration> m_regs;
    QList<WindowSeen> m_seen;
    QHash<QString, bool> m_told;  // service + path -> drawn
    QDBusServiceWatcher *m_watch = nullptr;
    QElapsedTimer m_clock;
    QTimer m_settle;
    bool m_active = false;
    bool m_foreign = false;
    void ownForeign();
};
