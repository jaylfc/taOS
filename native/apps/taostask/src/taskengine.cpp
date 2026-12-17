// SPDX-License-Identifier: AGPL-3.0-or-later
#include "taskengine.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QFile>
#include <QJsonDocument>
#include <QTime>
#include <QUrl>
#include <QtQml/qqml.h>
#include <algorithm>
#include <cmath>

using namespace Qt::StringLiterals;

namespace Taos::TaskApp {

namespace {

double wallNowSecs()
{
    return QDateTime::currentMSecsSinceEpoch() / 1000.0;
}

QString formatClockTime(double epochSec)
{
    if (epochSec <= 0.0)
        return {};
    const QDateTime dt = QDateTime::fromMSecsSinceEpoch(static_cast<qint64>(epochSec * 1000.0)).toLocalTime();
    return dt.toString(u"HH:mm:ss"_s);
}

QString formatShortTime(double epochSec)
{
    if (epochSec <= 0.0)
        return QTime::currentTime().toString(u"HH:mm"_s);
    const QDateTime dt = QDateTime::fromMSecsSinceEpoch(static_cast<qint64>(epochSec * 1000.0)).toLocalTime();
    return dt.toString(u"HH:mm"_s);
}

QString tempToneFor(int tempC)
{
    if (tempC >= 90)
        return u"danger"_s;
    if (tempC >= 80)
        return u"warning"_s;
    return u"neutral"_s;
}

const JobInfo *findActiveJobForDevice(const State &st, const DeviceInfo &dev)
{
    if (!dev.holderJobId.isEmpty()) {
        const auto it = st.jobs.constFind(dev.holderJobId);
        if (it != st.jobs.constEnd()
            && (it->status == u"starting"_s || it->status == u"running"_s))
            return &it.value();
    }
    for (auto it = st.jobs.constBegin(); it != st.jobs.constEnd(); ++it) {
        const JobInfo &j = it.value();
        if (j.status != u"starting"_s && j.status != u"running"_s)
            continue;
        if (j.device == dev.uuid || j.device == QString::number(dev.index))
            return &j;
    }
    return nullptr;
}

QString fixtureResourcePath(const QString &scenario)
{
    if (scenario == u"cpu"_s)
        return u":/my.taos.task/fixtures/sample_cpu_only.json"_s;
    if (scenario == u"amd"_s)
        return u":/my.taos.task/fixtures/sample_single_amd.json"_s;
    if (scenario == u"mixed"_s)
        return u":/my.taos.task/fixtures/sample_two_mixed.json"_s;
    return u":/my.taos.task/fixtures/image_swap_cycle.json"_s;
}

} // namespace

TaskEngine::TaskEngine(QObject *parent)
    : QObject(parent)
    , m_now(wallNowSecs())
{
    m_clockTimer.setInterval(1000);
    connect(&m_clockTimer, &QTimer::timeout, this, [this] {
        if (m_sampleMode && m_sampleCycleStartMs > 0) {
            const double elapsed = (QDateTime::currentMSecsSinceEpoch() - m_sampleCycleStartMs) / 1000.0;
            m_sampleOffsetS = elapsed;
            m_now = m_sampleBaseTs + elapsed;
        } else {
            m_now = wallNowSecs();
        }
        Q_EMIT clockChanged();
        rebuildViewModels();
    });

    m_sampleTimer.setSingleShot(true);
    connect(&m_sampleTimer, &QTimer::timeout, this, [this] {
        if (!m_sampleMode)
            return;
        if (m_sampleEventIndex >= m_sampleEvents.size()) {
            resetSampleCycle();
            return;
        }
        const QJsonObject ev = m_sampleEvents.at(m_sampleEventIndex).toObject();
        ++m_sampleEventIndex;
        const double ts = ev.value(u"ts"_s).toDouble(m_now);
        m_now = ts;
        m_sampleOffsetS = ev.value(u"offset_s"_s).toDouble(m_sampleOffsetS);
        applyFrame({u"event"_s, ev});
        Q_EMIT clockChanged();
        scheduleNextSampleEvent();
    });

    applyCommandLineArgs();
    rebuildViewModels();
}

TaskEngine::~TaskEngine()
{
    stopLive();
}

void TaskEngine::registerTypes()
{
    qmlRegisterType<TaskEngine>("Taos.Task", 1, 0, "TaskEngine");
}

void TaskEngine::setClientForTests(Taos::Client *client)
{
    m_client = client;
}

Taos::Client *TaskEngine::client() const
{
    return m_client ? m_client.data() : Taos::defaultClient();
}

QVariantList TaskEngine::sampleScenarios() const
{
    return {
        QVariantMap{{u"id"_s, u"swap"_s}, {u"label"_s, u"Two-card swap"_s}},
        QVariantMap{{u"id"_s, u"amd"_s}, {u"label"_s, u"Single AMD card"_s}},
        QVariantMap{{u"id"_s, u"mixed"_s}, {u"label"_s, u"Two mixed cards"_s}},
        QVariantMap{{u"id"_s, u"cpu"_s}, {u"label"_s, u"CPU only (no GPU)"_s}},
    };
}

QVariantList TaskEngine::bandOptions() const
{
    QVariantList out;
    for (int b = 0; b <= 4; ++b)
        out.append(QVariantMap{{u"label"_s, TaskLogic::bandLabel(b)}, {u"value"_s, b}});
    return out;
}

void TaskEngine::applyCommandLineArgs()
{
    const QString envScenario = qEnvironmentVariable("TAOSTASK_SAMPLE");
    if (!envScenario.isEmpty()) {
        startSample(envScenario == u"1"_s ? u"swap"_s : envScenario);
        return;
    }
    const QStringList args = QCoreApplication::arguments();
    for (int i = 1; i < args.size(); ++i) {
        const QString &a = args.at(i);
        if (a == u"--sample"_s) {
            QString scenario = u"swap"_s;
            if (i + 1 < args.size() && !args.at(i + 1).startsWith(u'-'))
                scenario = args.at(i + 1);
            startSample(scenario);
            return;
        }
        if (a.startsWith(u"--sample="_s)) {
            startSample(a.mid(9));
            return;
        }
    }
}

void TaskEngine::setRunning(bool on)
{
    if (on == m_running)
        return;
    m_running = on;
    Q_EMIT runningChanged();
    if (m_sampleMode)
        return;
    if (m_running)
        startLive();
    else
        stopLive();
}

void TaskEngine::setWindowVisible(bool on)
{
    if (on == m_windowVisible)
        return;
    m_windowVisible = on;
    Q_EMIT windowVisibleChanged();
    if (!m_sampleMode && m_running) {
        if (m_windowVisible) {
            if (m_fallbackMode)
                fetchFallbackQueue();
            else
                openPrimaryStream();
        } else {
            closePrimaryStream();
        }
    }
    syncClockTimer();
}

void TaskEngine::startLive()
{
    if (m_sampleMode || !client())
        return;
    m_loading = true;
    m_queueOff = false;
    m_queueNotConfigured = false;
    Q_EMIT statusChanged();

    connect(client(), &Taos::Client::connectionStateChanged,
            this, &TaskEngine::onClientConnectionState, Qt::UniqueConnection);

    refresh();
    if (m_windowVisible && !m_fallbackMode)
        openPrimaryStream();
}

void TaskEngine::stopLive()
{
    closePrimaryStream();
    leaveFallbackMode();
    m_clockTimer.stop();
}

void TaskEngine::openPrimaryStream()
{
    if (m_sampleMode || m_fallbackMode || !client())
        return;
    if (m_stream) {
        if (m_stream->state() == Taos::EventStream::Idle || m_stream->state() == Taos::EventStream::Ended)
            m_stream->start();
        return;
    }
    m_stream = client()->openStream(u"/api/gpu/stream"_s, {}, this);
    connect(m_stream, &Taos::EventStream::eventReceived, this, &TaskEngine::onStreamEvent);
    connect(m_stream, &Taos::EventStream::stateChanged, this, &TaskEngine::onStreamState);
    connect(m_stream, &Taos::EventStream::errorOccurred, this, &TaskEngine::onStreamError);
    connect(m_stream, &Taos::EventStream::connected, this, [this] {
        m_live = true;
        m_streamDown = false;
        m_reconnecting = false;
        markFresh();
        Q_EMIT statusChanged();
        refresh();
    });
    m_stream->start();
}

void TaskEngine::closePrimaryStream()
{
    if (m_stream) {
        m_stream->stop();
        m_stream->deleteLater();
        m_stream = nullptr;
    }
    if (!m_sampleMode && m_live) {
        m_live = false;
        Q_EMIT statusChanged();
    }
}

void TaskEngine::enterFallbackMode()
{
    if (m_fallbackMode || m_sampleMode)
        return;
    closePrimaryStream();
    m_fallbackMode = true;
    m_live = false;
    m_streamDown = false;
    Q_EMIT statusChanged();

    if (client() && !m_osRetained) {
        m_osRetained = true;
        client()->retainOsEvents();
        connect(client()->sharedOsEvents(), &Taos::EventStream::eventReceived,
                this, &TaskEngine::onOsEvent, Qt::UniqueConnection);
    }
    fetchFallbackQueue();
}

void TaskEngine::leaveFallbackMode()
{
    if (m_osRetained && client()) {
        client()->releaseOsEvents();
        m_osRetained = false;
    }
    if (m_fallbackMode) {
        m_fallbackMode = false;
        Q_EMIT statusChanged();
    }
}

void TaskEngine::refresh()
{
    if (m_sampleMode) {
        resetSampleCycle();
        return;
    }
    if (!client())
        return;
    fetchViewerRole();
    if (m_fallbackMode) {
        fetchFallbackQueue();
        fetchPlacements();
        fetchConfig();
        return;
    }
    fetchDevices();
    fetchJobs();
    fetchPlacements();
    fetchConfig();
}

void TaskEngine::fetchViewerRole()
{
    if (!client())
        return;
    client()->http(u"GET"_s, u"/api/auth/me"_s)->then(this, [this](const Taos::Result &r) {
        if (!r.ok())
            return;
        const QJsonObject o = r.value.toObject();
        const QString role = o.value(u"role"_s).toString();
        const bool isAdmin = o.value(u"is_admin"_s).toBool(false)
                             || role.compare(u"admin"_s, Qt::CaseInsensitive) == 0
                             || role.compare(u"owner"_s, Qt::CaseInsensitive) == 0;
        if (isAdmin != m_viewerIsAdmin) {
            m_viewerIsAdmin = isAdmin;
            m_state.viewerIsAdmin = isAdmin;
            Q_EMIT statusChanged();
            rebuildViewModels();
        }
    });
}

void TaskEngine::fetchDevices()
{
    if (!client())
        return;
    client()->http(u"GET"_s, u"/api/gpu/devices"_s)->then(this, [this](const Taos::Result &r) {
        if (m_sampleMode)
            return;
        if (!r.ok()) {
            if (r.error.httpStatus() == 404) {
                enterFallbackMode();
                return;
            }
            if (r.error.kind() == Taos::Error::Network) {
                m_reconnecting = true;
                markStale();
                Q_EMIT statusChanged();
            }
            return;
        }
        m_loading = false;
        m_reconnecting = false;
        markFresh();
        QJsonObject payload = r.value.toObject();
        if (r.value.isArray())
            payload = QJsonObject{{u"devices"_s, r.value.toArray()}};
        applyFrame({u"devices"_s, payload});
        Q_EMIT statusChanged();
    });
}

void TaskEngine::fetchJobs()
{
    if (!client())
        return;
    const QJsonObject query{{u"include_history"_s, true}, {u"limit"_s, 50}};
    client()->http(u"GET"_s, u"/api/gpu/jobs"_s, query)->then(this, [this](const Taos::Result &r) {
        if (m_sampleMode)
            return;
        if (!r.ok()) {
            if (r.error.httpStatus() == 404) {
                if (!m_fallbackMode) {
                    enterFallbackMode();
                    return;
                }
                m_loading = false;
                m_queueOff = true;
                Q_EMIT statusChanged();
                return;
            }
            if (r.error.httpStatus() == 503) {
                m_loading = false;
                m_queueNotConfigured = true;
                Q_EMIT statusChanged();
                return;
            }
            return;
        }
        m_loading = false;
        m_queueOff = false;
        m_queueNotConfigured = false;
        markFresh();
        QJsonObject payload = r.value.toObject();
        if (r.value.isArray())
            payload = QJsonObject{{u"jobs"_s, r.value.toArray()}};
        applyFrame({u"jobs"_s, payload});
        Q_EMIT statusChanged();
    });
}

void TaskEngine::fetchPlacements()
{
    if (!client())
        return;
    client()->http(u"GET"_s, u"/api/gpu/placement"_s)->then(this, [this](const Taos::Result &r) {
        if (m_sampleMode || !r.ok())
            return;
        QJsonObject payload = r.value.toObject();
        if (r.value.isArray())
            payload = QJsonObject{{u"placements"_s, r.value.toArray()}};
        applyFrame({u"placements"_s, payload});
    });
}

void TaskEngine::fetchConfig()
{
    if (!client())
        return;
    client()->http(u"GET"_s, u"/api/gpu/queue/config"_s)->then(this, [this](const Taos::Result &r) {
        if (m_sampleMode || !r.ok())
            return;
        applyFrame({u"config"_s, r.value.toObject()});
    });
}

void TaskEngine::fetchFallbackQueue()
{
    if (!client() || m_sampleMode)
        return;
    client()->http(u"GET"_s, u"/api/gpu/queue"_s)->then(this, [this](const Taos::Result &r) {
        if (m_sampleMode)
            return;
        if (!r.ok()) {
            if (r.error.httpStatus() == 404) {
                m_loading = false;
                m_queueOff = true;
                Q_EMIT statusChanged();
                return;
            }
            if (r.error.httpStatus() == 503) {
                m_loading = false;
                m_queueNotConfigured = true;
                Q_EMIT statusChanged();
                return;
            }
            return;
        }
        m_loading = false;
        m_queueOff = false;
        m_queueNotConfigured = false;
        markFresh();
        const QJsonObject o = r.value.toObject();
        if (o.value(u"devices"_s).isArray())
            applyFrame({u"devices"_s, QJsonObject{{u"devices"_s, o.value(u"devices"_s)}}});
        if (o.value(u"jobs"_s).isArray())
            applyFrame({u"jobs"_s, QJsonObject{{u"jobs"_s, o.value(u"jobs"_s)}}});
        else if (o.value(u"queue"_s).isArray())
            applyFrame({u"jobs"_s, QJsonObject{{u"jobs"_s, o.value(u"queue"_s)}}});
        Q_EMIT statusChanged();
    });

    client()->http(u"GET"_s, u"/api/gpu/queue/events"_s, {{u"limit"_s, 50}})->then(this, [this](const Taos::Result &r) {
        if (m_sampleMode || !r.ok())
            return;
        const QJsonArray arr = r.value.isArray() ? r.value.toArray()
                                                 : r.value.toObject().value(u"events"_s).toArray();
        for (const QJsonValue &v : arr)
            applyFrame({u"event"_s, v.toObject()});
    });
}

void TaskEngine::onStreamEvent(const QString &event, const QString &, const QJsonValue &data)
{
    if (m_sampleMode)
        return;
    const QJsonObject obj = data.toObject();
    if (event == u"devices"_s) {
        applyFrame({u"devices"_s, obj});
    } else if (event == u"job"_s) {
        applyFrame({u"job"_s, obj});
    } else if (event == u"event"_s) {
        applyFrame({u"event"_s, obj});
    } else if (event == u"config"_s) {
        applyFrame({u"config"_s, obj});
    } else if (event == u"placements"_s) {
        applyFrame({u"placements"_s, obj});
    }
    if (!m_actionError.isEmpty())
        clearActionError();
}

void TaskEngine::onStreamState(Taos::EventStream::State state)
{
    if (m_sampleMode)
        return;
    m_live = (state == Taos::EventStream::Live);
    m_streamDown = (state == Taos::EventStream::Reconnecting);
    if (state == Taos::EventStream::Ended)
        m_live = false;
    Q_EMIT statusChanged();
}

void TaskEngine::onStreamError(const Taos::Error &error)
{
    if (m_sampleMode)
        return;
    if (error.httpStatus() == 404) {
        enterFallbackMode();
        return;
    }
    if (error.httpStatus() == 503) {
        m_queueNotConfigured = true;
        Q_EMIT statusChanged();
    }
}

void TaskEngine::onOsEvent(const QString &, const QString &, const QJsonValue &data)
{
    if (m_sampleMode || !m_fallbackMode)
        return;
    const QString kind = data.toObject().value(u"kind"_s).toString();
    if (kind.startsWith(u"gpu."_s) || kind.startsWith(u"image."_s) || kind.startsWith(u"queue."_s))
        fetchFallbackQueue();
}

void TaskEngine::onClientConnectionState(Taos::Client::ConnectionState s)
{
    if (m_sampleMode)
        return;
    const bool recon = (s == Taos::Client::Reconnecting);
    if (recon != m_reconnecting) {
        m_reconnecting = recon;
        if (recon)
            markStale();
        Q_EMIT statusChanged();
        syncClockTimer();
    }
}

void TaskEngine::applyFrame(const Frame &frame)
{
    // Detect active step change for accessibility announcement
    QString prevStepKey;
    QString prevStepSentence;
    for (const auto &dev : m_state.devices) {
        if (const JobInfo *act = findActiveJobForDevice(m_state, dev)) {
            for (const auto &s : act->steps) {
                if (s.state == u"active"_s) {
                    prevStepKey = u"%1:%2"_s.arg(act->id, s.key);
                    prevStepSentence = s.activeSentence;
                    break;
                }
            }
        }
    }

    m_state = TaskLogic::reduce(m_state, frame);
    m_state.viewerIsAdmin = m_viewerIsAdmin;

    for (const auto &dev : m_state.devices) {
        if (const JobInfo *act = findActiveJobForDevice(m_state, dev)) {
            for (const auto &s : act->steps) {
                if (s.state == u"active"_s) {
                    const QString curKey = u"%1:%2"_s.arg(act->id, s.key);
                    if (curKey != prevStepKey && curKey != m_lastAnnouncedKey) {
                        m_lastAnnouncedKey = curKey;
                        announce(s.activeSentence);
                    }
                    break;
                }
            }
        }
    }

    rebuildViewModels();
    syncClockTimer();
}

QJsonObject TaskEngine::loadSampleFixture(const QString &scenario) const
{
    QFile f(fixtureResourcePath(scenario));
    if (!f.open(QIODevice::ReadOnly))
        return {};
    return QJsonDocument::fromJson(f.readAll()).object();
}

void TaskEngine::startSample(const QString &scenario)
{
    stopLive();
    m_sampleTimer.stop();
    m_sampleMode = true;
    m_sampleScenario = scenario.isEmpty() ? u"swap"_s : scenario;
    m_loading = false;
    m_live = true;
    m_reconnecting = false;
    m_streamDown = false;
    m_fallbackMode = false;
    m_queueOff = false;
    m_queueNotConfigured = false;
    m_stale = false;
    m_viewerIsAdmin = true;

    m_sampleDoc = loadSampleFixture(m_sampleScenario);
    m_sampleEvents = m_sampleDoc.value(u"events"_s).toArray();
    Q_EMIT sampleModeChanged();
    Q_EMIT statusChanged();

    resetSampleCycle();
}

void TaskEngine::loadSampleAt(const QString &scenario, double offsetSeconds)
{
    stopLive();
    m_sampleTimer.stop();
    m_clockTimer.stop();
    m_sampleMode = true;
    m_sampleScenario = scenario.isEmpty() ? u"swap"_s : scenario;
    m_loading = false;
    m_live = true;
    m_reconnecting = false;
    m_streamDown = false;
    m_fallbackMode = false;
    m_queueOff = false;
    m_queueNotConfigured = false;
    m_stale = false;
    m_viewerIsAdmin = true;

    m_sampleDoc = loadSampleFixture(m_sampleScenario);
    m_sampleEvents = m_sampleDoc.value(u"events"_s).toArray();

    m_state = State{};
    m_state.viewerIsAdmin = true;
    if (m_sampleDoc.value(u"devices"_s).isArray())
        m_state = TaskLogic::reduce(m_state, {u"devices"_s, QJsonObject{{u"devices"_s, m_sampleDoc.value(u"devices"_s)}}});
    if (m_sampleDoc.value(u"jobs"_s).isArray())
        m_state = TaskLogic::reduce(m_state, {u"jobs"_s, QJsonObject{{u"jobs"_s, m_sampleDoc.value(u"jobs"_s)}}});
    if (m_sampleDoc.value(u"placements"_s).isArray())
        m_state = TaskLogic::reduce(m_state, {u"placements"_s, QJsonObject{{u"placements"_s, m_sampleDoc.value(u"placements"_s)}}});
    if (m_sampleDoc.value(u"config"_s).isObject())
        m_state = TaskLogic::reduce(m_state, {u"config"_s, m_sampleDoc.value(u"config"_s).toObject()});

    m_sampleBaseTs = m_sampleEvents.isEmpty()
                         ? 1765836000.0
                         : m_sampleEvents.at(0).toObject().value(u"ts"_s).toDouble(1765836000.0);
    m_sampleOffsetS = offsetSeconds;
    m_now = m_sampleBaseTs + offsetSeconds;
    m_sampleEventIndex = 0;

    for (int i = 0; i < m_sampleEvents.size(); ++i) {
        const QJsonObject ev = m_sampleEvents.at(i).toObject();
        const double off = ev.value(u"offset_s"_s).toDouble(0.0);
        if (off <= offsetSeconds + 1e-6) {
            m_state = TaskLogic::reduce(m_state, {u"event"_s, ev});
            m_sampleEventIndex = i + 1;
        }
    }

    Q_EMIT sampleModeChanged();
    Q_EMIT statusChanged();
    Q_EMIT clockChanged();
    rebuildViewModels();
}

void TaskEngine::resetSampleCycle()
{
    m_state = State{};
    m_state.viewerIsAdmin = true;
    if (m_sampleDoc.value(u"devices"_s).isArray())
        m_state = TaskLogic::reduce(m_state, {u"devices"_s, QJsonObject{{u"devices"_s, m_sampleDoc.value(u"devices"_s)}}});
    if (m_sampleDoc.value(u"jobs"_s).isArray())
        m_state = TaskLogic::reduce(m_state, {u"jobs"_s, QJsonObject{{u"jobs"_s, m_sampleDoc.value(u"jobs"_s)}}});
    if (m_sampleDoc.value(u"placements"_s).isArray())
        m_state = TaskLogic::reduce(m_state, {u"placements"_s, QJsonObject{{u"placements"_s, m_sampleDoc.value(u"placements"_s)}}});
    if (m_sampleDoc.value(u"config"_s).isObject())
        m_state = TaskLogic::reduce(m_state, {u"config"_s, m_sampleDoc.value(u"config"_s).toObject()});

    m_sampleBaseTs = m_sampleEvents.isEmpty()
                         ? wallNowSecs()
                         : m_sampleEvents.at(0).toObject().value(u"ts"_s).toDouble(wallNowSecs());
    m_now = m_sampleBaseTs;
    m_sampleOffsetS = 0.0;
    m_sampleEventIndex = 0;
    m_sampleCycleStartMs = QDateTime::currentMSecsSinceEpoch();

    // Immediately apply offset 0 events so initial frame is populated
    while (m_sampleEventIndex < m_sampleEvents.size()) {
        const QJsonObject ev = m_sampleEvents.at(m_sampleEventIndex).toObject();
        if (ev.value(u"offset_s"_s).toDouble(0.0) > 0.001)
            break;
        ++m_sampleEventIndex;
        m_state = TaskLogic::reduce(m_state, {u"event"_s, ev});
    }

    rebuildViewModels();
    syncClockTimer();
    scheduleNextSampleEvent();
}

void TaskEngine::scheduleNextSampleEvent()
{
    if (!m_sampleMode || m_sampleEvents.isEmpty())
        return;
    if (m_sampleEventIndex >= m_sampleEvents.size()) {
        // Rest 4 seconds at idle before looping cleanly
        m_sampleTimer.start(4000);
        return;
    }
    const double nextOff = m_sampleEvents.at(m_sampleEventIndex).toObject().value(u"offset_s"_s).toDouble(0.0);
    const double elapsed = (QDateTime::currentMSecsSinceEpoch() - m_sampleCycleStartMs) / 1000.0;
    const int waitMs = qMax(50, qRound((nextOff - elapsed) * 1000.0));
    m_sampleTimer.start(waitMs);
}

void TaskEngine::stopSample()
{
    if (!m_sampleMode)
        return;
    m_sampleTimer.stop();
    m_sampleMode = false;
    m_state = State{};
    m_now = wallNowSecs();
    Q_EMIT sampleModeChanged();
    Q_EMIT statusChanged();
    rebuildViewModels();
    if (m_running)
        startLive();
}

void TaskEngine::bumpToFront(const QString &jobId)
{
    if (!m_state.jobs.contains(jobId))
        return;
    const JobInfo target = m_state.jobs.value(jobId);
    const QList<JobInfo> peers = TaskLogic::orderedWaiting(m_state, target.device);
    const QJsonObject body = TaskLogic::bumpToFrontPayload(target, peers);

    // Snapshot only the mutated job/position fields so concurrent SSE frames are preserved on rollback.
    const int prevPriority = target.priority;
    QHash<QString, int> prevPositions;
    prevPositions.insert(jobId, target.position);

    // Optimistic reorder
    JobInfo &mut = m_state.jobs[jobId];
    mut.priority = body.value(u"priority"_s).toInt();
    mut.position = 1;
    for (auto it = m_state.jobs.begin(); it != m_state.jobs.end(); ++it) {
        if (it.key() != jobId && it->device == target.device && it->position >= 1
            && (it->status == u"queued"_s || it->status == u"blocked"_s)) {
            prevPositions.insert(it.key(), it->position);
            it->position += 1;
        }
    }
    const QString msg = u"Moved to the front of %1."_s.arg(TaskLogic::bandLabel(target.band));
    FeedEntry fe;
    fe.id = u"bump_%1_%2"_s.arg(jobId).arg(QDateTime::currentMSecsSinceEpoch());
    fe.ts = m_now;
    fe.text = u"You moved a task to the front"_s;
    fe.tone = u"neutral"_s;
    const QString optimisticFeedId = fe.id;
    m_state.feed.prepend(fe);
    clearActionError();
    announce(msg);
    rebuildViewModels();

    if (m_sampleMode || !client())
        return;

    client()->http(u"POST"_s, u"/api/gpu/jobs/%1/bump"_s.arg(jobId), {}, body)
        ->then(this, [this, jobId, prevPriority, prevPositions, optimisticFeedId](const Taos::Result &r) {
            if (r.ok())
                return;
            if (m_state.jobs.contains(jobId)) {
                JobInfo &cur = m_state.jobs[jobId];
                if (cur.status == u"queued"_s || cur.status == u"blocked"_s)
                    cur.priority = prevPriority;
            }
            for (auto it = prevPositions.cbegin(); it != prevPositions.cend(); ++it) {
                if (m_state.jobs.contains(it.key())) {
                    JobInfo &cur = m_state.jobs[it.key()];
                    if (cur.status == u"queued"_s || cur.status == u"blocked"_s)
                        cur.position = it.value();
                }
            }
            m_state.feed.removeIf([&](const FeedEntry &e) { return e.id == optimisticFeedId; });
            if (r.error.httpStatus() == 403)
                setActionError(jobId, u"You can only move your own tasks."_s);
            else if (r.error.httpStatus() == 409)
                setActionError(jobId, u"This task already started."_s);
            else
                setActionError(jobId, r.error.userMessage());
            rebuildViewModels();
        });
}

void TaskEngine::changeBand(const QString &jobId, int band)
{
    if (!m_state.jobs.contains(jobId))
        return;
    const JobInfo &orig = m_state.jobs[jobId];
    const int prevBand = orig.band;
    const bool prevHasBand = orig.hasBand;
    const int prevPosition = orig.position;

    m_state.jobs[jobId].band = band;
    m_state.jobs[jobId].hasBand = true;
    m_state.jobs[jobId].position = -1;
    clearActionError();
    rebuildViewModels();

    if (m_sampleMode || !client())
        return;
    const QJsonObject body = TaskLogic::changeBandPayload(band);
    client()->http(u"POST"_s, u"/api/gpu/jobs/%1/bump"_s.arg(jobId), {}, body)
        ->then(this, [this, jobId, prevBand, prevHasBand, prevPosition](const Taos::Result &r) {
            if (r.ok())
                return;
            if (m_state.jobs.contains(jobId)) {
                JobInfo &cur = m_state.jobs[jobId];
                if (cur.status == u"queued"_s || cur.status == u"blocked"_s) {
                    cur.band = prevBand;
                    cur.hasBand = prevHasBand;
                    cur.position = prevPosition;
                }
            }
            if (r.error.httpStatus() == 403)
                setActionError(jobId, u"You can only move your own tasks."_s);
            else if (r.error.httpStatus() == 409)
                setActionError(jobId, u"This task already started."_s);
            else
                setActionError(jobId, r.error.userMessage());
            rebuildViewModels();
        });
}

void TaskEngine::cancelTask(const QString &jobId)
{
    if (!m_state.jobs.contains(jobId))
        return;
    const JobInfo target = m_state.jobs.value(jobId);
    const QString prevStatus = target.status;
    const double prevFinishedAt = target.finishedAt;

    m_state.jobs[jobId].status = u"cancelled"_s;
    m_state.jobs[jobId].finishedAt = m_now;
    FeedEntry fe;
    fe.id = u"cancel_%1_%2"_s.arg(jobId).arg(QDateTime::currentMSecsSinceEpoch());
    fe.ts = m_now;
    fe.text = u"Task cancelled"_s;
    fe.tone = u"neutral"_s;
    const QString optimisticFeedId = fe.id;
    m_state.feed.prepend(fe);
    clearActionError();
    announce(u"Task cancelled."_s);
    rebuildViewModels();

    if (m_sampleMode || !client())
        return;
    client()->http(u"DELETE"_s, TaskLogic::cancelPath(target))
        ->then(this, [this, jobId, prevStatus, prevFinishedAt, optimisticFeedId](const Taos::Result &r) {
            if (r.ok())
                return;
            if (m_state.jobs.contains(jobId)) {
                JobInfo &cur = m_state.jobs[jobId];
                if (cur.status == u"cancelled"_s) {
                    cur.status = prevStatus;
                    cur.finishedAt = prevFinishedAt;
                }
            }
            m_state.feed.removeIf([&](const FeedEntry &e) { return e.id == optimisticFeedId; });
            if (r.error.httpStatus() == 403)
                setActionError(jobId, u"You can only cancel your own tasks."_s);
            else if (r.error.httpStatus() == 409)
                setActionError(jobId, u"This task already started."_s);
            else
                setActionError(jobId, r.error.userMessage());
            rebuildViewModels();
        });
}

void TaskEngine::retryTask(const QString &jobId)
{
    if (!m_state.jobs.contains(jobId))
        return;
    const JobInfo target = m_state.jobs.value(jobId);
    clearActionError();
    if (m_sampleMode || !client())
        return;
    client()->http(u"POST"_s, u"/api/images/generate"_s, {}, TaskLogic::retryImagePayload(target))
        ->then(this, [this, jobId](const Taos::Result &r) {
            if (!r.ok()) {
                setActionError(jobId, r.error.userMessage());
                return;
            }
            fetchJobs();
        });
}

void TaskEngine::savePlacement(const QString &kind, const QString &id,
                               bool anyCard, const QStringList &gpus, int ramLimitMib)
{
    clearSaveError();
    const QJsonObject body = TaskLogic::placementPayload(anyCard, gpus, ramLimitMib);

    auto applyLocal = [&]() {
        bool updated = false;
        for (auto &p : m_state.placements) {
            if (p.kind == kind && p.id == id) {
                p.anyCard = anyCard || gpus.isEmpty();
                p.gpus = p.anyCard ? QStringList{} : gpus;
                p.ramLimitMib = ramLimitMib;
                updated = true;
                break;
            }
        }
        if (!updated) {
            PlacementRecord p;
            p.kind = kind;
            p.id = id;
            p.name = id;
            p.anyCard = anyCard || gpus.isEmpty();
            p.gpus = p.anyCard ? QStringList{} : gpus;
            p.ramLimitMib = ramLimitMib;
            m_state.placements.append(p);
        }
        rebuildViewModels();
    };

    if (m_sampleMode || !client()) {
        applyLocal();
        return;
    }

    const QString path = u"/api/gpu/placement/%1/%2"_s.arg(
        QString::fromUtf8(QUrl::toPercentEncoding(kind)),
        QString::fromUtf8(QUrl::toPercentEncoding(id)));
    client()->http(u"PUT"_s, path, {}, body)->then(this, [this, applyLocal](const Taos::Result &r) {
        if (!r.ok()) {
            setSaveError(u"That setting was not accepted: %1."_s.arg(r.error.message().isEmpty()
                                                                         ? r.error.userMessage()
                                                                         : r.error.message()));
            return;
        }
        applyLocal();
        fetchPlacements();
    });
}

void TaskEngine::resetPlacement(const QString &kind, const QString &id)
{
    clearSaveError();
    if (m_sampleMode || !client()) {
        for (auto &p : m_state.placements) {
            if (p.kind == kind && p.id == id) {
                p.anyCard = true;
                p.gpus.clear();
                p.ramLimitMib = -1;
            }
        }
        rebuildViewModels();
        return;
    }
    const QString path = u"/api/gpu/placement/%1/%2"_s.arg(
        QString::fromUtf8(QUrl::toPercentEncoding(kind)),
        QString::fromUtf8(QUrl::toPercentEncoding(id)));
    client()->http(u"DELETE"_s, path)->then(this, [this](const Taos::Result &r) {
        if (!r.ok()) {
            setSaveError(u"That setting was not accepted: %1."_s.arg(r.error.message()));
            return;
        }
        fetchPlacements();
    });
}

void TaskEngine::saveConfig(const QVariantMap &cfg)
{
    clearSaveError();
    QJsonObject body;
    if (cfg.contains(u"agingAfterS"_s)) body.insert(u"aging_after_s"_s, cfg.value(u"agingAfterS"_s).toInt());
    if (cfg.contains(u"agingAfterMaintenanceS"_s)) body.insert(u"aging_after_maintenance_s"_s, cfg.value(u"agingAfterMaintenanceS"_s).toInt());
    if (cfg.contains(u"maxWaitS"_s)) body.insert(u"max_wait_s"_s, cfg.value(u"maxWaitS"_s).toInt());
    if (cfg.contains(u"bundleMaxJobs"_s)) body.insert(u"bundle_max_jobs"_s, cfg.value(u"bundleMaxJobs"_s).toInt());
    if (cfg.contains(u"bundleMaxS"_s)) body.insert(u"bundle_max_s"_s, cfg.value(u"bundleMaxS"_s).toInt());
    if (cfg.contains(u"baselineMarginMb"_s)) body.insert(u"baseline_margin_mb"_s, cfg.value(u"baselineMarginMb"_s).toInt());
    if (cfg.contains(u"gpuImageEngine"_s)) body.insert(u"gpu_image_engine"_s, cfg.value(u"gpuImageEngine"_s).toString());

    if (m_sampleMode || !client()) {
        m_state.config = TaskLogic::normaliseConfig(body);
        if (m_sampleDoc.value(u"config"_s).toObject().value(u"image_engines"_s).isArray()) {
            m_state.config.imageEngines.clear();
            for (const QJsonValue &v : m_sampleDoc.value(u"config"_s).toObject().value(u"image_engines"_s).toArray())
                m_state.config.imageEngines.append(v.toString());
        }
        rebuildViewModels();
        return;
    }

    client()->http(u"PUT"_s, u"/api/gpu/queue/config"_s, {}, body)->then(this, [this](const Taos::Result &r) {
        if (!r.ok()) {
            setSaveError(u"That setting was not accepted: %1."_s.arg(r.error.message().isEmpty()
                                                                         ? r.error.userMessage()
                                                                         : r.error.message()));
            return;
        }
        fetchConfig();
    });
}

QVariantMap TaskEngine::stepToVariant(const TimelineStep &s, const QString &engine) const
{
    double elapsed = -1.0;
    double prevDuration = -1.0;
    double progress = -1.0;
    QString durationText;

    if (s.state == u"done"_s) {
        durationText = s.durationS >= 0.0 ? TaskLogic::formatDuration(s.durationS) : QString{};
    } else if (s.state == u"active"_s) {
        elapsed = (s.startedAt > 0.0 && m_now >= s.startedAt) ? (m_now - s.startedAt) : 0.0;
        durationText = TaskLogic::formatDuration(elapsed);
        const QString histKey = u"%1:%2"_s.arg(engine, s.key);
        if (m_state.stepDurationHistory.contains(histKey)) {
            prevDuration = m_state.stepDurationHistory.value(histKey);
            if (prevDuration > 0.5)
                progress = std::min(0.95, elapsed / prevDuration);
        }
    }

    return QVariantMap{
        {u"key"_s, s.key},
        {u"label"_s, s.label},
        {u"activeSentence"_s, s.activeSentence},
        {u"doneLabel"_s, s.doneLabel},
        {u"state"_s, s.state},
        {u"durationS"_s, s.durationS},
        {u"durationText"_s, durationText},
        {u"elapsedS"_s, elapsed},
        {u"prevDurationS"_s, prevDuration},
        {u"estimateText"_s, prevDuration > 0.5 ? u"about %1"_s.arg(TaskLogic::formatDuration(prevDuration)) : QString{}},
        {u"progress"_s, progress},
        {u"note"_s, s.note},
    };
}

QVariantMap TaskEngine::jobToVariant(const JobInfo &j, bool includeDetails) const
{
    QVariantList stepList;
    QString activeSentence;
    QString activeStepLabel;
    double activeElapsed = 0.0;
    double activeProgress = -1.0;
    QString activeEstimate;

    for (const auto &s : j.steps) {
        const QVariantMap sm = stepToVariant(s, j.engine);
        stepList.append(sm);
        if (s.state == u"active"_s) {
            activeSentence = s.activeSentence;
            activeStepLabel = s.label;
            activeElapsed = sm.value(u"elapsedS"_s).toDouble();
            activeProgress = sm.value(u"progress"_s).toDouble();
            activeEstimate = sm.value(u"estimateText"_s).toString();
        }
    }

    QString cardName;
    for (const auto &d : m_state.devices) {
        if (d.uuid == j.device || QString::number(d.index) == j.device) {
            cardName = TaskLogic::shortCardName(d);
            break;
        }
    }

    const PlainFailure pf = j.status == u"failed"_s ? TaskLogic::plainFailure(j.error) : PlainFailure{};
    const double totalDuration = (j.finishedAt > 0.0 && j.createdAt > 0.0 && j.finishedAt >= j.createdAt)
                                     ? (j.finishedAt - j.createdAt)
                                     : ((j.startedAt > 0.0 && m_now >= j.startedAt) ? (m_now - j.startedAt) : 0.0);

    QVariantMap m{
        {u"id"_s, j.id},
        {u"kind"_s, j.kind},
        {u"status"_s, j.status},
        {u"title"_s, TaskLogic::displayJobTitle(j)},
        {u"prompt"_s, j.prompt},
        {u"size"_s, j.size},
        {u"band"_s, j.band},
        {u"hasBand"_s, j.hasBand},
        {u"bandLabel"_s, j.hasBand ? TaskLogic::bandLabel(j.band) : QString{}},
        {u"bandGlyph"_s, j.hasBand ? TaskLogic::bandGlyph(j.band) : QString{}},
        {u"aged"_s, j.aged},
        {u"priority"_s, j.priority},
        {u"position"_s, j.position},
        {u"device"_s, j.device},
        {u"cardName"_s, cardName},
        {u"engine"_s, j.engine},
        {u"model"_s, j.model},
        {u"requester"_s, TaskLogic::displayRequester(j)},
        {u"mine"_s, j.mine},
        {u"canAct"_s, TaskLogic::canActOnJob(j, m_viewerIsAdmin)},
        {u"chatRef"_s, j.chatRef},
        {u"error"_s, j.error},
        {u"plainFailure"_s, pf.sentence},
        {u"failureAction"_s, pf.action},
        {u"blockedReason"_s, j.blockedReason},
        {u"blockedFatal"_s, j.blockedFatal},
        {u"resultUrl"_s, j.resultUrl},
        {u"createdAt"_s, j.createdAt},
        {u"startedAt"_s, j.startedAt},
        {u"finishedAt"_s, j.finishedAt},
        {u"updatedAt"_s, j.updatedAt},
        {u"waitText"_s, TaskLogic::formatWaitTime(std::max(0.0, m_now - j.createdAt))},
        {u"durationText"_s, TaskLogic::formatDuration(totalDuration)},
        {u"hadSwap"_s, j.hadSwap},
        {u"activeSentence"_s, activeSentence},
        {u"activeStepLabel"_s, activeStepLabel},
        {u"activeElapsedText"_s, TaskLogic::formatDuration(activeElapsed)},
        {u"activeProgress"_s, activeProgress},
        {u"activeEstimate"_s, activeEstimate},
        {u"steps"_s, stepList},
    };

    if (includeDetails) {
        QVariantList rawEvents;
        for (const auto &ev : j.events) {
            rawEvents.append(QVariantMap{
                {u"id"_s, ev.id},
                {u"time"_s, formatClockTime(ev.ts)},
                {u"state"_s, ev.state},
                {u"detail"_s, QString::fromUtf8(QJsonDocument(ev.detail).toJson(QJsonDocument::Compact))},
            });
        }
        m.insert(u"rawEvents"_s, rawEvents);
    }
    return m;
}

QVariantMap TaskEngine::jobById(const QString &jobId) const
{
    if (!m_state.jobs.contains(jobId))
        return {};
    return jobToVariant(m_state.jobs.value(jobId), true);
}

QString TaskEngine::placementEffect(const QString &subjectName, bool anyCard,
                                    const QStringList &selectedIds) const
{
    return TaskLogic::placementEffectSentence(subjectName, anyCard, selectedIds, m_state.devices);
}

QString TaskEngine::formatWait(double createdAt) const
{
    return TaskLogic::formatWaitTime(std::max(0.0, m_now - createdAt));
}

QString TaskEngine::formatDuration(double seconds) const
{
    return TaskLogic::formatDuration(seconds);
}

void TaskEngine::clearActionError()
{
    if (m_actionError.isEmpty() && m_actionErrorJobId.isEmpty())
        return;
    m_actionError.clear();
    m_actionErrorJobId.clear();
    Q_EMIT actionErrorChanged();
}

void TaskEngine::clearSaveError()
{
    if (m_saveError.isEmpty())
        return;
    m_saveError.clear();
    Q_EMIT saveErrorChanged();
}

void TaskEngine::setActionError(const QString &jobId, const QString &message)
{
    m_actionErrorJobId = jobId;
    m_actionError = message;
    Q_EMIT actionErrorChanged();
}

void TaskEngine::setSaveError(const QString &message)
{
    m_saveError = message;
    Q_EMIT saveErrorChanged();
}

void TaskEngine::announce(const QString &text)
{
    if (text.isEmpty() || text == m_announcement)
        return;
    m_announcement = text;
    Q_EMIT announcementChanged();
}

void TaskEngine::markFresh()
{
    m_stale = false;
    m_staleSince.clear();
}

void TaskEngine::markStale()
{
    if (!m_stale) {
        m_stale = true;
        m_staleSince = formatShortTime(m_now);
    }
}

void TaskEngine::syncClockTimer()
{
    const bool needTick = m_windowVisible && !m_reconnecting && (m_activeCount > 0 || m_waitingCount > 0);
    if (needTick && !m_clockTimer.isActive())
        m_clockTimer.start();
    else if (!needTick && m_clockTimer.isActive())
        m_clockTimer.stop();
}

void TaskEngine::rebuildViewModels()
{
    QVariantList lanesOut;
    int activeTotal = 0;
    int waitingTotal = 0;

    for (const auto &dev : m_state.devices) {
        const JobInfo *active = findActiveJobForDevice(m_state, dev);
        if (active)
            ++activeTotal;

        const QList<JobInfo> waiting = TaskLogic::orderedWaiting(m_state, dev.uuid);
        waitingTotal += waiting.size();

        QVariantList resList;
        double residentSum = 0.0;
        bool residentReloading = false;
        for (const auto &r : dev.residents) {
            if (r.vramMb > 0.0 && r.state == u"ready"_s)
                residentSum += r.vramMb;
            if (r.state == u"loading"_s)
                residentReloading = true;

            QString line1;
            QString line2;
            QString glyph;
            QString tone = u"neutral"_s;
            if (r.state == u"ready"_s) {
                glyph = u"check-circle"_s;
                tone = u"success"_s;
                line1 = !r.model.isEmpty() ? u"%1 \u00b7 %2"_s.arg(r.label, r.model) : r.label;
                if (r.vramMb > 0.0)
                    line2 = u"Ready \u00b7 Using %1 GB"_s.arg(QString::number(r.vramMb / 1024.0, 'f', 1));
                else
                    line2 = u"Ready"_s;
            } else if (r.state == u"loading"_s) {
                glyph = u"refresh"_s;
                tone = u"accent"_s;
                line1 = u"%1 \u00b7 Waking up"_s.arg(r.label);
                line2 = r.etaS > 0 ? u"About %1 s to go"_s.arg(r.etaS) : u"Returning to this card"_s;
            } else if (r.state == u"unloading"_s) {
                glyph = u"circle-dashed"_s;
                tone = u"neutral"_s;
                line1 = u"%1 \u00b7 Stepping aside for a task"_s.arg(r.label);
            } else if (r.state == u"held"_s) {
                glyph = u"clock"_s;
                tone = u"warning"_s;
                line1 = r.etaS > 0
                            ? u"%1 \u00b7 Resting while an image is made. Back in about %2 s."_s.arg(r.label).arg(r.etaS)
                            : u"%1 \u00b7 Resting while an image is made."_s.arg(r.label);
                if (r.waiting == 1)
                    line2 = u"1 chat is waiting for it"_s;
                else if (r.waiting > 1)
                    line2 = u"%1 chats are waiting for it"_s.arg(r.waiting);
                else
                    line2 = u"Chats to %1 wait and answer when it is back."_s.arg(r.label);
            } else if (r.state == u"failed"_s) {
                glyph = u"alert"_s;
                tone = u"danger"_s;
                line1 = u"%1 did not come back"_s.arg(r.label);
                line2 = u"Open %1 to start it again."_s.arg(r.label);
            } else {
                glyph = u"check-circle"_s;
                line1 = r.label;
            }

            resList.append(QVariantMap{
                {u"engine"_s, r.engine},
                {u"label"_s, r.label},
                {u"model"_s, r.model},
                {u"vramMb"_s, r.vramMb},
                {u"state"_s, r.state},
                {u"glyph"_s, glyph},
                {u"tone"_s, tone},
                {u"line1"_s, line1},
                {u"line2"_s, line2},
                {u"etaS"_s, r.etaS},
                {u"waiting"_s, r.waiting},
            });
        }

        double residentMb = 0.0;
        double taskMb = 0.0;
        double reservedMb = 0.0;
        double otherMb = 0.0;
        if (dev.memoryKnown) {
            if (residentReloading) {
                residentMb = dev.usedMb;
            } else {
                residentMb = std::min(dev.usedMb, residentSum);
                const double rem = std::max(0.0, dev.usedMb - residentMb);
                if (active)
                    taskMb = rem;
                else
                    otherMb = rem;
            }
            if (dev.reservedMb > 0.0) {
                const double remainingCap = std::max(0.0, dev.totalMb - (residentMb + taskMb + otherMb));
                reservedMb = std::min(dev.reservedMb, remainingCap);
            }
        }

        // Per-occupant memory breakdown for the "On this card" tile
        QVariantList memBreakdown;
        if (dev.memoryKnown && dev.totalMb > 0.0) {
            if (residentMb > 50.0) {
                const QString resName = !dev.residents.isEmpty() && !dev.residents.first().label.isEmpty()
                                            ? dev.residents.first().label : u"Resident"_s;
                memBreakdown.append(QVariantMap{
                    {u"label"_s, resName},
                    {u"gbText"_s, u"%1 GB"_s.arg(QString::number(residentMb / 1024.0, 'f', 1))},
                    {u"kind"_s, u"resident"_s},
                });
            }
            if (taskMb > 50.0) {
                memBreakdown.append(QVariantMap{
                    {u"label"_s, u"Active task"_s},
                    {u"gbText"_s, u"%1 GB"_s.arg(QString::number(taskMb / 1024.0, 'f', 1))},
                    {u"kind"_s, u"task"_s},
                });
            }
            if (reservedMb > 50.0) {
                memBreakdown.append(QVariantMap{
                    {u"label"_s, u"Reserved for incoming task"_s},
                    {u"gbText"_s, u"%1 GB"_s.arg(QString::number(reservedMb / 1024.0, 'f', 1))},
                    {u"kind"_s, u"reserved"_s},
                });
            }
            if (otherMb > 50.0) {
                memBreakdown.append(QVariantMap{
                    {u"label"_s, u"Other"_s},
                    {u"gbText"_s, u"%1 GB"_s.arg(QString::number(otherMb / 1024.0, 'f', 1))},
                    {u"kind"_s, u"other"_s},
                });
            }
            const double freeLeft = std::max(0.0, dev.totalMb - (residentMb + taskMb + reservedMb + otherMb));
            memBreakdown.append(QVariantMap{
                {u"label"_s, u"Available"_s},
                {u"gbText"_s, u"%1 GB"_s.arg(QString::number(freeLeft / 1024.0, 'f', 1))},
                {u"kind"_s, u"free"_s},
            });
        }

        QVariantList waitList;
        for (int i = 0; i < waiting.size(); ++i) {
            QVariantMap jm = jobToVariant(waiting.at(i), false);
            jm.insert(u"displayPosition"_s, waiting.at(i).position > 0 ? waiting.at(i).position : (i + 1));
            waitList.append(jm);
        }

        bool hasProblem = false;
        if (active) {
            for (const auto &s : active->steps) {
                if (s.state == u"failed"_s || s.state == u"problem"_s)
                    hasProblem = true;
            }
        }
        for (const auto &r : dev.residents) {
            if (r.state == u"failed"_s)
                hasProblem = true;
        }

        lanesOut.append(QVariantMap{
            {u"uuid"_s, dev.uuid},
            {u"index"_s, dev.index},
            {u"name"_s, dev.name},
            {u"shortName"_s, TaskLogic::shortCardName(dev)},
            {u"connected"_s, dev.connected},
            {u"memoryKnown"_s, dev.memoryKnown},
            {u"totalMb"_s, dev.totalMb},
            {u"usedMb"_s, dev.usedMb},
            {u"freeMb"_s, dev.freeMb},
            {u"residentMb"_s, residentMb},
            {u"taskMb"_s, taskMb},
            {u"reservedMb"_s, reservedMb},
            {u"otherMb"_s, otherMb},
            {u"memoryBreakdown"_s, memBreakdown},
            {u"memoryLine"_s, TaskLogic::formatMemoryLine(dev)},
            {u"temperatureC"_s, dev.temperatureC},
            {u"tempTone"_s, tempToneFor(dev.temperatureC)},
            {u"powerW"_s, dev.powerW},
            {u"powerLimitW"_s, dev.powerLimitW},
            {u"utilizationPct"_s, dev.utilizationPct},
            {u"laneSentence"_s, TaskLogic::laneSentence(dev, active, m_now)},
            {u"hasActive"_s, active != nullptr},
            {u"hasProblem"_s, hasProblem},
            {u"activeJob"_s, active ? jobToVariant(*active, false) : QVariantMap{}},
            {u"residents"_s, resList},
            {u"waiting"_s, waitList},
            {u"waitingCount"_s, waiting.size()},
        });
    }

    // Waiting for any card
    const QList<JobInfo> anyCard = TaskLogic::waitingWithoutDevice(m_state);
    waitingTotal += anyCard.size();
    QVariantList anyOut;
    for (int i = 0; i < anyCard.size(); ++i) {
        QVariantMap jm = jobToVariant(anyCard.at(i), false);
        jm.insert(u"displayPosition"_s, anyCard.at(i).position > 0 ? anyCard.at(i).position : (i + 1));
        anyOut.append(jm);
    }

    // All jobs sorted newest/active first for Tasks view
    QList<JobInfo> allList = m_state.jobs.values();
    std::sort(allList.begin(), allList.end(), [](const JobInfo &a, const JobInfo &b) {
        auto rank = [](const QString &s) {
            if (s == u"running"_s || s == u"starting"_s) return 0;
            if (s == u"queued"_s || s == u"blocked"_s) return 1;
            if (s == u"failed"_s) return 2;
            return 3;
        };
        if (rank(a.status) != rank(b.status))
            return rank(a.status) < rank(b.status);
        if (a.updatedAt != b.updatedAt)
            return a.updatedAt > b.updatedAt;
        return a.createdAt > b.createdAt;
    });
    QVariantList allOut;
    for (const auto &j : allList)
        allOut.append(jobToVariant(j, false));

    // Priorities view: grouped bands 0..4 or flat list
    const QList<JobInfo> allWaiting = TaskLogic::orderedWaiting(m_state);
    const bool hasBands = TaskLogic::hasBandMetadata(allWaiting);
    QVariantList bandsOut;
    if (hasBands) {
        for (int b = 0; b <= 4; ++b) {
            QVariantList bJobs;
            for (int i = 0; i < allWaiting.size(); ++i) {
                const auto &j = allWaiting.at(i);
                if (j.hasBand && j.band == b) {
                    QVariantMap jm = jobToVariant(j, false);
                    jm.insert(u"displayPosition"_s, j.position > 0 ? j.position : (i + 1));
                    bJobs.append(jm);
                }
            }
            if (!bJobs.isEmpty()) {
                bandsOut.append(QVariantMap{
                    {u"band"_s, b},
                    {u"label"_s, TaskLogic::bandLabel(b)},
                    {u"glyph"_s, TaskLogic::bandGlyph(b)},
                    {u"subtitle"_s, TaskLogic::bandSubtitle(b)},
                    {u"count"_s, bJobs.size()},
                    {u"jobs"_s, bJobs},
                });
            }
        }
    }
    QVariantList flatOut;
    for (int i = 0; i < allWaiting.size(); ++i) {
        QVariantMap jm = jobToVariant(allWaiting.at(i), false);
        jm.insert(u"displayPosition"_s, allWaiting.at(i).position > 0 ? allWaiting.at(i).position : (i + 1));
        flatOut.append(jm);
    }

    // Activity feed
    QVariantList feedOut;
    for (const auto &f : m_state.feed) {
        feedOut.append(QVariantMap{
            {u"id"_s, f.id},
            {u"ts"_s, f.ts},
            {u"timeText"_s, formatClockTime(f.ts)},
            {u"text"_s, f.text},
            {u"cardName"_s, f.cardName},
            {u"tone"_s, f.tone},
        });
    }

    // Placements
    QVariantList placeOut;
    for (const auto &p : m_state.placements) {
        placeOut.append(QVariantMap{
            {u"kind"_s, p.kind},
            {u"id"_s, p.id},
            {u"name"_s, p.name},
            {u"anyCard"_s, p.anyCard},
            {u"gpus"_s, p.gpus},
            {u"ramLimitMib"_s, p.ramLimitMib},
            {u"subtitle"_s, TaskLogic::placementShortSubtitle(p.anyCard, p.gpus, m_state.devices)},
        });
    }

    // Config (only include numeric keys reported by the controller; never fabricate defaults)
    QVariantMap cfgOut{
        {u"gpuImageEngine"_s, m_state.config.gpuImageEngine},
        {u"imageEngines"_s, m_state.config.imageEngines},
    };
    if (m_state.config.agingAfterS >= 0) cfgOut.insert(u"agingAfterS"_s, m_state.config.agingAfterS);
    if (m_state.config.agingAfterMaintenanceS >= 0) cfgOut.insert(u"agingAfterMaintenanceS"_s, m_state.config.agingAfterMaintenanceS);
    if (m_state.config.maxWaitS >= 0) cfgOut.insert(u"maxWaitS"_s, m_state.config.maxWaitS);
    if (m_state.config.bundleMaxJobs >= 0) cfgOut.insert(u"bundleMaxJobs"_s, m_state.config.bundleMaxJobs);
    if (m_state.config.bundleMaxS >= 0) cfgOut.insert(u"bundleMaxS"_s, m_state.config.bundleMaxS);
    if (m_state.config.baselineMarginMb >= 0) cfgOut.insert(u"baselineMarginMb"_s, m_state.config.baselineMarginMb);

    // Header summary (Section 5.6 exact copy)
    const int nCards = m_state.devices.size();
    QString summary;
    if (nCards == 0) {
        summary = u"No graphics card found"_s;
    } else if (activeTotal == 0 && waitingTotal == 0) {
        summary = u"All quiet. Your graphics cards are ready."_s;
    } else {
        const QString cardWord = (nCards == 1) ? u"1 graphics card"_s : u"%1 graphics cards"_s.arg(nCards);
        const QString runWord = (activeTotal == 1) ? u"1 task running"_s : u"%1 tasks running"_s.arg(activeTotal);
        summary = u"%1 \u00b7 %2 \u00b7 %3 waiting"_s.arg(cardWord, runWord).arg(waitingTotal);
    }

    m_lanes = lanesOut;
    m_waitingAnyCard = anyOut;
    m_allJobs = allOut;
    m_priorities = QVariantMap{
        {u"hasBands"_s, hasBands},
        {u"bands"_s, bandsOut},
        {u"flatJobs"_s, flatOut},
        {u"empty"_s, allWaiting.isEmpty()},
    };
    m_feed = feedOut;
    m_placements = placeOut;
    m_config = cfgOut;
    m_activeCount = activeTotal;
    m_waitingCount = waitingTotal;
    m_headerSummary = summary;

    Q_EMIT dataChanged();
}

} // namespace Taos::TaskApp
