// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Requests to the controller as the signed-in person: the shared desktop session file (read afresh for every
// request, so a new sign-in is picked up), its taos_session cookie, the exact User-Agent the session is bound to, and
// the CSRF token on writes (the middleware re-issues it on a refusal; it is used once and kept).
#include <QJsonObject>
#include <QNetworkAccessManager>
#include <QObject>
#include <functional>

#include "forwarder.h"

namespace Taos::Notifyd {

class ControllerHttp : public QObject
{
    Q_OBJECT
public:
    /// status 0: no answer (no session, controller unreachable, timeout).
    using Done = std::function<void(int status, const QByteArray &body)>;
    ControllerHttp(const QString &runtimeDir, int timeoutMs, QObject *parent = nullptr);
    Credentials credentials() const { return readCredentials(m_runtimeDir); }
    /// A request carrying the session (and the CSRF token when `write`); empty URL without a session.
    QNetworkRequest request(const Credentials &c, const QString &pathAndQuery, bool write) const;
    QNetworkAccessManager *net() { return &m_net; }
    void get(const QString &pathAndQuery, Done done);
    void postJson(const QString &path, const QJsonObject &body, Done done);
    /// The session changed: the re-issued token belonged to the old one.
    void forgetCsrf() { m_csrf.clear(); }
    /// The reason an answer gives, for a person: the controller's "detail" or "error", else the status.
    static QString reason(int status, const QByteArray &body);

private:
    void post(const QString &path, const QByteArray &body, Done done, bool replay);
    QString m_runtimeDir;
    int m_timeoutMs;
    QString m_csrf; ///< re-issued by the controller, newer than the session file's
    QNetworkAccessManager m_net;
};

} // namespace Taos::Notifyd
