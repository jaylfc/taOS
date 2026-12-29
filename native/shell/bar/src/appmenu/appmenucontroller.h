// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// What the bar draws for the focused window: its app's name. Shows nothing while the desktop is locked or
// the lock state is unknown, and nothing for a private window. The faces (bar, menu overlay, command) only
// read this object.
#include <QObject>
#include <QString>
#include <functional>

#include "appinfo.h"
#include "windowtracker.h"

class AppMenuController : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString appName READ appName NOTIFY changed)
public:
    AppMenuController(WindowTracker *windows, QObject *parent = nullptr);
    QString appName() const { return m_appName; }
    // Asked on every update; the default says locked, so nothing shows until someone answers.
    void setLockProbe(std::function<bool()> locked) { m_locked = std::move(locked); update(); }

public slots:
    void update();

signals:
    void changed();

private:
    QString nameNow() const;
    WindowTracker *m_windows;
    std::function<bool()> m_locked = [] { return true; };
    QString m_appName;
};
