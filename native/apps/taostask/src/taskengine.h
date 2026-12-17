// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Live controller + SSE + fallback + sample-replay engine for taOStask.
#include <QJsonArray>
#include <QJsonObject>
#include <QObject>
#include <QPointer>
#include <QStringList>
#include <QTimer>
#include <QVariantList>
#include <QVariantMap>

#include "tasklogic.h"
#include "taosqt/client.h"
#include "taosqt/eventstream.h"

namespace Taos::TaskApp {

class TaskEngine : public QObject
{
    Q_OBJECT
    Q_PROPERTY(bool running READ running WRITE setRunning NOTIFY runningChanged)
    Q_PROPERTY(bool windowVisible READ windowVisible WRITE setWindowVisible NOTIFY windowVisibleChanged)
    Q_PROPERTY(bool sampleMode READ sampleMode NOTIFY sampleModeChanged)
    Q_PROPERTY(QString sampleScenario READ sampleScenario NOTIFY sampleModeChanged)
    Q_PROPERTY(QVariantList sampleScenarios READ sampleScenarios CONSTANT)
    Q_PROPERTY(QVariantList bandOptions READ bandOptions CONSTANT)

    Q_PROPERTY(bool loading READ loading NOTIFY statusChanged)
    Q_PROPERTY(bool live READ live NOTIFY statusChanged)
    Q_PROPERTY(bool reconnecting READ reconnecting NOTIFY statusChanged)
    Q_PROPERTY(bool streamDown READ streamDown NOTIFY statusChanged)
    Q_PROPERTY(bool fallbackMode READ fallbackMode NOTIFY statusChanged)
    Q_PROPERTY(bool queueOff READ queueOff NOTIFY statusChanged)
    Q_PROPERTY(bool queueNotConfigured READ queueNotConfigured NOTIFY statusChanged)
    Q_PROPERTY(bool stale READ stale NOTIFY statusChanged)
    Q_PROPERTY(QString staleSince READ staleSince NOTIFY statusChanged)
    Q_PROPERTY(bool viewerIsAdmin READ viewerIsAdmin NOTIFY statusChanged)

    Q_PROPERTY(double now READ now NOTIFY clockChanged)
    Q_PROPERTY(int deviceCount READ deviceCount NOTIFY dataChanged)
    Q_PROPERTY(int activeCount READ activeCount NOTIFY dataChanged)
    Q_PROPERTY(int waitingCount READ waitingCount NOTIFY dataChanged)
    Q_PROPERTY(QString headerSummary READ headerSummary NOTIFY dataChanged)
    Q_PROPERTY(QString announcement READ announcement NOTIFY announcementChanged)
    Q_PROPERTY(QString actionError READ actionError NOTIFY actionErrorChanged)
    Q_PROPERTY(QString actionErrorJobId READ actionErrorJobId NOTIFY actionErrorChanged)
    Q_PROPERTY(QString saveError READ saveError NOTIFY saveErrorChanged)

    Q_PROPERTY(QVariantList lanes READ lanes NOTIFY dataChanged)
    Q_PROPERTY(QVariantList waitingAnyCard READ waitingAnyCard NOTIFY dataChanged)
    Q_PROPERTY(QVariantList allJobs READ allJobs NOTIFY dataChanged)
    Q_PROPERTY(QVariantMap priorities READ priorities NOTIFY dataChanged)
    Q_PROPERTY(QVariantList feed READ feed NOTIFY dataChanged)
    Q_PROPERTY(QVariantList placements READ placements NOTIFY dataChanged)
    Q_PROPERTY(QVariantMap config READ config NOTIFY dataChanged)

public:
    explicit TaskEngine(QObject *parent = nullptr);
    ~TaskEngine() override;

    static void registerTypes();

    void setClientForTests(Taos::Client *client);

    bool running() const { return m_running; }
    void setRunning(bool on);

    bool windowVisible() const { return m_windowVisible; }
    void setWindowVisible(bool on);

    bool sampleMode() const { return m_sampleMode; }
    QString sampleScenario() const { return m_sampleScenario; }
    QVariantList sampleScenarios() const;
    QVariantList bandOptions() const;

    bool loading() const { return m_loading; }
    bool live() const { return m_live; }
    bool reconnecting() const { return m_reconnecting; }
    bool streamDown() const { return m_streamDown; }
    bool fallbackMode() const { return m_fallbackMode; }
    bool queueOff() const { return m_queueOff; }
    bool queueNotConfigured() const { return m_queueNotConfigured; }
    bool stale() const { return m_stale; }
    QString staleSince() const { return m_staleSince; }
    bool viewerIsAdmin() const { return m_viewerIsAdmin; }

    double now() const { return m_now; }
    int deviceCount() const { return m_state.devices.size(); }
    int activeCount() const { return m_activeCount; }
    int waitingCount() const { return m_waitingCount; }
    QString headerSummary() const { return m_headerSummary; }
    QString announcement() const { return m_announcement; }
    QString actionError() const { return m_actionError; }
    QString actionErrorJobId() const { return m_actionErrorJobId; }
    QString saveError() const { return m_saveError; }

