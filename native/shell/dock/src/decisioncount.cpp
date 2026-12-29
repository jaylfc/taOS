// SPDX-License-Identifier: AGPL-3.0-or-later
#include "decisioncount.h"

#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QNetworkReply>
#include <QNetworkRequest>

#include "dockmodel.h"

using Taos::Shell::Credentials;
using Taos::Shell::readCredentials;

namespace {
struct List { const char *path, *key; bool adminOnly; };
// The Pending tab of the Decisions app, in its order.
constexpr List kLists[] = {{"/api/decisions?status=pending", "items", false},
                           {"/api/agents/auth-requests?status=pending", "requests", true},
                           {"/api/agents/scope-requests?status=pending", "requests", true}};
constexpr int kPollMs = 30000, kStreamMs = 35000 /* the controller sends a keepalive every 10 s */, kMaxBackoffMs = 30000;

QNetworkRequest request(const Credentials &c, const char *path, int timeoutMs) {
    QNetworkRequest req{QUrl(c.baseUrl + QLatin1String(path))};
    req.setHeader(QNetworkRequest::UserAgentHeader, c.userAgent);
    req.setRawHeader("Cookie", "taos_session=" + c.session.toUtf8());
    req.setAttribute(QNetworkRequest::RedirectPolicyAttribute, QNetworkRequest::ManualRedirectPolicy);
    req.setTransferTimeout(timeoutMs);
    return req;
}
int statusOf(const QNetworkReply *r) { return r->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt(); }
}  // namespace

DecisionCountSource::DecisionCountSource(QObject *parent) : QObject(parent) {
    m_poll.setInterval(kPollMs);
    m_soon.setSingleShot(true);
    m_soon.setInterval(200);   // one answer sends several events: ask once
    m_reconnect.setSingleShot(true);
    connect(&m_poll, &QTimer::timeout, this, &DecisionCountSource::refresh);
    connect(&m_soon, &QTimer::timeout, this, &DecisionCountSource::refresh);
    connect(&m_reconnect, &QTimer::timeout, this, &DecisionCountSource::connectStream);
}

DecisionCountSource *DecisionCountSource::attach(DockModel *model, QObject *parent) {
    auto *s = new DecisionCountSource(parent);
    connect(s, &DecisionCountSource::changed, model, &DockModel::setDecisionCount);
    s->start();
    return s;
}

void DecisionCountSource::start() {
    m_poll.start();
    refresh();
    connectStream();
}

void DecisionCountSource::refresh() {
    if (m_busy) {
        m_again = true;
        return;
    }
    const Credentials c = readCredentials(qEnvironmentVariable("XDG_RUNTIME_DIR"));
    if (!c.valid()) {
        finish(-1);
        return;
    }
    m_busy = true;
    ask(c, 0, 0);
}

void DecisionCountSource::ask(const Credentials &c, int step, int sum) {
    QNetworkReply *r = m_net.get(request(c, kLists[step].path, 10000));
    connect(r, &QNetworkReply::finished, this, [this, r, c, step, sum] {
        r->deleteLater();
        const int status = statusOf(r);
        const QJsonValue list = QJsonDocument::fromJson(r->readAll()).object().value(QLatin1String(kLists[step].key));
        int add = 0;
        if (status == 200 && list.isArray())
            add = int(list.toArray().size());
        else if (!(kLists[step].adminOnly && status == 403)) {   // someone else's to approve: nothing waits for us there
            finish(-1);
            return;
        }
        if (step + 1 < int(std::size(kLists)))
            ask(c, step + 1, sum + add);
        else
            finish(sum + add);
    });
}

void DecisionCountSource::finish(int n) {
    m_busy = false;
    if (n != m_count) {
        m_count = n;
        emit changed(n);
    }
    if (m_again) {
        m_again = false;
        m_soon.start();
    }
}

// The stream only says that something changed; the lists say what.
void DecisionCountSource::connectStream() {
    if (m_stream) return;
    const Credentials c = readCredentials(qEnvironmentVariable("XDG_RUNTIME_DIR"));
    auto later = [this] {
        m_reconnect.start(m_backoff);
        m_backoff = qMin(m_backoff * 2, kMaxBackoffMs);
    };
    if (!c.valid()) {
        later();
        return;
    }
    m_buf.clear();
    QNetworkReply *r = m_net.get(request(c, "/api/events/stream", kStreamMs));
    m_stream = r;
    connect(r, &QNetworkReply::metaDataChanged, this, [this, r] {
        if (statusOf(r) != 200) return;
        m_backoff = 1000;
        m_soon.start();   // what was sent while we were away
    });
    connect(r, &QNetworkReply::readyRead, this, &DecisionCountSource::streamData);
    connect(r, &QNetworkReply::finished, this, [this, r, later] {
        r->deleteLater();
        if (m_stream == r) m_stream = nullptr;
        later();
    });
}

void DecisionCountSource::streamData() {
    if (!m_stream || statusOf(m_stream) != 200) return;
    m_buf += m_stream->readAll();
    for (qsizetype nl = m_buf.indexOf('\n'); nl >= 0; nl = m_buf.indexOf('\n')) {
        const QByteArray line = m_buf.left(nl);
        m_buf.remove(0, nl + 1);
        if (!line.startsWith("data:")) continue;
        const QString type = QJsonDocument::fromJson(line.mid(5).trimmed()).object().value(QStringLiteral("type")).toString();
        if (type == QLatin1String("notification.added") || type == QLatin1String("device_pair_request")
            || type.startsWith(QLatin1String("decision.")))
            m_soon.start();
    }
    if (m_buf.size() > (1 << 20)) m_buf.clear();
}
