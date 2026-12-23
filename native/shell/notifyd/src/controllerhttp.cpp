// SPDX-License-Identifier: AGPL-3.0-or-later
#include "controllerhttp.h"

#include <QJsonDocument>
#include <QNetworkCookie>
#include <QNetworkReply>
#include <QUrl>

using namespace Qt::StringLiterals;

namespace Taos::Notifyd {

ControllerHttp::ControllerHttp(const QString &runtimeDir, int timeoutMs, QObject *parent)
    : QObject(parent), m_runtimeDir(runtimeDir), m_timeoutMs(timeoutMs) {}

QNetworkRequest ControllerHttp::request(const Credentials &c, const QString &pathAndQuery, bool write) const
{
    QNetworkRequest req(QUrl(c.baseUrl + pathAndQuery));
    req.setHeader(QNetworkRequest::UserAgentHeader, c.userAgent);
    QString cookie = u"taos_session="_s + c.session;
    const QString csrf = m_csrf.isEmpty() ? c.csrf : m_csrf;
    if (write && !csrf.isEmpty()) {
        cookie += u"; csrf_token="_s + csrf;
        req.setRawHeader("X-CSRF-Token", csrf.toUtf8());
    }
    req.setRawHeader("Cookie", cookie.toUtf8());
    // The cookies are the session file's, always: Qt's cookie jar would store a re-issued csrf_token and send only
    // what it holds in place of this header, dropping the session on the replay.
    req.setAttribute(QNetworkRequest::CookieLoadControlAttribute, QNetworkRequest::Manual);
    req.setAttribute(QNetworkRequest::CookieSaveControlAttribute, QNetworkRequest::Manual);
    return req;
}

void ControllerHttp::get(const QString &pathAndQuery, Done done)
{
    const Credentials c = credentials();
    if (!c.valid()) {
        done(0, {});
        return;
    }
    QNetworkRequest req = request(c, pathAndQuery, false);
    req.setTransferTimeout(m_timeoutMs);
    QNetworkReply *r = m_net.get(req);
    connect(r, &QNetworkReply::finished, this, [r, done] {
        r->deleteLater();
        done(r->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt(), r->readAll());
    });
}

void ControllerHttp::postJson(const QString &path, const QJsonObject &body, Done done)
{
    post(path, QJsonDocument(body).toJson(QJsonDocument::Compact), std::move(done), false);
}

void ControllerHttp::post(const QString &path, const QByteArray &body, Done done, bool replay)
{
    const Credentials c = credentials();
    if (!c.valid()) {
        done(0, {});
        return;
    }
    QNetworkRequest req = request(c, path, true);
    req.setHeader(QNetworkRequest::ContentTypeHeader, u"application/json"_s);
    req.setTransferTimeout(m_timeoutMs);
    QNetworkReply *r = m_net.post(req, body);
    connect(r, &QNetworkReply::finished, this, [this, r, path, body, done, replay, session = c.session] {
        r->deleteLater();
        const int status = r->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
        // Never sent again under another session than the one it was written for.
        if (status == 403 && !replay && credentials().session == session) {
            for (const QNetworkCookie &c : r->header(QNetworkRequest::SetCookieHeader).value<QList<QNetworkCookie>>()) {
                if (c.name() != "csrf_token")
                    continue;
                const QString fresh = QString::fromUtf8(c.value());
                if (!fresh.isEmpty() && fresh != m_csrf) {
                    m_csrf = fresh;
                    post(path, body, done, true);
                    return;
                }
            }
        }
        done(status, r->readAll());
    });
}

QString ControllerHttp::reason(int status, const QByteArray &body)
{
    if (status == 0)
        return u"the controller cannot be reached"_s;
    const QJsonObject o = QJsonDocument::fromJson(body).object();
    for (const QString &k : {u"detail"_s, u"error"_s}) {
        const QString v = o.value(k).toString().simplified();
        if (!v.isEmpty())
            return v.left(160);
    }
    return u"the controller answered %1"_s.arg(status);
}

} // namespace Taos::Notifyd
