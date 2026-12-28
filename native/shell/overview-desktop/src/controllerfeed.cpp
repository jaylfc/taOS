// SPDX-License-Identifier: AGPL-3.0-or-later
#include "controllerfeed.h"
#include "taosqt/machinewords.h"

#include <cstdio>

#include <QDateTime>
#include <QJsonDocument>
#include <QJsonObject>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QUrl>

#include "forwarder.h"   // Taos::Notifyd::readCredentials: the one reader of the desktop session file

static double nowSecs() { return QDateTime::currentMSecsSinceEpoch() / 1000.0; }

ControllerFeed::ControllerFeed(const QString &runtimeDir, const QString &hostname, QObject *parent)
    : QObject(parent), m_runtimeDir(runtimeDir), m_host(hostname) {
    m_slow.setInterval(30000);
    m_backupTimer.setInterval(5 * 60000);
    m_nudge.setSingleShot(true);
    m_nudge.setInterval(1000);   // a burst of events becomes one refetch
    m_nudgeAll.setSingleShot(true);
    m_nudgeAll.setInterval(3000);
    m_retry.setSingleShot(true);
    connect(&m_slow, &QTimer::timeout, this, &ControllerFeed::refreshAll);
    connect(&m_backupTimer, &QTimer::timeout, this, &ControllerFeed::refreshBackup);
    connect(&m_nudge, &QTimer::timeout, this, &ControllerFeed::refreshAttention);
    connect(&m_nudgeAll, &QTimer::timeout, this, &ControllerFeed::refreshAll);
    connect(&m_retry, &QTimer::timeout, this, &ControllerFeed::openStream);
}

void ControllerFeed::setActive(bool on) {
    if (on == m_active) return;
    m_active = on;
    if (on) {
        refreshAll();
        m_backupTimer.start();
        refreshBackup();
        m_slow.start();
        openStream();
    } else {
        m_slow.stop();
        m_backupTimer.stop();
        m_nudge.stop();
        m_nudgeAll.stop();
        m_retry.stop();
        closeStream();
    }
}

void ControllerFeed::setState(State s, const QString &err) {
    if (s == m_state && err == m_error) return;
    m_state = s;
    m_error = err;
    emit stateChanged();
}

// The session cookie is set by hand from the session file. Qt's cookie jar must stay out of it: once a reply
// has set any cookie (the controller sets csrf_token on every answer), Qt would put the jar's cookies in the
// Cookie header in place of ours, and every later request would go out without the session (401).
static void manualCookies(QNetworkRequest &req) {
    req.setAttribute(QNetworkRequest::CookieLoadControlAttribute, QNetworkRequest::Manual);
    req.setAttribute(QNetworkRequest::CookieSaveControlAttribute, QNetworkRequest::Manual);
}

void ControllerFeed::get(const QString &path, Handler ok, bool optional) {
    const Taos::Notifyd::Credentials c = Taos::Notifyd::readCredentials(m_runtimeDir);
    if (!c.valid()) {
        setState(SignedOut, tr("Sign in to taOS to see this."));
        return;
    }
    QNetworkRequest req(QUrl(c.baseUrl + path));
    req.setRawHeader("User-Agent", c.userAgent.toUtf8());
    req.setRawHeader("Cookie", QByteArrayLiteral("taos_session=") + c.session.toUtf8());
    req.setRawHeader("Accept", "application/json");
    manualCookies(req);
    req.setTransferTimeout(15000);
    QNetworkReply *r = m_net.get(req);
    connect(r, &QNetworkReply::finished, this, [this, r, ok, path, optional] {
        r->deleteLater();
        const int status = r->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
        if (status != 200)
            fprintf(stderr, "taos-overview-desktop: %s answered %d %s\n", qPrintable(path.section('?', 0, 0)), status,
                    status == 0 ? qPrintable(r->errorString()) : r->peek(160).simplified().constData());
        // 401: the session is gone, so every section is signed out. 403 is one route this account may not
        // read: only that section stays empty, the rest of the board keeps its data.
        if (status == 401 || (status == 403 && !m_loaded)) { setState(SignedOut, tr("Sign in to taOS to see this.")); return; }
        // an optional question never changes the board's state: 404 is "no such route" (an empty answer),
        // anything else is no answer at all
        if (optional) {
            if (status == 200) ok(QJsonDocument::fromJson(r->readAll()).toVariant());
            else ok(status == 404 ? QVariant(QVariantMap()) : QVariant());
            return;
        }
        if (status == 403) return;
        if (r->error() != QNetworkReply::NoError || status != 200) {
            if (!m_loaded) setState(Unreachable, tr("Cannot reach the taOS controller."));
            return;
        }
        const QJsonDocument d = QJsonDocument::fromJson(r->readAll());
        m_loaded = true;
        setState(Ready);
        ok(d.toVariant());
    });
}