    QVariantList lanes() const { return m_lanes; }
    QVariantList waitingAnyCard() const { return m_waitingAnyCard; }
    QVariantList allJobs() const { return m_allJobs; }
    QVariantMap priorities() const { return m_priorities; }
    QVariantList feed() const { return m_feed; }
    QVariantList placements() const { return m_placements; }
    QVariantMap config() const { return m_config; }

    Q_INVOKABLE void refresh();
    Q_INVOKABLE void startSample(const QString &scenario = QStringLiteral("swap"));
    Q_INVOKABLE void loadSampleAt(const QString &scenario, double offsetSeconds);
    Q_INVOKABLE void stopSample();

    Q_INVOKABLE void bumpToFront(const QString &jobId);
    Q_INVOKABLE void changeBand(const QString &jobId, int band);
    Q_INVOKABLE void cancelTask(const QString &jobId);
    Q_INVOKABLE void retryTask(const QString &jobId);
    Q_INVOKABLE void savePlacement(const QString &kind, const QString &id,
                                   bool anyCard, const QStringList &gpus, int ramLimitMib);
    Q_INVOKABLE void resetPlacement(const QString &kind, const QString &id);
    Q_INVOKABLE void saveConfig(const QVariantMap &cfg);

    Q_INVOKABLE QVariantMap jobById(const QString &jobId) const;
    Q_INVOKABLE QString placementEffect(const QString &subjectName, bool anyCard,
                                        const QStringList &selectedIds) const;
    Q_INVOKABLE QString formatWait(double createdAt) const;
    Q_INVOKABLE QString formatDuration(double seconds) const;
    Q_INVOKABLE void clearActionError();
    Q_INVOKABLE void clearSaveError();

Q_SIGNALS:
    void runningChanged();
    void windowVisibleChanged();
    void sampleModeChanged();
    void statusChanged();
    void clockChanged();
    void dataChanged();
    void announcementChanged();
    void actionErrorChanged();
    void saveErrorChanged();

private:
    Taos::Client *client() const;
    void applyCommandLineArgs();
    void startLive();
    void stopLive();
    void openPrimaryStream();
    void closePrimaryStream();
    void enterFallbackMode();
    void leaveFallbackMode();

    void fetchDevices();
    void fetchJobs();
    void fetchPlacements();
    void fetchConfig();
    void fetchViewerRole();
    void fetchFallbackQueue();

    void onStreamEvent(const QString &event, const QString &id, const QJsonValue &data);
    void onStreamState(Taos::EventStream::State state);
    void onStreamError(const Taos::Error &error);
    void onOsEvent(const QString &event, const QString &id, const QJsonValue &data);
    void onClientConnectionState(Taos::Client::ConnectionState state);

    void applyFrame(const Frame &frame);
    void rebuildViewModels();
    void syncClockTimer();
    void setActionError(const QString &jobId, const QString &message);
    void setSaveError(const QString &message);
    void announce(const QString &text);
    void markFresh();
    void markStale();

    // Sample replay helpers
    QJsonObject loadSampleFixture(const QString &scenario) const;
    void resetSampleCycle();
    void scheduleNextSampleEvent();

    QVariantMap jobToVariant(const JobInfo &j, bool includeDetails) const;
    QVariantMap stepToVariant(const TimelineStep &s, const QString &engine) const;

    QPointer<Taos::Client> m_client;
    QPointer<Taos::EventStream> m_stream;
    bool m_osRetained = false;

    bool m_running = false;
    bool m_windowVisible = true;
    bool m_sampleMode = false;
    QString m_sampleScenario = QStringLiteral("swap");
    bool m_loading = false;
    bool m_live = false;
    bool m_reconnecting = false;
    bool m_streamDown = false;
    bool m_fallbackMode = false;
    bool m_queueOff = false;
    bool m_queueNotConfigured = false;
    bool m_stale = false;
    QString m_staleSince;
    bool m_viewerIsAdmin = false;

    State m_state;
    double m_now = 0.0;
    int m_activeCount = 0;
    int m_waitingCount = 0;
    QString m_headerSummary;
    QString m_announcement;
    QString m_lastAnnouncedKey;
    QString m_actionError;
    QString m_actionErrorJobId;
    QString m_saveError;

    QVariantList m_lanes;
    QVariantList m_waitingAnyCard;
    QVariantList m_allJobs;
    QVariantMap m_priorities;
    QVariantList m_feed;
    QVariantList m_placements;
    QVariantMap m_config;

    QTimer m_clockTimer;
    QTimer m_sampleTimer;
    QJsonObject m_sampleDoc;
    QJsonArray m_sampleEvents;
    int m_sampleEventIndex = 0;
    double m_sampleBaseTs = 0.0;
    double m_sampleOffsetS = 0.0;
    qint64 m_sampleCycleStartMs = 0;
};

} // namespace Taos::TaskApp
