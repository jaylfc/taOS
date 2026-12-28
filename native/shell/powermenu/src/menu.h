// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QDBusConnection>
#include <QObject>
#include <QString>
#include <QTimer>

#include "lockwatch.h"

namespace taos::powermenu {

// The rules of the power menu, without a window. One object is one showing: it asks the lock, says when the window
// may come up, runs at most one command, and ends once.
class Menu : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString armed READ armed NOTIFY changed)   // the action waiting for its second tap
    Q_PROPERTY(QString running READ running NOTIFY changed)
    Q_PROPERTY(QString failed READ failed NOTIFY changed)
public:
    struct Options {
        int askMs = 3000;       // how long the lock may take to answer
        int confirmMs = 5000;   // how long the second tap counts
        QString command = QStringLiteral("systemctl");
    };
    enum Exit { Done = 0, Locked = 3 };

    Menu(const QDBusConnection &bus, const Options &o, QObject *parent = nullptr);

    void show();
    void surfaceUp();   // the window is on the screen
    bool isOpen() const { return m_state == State::Open; }
    Q_INVOKABLE void close();
    Q_INVOKABLE void tap(const QString &action);   // "reboot" or "poweroff"

    QString armed() const { return m_armed; }
    QString running() const { return m_running; }
    QString failed() const { return m_failed; }

signals:
    void changed();
    void showWindow();
    void hideWindow();
    void ended(int exitCode);

private:
    enum class State { Idle, Asking, Opening, Open, Ended };
    void end(int exitCode);
    void run(const QString &action);
    void commandEnded(bool ok);

    QDBusConnection m_bus;
    Options m_o;
    Taos::Pairing::LockWatch m_lock;
    QTimer m_confirm;
    State m_state = State::Idle;
    QString m_armed, m_running, m_failed;
};

}  // namespace taos::powermenu
