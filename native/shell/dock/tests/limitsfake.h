// SPDX-License-Identifier: AGPL-3.0-or-later
// A fake controller on 127.0.0.1 for the AI limits tests, and answers in the shape of GET /api/ai-limits.
#pragma once
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QTcpServer>
#include <QTcpSocket>
#include <QTimeZone>

namespace LimitsFake {
using namespace Qt::StringLiterals;

// Monday 28 December 2026, 12:00 UTC: the clock the tests control.
inline qint64 now() { return QDateTime(QDate(2026, 12, 28), QTime(12, 0), QTimeZone::UTC).toSecsSinceEpoch(); }
// Friday 1 January 2027, 12:25 UTC.
inline qint64 friday() { return QDateTime(QDate(2027, 1, 1), QTime(12, 25), QTimeZone::UTC).toSecsSinceEpoch(); }

inline QJsonObject window(const QString &kind, int left, qint64 resets) {
    return {{u"kind"_s, kind}, {u"left_percent"_s, left}, {u"resets_at"_s, resets}};
}
// A plan as the controller builds it: the top fields belong to the tightest window.
inline QJsonObject plan(const QString &name, const QJsonArray &windows, qint64 seen = now()) {
    QJsonObject tight = windows.first().toObject();
    for (const QJsonValue &v : windows)
        if (v[u"left_percent"_s].toInt() < tight.value(u"left_percent"_s).toInt()) tight = v.toObject();
    return {{u"tool"_s, name.toLower()}, {u"bucket"_s, u"main"_s}, {u"name"_s, name},
            {u"left_percent"_s, tight.value(u"left_percent"_s)}, {u"window"_s, tight.value(u"kind"_s)},
            {u"resets_at"_s, tight.value(u"resets_at"_s)}, {u"seen_at"_s, seen}, {u"windows"_s, windows}};
}
inline QJsonObject week(const QString &name, int left) { return plan(name, {window(u"week"_s, left, friday())}); }
inline QByteArray answer(const QJsonArray &plans) {
    return QJsonDocument(QJsonObject{{u"on"_s, true}, {u"plans"_s, plans}}).toJson(QJsonDocument::Compact);
}

class Controller : public QObject {
public:
    int status = 200;
    bool hold = false;
    bool holdAgents = false;
    QByteArray body = answer({});
    QStringList asked;   // the paths asked for, in order
    QList<QTcpSocket *> held, heldAgents;
    QTcpServer server;

    bool start(const QString &runtimeDir) {
        if (!server.listen(QHostAddress::LocalHost, 0)) return false;
        connect(&server, &QTcpServer::newConnection, this, [this] {
            while (QTcpSocket *s = server.nextPendingConnection())
                connect(s, &QTcpSocket::readyRead, this, [this, s] {
                    const QString path = QString::fromUtf8(s->readAll().split('\n').value(0).split(' ').value(1));
                    if (path.isEmpty()) return;
                    asked << path;
                    if (path != u"/api/ai-limits"_s) {
                        if (holdAgents) { heldAgents << s; return; }
                        return reply(s, 404, {});
                    }
                    if (hold) { held << s; return; }
                    reply(s, status, body);
                });
        });
        QDir().mkpath(runtimeDir + u"/taos"_s);
        QFile f(runtimeDir + u"/taos/session"_s);
        if (!f.open(QIODevice::WriteOnly)) return false;
        f.write(u"{\"base_url\":\"http://127.0.0.1:%1\",\"user_agent\":\"taos-test\",\"session\":\"test-tok\"}"_s
                    .arg(server.serverPort()).toUtf8());
        f.close();
        return f.setPermissions(QFileDevice::ReadOwner | QFileDevice::WriteOwner);
    }
    static void reply(QTcpSocket *s, int code, const QByteArray &b) {
        s->write("HTTP/1.1 " + QByteArray::number(code) + " X\r\nContent-Type: application/json\r\n"
                 + (code == 302 ? "Location: /elsewhere\r\n" : "") + "Content-Length: " + QByteArray::number(b.size())
                 + "\r\nConnection: close\r\n\r\n" + b);
        s->disconnectFromHost();
    }
    int limitsAsked() const { return int(asked.count(u"/api/ai-limits"_s)); }
};
}  // namespace LimitsFake