QVariantList ControllerFeed::shapeAgents(const QVariant &json) {
    QVariantList out;
    for (const QVariant &v : json.toList()) {
        const QVariantMap a = v.toMap();
        QVariantMap m;
        const QString name = a.value(QStringLiteral("display_name")).toString();
        m.insert(QStringLiteral("name"), name.isEmpty() ? a.value(QStringLiteral("name")).toString() : name);
        const bool paused = a.value(QStringLiteral("paused")).toBool();
        const QString status = a.value(QStringLiteral("status")).toString();
        m.insert(QStringLiteral("status"), paused ? QStringLiteral("paused") : status);
        m.insert(QStringLiteral("framework"), a.value(QStringLiteral("framework")).toString());
        m.insert(QStringLiteral("model"), a.value(QStringLiteral("model")).toString());
        m.insert(QStringLiteral("color"), a.value(QStringLiteral("color")).toString());
        out << m;
    }
    // running first, then by name
    std::stable_sort(out.begin(), out.end(), [](const QVariant &x, const QVariant &y) {
        const bool rx = x.toMap().value(QStringLiteral("status")) == QLatin1String("running");
        const bool ry = y.toMap().value(QStringLiteral("status")) == QLatin1String("running");
        if (rx != ry) return rx;
        return x.toMap().value(QStringLiteral("name")).toString().localeAwareCompare(y.toMap().value(QStringLiteral("name")).toString()) < 0;
    });
    return out;
}

QVariantList ControllerFeed::shapeWorkers(const QVariant &json, const QString &host, double now, QHash<QString, QString> *gpuNames,
                                          const QVariantMap &who) {
    namespace Words = Taos::MachineWords;
    const QVariantMap controller = who.value(QStringLiteral("controller")).toMap();
    QVariantList out;
    for (const QVariant &v : json.toList()) {
        const QVariantMap w = v.toMap();
        const QVariantMap hw = w.value(QStringLiteral("hardware")).toMap();
        QVariantMap m;
        const QString name = w.value(QStringLiteral("name")).toString();
        const bool self = Words::isHere(w, who, controller);
        // GPU names are matched by PCI address: without an answer about which computer this is, the host name
        // still finds them. It never makes a row "this computer".
        const bool cards = self || (who.value(QStringLiteral("device_id")).toString().isEmpty() && !host.isEmpty()
                                    && name.compare(host, Qt::CaseInsensitive) == 0);
        const bool isController = Words::isController(w);
        m.insert(QStringLiteral("name"), Words::titled(w, controller));
        m.insert(QStringLiteral("controller"), isController);
        m.insert(QStringLiteral("self"), self);
        m.insert(QStringLiteral("online"), w.value(QStringLiteral("status")).toString() == QLatin1String("online"));
        const double hb = w.value(QStringLiteral("last_heartbeat")).toDouble();
        m.insert(QStringLiteral("lastSeenSecs"), hb > 0 ? qMax(0.0, now - hb) : -1.0);
        m.insert(QStringLiteral("load"), w.contains(QStringLiteral("load")) ? w.value(QStringLiteral("load")).toDouble() : -1.0);
        m.insert(QStringLiteral("ramBytes"), hw.value(QStringLiteral("ram_mb")).toDouble() * 1024 * 1024);
        int gpuCount = 0;
        for (const QVariant &g : hw.value(QStringLiteral("gpus")).toList()) {
            const QVariantMap gm = g.toMap();
            const QString type = gm.value(QStringLiteral("type")).toString();
            if (type.isEmpty() || type == QLatin1String("none")) continue;
            ++gpuCount;
            if (cards && gpuNames) {
                const QString pci = gm.value(QStringLiteral("pci_address")).toString().toLower();
                const QString model = gm.value(QStringLiteral("model")).toString();
                if (!pci.isEmpty() && !model.isEmpty()) gpuNames->insert(pci, model);
            }
        }
        m.insert(QStringLiteral("gpus"), gpuCount);
        m.insert(QStringLiteral("platform"), isController ? QString() : w.value(QStringLiteral("platform")).toString());
        out << m;
    }
    std::stable_sort(out.begin(), out.end(), [](const QVariant &x, const QVariant &y) {
        return x.toMap().value(QStringLiteral("self")).toBool() && !y.toMap().value(QStringLiteral("self")).toBool();
    });
    return out;
}

