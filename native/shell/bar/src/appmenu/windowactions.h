// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// What the bar may do with the one window it is looking at, and what that window allows. The compositor side is
// PlasmaWindows; the menu (windowmenu) and the controller know only this.
#include <QList>
#include <QObject>
#include <QStringList>
#include <optional>

struct WindowState {
    bool closeable = false, minimisable = false, maximisable = false, movable = false, desktopChangeable = false;
    bool maximised = false;
    QStringList desktops;  // ids of the virtual desktops it is on; empty: on all of them
};

struct ScreenChoice {
    QString name, label;
};

class WindowActions : public QObject {
    Q_OBJECT
public:
    using QObject::QObject;
    // Looks at this window from now on, and at no other. Empty: at none.
    virtual void watch(const QString &uuid) = 0;
    // Nothing for another window than the watched one, a window that is gone, or without the right.
    virtual std::optional<WindowState> state(const QString &uuid) const = 0;
    virtual QList<ScreenChoice> screens() const = 0;
    // Each asks the compositor; false when there is no such window (or screen). Close asks the program.
    virtual bool close(const QString &uuid) = 0;
    virtual bool minimise(const QString &uuid) = 0;
    virtual bool setMaximised(const QString &uuid, bool on) = 0;
    virtual bool moveToDesktop(const QString &uuid, const QString &desktop) = 0;
    virtual bool moveToScreen(const QString &uuid, const QString &screen) = 0;
signals:
    void changed();
};
