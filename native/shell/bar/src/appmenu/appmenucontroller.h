// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// What the bar draws for the focused window: its app's name, the titles of its menus and their rows. Shows
// nothing while the desktop is locked or the lock state is unknown, and nothing for a private window. The faces
// (bar, menu overlay, command) only read this object and press rows through it.
//
// A press is only sent when the window it was drawn for is still the focused one. One menu client per window,
// deleted on a change of window, so a late answer can never show under another app's name.
//
// With WindowActions set, every window has a "Window" menu (windowmenu.h): the app's own if it brings one, else
// one added by the bar (appmenutitles.cpp).
#include <QDBusConnection>
#include <QObject>
#include <QStringList>
#include <QVariant>
#include <functional>
#include <memory>
#include <vector>

#include "appinfo.h"
#include "menuregistrar.h"
#include "windowtracker.h"

class DBusMenuClient;
class WindowActions;

class AppMenuController : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString appName READ appName NOTIFY changed)
    Q_PROPERTY(QStringList titles READ titles NOTIFY changed)
    Q_PROPERTY(bool hasAppMenu READ hasAppMenu NOTIFY changed)
    Q_PROPERTY(int serial READ serial NOTIFY changed)
    Q_PROPERTY(QString output READ output NOTIFY changed)
    Q_PROPERTY(int revision READ revision NOTIFY rowsChanged)
public:
    AppMenuController(WindowTracker *windows, MenuRegistrar *registrar, const QDBusConnection &bus,
                      QObject *parent = nullptr);
    ~AppMenuController() override;

    QString appName() const { return m_appName; }
    QStringList titles() const { return m_titles; }
    // The app's name opens a menu of its own (Hide, Quit, ...).
    bool hasAppMenu() const { return !m_uuid.isEmpty(); }
    // Changes with the window the menus belong to; a face hands it back with a press.
    int serial() const { return m_serial; }
    int revision() const { return m_revision; }
    // Who may act on the focused window; without it there are no window rows.
    void setWindowActions(WindowActions *actions);
    // Asked on every update; the default says locked, so nothing shows until someone answers.
    void setLockProbe(std::function<bool()> locked) { m_locked = std::move(locked); update(); }

    // menu -1: the menu under the app's name. Else an index into titles().
    // {id, text, enabled, reason, check, checked, separator, icon, shortcut, rows}
    Q_INVOKABLE QVariantList rows(int menu) const;
    // Tells the app a menu is about to be seen (lazy menus fill now).
    Q_INVOKABLE void aboutToShow(int menu);
    Q_INVOKABLE bool press(int serial, const QString &id);
    // A row picked in an open menu: pressed once the overlay has let go of the keyboard.
    Q_INVOKABLE void choose(int serial, const QString &id);
    // The screen the window is on.
    QString output() const { return m_output; }
    // The session key and the command: go to the first menu.
    void requestFocusMenu() { if (!m_uuid.isEmpty()) emit focusMenuRequested(); }
    // While a menu is open the overlay holds the keyboard: "no window focused" is not a change.
    Q_INVOKABLE void setOpen(bool open);
    // Gives the keyboard back to the window the menus belong to.
    Q_INVOKABLE void giveBackFocus();

public slots:
    void update();

signals:
    void changed();
    void rowsChanged();
    // The window changed while a menu was open: the face closes it.
    void targetLost();
    // A taOS app window asked for its first menu (F10, tapped Alt).
    void focusMenuRequested();

private:
    void clearTarget();
    // appmenutitles.cpp: the titles and rows of the bar, the Window menu among them.
    void rebuild();
    QVariantList ownWindowRows() const;
    bool pressWindowRow(const QString &id);
    bool targetStillFocused() const;
    QVariantList appRows() const;
    bool pressAppRow(const QString &id);
    QStringList windowsOfTarget() const;
    // Menus of this process that no window could be named for: under the app's name, never as its titles.
    void followOthers();
    QVariantList otherRows() const;

    WindowTracker *m_windows;
    MenuRegistrar *m_registrar;
    QDBusConnection m_bus;
    std::function<bool()> m_locked = [] { return true; };
    std::unique_ptr<DBusMenuClient> m_client;
    std::vector<std::unique_ptr<DBusMenuClient>> m_others;
    QStringList m_otherKeys;
    bool m_choosing = false;
    QString m_output;
    QString m_appName, m_uuid, m_service, m_path;
    AppInfo m_info;
    qint64 m_pid = 0;
    QString m_location;
    QStringList m_titles;
    QList<int> m_titleIds;
    WindowActions *m_actions = nullptr;
    int m_windowAt = -1;   // where the Window menu stands in m_titles
    bool m_taos = false;   // a taOS app: its Window rows are the bar's, not beside them
    QStringList m_desktopsSeen;
    int m_serial = 0, m_revision = 0;
    bool m_open = false;
};
