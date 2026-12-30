// SPDX-License-Identifier: AGPL-3.0-or-later
// A GET to the controller with the desktop's own session, as every request of the dock sends it.
// Qt's cookie jar must stay out: once an answer has set any cookie (the controller sets csrf_token), Qt would send
// the jar's cookies in place of ours, and every later request would go out without the session (401).
#pragma once
#include <QNetworkRequest>
#include <QString>
#include <QUrl>

inline QNetworkRequest controllerRequest(const QString &baseUrl, const QString &path, const QString &session, const QString &ua) {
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
