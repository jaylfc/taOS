// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QDBusConnection>
#include <QNetworkAccessManager>
#include <QNetworkReply>
#include <QObject>
#include <QPointer>
#include <QString>
#include <QStringList>
#include <QTimer>
#include <QVariantList>
#include <functional>

#include "ailimits.h"
#include "localstats.h"
#include "lockwatch.h"

// Live metrics for the dock's measuring islands (agents, processor, memory, AI limits, disk).
// Shares LocalStats with the overview desktop (/proc/stat, /proc/meminfo, mountedVolumes, 2 s) and the controller's
// GET /api/agents/working route via desktopcreds.h (15 s + immediate on show, single in-flight request).
// Uses common/lockwatch (fails closed) so polling runs ONLY while the dock is visible and unlocked.
// AI limits asks GET /api/ai-limits on the same poll (dockmetrics_limits.cpp; rules in ailimits.h): one ring per
// plan, at most two, and hidden whenever there is no good answer.
class DockMetrics : public QObject {
    Q_OBJECT
    Q_PROPERTY(bool agentsAvailable READ agentsAvailable NOTIFY changed)
    Q_PROPERTY(int agentsWorking READ agentsWorking NOTIFY changed)
    Q_PROPERTY(QVariantList agentStates READ agentStates NOTIFY changed)
    Q_PROPERTY(int agentsWaiting READ agentsWaiting NOTIFY changed)
    Q_PROPERTY(bool cpuAvailable READ cpuAvailable NOTIFY changed)
    Q_PROPERTY(int cpuPercent READ cpuPercent NOTIFY changed)
    Q_PROPERTY(QVariantList cpuHistory READ cpuHistory NOTIFY changed)
    Q_PROPERTY(bool memoryAvailable READ memoryAvailable NOTIFY changed)
    Q_PROPERTY(int memoryPercent READ memoryPercent NOTIFY changed)
    Q_PROPERTY(QString memoryUsedText READ memoryUsedText NOTIFY changed)
    Q_PROPERTY(bool limitsAvailable READ limitsAvailable NOTIFY changed)
    Q_PROPERTY(int limitsPrimaryPercent READ limitsPrimaryPercent NOTIFY changed)
    Q_PROPERTY(int limitsSecondaryPercent READ limitsSecondaryPercent NOTIFY changed)
    Q_PROPERTY(QString limitsText READ limitsText NOTIFY changed)
    Q_PROPERTY(QStringList limitsLevels READ limitsLevels NOTIFY changed)   // for each ring: ok, warn, bad, old
    Q_PROPERTY(QStringList limitsNumberLabels READ limitsNumberLabels NOTIFY changed)   // "38 %", one for each ring
    Q_PROPERTY(QStringList limitsNameLabels READ limitsNameLabels NOTIFY changed)       // "Claude 38 %"
    Q_PROPERTY(bool diskAvailable READ diskAvailable NOTIFY changed)
    Q_PROPERTY(QString diskFreeText READ diskFreeText NOTIFY changed)
public:
    static constexpr int kMaxAgentSquares = 10;
    static constexpr int kControllerPollMs = 15000;

    explicit DockMetrics(const QDBusConnection &bus = QDBusConnection::sessionBus(), QObject *parent = nullptr);

    void setVisible(bool visible);
    void setLocked(bool locked);
    bool locked() const { return m_locked; }
    bool active() const { return m_visible && !m_locked; }
    bool timerRunning() const { return m_controllerTimer.isActive(); }
    int controllerPollIntervalMs() const { return m_controllerTimer.interval(); }
    bool agentsRequestInFlight() const { return !m_agentsReply.isNull(); }

    void setProcRoot(const QString &root) { m_local.setProcRoot(root); }
    void setRuntimeDir(const QString &dir) { m_runtimeDir = dir; }
    void setDisableControllerPoll(bool off) { m_disableController = off; }

