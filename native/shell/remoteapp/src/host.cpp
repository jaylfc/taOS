// SPDX-License-Identifier: GPL-3.0-or-later
#include "host.h"

#include <QEventLoop>
#include <QNetworkAccessManager>
#include <QNetworkProxy>
#include <QNetworkReply>
#include <QSslConfiguration>
#include <QTimer>
#include <QUuid>
#include <QXmlStreamReader>

bool Host::get(const QString &path, QUrlQuery q, QByteArray *body, QString *error, int timeoutMs, bool stoppable) {
    m_refused = false;
    QUrl u;
    u.setScheme("https");
    u.setHost(m_address);
    u.setPort(m_port - 5);
    u.setPath("/" + path);
    q.addQueryItem("uniqueid", "0123456789ABCDEF");
    q.addQueryItem("uuid", QUuid::createUuid().toString(QUuid::Id128));
    u.setQuery(q);

    QNetworkAccessManager nam;
    nam.setProxy(QNetworkProxy::NoProxy);
    nam.setRedirectPolicy(QNetworkRequest::ManualRedirectPolicy);
    QNetworkRequest r(u);
    QSslConfiguration c = QSslConfiguration::defaultConfiguration();
    c.setLocalCertificate(m_id.cert);
    c.setPrivateKey(m_id.key);
    c.setPeerVerifyMode(QSslSocket::VerifyPeer);
    c.setCaCertificates({m_pinned});
    r.setSslConfiguration(c);
    r.setAttribute(QNetworkRequest::Http2AllowedAttribute, false);

    bool stranger = false;
    std::unique_ptr<QNetworkReply> reply(nam.get(r));
    // The name in the certificate does not matter, the certificate itself does.
    QObject::connect(reply.get(), &QNetworkReply::sslErrors, [&](const QList<QSslError> &) {
        if (!m_pinned.isNull() && reply->sslConfiguration().peerCertificate() == m_pinned) reply->ignoreSslErrors();
        else stranger = true;
    });
    // Comes before the request is written.
    QObject::connect(reply.get(), &QNetworkReply::encrypted, [&] {
        if (m_pinned.isNull() || reply->sslConfiguration().peerCertificate() != m_pinned) { stranger = true; reply->abort(); }
    });
    QEventLoop loop;
    QTimer limit, poll;
    limit.setSingleShot(true);
    QObject::connect(&limit, &QTimer::timeout, reply.get(), &QNetworkReply::abort);
    QObject::connect(&poll, &QTimer::timeout, [&] { if (stoppable && *m_stop) reply->abort(); });
    QObject::connect(reply.get(), &QNetworkReply::finished, &loop, &QEventLoop::quit);
    limit.start(timeoutMs);
    poll.start(100);
    if (!reply->isFinished()) loop.exec();
    if (stranger) {
        m_refused = true;
        *error = "This is not the computer this device knows. Nothing was sent.";
        return false;
    }
    if (reply->error() != QNetworkReply::NoError) {
        *error = "No connection";
        qWarning("%s: %s", qPrintable(path), qPrintable(reply->errorString()));
        return false;
    }
    *body = reply->readAll();
    QXmlStreamReader x(*body);
    if (!x.readNextStartElement()) {
        *error = "The computer gave an answer that cannot be read";
        return false;
    }
    const int code = x.attributes().value("status_code").toInt();
    if (code == 200) return true;
    m_refused = true;
    *error = code == 401 ? QStringLiteral("This device is not allowed on the computer yet") : x.attributes().value("status_message").toString();
    if (error->isEmpty()) *error = QStringLiteral("The computer said no (%1)").arg(code);
    return false;
}

static QString tag(const QByteArray &xml, QLatin1StringView name) {
    QXmlStreamReader x(xml);
    while (!x.atEnd())
        if (x.readNext() == QXmlStreamReader::StartElement && x.name() == name) return x.readElementText(QXmlStreamReader::SkipChildElements);
    return {};
}

bool Host::info(HostInfo *o, QString *error) {
    QByteArray b;
    if (!get("serverinfo", {}, &b, error)) return false;
    o->appVersion = tag(b, QLatin1StringView("appversion"));
    o->gfeVersion = tag(b, QLatin1StringView("GfeVersion"));
    o->codecs = tag(b, QLatin1StringView("ServerCodecModeSupport")).toInt();
    o->currentApp = tag(b, QLatin1StringView("currentgame")).toInt();
    if (tag(b, QLatin1StringView("PairStatus")) != "1") {
        m_refused = true;
        *error = "This device is not allowed on the computer yet";
        return false;
    }
    return true;
}

bool Host::findApp(const QString &title, int *id, QString *error) {
    QByteArray b;
    if (!get("applist", {}, &b, error)) return false;
    QXmlStreamReader x(b);
    QString t;
    int i = 0;
    while (!x.atEnd()) {
        const auto k = x.readNext();
        if (k == QXmlStreamReader::StartElement) {
            if (x.name() == u"App") { t.clear(); i = 0; }
            else if (x.name() == u"AppTitle") t = x.readElementText();
            else if (x.name() == u"ID") i = x.readElementText().toInt();
        } else if (k == QXmlStreamReader::EndElement && x.name() == u"App" && i && !t.compare(title, Qt::CaseInsensitive)) {
            *id = i;
            return true;
        }
    }
    m_refused = true;
    *error = title + " is not offered by the computer";
    return false;
}

bool Host::start(const QString &verb, const QUrlQuery &q, QString *rtsp, QString *error) {
    QByteArray b;
    if (!get(verb, q, &b, error, 30000)) return false;
    *rtsp = tag(b, QLatin1StringView("sessionUrl0"));
    if (tag(b, verb == "launch" ? QLatin1StringView("gamesession") : QLatin1StringView("resume")).toLongLong() != 0) return true;
    m_refused = true;
    *error = "The computer did not start the app";
    return false;
}

bool Host::cancel(QString *error) {
    QByteArray b;
    return get("cancel", {}, &b, error, 4000, false);
}
