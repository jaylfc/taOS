// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once

#include <QHash>
#include <QObject>
#include <QString>
#include <QVariantList>

#include "systemdeps.h"

// Backend for the taOS top-left system menu and the clock's home-panel action.
// No sample data and no dead rows: every row is gated on its real service or
// binary, and destructive power/session actions require an explicit second step.
// An action that worked emits done(); one that did not sets errorText.
class SystemMenu : public QObject {
    Q_OBJECT
    Q_PROPERTY(bool hasAbout READ hasAbout NOTIFY changed)
    Q_PROPERTY(bool hasSettings READ hasSettings NOTIFY changed)
    Q_PROPERTY(bool hasUpdates READ hasUpdates NOTIFY changed)
    Q_PROPERTY(bool updateAvailable READ updateAvailable NOTIFY changed)
    Q_PROPERTY(bool hasStore READ hasStore NOTIFY changed)
    Q_PROPERTY(QVariantList recentItems READ recentItems NOTIFY changed)
    Q_PROPERTY(bool hasRecent READ hasRecent NOTIFY changed)
    Q_PROPERTY(bool hasForceQuit READ hasForceQuit NOTIFY changed)
    Q_PROPERTY(bool hasWindowTool READ hasWindowTool NOTIFY changed)
    Q_PROPERTY(QVariantList runningWindows READ runningWindows NOTIFY windowsChanged)
    Q_PROPERTY(bool windowsKnown READ windowsKnown NOTIFY windowsChanged)
    Q_PROPERTY(bool canSleep READ canSleep NOTIFY changed)
    Q_PROPERTY(bool canRestart READ canRestart NOTIFY changed)
    Q_PROPERTY(bool canShutdown READ canShutdown NOTIFY changed)
    Q_PROPERTY(bool canLock READ canLock NOTIFY changed)
    Q_PROPERTY(bool canSignOut READ canSignOut NOTIFY changed)
    Q_PROPERTY(bool canOpenHomePanel READ canOpenHomePanel NOTIFY changed)
    Q_PROPERTY(QString armedAction READ armedAction NOTIFY changed)
    Q_PROPERTY(QString errorText READ errorText NOTIFY changed)

public:
    using Deps = SystemDeps;

    explicit SystemMenu(QObject *parent = nullptr);
    explicit SystemMenu(Deps deps, QObject *parent = nullptr);

    bool hasAbout() const { return m_hasSettings; }
    bool hasSettings() const { return m_hasSettings; }
    bool hasUpdates() const { return m_hasSettings; }
    bool updateAvailable() const { return m_updateAvailable; }
    bool hasStore() const { return m_hasStore; }
    QVariantList recentItems() const { return m_recentItems; }
    bool hasRecent() const { return !m_recentItems.isEmpty(); }
    bool hasForceQuit() const { return m_hasWindowTool || m_hasActivity; }
    bool hasWindowTool() const { return m_hasWindowTool; }
    QVariantList runningWindows() const { return m_runningWindows; }
    bool windowsKnown() const { return m_windowsKnown; }
    bool canSleep() const { return allowed(m_suspend); }
    bool canRestart() const { return allowed(m_reboot); }
    bool canShutdown() const { return allowed(m_powerOff); }
    bool canLock() const { return m_screenSaver || m_hasSwaylock || m_hasLoginctl; }
    bool canSignOut() const { return m_hasKWinSession || m_kdeShutdown || m_hasLoginctl || m_hasSwaymsg; }
    bool canOpenHomePanel() const { return m_canOpenHomePanel; }
    QString armedAction() const { return m_armedAction; }
    QString errorText() const { return m_errorText; }

    Q_INVOKABLE void refresh();
    Q_INVOKABLE void refreshWindows();
    Q_INVOKABLE void openAbout();
    Q_INVOKABLE void openSettings();
    Q_INVOKABLE void openUpdates();
    Q_INVOKABLE void openStore();
    Q_INVOKABLE void openRecent(const QString &target);
    Q_INVOKABLE void clearRecent();
    // First press: asks the window to close. On a window that stayed open: ends its process.
    Q_INVOKABLE void quitWindow(int windowId);
    Q_INVOKABLE void openActivity();
    Q_INVOKABLE void sleep();
    Q_INVOKABLE void lockScreen();
    Q_INVOKABLE void requestConfirm(const QString &action);
    Q_INVOKABLE void confirmAction(const QString &action);
    Q_INVOKABLE void cancelConfirm();
    Q_INVOKABLE void clearError();
    Q_INVOKABLE bool openHomePanel(const QString &outputName = QString());

signals:
    void changed();
    void windowsChanged();
    void done();  // the menu may close

private:
    // What login1 said: not asked yet, yes, no, or not there (then systemctl is the way).
    enum class Can { Unknown, Yes, No, NoLogin1 };
    struct Closing {
        qint64 pid = 0;
        quint64 startTime = 0;
        bool stuck = false;
        int press = 0;  // which Quit this is: an older timer says nothing about a newer one
    };

    bool allowed(Can c) const { return c == Can::Yes || (c == Can::NoLogin1 && m_hasSystemctl); }
    bool has(const char *program) const;
    void fail(const QString &text);
    void open(bool there, const QString &program, const QStringList &args, const QString &error);
    void askCan(const QString &method, Can SystemMenu::*field);
    void power(const QString &method, const QString &verb, const QString &what);
    void signOut();
    void endSession(int step);
    void lockFallback(int step);
    void loadRecentItems();
    void refreshUpdates();
    void listWindows(std::function<void(bool, const QVariantList &)> then);
    void showWindows(bool known, const QVariantList &windows);
    void publishWindows();
    void markStuck(int windowId, int press);
    void forceQuit(int windowId, const QString &title);

    Deps m_deps;
    Can m_suspend = Can::Unknown;
    Can m_reboot = Can::Unknown;
    Can m_powerOff = Can::Unknown;
    bool m_hasSettings = false;
    bool m_hasStore = false;
    bool m_hasWindowTool = false;
    bool m_hasActivity = false;
    bool m_hasSystemctl = false;
    bool m_hasSwaylock = false;
    bool m_hasLoginctl = false;
    bool m_hasSwaymsg = false;
    bool m_hasKWinSession = false;
    bool m_hasXdgOpen = false;
    bool m_screenSaver = false;
    bool m_kdeShutdown = false;
    bool m_canOpenHomePanel = false;
    bool m_busy = false;  // one power or session action at a time

    QString m_updater;
    bool m_updateCacheRead = false;
    bool m_checking = false;
    qint64 m_checkedAt = 0;
    qint64 m_offerBuild = 0;
    qint64 m_installedBuild = 0;
    bool m_updateAvailable = false;

    QVariantList m_recentItems;
    QVariantList m_runningWindows;  // as listed; publishWindows adds the closing state
    bool m_windowsKnown = true;
    QHash<int, Closing> m_closing;
    int m_presses = 0;
    QString m_armedAction;
    QString m_errorText;
};
