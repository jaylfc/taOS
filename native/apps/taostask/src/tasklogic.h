// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Pure QtCore-only logic for taOStask: payload normalisation, event-to-step reducer,
// band ordering, plain-language copy, placement effect sentences, and mutation payloads.
#include <QHash>
#include <QJsonArray>
#include <QJsonObject>
#include <QList>
#include <QSet>
#include <QString>
#include <QStringList>
#include <QVariantList>
#include <QVariantMap>

namespace Taos::TaskApp {

struct ResidentInfo {
    QString engine;
    QString label;
    QString model;
    double vramMb = -1.0;        // < 0 when absent
    QString state;               // ready | loading | unloading | held | failed
    bool exclusive = false;
    QString heldBy;
    int etaS = -1;               // < 0 when absent
    int waiting = -1;            // < 0 when absent
};

struct DeviceInfo {
    QString uuid;
    int index = 0;
    QString name;
    double totalMb = 0.0;
    double usedMb = 0.0;
    double freeMb = 0.0;
    bool memoryKnown = true;
    bool connected = true;
    int temperatureC = -1;       // < 0 when absent
    int powerW = -1;             // < 0 when absent
    int powerLimitW = -1;
    int utilizationPct = -1;
    QList<ResidentInfo> residents;
    QString holderJobId;
};

struct TimelineStep {
    QString key;                 // wait | unload | start | run | cleanup | reload | post | done
    QString label;
    QString activeSentence;
    QString doneLabel;
    QString state;               // waiting | active | done | problem | failed
    double startedAt = 0.0;
    double finishedAt = 0.0;
    double durationS = -1.0;     // >= 0 once finished
    QString note;
};

struct JobEvent {
    qint64 id = 0;
    double ts = 0.0;
    QString jobId;
    QString state;
    QJsonObject detail;
    bool hasVram = false;
    bool vramNull = false;
    QJsonArray vram;
};

struct JobInfo {
    QString id;
    QString kind;                // image | ...
    QString status;              // queued | blocked | starting | running | done | failed | cancelled
    QString title;
    QString prompt;
    QString size;
    int band = -1;               // -1 when absent from API
    bool hasBand = false;
    bool aged = false;
    int priority = 0;
    int position = -1;           // < 0 when absent
    QString device;              // uuid or index string; empty = any card
    QString engine;
    QString model;
    QString requesterKind;       // person | agent | app
    QString requesterId;
    QString requesterName;
    bool mine = false;
    QString chatRef;
    QString error;
    QString resultUrl;
    QString blockedReason;
    bool blockedFatal = false;
    double createdAt = 0.0;
    double startedAt = 0.0;
    double finishedAt = 0.0;
    double updatedAt = 0.0;

    // Derived timeline state
    bool hadSwap = false;
    QString swappedEngine;
    QString swappedEngineLabel;
    QList<TimelineStep> steps;
    QList<JobEvent> events;
    QSet<qint64> seenEventIds;
};

struct FeedEntry {
    QString id;
    double ts = 0.0;
    QString text;
    QString cardName;
    QString tone;                // neutral | success | warning | danger
};

struct PlacementRecord {
    QString kind;                // engine | app | model
    QString id;
    QString name;
    bool anyCard = true;
    QStringList gpus;            // uuids or indexes when !anyCard
    int ramLimitMib = -1;        // < 0 when unset
};

struct QueueConfig {
    int agingAfterS = 120;
    int agingAfterMaintenanceS = 600;
    int maxWaitS = 900;
    int bundleMaxJobs = 5;
    int bundleMaxS = 60;
    int baselineMarginMb = 512;
    QString gpuImageEngine = QStringLiteral("comfyui");
    QStringList imageEngines = {QStringLiteral("comfyui")};
};

struct PlainFailure {
    QString sentence;
    QString action;              // retry | placement | store
};

struct State {
    QList<DeviceInfo> devices;
    QHash<QString, JobInfo> jobs;
    QHash<QString, double> stepDurationHistory; // "<engine>:<stepKey>" -> last measured duration
    QList<FeedEntry> feed;
    QList<PlacementRecord> placements;
    QueueConfig config;
    bool viewerIsAdmin = false;
    double lastReloadS = 37.0;
    QSet<qint64> seenEventIds;
};

struct Frame {
    QString type;                // devices | jobs | job | event | config | placements | clear_active
    QJsonObject payload;
};

class TaskLogic
{
public:
    static DeviceInfo normaliseDevice(const QJsonObject &obj);
    static JobInfo normaliseJob(const QJsonObject &obj);
    static JobEvent normaliseEvent(const QJsonObject &obj, const QString &fallbackJobId = {});
    static QueueConfig normaliseConfig(const QJsonObject &obj);
    static PlacementRecord normalisePlacement(const QJsonObject &obj);

    static State reduce(const State &prev, const Frame &frame);

    static QList<JobInfo> orderedWaiting(const State &state, const QString &deviceUuid = {});
    static QList<JobInfo> waitingWithoutDevice(const State &state);
    static bool hasBandMetadata(const QList<JobInfo> &jobs);

    // Formatting and copy helpers (Sections 3.3, 4.3, 4.5, 5.1-5.6)
    static QString shortCardName(const DeviceInfo &dev);
    static QString formatMemoryLine(const DeviceInfo &dev);
    static QString formatDuration(double seconds);
    static QString formatWaitTime(double seconds);
    static QString bandLabel(int band);
    static QString bandGlyph(int band);
    static QString bandSubtitle(int band);
    static QString displayJobTitle(const JobInfo &job);
    static QString displayRequester(const JobInfo &job);
    static bool canActOnJob(const JobInfo &job, bool viewerIsAdmin);
    static PlainFailure plainFailure(const QString &rawError);
    static QString laneSentence(const DeviceInfo &dev, const JobInfo *active, double nowSec);
    static QString placementEffectSentence(const QString &subjectName, bool anyCard,
                                           const QStringList &selectedIds,
                                           const QList<DeviceInfo> &devices,
                                           const QString &recentConflict = {});
    static QString placementShortSubtitle(bool anyCard, const QStringList &selectedIds,
                                          const QList<DeviceInfo> &devices);

    // Mutation payload builders (Section 6)
    static QJsonObject bumpToFrontPayload(const JobInfo &job, const QList<JobInfo> &bandJobs);
    static QJsonObject changeBandPayload(int band);
    static QString cancelPath(const JobInfo &job);
    static QJsonObject placementPayload(bool anyCard, const QStringList &gpus, int ramLimitMib);
    static QJsonObject retryImagePayload(const JobInfo &job);
};

} // namespace Taos::TaskApp