QVariantList ControllerFeed::shapeDecisions(const QVariant &json) {
    QVariantList out;
    const QVariantList items = json.toMap().value(QStringLiteral("items")).toList();
    for (const QVariant &v : items) {
        const QVariantMap d = v.toMap();
        if (d.value(QStringLiteral("status")).toString() != QLatin1String("pending")) continue;
        QVariantMap m;
        m.insert(QStringLiteral("id"), d.value(QStringLiteral("id")));
        m.insert(QStringLiteral("question"), d.value(QStringLiteral("question")).toString().simplified());
        m.insert(QStringLiteral("from"), d.value(QStringLiteral("from_agent")).toString());
        m.insert(QStringLiteral("priority"), d.value(QStringLiteral("priority")).toString());
        m.insert(QStringLiteral("created"), d.value(QStringLiteral("created_at")).toDouble());
        out << m;
    }
    std::stable_sort(out.begin(), out.end(), [](const QVariant &x, const QVariant &y) {
        return x.toMap().value(QStringLiteral("created")).toDouble() > y.toMap().value(QStringLiteral("created")).toDouble();
    });
    return out;
}

bool ControllerFeed::forPerson(const QVariantMap &x) {
    if (x.value(QStringLiteral("read")).toBool()) return false;
    const QString source = x.value(QStringLiteral("source")).toString().toLower();
    const QString head = source.section(QLatin1Char('.'), 0, 0);
    static const QStringList fleet = {QStringLiteral("task"), QStringLiteral("tasks"), QStringLiteral("project"),
                                      QStringLiteral("projects"), QStringLiteral("board"), QStringLiteral("card")};
    if (fleet.contains(head)) return false;
    const QString level = x.value(QStringLiteral("level")).toString().toLower();
    if (level == u"warning" || level == u"error" || level == u"critical") return true;
    static const QStringList asks = {QStringLiteral("grant"), QStringLiteral("grants"), QStringLiteral("message"),
                                     QStringLiteral("messages"), QStringLiteral("dm"), QStringLiteral("decision"),
                                     QStringLiteral("decisions"), QStringLiteral("backup"), QStringLiteral("update"),
                                     QStringLiteral("updates"), QStringLiteral("security"), QStringLiteral("alert"),
                                     QStringLiteral("alerts")};
    return asks.contains(head);
}

QVariantList ControllerFeed::shapeNotifications(const QVariant &json, int *unread) {
    QVariantList out;
    int n = 0;
    for (const QVariant &v : json.toList()) {
        const QVariantMap x = v.toMap();
        if (!forPerson(x)) continue;
        ++n;
        QVariantMap m;
        m.insert(QStringLiteral("title"), x.value(QStringLiteral("title")).toString().simplified());
        m.insert(QStringLiteral("message"), x.value(QStringLiteral("message")).toString().simplified());
        m.insert(QStringLiteral("level"), x.value(QStringLiteral("level")).toString());
        m.insert(QStringLiteral("time"), x.value(QStringLiteral("timestamp")).toDouble());
        m.insert(QStringLiteral("read"), x.value(QStringLiteral("read")).toBool());
        out << m;
    }
    std::stable_sort(out.begin(), out.end(), [](const QVariant &x, const QVariant &y) {
        return x.toMap().value(QStringLiteral("time")).toDouble() > y.toMap().value(QStringLiteral("time")).toDouble();
    });
    if (unread) *unread = n;
    return out;
}

void ControllerFeed::adopt(const QVariant &agents, const QVariant &workers, const QVariant &decisions,
                           const QVariant &notifications, const QVariant &backup, double now, const QVariantMap &who) {
    m_who = who;
    m_agents = shapeAgents(agents);
    m_gpuNames.clear();
    m_workers = shapeWorkers(workers, m_host, now, &m_gpuNames, m_who);
    m_decisions = shapeDecisions(decisions);
    m_notifications = shapeNotifications(notifications, &m_unread);
    m_backup = backup.toMap();
    m_loaded = true;
    setState(Ready);
    emit agentsChanged();
    emit workersChanged();
    emit attentionChanged();
    emit backupChanged();
}

