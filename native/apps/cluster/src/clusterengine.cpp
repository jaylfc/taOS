// SPDX-License-Identifier: AGPL-3.0-or-later
#include "clusterengine.h"

#include <QJsonArray>
#include <QJsonObject>
#include <QDateTime>

#include "taosqt/client.h"

using namespace Qt::StringLiterals;

namespace Taos::Apps {

namespace {
QString errorKind(const Taos::Error &e)
{
    switch (e.kind()) {
    case Taos::Error::Unauthenticated: return QStringLiteral("unauthenticated");
    case Taos::Error::Forbidden: return QStringLiteral("forbidden");
    case Taos::Error::NotFound: return QStringLiteral("notfound");
    case Taos::Error::Network: return QStringLiteral("network");
    case Taos::Error::Server: return QStringLiteral("server");
    case Taos::Error::RateLimited: return QStringLiteral("rateLimited");
    default: return QStringLiteral("error");
    }
}
} // namespace

ClusterEngine::ClusterEngine(QObject *parent) : QObject(parent),
    m_model(new Taos::JsonListModel({u"name"_s, u"status"_s, u"kind"_s, u"url"_s,
                                     u"tier"_s, u"heartbeat"_s, u"online"_s,
                                     u"limited"_s, u"asOf"_s}, u"name"_s, this))
{
    m_poll.setInterval(10000);
    m_poll.setSingleShot(true);
    connect(&m_poll, &QTimer::timeout, this, [this] {
        if (m_running && !m_loading)
            refresh();
    });
}

void ClusterEngine::setRunning(bool on)
{
    if (m_running == on)
        return;
    m_running = on;
    if (on) {
        m_poll.start();
        refresh();
    } else {
        m_poll.stop();
    }
    emit runningChanged();
}

void ClusterEngine::start() { setRunning(true); }
void ClusterEngine::stop() { setRunning(false); }

void ClusterEngine::refresh()
{
    if (!m_running || !client())
        return;
    ++m_requestId;
    const quint64 id = m_requestId;
    setLoading(true);
    client()->http(u"GET"_s, u"/api/cluster/workers"_s)
        ->then(this, [this, id](const Taos::Result &r) {
            if (id != m_requestId)
                return; // a newer request is in flight or answered: newest wins
            setLoading(false);
            if (!r.ok()) {
                m_errorText = r.error.userMessage();
                m_errorKind = errorKind(r.error);
                emit errorChanged();
                emit failed(r.error);
                return;
            }
            m_errorText.clear();
            m_errorKind.clear();
            emit errorChanged();
            QJsonArray rows;
            for (const QJsonValue &v : r.value.toArray()) {
                QJsonObject w = v.toObject();
                const qreal hb = w.value(u"last_heartbeat"_s).toDouble();
                const bool online = w.value(u"status"_s).toString() == u"online"_s;
                const bool limited = !w.contains(u"tier_id"_s) || !w.contains(u"platform"_s);
                const QString asOf = hb > 0
                    ? QDateTime::fromSecsSinceEpoch((qint64)hb).toString(u"hh:mm"_s)
                    : QStringLiteral("");
                w.insert(u"online"_s, online);
                w.insert(u"limited"_s, limited);
                w.insert(u"asOf"_s, asOf);
                rows.append(w);
            }
            m_model->setRows(rows);
            m_loaded = true;
            emit loadedChanged();
            emit loaded();
        });
}

QVariantMap ClusterEngine::machine(const QString &name) const
{
    for (int i = 0; i < m_model->rowCount(); ++i) {
        const QJsonObject row = m_model->row(i);
        if (row.value(u"name"_s).toString() == name)
            return m_model->get(i);
    }
    return {};
}

Taos::Client *ClusterEngine::client() const { return Taos::defaultClient(); }

void ClusterEngine::setLoading(bool b)
{
    if (m_loading == b)
        return;
    m_loading = b;
    emit loadingChanged();
}

void ClusterEngine::setLoaded(bool b)
{
    if (m_loaded == b)
        return;
    m_loaded = b;
    emit loadedChanged();
}

} // namespace Taos::Apps
