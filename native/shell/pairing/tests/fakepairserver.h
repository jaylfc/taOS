// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// A small stand-in for the controller's three routes the dialog uses, on 127.0.0.1: the event stream (held
// open), the request to show, and the answer to it.
#include <QDateTime>
#include <QJsonDocument>
#include <QJsonObject>
#include <QPointer>
#include <QTcpServer>
#include <QTcpSocket>

class FakePairServer : public QObject
{
public:
    QJsonObject current;          ///< what `active` answers; empty means null
    int decisionStatus = 200;
    int activeStatus = 200;
    bool goneOnDecision = false;  ///< answered elsewhere before ours arrived
    QByteArray boundCsrf; ///< when set, any other token is refused and this one handed out
    bool dropDecision = false;    ///< close without answering
    int activeCalls = 0, streamCalls = 0;
    QList<QJsonObject> decisions; ///< {id, approve, cookie, csrf}
    QList<QPointer<QTcpSocket>> streams;

    FakePairServer()
    {
        connect(&m_srv, &QTcpServer::newConnection, this, [this] {
            while (QTcpSocket *s = m_srv.nextPendingConnection()) {
                connect(s, &QTcpSocket::readyRead, this, [this, s] { read(s); });
                connect(s, &QTcpSocket::disconnected, s, &QObject::deleteLater);
            }
        });
    }
    bool listen() { return m_srv.listen(QHostAddress::LocalHost, m_port) && (m_port = m_srv.serverPort()); }
    QString url() const { return QStringLiteral("http://127.0.0.1:%1").arg(m_port); }
    /// The controller goes away: nothing listens and the held stream ends.
    void stop()
    {
        m_srv.close();
        for (const auto &s : std::as_const(streams))
            if (s)
                s->abort();
        streams.clear();
    }
    void event(const QString &state, const QString &id, const QString &type = QStringLiteral("device_pair_request"))
    {
        const QJsonObject frame{{"type", type}, {"payload", QJsonObject{{"id", id}, {"state", state}}}, {"ts", 1}, {"id", "t"}};
        for (const auto &s : std::as_const(streams))
            if (s)
                s->write("id: 1\ndata: " + QJsonDocument(frame).toJson(QJsonDocument::Compact) + "\n\n");
    }
    static QJsonObject make(const QString &id, const QString &qrText, const QString &state = QStringLiteral("waiting"),
                            int seconds = 300)
    {
        return {{"id", id},
                {"display_name", "Kitchen Slate"},
                {"platform", "embedded"},
                {"address", "fd00::17"},
                {"verify_code", "482913"},
                {"state", state},
                {"expires_at", QDateTime::currentDateTimeUtc().addSecs(seconds).toString(Qt::ISODateWithMs)},
                {"qr_text", state == QLatin1String("scanned") || qrText.isEmpty() ? QJsonValue() : QJsonValue(qrText)},
                {"qr_unavailable_reason", QJsonValue()}};
    }

private:
    void read(QTcpSocket *s)
    {
        QByteArray buf = s->property("buf").toByteArray() + s->readAll();
        s->setProperty("buf", buf);
        const int head = buf.indexOf("\r\n\r\n");
        if (head < 0)
            return;
        const QList<QByteArray> lines = buf.left(head).split('\n');
        const QList<QByteArray> first = lines.first().trimmed().split(' ');
        QMap<QByteArray, QByteArray> headers;
        for (int i = 1; i < lines.size(); ++i) {
            const int c = lines[i].indexOf(':');
            if (c > 0)
                headers[lines[i].left(c).trimmed().toLower()] = lines[i].mid(c + 1).trimmed();
        }
        if (buf.size() < head + 4 + headers.value("content-length", "0").toInt())
            return;
        s->setProperty("buf", QByteArray());
        const QByteArray method = first.value(0), path = first.value(1);
        if (path == "/api/events/stream") {
            ++streamCalls;
            s->write("HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nConnection: close\r\n\r\n:keepalive\n\n");
            streams.append(s);
        } else if (path == "/api/devices/pair-requests/active") {
            ++activeCalls;
            const QJsonObject body{{"request", current.isEmpty() ? QJsonValue() : QJsonValue(current)}};
            answer(s, activeStatus, QJsonDocument(body).toJson(QJsonDocument::Compact));
        } else if (method == "POST" && path.endsWith("/decision")) {
            const QJsonObject b = QJsonDocument::fromJson(buf.mid(head + 4)).object();
            decisions.append({{"id", QString::fromUtf8(path.split('/').value(4))},
                              {"approve", b.value("approve")},
                              {"body", b},
                              {"cookie", QString::fromUtf8(headers.value("cookie"))},
                              {"csrf", QString::fromUtf8(headers.value("x-csrf-token"))}});
            if (dropDecision) {
                s->abort();
                return;
            }
            if (!boundCsrf.isEmpty() && headers.value("x-csrf-token") != boundCsrf) {
                // As the controller does it: the old cookie deleted, then the new one, on the refusal itself.
                answer(s, 403, "{\"detail\":\"CSRF\"}",
                       "Set-Cookie: csrf_token=\"\"; expires=Thu, 01 Jan 1970 00:00:00 GMT; Max-Age=0; Path=/\r\n"
                       "Set-Cookie: csrf_token=" + boundCsrf + "; Path=/; SameSite=strict\r\n");
                return;
            }
            if (decisionStatus == 200 || goneOnDecision)
                current = {};
            answer(s, decisionStatus, decisionStatus == 200 ? "{\"status\":\"ok\"}" : "{\"error\":\"no\"}");
        } else {
            answer(s, 404, "{}");
        }
    }
    static void answer(QTcpSocket *s, int status, const QByteArray &body, const QByteArray &headers = {})
    {
        s->write("HTTP/1.1 " + QByteArray::number(status) + " X\r\nContent-Type: application/json\r\nContent-Length: "
                 + QByteArray::number(body.size()) + "\r\n" + headers + "Connection: close\r\n\r\n" + body);
        s->disconnectFromHost();
    }
    QTcpServer m_srv;
    quint16 m_port = 0;
};