void ControllerFeed::refreshBackup() {
    get(QStringLiteral("/api/settings/backup-schedule"), [this](const QVariant &v) { m_backup = v.toMap(); emit backupChanged(); });
}

void ControllerFeed::refreshAttention() {
    get(QStringLiteral("/api/decisions?status=pending&limit=50"), [this](const QVariant &v) {
        m_decisions = shapeDecisions(v);
        emit attentionChanged();
    });
    get(QStringLiteral("/api/notifications"), [this](const QVariant &v) {
        m_notifications = shapeNotifications(v, &m_unread);
        emit attentionChanged();
    });
}

void ControllerFeed::refreshAll() {
    refreshAttention();
    get(QStringLiteral("/api/agents"), [this](const QVariant &v) {
        m_agents = shapeAgents(v);
        emit agentsChanged();
    });
    // which computer this is, then the machines; an older controller has no such route
    get(QStringLiteral("/api/cluster/this-computer"), [this](const QVariant &who) {
        if (who.isValid()) m_who = who.toMap();
        get(QStringLiteral("/api/cluster/workers"), [this](const QVariant &v) {
            QHash<QString, QString> names;
            m_workers = shapeWorkers(v, m_host, nowSecs(), &names, m_who);
            m_gpuNames = names;
            emit workersChanged();
        });
    }, true);
}

ControllerFeed::Refetch ControllerFeed::refetchFor(const QString &type) {
    const QString head = type.section(QLatin1Char('.'), 0, 0);
    if (head == u"notification" || head == u"notifications" || head == u"decision" || head == u"decisions")
        return Refetch::Attention;
    if (head == u"agent" || head == u"agents" || head == u"worker" || head == u"workers" || head == u"cluster")
        return Refetch::All;
    return Refetch::None;
}

void ControllerFeed::openStream() {
    if (!m_active || m_stream) return;
    const Taos::Notifyd::Credentials c = Taos::Notifyd::readCredentials(m_runtimeDir);
    if (!c.valid()) { m_retry.start(30000); return; }
    QNetworkRequest req(QUrl(c.baseUrl + QStringLiteral("/api/events/stream")));
    req.setRawHeader("User-Agent", c.userAgent.toUtf8());
    req.setRawHeader("Cookie", QByteArrayLiteral("taos_session=") + c.session.toUtf8());
    req.setRawHeader("Accept", "text/event-stream");
    manualCookies(req);
    req.setAttribute(QNetworkRequest::CacheLoadControlAttribute, QNetworkRequest::AlwaysNetwork);
    m_streamBuf.clear();
    m_stream = m_net.get(req);
    connect(m_stream, &QNetworkReply::readyRead, this, [this] {
        if (!m_stream) return;
        if (!m_live) { m_live = true; m_retryStep = 0; emit stateChanged(); }
        m_streamBuf += m_stream->readAll();
        // Only events about what the board shows start a refetch, and a burst of them becomes one.
        Refetch want = Refetch::None;
        int nl;
        while ((nl = m_streamBuf.indexOf('\n')) >= 0) {
            const QByteArray line = m_streamBuf.left(nl);
            m_streamBuf.remove(0, nl + 1);
            if (!line.startsWith("data:")) continue;
            const QString type = QJsonDocument::fromJson(line.mid(5).trimmed()).object().value(QStringLiteral("type")).toString();
            const Refetch r = refetchFor(type);
            if (r == Refetch::All) want = Refetch::All;
            else if (r == Refetch::Attention && want == Refetch::None) want = Refetch::Attention;
        }
        if (m_streamBuf.size() > 1 << 20) m_streamBuf.clear();
        if (want == Refetch::All && !m_nudgeAll.isActive()) m_nudgeAll.start();
        else if (want == Refetch::Attention && !m_nudge.isActive()) m_nudge.start();
    });
    connect(m_stream, &QNetworkReply::finished, this, [this] {
        QNetworkReply *r = m_stream;
        m_stream = nullptr;
        if (r) r->deleteLater();
        if (m_live) { m_live = false; emit stateChanged(); }
        if (!m_active) return;
        static const int steps[] = {1000, 2000, 5000, 30000};
        m_retry.start(steps[qMin(m_retryStep, 3)]);
        ++m_retryStep;
    });
}

void ControllerFeed::closeStream() {
    if (m_stream) {
        QNetworkReply *r = m_stream;
        m_stream = nullptr;
        r->abort();
        r->deleteLater();
    }
    if (m_live) { m_live = false; emit stateChanged(); }
}
