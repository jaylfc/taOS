// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QDBusConnection>
#include <QNetworkAccessManager>
#include <QObject>
#include <QString>
#include <QStringList>
#include <QTimer>
#include <QVariantList>

#include "localstats.h"

// Live metrics for the dock's measuring islands (agents, processor, memory, AI limits, disk).
// Reuses overview-desktop's LocalStats (/proc/stat, /proc/meminfo, mountedVolumes) and the controller's
// existing /api/agents and /api/observatory/wake-budget routes via desktopcreds.h: no second collector and
// no made-up numbers (an unavailable source hides its island). Runs its 2 s timer ONLY while the dock is
// visible and the screen is unlocked.
class DockMetrics : public QObject {
    Q_OBJECT
    Q_PROPERTY(bool agentsAvailable READ agentsAvailable NOTIFY changed)
    Q_PROPERTY(int agentsWorking READ agentsWorking NOTIFY changed)
    Q_PROPERTY(QVariantList agentStates READ agentStates NOTIFY changed)
    Q_PROPERTY(bool cpuAvailable READ cpuAvailable NOTIFY changed)
    Q_PROPERTY(int cpuPercent READ cpuPercent NOTIFY changed)
    Q_PROPERTY(QVariantList cpuHistory READ cpuHistory NOTIFY changed)
    Q_PROPERTY(bool memoryAvailable READ memoryAvailable NOTIFY changed)
    Q_PROPERTY(int memoryPercent READ memoryPercent NOTIFY changed)
    Q_PROPERTY(QString memoryUsedText READ memoryUsedText NOTIFY changed)
    Q_PROPERTY(bool limitsAvailable READ limitsAvailable NOTIFY changed)
    Q_PROPERTY(int limitsPrimaryPercent READ limitsPrimaryPercent NOTIFY changed)
    Q_PROPERTY(int limitsSecondaryPercent READ limitsSecondaryPercent NOTIFY changed)
    Q_PROPERTY(bool diskAvailable READ diskAvailable NOTIFY changed)
    Q_PROPERTY(QString diskFreeText READ diskFreeText NOTIFY changed)
public:
    explicit DockMetrics(const QDBusConnection &bus = QDBusConnection::sessionBus(), QObject *parent = nullptr);

    void setVisible(bool visible);
    void setLocked(bool locked);
    bool active() const { return m_visible && !m_locked; }
    bool timerRunning() const { return m_controllerTimer.isActive(); }

    void setProcRoot(const QString &root) { m_local.setProcRoot(root); }
    void setRuntimeDir(const QString &dir) { m_runtimeDir = dir; }
    void setDisableControllerPoll(bool off) { m_disableController = off; }

    bool agentsAvailable() const { return m_agentsAvailable; }
    int agentsWorking() const { return m_agentsWorking; }
    QVariantList agentStates() const { return m_agentStates; }

    bool cpuAvailable() const { return m_cpuAvailable; }
    int cpuPercent() const { return m_cpuPercent; }
    QVariantList cpuHistory() const { return m_cpuHistory; }

    bool memoryAvailable() const { return m_memoryAvailable; }
    int memoryPercent() const { return m_memoryPercent; }
    QString memoryUsedText() const { return m_memoryUsedText; }

    bool limitsAvailable() const { return m_limitsAvailable; }
    int limitsPrimaryPercent() const { return m_limitsPrimary; }
    int limitsSecondaryPercent() const { return m_limitsSecondary; }

    bool diskAvailable() const { return m_diskAvailable; }
    QString diskFreeText() const { return m_diskFreeText; }

    bool isAvailable(const QString &id) const;
    QStringList availableIds() const;

    // Deterministic setters for tests and dockshot.
    void setTestAgents(bool available, int working, const QVariantList &states);
    void setTestCpu(bool available, int percent, const QVariantList &history);
    void setTestMemory(bool available, int percent, const QString &usedText);
    void setTestLimits(bool available, int primaryPercent, int secondaryPercent = -1);
    void setTestDisk(bool available, const QString &freeText);

    static QString formatBytes(double bytes);

public slots:
    void pollController();

signals:
    void changed();
    // Emitted only when the set of available islands or agent square count changes (triggers dock relayout).
    void availabilityChanged();

private slots:
    void onLocalChanged();
    void onDisksChanged();
    void onScreenSaverActiveChanged(bool active);

private:
    void syncActive();
    void checkLayoutChange();
    void fetchAgents(const QString &baseUrl, const QString &session, const QString &userAgent);
    void fetchLimits(const QString &baseUrl, const QString &session, const QString &userAgent);

    LocalStats m_local;
    QDBusConnection m_bus;
    QNetworkAccessManager m_net;
    QTimer m_controllerTimer;
    QString m_runtimeDir;
    bool m_visible = false;
    bool m_locked = false;
    bool m_disableController = false;

    bool m_agentsAvailable = false;
    int m_agentsWorking = 0;
    QVariantList m_agentStates;

    bool m_cpuAvailable = false;
    int m_cpuPercent = 0;
    QVariantList m_cpuHistory;

    bool m_memoryAvailable = false;
    int m_memoryPercent = 0;
    QString m_memoryUsedText;

    bool m_limitsAvailable = false;
    int m_limitsPrimary = 0;
    int m_limitsSecondary = -1;

    bool m_diskAvailable = false;
    QString m_diskFreeText;
    QStringList m_lastAvail;
    int m_lastAgentCount = 0;
};
