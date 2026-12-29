// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The lock screen's answer for tests: unlocked until the test says otherwise.
#include <QObject>

class FakeScreenSaver : public QObject {
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "org.freedesktop.ScreenSaver")
public:
    bool active = false;
    void set(bool on, class QDBusConnection &) { active = on; emit ActiveChanged(on); }
public slots:
    bool GetActive() { return active; }
signals:
    void ActiveChanged(bool);
};
