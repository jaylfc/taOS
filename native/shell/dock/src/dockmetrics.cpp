// SPDX-License-Identifier: AGPL-3.0-or-later
#include "dockmetrics.h"

#include <QDBusMessage>
#include <QDBusReply>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QUrl>
#include <cmath>

#include "desktopcreds.h"

using namespace Qt::StringLiterals;

namespace {
constexpr int kHistoryMax = 12;
constexpr int kControllerPollMs = 2000;

QNetworkRequest makeReq(const QString &baseUrl, const QString &path, const QString &session, const QString &ua) {
    QNetworkRequest req{QUrl(baseUrl + path)};
    req.setHeader(QNetworkRequest::UserAgentHeader, ua);
    req.setRawHeader("Cookie", "taos_session=" + session.toUtf8());
    req.setRawHeader("Accept", "application/json");
    req.setAttribute(QNetworkRequest::CookieLoadControlAttribute, QNetworkRequest::Manual);
    req.setAttribute(QNetworkRequest::CookieSaveControlAttribute, QNetworkRequest::Manual);
    req.setAttribute(QNetworkRequest::RedirectPolicyAttribute, QNetworkRequest::ManualRedirectPolicy);
    req.setTransferTimeout(4000);
    return req;
}
}  // namespace

DockMetrics::DockMetrics(const QDBusConnection &bus, QObject *parent)
    : QObject(parent), m_bus(bus), m_runtimeDir(qEnvironmentVariable("XDG_RUNTIME_DIR")) {
    connect(&m_local, &LocalStats::changed, this, &DockMetrics::onLocalChanged);
    connect(&m_local, &LocalStats::disksChanged, this, &DockMetrics::onDisksChanged);
    m_controllerTimer.setInterval(kControllerPollMs);
    connect(&m_controllerTimer, &QTimer::timeout, this, &DockMetrics::pollController);

    if (m_bus.isConnected()) {
        m_bus.connect(u"org.freedesktop.ScreenSaver"_s, u"/ScreenSaver"_s,
                      u"org.freedesktop.ScreenSaver"_s, u"ActiveChanged"_s,
                      this, SLOT(onScreenSaverActiveChanged(bool)));
        QDBusMessage q = QDBusMessage::createMethodCall(
            u"org.freedesktop.ScreenSaver"_s, u"/ScreenSaver"_s,
            u"org.freedesktop.ScreenSaver"_s, u"GetActive"_s);
        QDBusReply<bool> r = m_bus.call(q, QDBus::Block, 200);
        if (r.isValid()) m_locked = r.value();
    }
}

void DockMetrics::setVisible(bool visible) {
    if (m_visible == visible) return;
    m_visible = visible;
    syncActive();
}

void DockMetrics::setLocked(bool locked) {
    if (m_locked == locked) return;
    m_locked = locked;
    syncActive();
}

void DockMetrics::onScreenSaverActiveChanged(bool active) {
    setLocked(active);
}

void DockMetrics::syncActive() {
    const bool on = active();
    m_local.setActive(on);
    if (on) {
        if (!m_disableController) {
            pollController();
            if (!m_controllerTimer.isActive()) m_controllerTimer.start();
        }
    } else {
        m_controllerTimer.stop();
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
        bool dirty = false;
        if (m_agentsAvailable) { m_agentsAvailable = false; m_agentsWorking = 0; m_agentStates.clear(); dirty = true; }
        if (m_limitsAvailable) { m_limitsAvailable = false; m_limitsPrimary = 0; m_limitsSecondary = -1; dirty = true; }
        if (dirty) { emit changed(); checkLayoutChange(); }
        return;
    }
    fetchAgents(creds.baseUrl, creds.session, creds.userAgent);
    fetchLimits(creds.baseUrl, creds.session, creds.userAgent);
}

void DockMetrics::fetchAgents(const QString &baseUrl, const QString &session, const QString &userAgent) {
    QNetworkReply *r = m_net.get(makeReq(baseUrl, u"/api/agents"_s, session, userAgent));
    connect(r, &QNetworkReply::finished, this, [this, r] {
        r->deleteLater();
        const int status = r->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
        if (r->error() != QNetworkReply::NoError || status != 200) {
            if (m_agentsAvailable) {
                m_agentsAvailable = false;
                m_agentsWorking = 0;
                m_agentStates.clear();
                emit changed();
                checkLayoutChange();
            }
            return;
        }
        const QJsonDocument doc = QJsonDocument::fromJson(r->readAll());
        if (!doc.isArray() || doc.array().isEmpty()) {
            if (m_agentsAvailable) {
                m_agentsAvailable = false;
                m_agentsWorking = 0;
                m_agentStates.clear();
                emit changed();
                checkLayoutChange();
            }
            return;
        }
        int working = 0;
        QVariantList states;
        for (const QJsonValue &v : doc.array()) {
            const QJsonObject o = v.toObject();
            const bool paused = o.value(u"paused"_s).toBool(false);
            const bool busy = !paused && o.value(u"status"_s).toString() == u"running"_s;
            if (busy) ++working;
            states.append(busy);
        }
        if (!m_agentsAvailable || m_agentsWorking != working || m_agentStates != states) {
            m_agentsAvailable = true;
            m_agentsWorking = working;
            m_agentStates = states;
            emit changed();
            checkLayoutChange();
        }
    });
}

void DockMetrics::fetchLimits(const QString &baseUrl, const QString &session, const QString &userAgent) {
    QNetworkReply *r = m_net.get(makeReq(baseUrl, u"/api/observatory/wake-budget"_s, session, userAgent));
    connect(r, &QNetworkReply::finished, this, [this, r] {
        r->deleteLater();
        const int status = r->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
        if (r->error() != QNetworkReply::NoError || status != 200) {
            if (m_limitsAvailable) {
                m_limitsAvailable = false;
                m_limitsPrimary = 0;
                m_limitsSecondary = -1;
                emit changed();
                checkLayoutChange();
            }
            return;
        }
        const QJsonDocument doc = QJsonDocument::fromJson(r->readAll());
        const QJsonArray arr = doc.object().value(u"agents"_s).toArray();
        double totalBudget = 0.0, totalRemaining = 0.0;
        int lowestPct = 101;
        int counted = 0;
        for (const QJsonValue &v : arr) {
            const QJsonObject o = v.toObject();
            const double limit = o.value(u"daily_limit"_s).toDouble(o.value(u"budget"_s).toDouble(0.0));
            const double used = o.value(u"used"_s).toDouble(o.value(u"consumed"_s).toDouble(-1.0));
            if (limit > 0.0 && used >= 0.0) {
                const double rem = std::max(0.0, limit - used);
                totalBudget += limit;
                totalRemaining += rem;
                lowestPct = std::min(lowestPct, qBound(0, int(std::lround(100.0 * rem / limit)), 100));
                ++counted;
            }
        }
        if (counted == 0 || totalBudget <= 0.0) {
            if (m_limitsAvailable) {
                m_limitsAvailable = false;
                m_limitsPrimary = 0;
                m_limitsSecondary = -1;
                emit changed();
                checkLayoutChange();
            }
            return;
        }
        const int primary = qBound(0, int(std::lround(100.0 * totalRemaining / totalBudget)), 100);
        const int secondary = (counted > 1 && lowestPct <= 100) ? lowestPct : -1;
        if (!m_limitsAvailable || m_limitsPrimary != primary || m_limitsSecondary != secondary) {
            m_limitsAvailable = true;
            m_limitsPrimary = primary;
            m_limitsSecondary = secondary;
            emit changed();
            checkLayoutChange();
        }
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
    m_agentStates = states;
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
