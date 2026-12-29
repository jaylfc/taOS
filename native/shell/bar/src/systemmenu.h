// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once

#include <QObject>
#include <QString>
#include <QStringList>
#include <QTimer>
#include <QVariantList>
#include <functional>

// Backend for the taOS top-left system menu and the clock's home-panel action.
// No sample data and no dead rows: every row is gated on its real service or
// binary, and destructive power/session actions require an explicit second step.
class SystemMenu : public QObject {
    Q_OBJECT
    Q_PROPERTY(bool hasAbout READ hasAbout NOTIFY changed)
    Q_PROPERTY(bool hasSettings READ hasSettings NOTIFY changed)
    Q_PROPERTY(bool hasUpdates READ hasUpdates NOTIFY changed)
    Q_PROPERTY(int updateCount READ updateCount NOTIFY changed)
    Q_PROPERTY(QString updateBadge READ updateBadge NOTIFY changed)
    Q_PROPERTY(bool hasStore READ hasStore NOTIFY changed)
    Q_PROPERTY(QVariantList recentItems READ recentItems NOTIFY changed)
    Q_PROPERTY(bool hasRecent READ hasRecent NOTIFY changed)
    Q_PROPERTY(bool hasForceQuit READ hasForceQuit NOTIFY changed)
    Q_PROPERTY(QVariantList runningWindows READ runningWindows NOTIFY windowsChanged)
    Q_PROPERTY(bool canSleep READ canSleep NOTIFY changed)
    Q_PROPERTY(bool canRestart READ canRestart NOTIFY changed)
    Q_PROPERTY(bool canShutdown READ canShutdown NOTIFY changed)
    Q_PROPERTY(bool canLock READ canLock NOTIFY changed)
    Q_PROPERTY(bool canSignOut READ canSignOut NOTIFY changed)
    Q_PROPERTY(bool canOpenHomePanel READ canOpenHomePanel NOTIFY changed)
    Q_PROPERTY(QString armedAction READ armedAction NOTIFY changed)
    Q_PROPERTY(QString errorText READ errorText NOTIFY changed)

public:
    struct ServiceCaps {
        bool screenSaver = false;
        bool kwinShutdown = false;
        bool login1Suspend = false;
        bool login1Reboot = false;
        bool login1PowerOff = false;
    };

    struct Deps {
        std::function<bool(const QString &)> programExists;
        std::function<bool(const QString &, const QStringList &)> launch;
        std::function<void(const QString &, const QStringList &, std::function<void(int, const QByteArray &)>)> runCommand;
        std::function<void(ServiceCaps *)> probeServices;
        std::function<bool(const QString &)> powerCall; // "Suspend", "Reboot", "PowerOff"
        std::function<bool()> lockCall;
        std::function<bool()> logoutCall;
        QString recentXbelPath;
        QString dockSocketPath;
    };

    explicit SystemMenu(QObject *parent = nullptr);
    explicit SystemMenu(Deps deps, QObject *parent = nullptr);

    static Deps defaultDeps();

    bool hasAbout() const { return m_hasSettings; }
    bool hasSettings() const { return m_hasSettings; }
    bool hasUpdates() const { return m_hasSettings; }
    int updateCount() const { return m_updateCount; }
    QString updateBadge() const;
    bool hasStore() const { return m_hasStore; }
    QVariantList recentItems() const { return m_recentItems; }
    bool hasRecent() const { return !m_recentItems.isEmpty(); }
    bool hasForceQuit() const { return m_hasWindowTool || m_hasActivity; }
    QVariantList runningWindows() const { return m_runningWindows; }
    bool canSleep() const { return m_caps.login1Suspend || m_hasSystemctl; }
    bool canRestart() const { return m_caps.login1Reboot || m_hasSystemctl; }
    bool canShutdown() const { return m_caps.login1PowerOff || m_hasSystemctl; }
    bool canLock() const { return m_caps.screenSaver || m_hasSwaylock || m_hasLoginctl; }
    bool canSignOut() const { return m_caps.kwinShutdown || m_hasLoginctl || m_hasSwaymsg; }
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
    Q_INVOKABLE void forceQuitWindow(int windowId, qint64 pid);
    Q_INVOKABLE void openActivity();
    Q_INVOKABLE void sleep();
    Q_INVOKABLE void lockScreen();
    Q_INVOKABLE void requestConfirm(const QString &action);
    Q_INVOKABLE void confirmAction(const QString &action);
    Q_INVOKABLE void cancelConfirm();
    Q_INVOKABLE bool openHomePanel(const QString &outputName = QString());

signals:
    void changed();
    void windowsChanged();

private:
    void loadRecentItems();
    void refreshUpdates();

    Deps m_deps;
    ServiceCaps m_caps;
    bool m_hasSettings = false;
    bool m_hasStore = false;
    bool m_hasUpdatesBin = false;
    bool m_hasWindowTool = false;
    bool m_hasActivity = false;
    bool m_hasSystemctl = false;
    bool m_hasSwaylock = false;
    bool m_hasLoginctl = false;
    bool m_hasSwaymsg = false;
    bool m_hasXdgOpen = false;
    bool m_canOpenHomePanel = false;
    int m_updateCount = 0;
    QVariantList m_recentItems;
    QVariantList m_runningWindows;
    QString m_armedAction;
    QString m_errorText;
    QTimer m_confirmTimer;
};
