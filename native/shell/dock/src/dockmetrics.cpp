// SPDX-License-Identifier: AGPL-3.0-or-later
#include "dockmetrics.h"

#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <cmath>

#include "controllerrequest.h"
#include "desktopcreds.h"

using namespace Qt::StringLiterals;

namespace {
constexpr int kHistoryMax = 12;
}  // namespace

DockMetrics::DockMetrics(const QDBusConnection &bus, QObject *parent)
    : QObject(parent),
      m_lockWatch(bus, 5000, this),
      m_runtimeDir(qEnvironmentVariable("XDG_RUNTIME_DIR")) {
    connect(&m_local, &LocalStats::changed, this, &DockMetrics::onLocalChanged);
    connect(&m_local, &LocalStats::disksChanged, this, &DockMetrics::onDisksChanged);
    m_controllerTimer.setInterval(kControllerPollMs);
    connect(&m_controllerTimer, &QTimer::timeout, this, &DockMetrics::pollController);
    m_limitsTimer.setSingleShot(true);
    connect(&m_limitsTimer, &QTimer::timeout, this, &DockMetrics::refreshLimits);

    connect(&m_lockWatch, &Taos::Pairing::LockWatch::lockedChanged, this, &DockMetrics::setLocked);
    m_locked = m_lockWatch.locked();
    m_lockWatch.start();
}

void DockMetrics::setVisible(bool visible) {
    if (m_visible == visible) return;
    m_visible = visible;
    syncActive();
}

void DockMetrics::setLocked(bool locked) {
    if (m_locked == locked) return;
    m_locked = locked;
    if (locked) m_agentMoods.clear();   // names are not kept behind a lock screen
    syncActive();
}

void DockMetrics::syncActive() {
    const bool on = active();
    m_local.setActive(on);
    if (on) {
        if (!m_limitPlans.isEmpty()) refreshLimits();   // what passed while hidden or locked is not shown
        if (!m_disableController) {
            pollController();
            if (!m_controllerTimer.isActive()) m_controllerTimer.start();
        }
    } else {
        m_controllerTimer.stop();
        m_limitsTimer.stop();
    }
}

QString DockMetrics::formatBytes(double b) {
    if (b < 0) return {};
    const char *units[] = {"B", "KB", "MB", "GB", "TB", "PB"};
    int i = 0;
    while (b >= 1000.0 && i < 5) {
        b /= 1000.0;
        ++i;
    }
    const int decimals = (i >= 3 && b < 100.0) ? 1 : 0;
    return QString::number(b, 'f', decimals) + QLatin1Char(' ') + QLatin1String(units[i]);
}

QVariantList DockMetrics::capAgentSquares(const QVariantList &states) {
    QVariantList working;
    QVariantList idle;
    working.reserve(std::min(int(states.size()), kMaxAgentSquares));
    idle.reserve(std::min(int(states.size()), kMaxAgentSquares));
    for (const QVariant &v : states) {
        if (v.toBool()) {
            if (working.size() < kMaxAgentSquares) working.append(true);
        } else {
            idle.append(false);
        }
    }
    for (const QVariant &v : idle) {
        if (working.size() >= kMaxAgentSquares) break;
        working.append(v);
    }
    return working;
}

void DockMetrics::onLocalChanged() {
    bool dirty = false;
    const double cpu = m_local.cpuPercent();
    if (cpu >= 0.0) {
        const int pct = qBound(0, int(std::lround(cpu)), 100);
        if (!m_cpuAvailable || m_cpuPercent != pct) dirty = true;
        m_cpuAvailable = true;
        m_cpuPercent = pct;
        m_cpuHistory.append(pct);
        while (m_cpuHistory.size() > kHistoryMax) m_cpuHistory.removeFirst();
        dirty = true;
    } else if (m_cpuAvailable) {
        m_cpuAvailable = false;
        m_cpuHistory.clear();
        dirty = true;
    }

    const double used = m_local.memUsedBytes();
    const double total = m_local.memTotalBytes();
    if (used >= 0.0 && total > 0.0) {
        const int pct = qBound(0, int(std::lround(100.0 * used / total)), 100);
        const QString txt = formatBytes(used);
        if (!m_memoryAvailable || m_memoryPercent != pct || m_memoryUsedText != txt) {
            m_memoryAvailable = true;
            m_memoryPercent = pct;
            m_memoryUsedText = txt;
            dirty = true;
        }
    } else if (m_memoryAvailable) {
        m_memoryAvailable = false;
        m_memoryUsedText.clear();
        dirty = true;
    }

    if (dirty) {
        emit changed();
        checkLayoutChange();
    }
}

void DockMetrics::checkLayoutChange() {
    const QStringList avail = availableIds();
    const int ac = m_agentStates.size();
    if (avail == m_lastAvail && ac == m_lastAgentCount) return;
    m_lastAvail = avail;
    m_lastAgentCount = ac;
    emit availabilityChanged();
}

void DockMetrics::onDisksChanged() {
    const QVariantList disks = m_local.disks();
    if (disks.isEmpty()) {
        if (m_diskAvailable) {
            m_diskAvailable = false;
            m_diskFreeText.clear();
            emit changed();
            checkLayoutChange();
        }
        return;
    }
    const QVariantMap root = disks.first().toMap();
    const double total = root.value(u"total"_s).toDouble();
    const double used = root.value(u"used"_s).toDouble();
    const double freeBytes = std::max(0.0, total - used);
    const QString txt = formatBytes(freeBytes);
    if (!m_diskAvailable || m_diskFreeText != txt) {
        m_diskAvailable = true;
        m_diskFreeText = txt;
        emit changed();
        checkLayoutChange();
    }
}

