// SPDX-License-Identifier: AGPL-3.0-or-later
#include "ssestream.h"

#include <QDateTime>
#include <QJsonDocument>
#include <QNetworkReply>

#include "controllerhttp.h"

using namespace Qt::StringLiterals;

namespace Taos::Notifyd {

static constexpr int kSilenceMs = 45000;      // four missed keepalives: the connection is dead
static constexpr int kMaxBuffer = 1 << 20;    // one event is never this large

SseStream::SseStream(ControllerHttp *http, const QString &path, int backoffMinMs, int backoffMaxMs, QObject *parent)
    : QObject(parent), m_http(http), m_path(path), m_min(backoffMinMs), m_max(backoffMaxMs), m_backoff(backoffMinMs)
{
    m_retry.setSingleShot(true);
    connect(&m_retry, &QTimer::timeout, this, &SseStream::connectNow);
    m_silence.setSingleShot(true);
    m_silence.setInterval(kSilenceMs);
    connect(&m_silence, &QTimer::timeout, this, [this] {
        if (m_reply)
            m_reply->abort(); // finished() follows: lost()
    });
}

SseStream::~SseStream() { drop(); }

void SseStream::start() { connectNow(); }

void SseStream::stop()
{
    m_retry.stop();
    m_silence.stop();
    drop();
    m_buf.clear();
    m_backoff = m_min;
    setOpen(false);
}

void SseStream::drop()
{
    if (m_reply) {
        m_reply->disconnect(this);
        m_reply->abort();
        m_reply->deleteLater();
        m_reply = nullptr;
    }
}

void SseStream::connectNow()
{
    const Credentials c = m_http->credentials();
    if (!c.valid()) { // not signed in yet: look again later
        lost();
        return;
    }
    QNetworkRequest req = m_http->request(c, m_path, false);
    req.setRawHeader("Accept", "text/event-stream");
    req.setAttribute(QNetworkRequest::CacheLoadControlAttribute, QNetworkRequest::AlwaysNetwork);
    m_buf.clear();
    m_reply = m_http->net()->get(req);
    m_silence.start();
    connect(m_reply, &QNetworkReply::metaDataChanged, this, [this] {
        if (m_reply && m_reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt() == 200) {
            m_backoff = m_min;
            setOpen(true);
        }
    });
    connect(m_reply, &QNetworkReply::readyRead, this, &SseStream::onData);
    connect(m_reply, &QNetworkReply::finished, this, [this] {
        if (m_reply) {
            m_reply->deleteLater();
            m_reply = nullptr;
        }
        lost();
    });
}

void SseStream::onData()
{
    if (!m_reply)
        return;
    m_silence.start();
    m_buf += m_reply->readAll();
    m_buf.replace("\r\n", "\n");
    if (m_buf.size() > kMaxBuffer) {
        m_reply->abort();
        return;
    }
    for (qsizetype end = m_buf.indexOf("\n\n"); end >= 0; end = m_buf.indexOf("\n\n")) {
        const QByteArray event = m_buf.left(end);
        m_buf.remove(0, end + 2);
        QByteArray data;
        for (const QByteArray &line : event.split('\n')) {
            if (line.startsWith("data:"))
                data += (data.isEmpty() ? QByteArray() : QByteArray("\n")) + line.mid(5).trimmed();
        }
        if (data.isEmpty())
            continue; // a comment (keepalive) or an id line only
        const QJsonObject o = QJsonDocument::fromJson(data).object();
        if (!o.isEmpty())
            Q_EMIT frame(o);
    }
}

double SseStream::httpDate(const QByteArray &value)
{
    QString v = QString::fromLatin1(value).trimmed();
    if (v.endsWith(u" GMT"_s))
        v = v.chopped(4) + u" +0000"_s;
    const QDateTime t = QDateTime::fromString(v, Qt::RFC2822Date);
    return t.isValid() ? t.toMSecsSinceEpoch() / 1000.0 : 0;
}

void SseStream::lost()
{
    m_silence.stop();
    setOpen(false);
    m_retry.start(m_backoff);
    m_backoff = qMin(m_backoff * 2, m_max);
}

void SseStream::setOpen(bool on)
{
    if (on == m_open)
        return;
    m_open = on;
    if (on) {
        Q_EMIT opened(httpDate(m_reply ? m_reply->rawHeader("Date") : QByteArray()));
    }
    else
        Q_EMIT closed();
}

} // namespace Taos::Notifyd