    bool agentsAvailable() const { return m_agentsAvailable; }
    int agentsWorking() const { return m_agentsWorking; }
    QVariantList agentStates() const { return m_agentStates; }
    int agentsWaiting() const { return m_agentsWaiting; }   // how many wait for an answer (mood needs_you)
    QVariantList agentMoods() const { return m_agentMoods; }   // {name, mood}, for the agents panel

    bool cpuAvailable() const { return m_cpuAvailable; }
    int cpuPercent() const { return m_cpuPercent; }
    QVariantList cpuHistory() const { return m_cpuHistory; }

    bool memoryAvailable() const { return m_memoryAvailable; }
    int memoryPercent() const { return m_memoryPercent; }
    QString memoryUsedText() const { return m_memoryUsedText; }

    bool limitsAvailable() const { return m_limitsAvailable; }
    int limitsPrimaryPercent() const { return m_limitsPrimary; }
    int limitsSecondaryPercent() const { return m_limitsSecondary; }

    QString limitsText() const { return m_limitsText; }   // one line per plan: the tip and the spoken name
    QStringList limitsLevels() const { return m_limitsLevels; }
    QStringList limitsNumberLabels() const { return limitsLabels(false); }
    QStringList limitsNameLabels() const { return limitsLabels(true); }
    bool limitsRequestInFlight() const { return !m_limitsReply.isNull(); }
    void setClock(std::function<qint64()> clock) { m_clock = std::move(clock); }   // epoch seconds, for tests
    void applyLimitsAnswer(const QByteArray &body);   // the body of a good answer; anything else empties the island
    // For the panel and the warnings: "loading", "ready", "off", "signedout", "unreachable", "forbidden", "missing"
    // or "error", and the plans of the last good answer.
    QString limitsState() const { return m_limitsState; }
    const QList<AiLimits::Plan> &limitPlans() const { return m_limitPlans; }
    qint64 clockNow() const { return now(); }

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
    static QVariantList capAgentSquares(const QVariantList &states);

public slots:
    void pollController();
    void refreshLimits();   // drop what has passed by now and pick the rings again

signals:
    void changed();
    void agentsPolled();   // the agents route has just answered, or failed to
    void limitsRead();     // the limits answer has just been taken in, or the question could not be asked
    // Emitted only when the set of available islands or agent square count changes (triggers dock relayout).
    void availabilityChanged();

private slots:
    void onLocalChanged();
    void onDisksChanged();

private:
    void syncActive();
    void checkLayoutChange();
    void fetchAgents(const QString &baseUrl, const QString &session, const QString &userAgent);
    void fetchLimits(const QString &baseUrl, const QString &session, const QString &userAgent);
    void dropLimits();
    void takeLimits(const QString &state, const QByteArray &body);
    void dropAgents();
    void clearAgents();
    void dropReply(QPointer<QNetworkReply> &reply);
    qint64 now() const;
    QStringList limitsLabels(bool names) const;

    LocalStats m_local;
    Taos::Pairing::LockWatch m_lockWatch;
    QNetworkAccessManager m_net;
    QPointer<QNetworkReply> m_agentsReply;
    QPointer<QNetworkReply> m_limitsReply;
    QTimer m_limitsTimer;   // the next reset, between two polls
    std::function<qint64()> m_clock;
    QList<AiLimits::Plan> m_limitPlans;
    QStringList m_limitsLevels, m_limitsNames;
    QString m_limitsWords;
    QString m_limitsText;
    QString m_limitsState = QStringLiteral("loading");
    QTimer m_controllerTimer;
    QString m_runtimeDir;
    bool m_visible = false;
    bool m_locked = true;   // fail closed until LockWatch proves unlocked
    bool m_disableController = false;

    bool m_agentsAvailable = false;
    int m_agentsWorking = 0;
    QVariantList m_agentStates;
    QVariantList m_agentMoods;
    int m_agentsWaiting = 0;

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