void DockMetrics::pollController() {
    if (m_disableController || !active()) return;
    const auto creds = Taos::Shell::readCredentials(m_runtimeDir);
    if (!creds.valid()) {
        dropLimits();
        dropAgents();
        return;
    }
    fetchAgents(creds.baseUrl, creds.session, creds.userAgent);
    fetchLimits(creds.baseUrl, creds.session, creds.userAgent);
}

void DockMetrics::clearAgents() {
    m_agentMoods.clear();
    m_agentsWaiting = 0;
    if (!m_agentsAvailable) return;
    m_agentsAvailable = false;
    m_agentsWorking = 0;
    m_agentStates.clear();
    emit changed();
    checkLayoutChange();
}

void DockMetrics::dropAgents() {
    dropReply(m_agentsReply);
    clearAgents();
}

void DockMetrics::fetchAgents(const QString &baseUrl, const QString &session, const QString &userAgent) {
    // Never stack requests while one is already in flight.
    if (!m_agentsReply.isNull()) return;
    QNetworkReply *r = m_net.get(controllerRequest(baseUrl, u"/api/agents/working"_s, session, userAgent));
    m_agentsReply = r;
    connect(r, &QNetworkReply::finished, this, [this, r] {
        if (m_agentsReply == r) m_agentsReply.clear();
        r->deleteLater();
        const int status = r->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
        if (r->error() != QNetworkReply::NoError || status != 200) {
            // 404 (older controller) or no answer -> hide Agents island.
            clearAgents();
            emit agentsPolled();
            return;
        }
        const QJsonDocument doc = QJsonDocument::fromJson(r->readAll());
        const QJsonObject root = doc.object();
        const QJsonArray arr = root.value(u"agents"_s).toArray();
        if (!doc.isObject() || arr.isEmpty()) {
            clearAgents();
            emit agentsPolled();
            return;
        }
        int working = 0;
        int waiting = 0;
        QVariantList moods;
        QVariantList rawStates;
        rawStates.reserve(arr.size());
        for (const QJsonValue &v : arr) {
            const QJsonObject o = v.toObject();
            const QString mood = o.value(u"mood"_s).toString();
            if (mood == u"needs_you"_s) ++waiting;
            if (!m_locked) moods << QVariantMap{{u"name"_s, o.value(u"name"_s).toString()}, {u"mood"_s, mood}};
            const bool busy = mood == u"working"_s;
            if (busy) ++working;
            rawStates.append(busy);
        }
        if (root.contains(u"working"_s) && root.value(u"working"_s).isDouble()) {
            working = std::max(0, root.value(u"working"_s).toInt(working));
        }
        const QVariantList states = capAgentSquares(rawStates);
        if (!m_agentsAvailable || m_agentsWorking != working || m_agentStates != states || m_agentsWaiting != waiting
            || m_agentMoods != moods) {
            m_agentsWaiting = waiting;
            m_agentMoods = moods;
            m_agentsAvailable = true;
            m_agentsWorking = working;
            m_agentStates = states;
            emit changed();
            checkLayoutChange();
        }
        emit agentsPolled();
    });
}

bool DockMetrics::isAvailable(const QString &id) const {
    if (id == u"agents"_s) return m_agentsAvailable;
    if (id == u"cpu"_s) return m_cpuAvailable;
    if (id == u"memory"_s) return m_memoryAvailable;
    if (id == u"limits"_s) return m_limitsAvailable;
    if (id == u"disk"_s) return m_diskAvailable;
    return false;
}

QStringList DockMetrics::availableIds() const {
    QStringList out;
    for (const QString &id : {u"agents"_s, u"cpu"_s, u"memory"_s, u"limits"_s, u"disk"_s})
        if (isAvailable(id)) out << id;
    return out;
}

void DockMetrics::setTestAgents(bool available, int working, const QVariantList &states) {
    m_agentsAvailable = available;
    m_agentsWorking = working;
    m_agentStates = capAgentSquares(states);
    m_agentMoods.clear();
    m_agentsWaiting = 0;
    emit changed();
    checkLayoutChange();
}

void DockMetrics::setTestCpu(bool available, int percent, const QVariantList &history) {
    m_cpuAvailable = available;
    m_cpuPercent = percent;
    m_cpuHistory = history;
    emit changed();
    checkLayoutChange();
}

void DockMetrics::setTestMemory(bool available, int percent, const QString &usedText) {
    m_memoryAvailable = available;
    m_memoryPercent = percent;
    m_memoryUsedText = usedText;
    emit changed();
    checkLayoutChange();
}

void DockMetrics::setTestLimits(bool available, int primaryPercent, int secondaryPercent) {
    m_limitsAvailable = available;
    m_limitsPrimary = primaryPercent;
    m_limitsSecondary = secondaryPercent;
    emit changed();
    checkLayoutChange();
}

void DockMetrics::setTestDisk(bool available, const QString &freeText) {
    m_diskAvailable = available;
    m_diskFreeText = freeText;
    emit changed();
    checkLayoutChange();
}
