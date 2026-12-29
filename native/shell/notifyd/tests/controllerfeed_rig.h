// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// What the controller feed tests share: the fake controller as a child process, and a feed wired to a hub.
#include <QJsonArray>
#include <QJsonDocument>
#include <QNetworkAccessManager>
#include <QNetworkCookie>
#include <QNetworkReply>
#include <QProcess>
#include <QSaveFile>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QtTest>

#include "controllerfeed.h"
#include "presenter.h"
#include "ssestream.h"
#include "wsclient.h"

using namespace Taos::Notifyd;
using namespace Qt::StringLiterals;

namespace {
const QByteArray kUa = "taOS-native/notifyd-test";

struct Fake
{
    QProcess proc;
    QString base;
    QString token, csrf;
    QNetworkAccessManager net;

    bool start()
    {
        proc.setProgram(u"python3"_s);
        proc.setArguments({QStringLiteral(TAOS_FAKE_CHAT_CONTROLLER), u"--port"_s, u"0"_s});
        proc.start();
        if (!proc.waitForStarted(5000))
            return false;
        QByteArray out;
        for (int i = 0; i < 100 && !out.contains('\n'); ++i) {
            proc.waitForReadyRead(100);
            out += proc.readAllStandardOutput();
        }
        static const QByteArray kReady = "LISTENING ";
        const QByteArray line = out.left(out.indexOf('\n')).trimmed();
        if (!line.startsWith(kReady))
            return false;
        base = u"http://127.0.0.1:"_s + QString::fromLatin1(line.mid(kReady.size()));
        return control(u"/__fake/chat"_s, {{u"seed"_s, true}}) && login() && nothingOpen();
    }
    /// The fixtures hold one open question, which the feed would fetch: the tests store their own.
    bool nothingOpen()
    {
        return control(u"/__fake/config"_s, {{u"add_decision"_s, QJsonObject{{u"id"_s, u"dec_1"_s},
                                                                             {u"status"_s, u"answered"_s}}}});
    }
    ~Fake()
    {
        proc.kill();
        proc.waitForFinished(3000);
    }
    QNetworkReply *wait(QNetworkReply *r)
    {
        QSignalSpy done(r, &QNetworkReply::finished);
        if (!r->isFinished())
            done.wait(5000);
        return r;
    }
    bool control(const QString &path, const QJsonObject &body)
    {
        QNetworkRequest q(QUrl(base + path));
        q.setHeader(QNetworkRequest::ContentTypeHeader, u"application/json"_s);
        std::unique_ptr<QNetworkReply> r(wait(net.post(q, QJsonDocument(body).toJson())));
        return r->error() == QNetworkReply::NoError;
    }
    bool login()
    {
        QNetworkRequest q(QUrl(base + u"/auth/login"_s));
        q.setHeader(QNetworkRequest::ContentTypeHeader, u"application/json"_s);
        q.setHeader(QNetworkRequest::UserAgentHeader, QString::fromLatin1(kUa));
        std::unique_ptr<QNetworkReply> r(wait(net.post(
            q, QJsonDocument(QJsonObject{{u"username"_s, u"alex"_s}, {u"password"_s, u"hunter2-secret-pw"_s}}).toJson())));
        for (const QNetworkCookie &c : r->header(QNetworkRequest::SetCookieHeader).value<QList<QNetworkCookie>>()) {
            if (c.name() == "taos_session") token = QString::fromLatin1(c.value());
            if (c.name() == "csrf_token") csrf = QString::fromLatin1(c.value());
        }
        return !token.isEmpty() && !csrf.isEmpty();
    }
    /// GET as the person (the same session), for checking what the controller now holds.
    QJsonObject get(const QString &path)
    {
        QNetworkRequest q(QUrl(base + path));
        q.setHeader(QNetworkRequest::UserAgentHeader, QString::fromLatin1(kUa));
        q.setRawHeader("Cookie", ("taos_session=" + token).toLatin1());
        std::unique_ptr<QNetworkReply> r(wait(net.get(q)));
        return QJsonDocument::fromJson(r->readAll()).object();
    }
    QJsonObject chatLog()
    {
        std::unique_ptr<QNetworkReply> r(wait(net.get(QNetworkRequest(QUrl(base + u"/__fake/chat"_s)))));
        return QJsonDocument::fromJson(r->readAll()).object();
    }
    void push(const QJsonObject &frame) { QVERIFY(control(u"/__fake/config"_s, {{u"push"_s, frame}})); }
    void writeSession(const QString &runtime)
    {
        QDir().mkpath(runtime + u"/taos"_s);
        QFile::setPermissions(runtime + u"/taos"_s, QFileDevice::ReadOwner | QFileDevice::WriteOwner | QFileDevice::ExeOwner);
        QSaveFile f(runtime + u"/taos/session"_s); // replaced by rename, as the apps write it
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.setPermissions(QFileDevice::ReadOwner | QFileDevice::WriteOwner);
        f.write(QJsonDocument(QJsonObject{{u"v"_s, 1}, {u"base_url"_s, base}, {u"user_agent"_s, QString::fromLatin1(kUa)},
                                          {u"session"_s, token}, {u"csrf"_s, csrf}}).toJson());
        QVERIFY(f.commit());
    }
};

QJsonObject notificationFrame(const QString &traceId, const QJsonObject &row, double ts = -1)
{
    return {{u"type"_s, u"notification.added"_s}, {u"payload"_s, row}, {u"id"_s, traceId},
            {u"ts"_s, ts >= 0 ? ts : QDateTime::currentMSecsSinceEpoch() / 1000.0}};
}
QJsonObject decisionRow(int id, const QString &decisionId, const QString &type = u"approve_deny"_s)
{
    return {{u"id"_s, id}, {u"title"_s, u"Decision needed"_s}, {u"message"_s, u"alpha needs a decision: Ship the release?"_s},
            {u"level"_s, u"info"_s}, {u"source"_s, u"decisions"_s}, {u"read"_s, false},
            {u"data"_s, QJsonObject{{u"decision_type"_s, type}, {u"decision_id"_s, decisionId}, {u"kind"_s, u"decision"_s},
                                    {u"from_agent"_s, u"alpha"_s}, {u"priority"_s, u"normal"_s},
                                    {u"options"_s, QJsonArray{QJsonObject{{u"label"_s, u"Approve"_s}, {u"value"_s, u"approve"_s}},
                                                              QJsonObject{{u"label"_s, u"Deny"_s}, {u"value"_s, u"deny"_s}}}}}}};
}
QJsonObject dm(const QString &id, const QStringList &members, const QString &owner = {})
{
    QJsonObject settings;
    if (!owner.isEmpty())
        settings[u"owner_user_id"_s] = owner;
    return {{u"id"_s, id}, {u"name"_s, id}, {u"type"_s, u"dm"_s}, {u"members"_s, QJsonArray::fromStringList(members)},
            {u"settings"_s, settings}};
}
QStringList keys(const QJsonObject &shown)
{
    QStringList k;
    for (const QJsonValue &a : shown[u"actions"_s].toArray())
        k << a[u"key"_s].toString();
    return k;
}

struct Rig
{
    Fake fake;
    QTemporaryDir dir;
    PresenterHub hub;
    std::unique_ptr<ControllerFeed> feed;
    QStringList launched;
    std::unique_ptr<QSignalSpy> shown, hidden;
    bool up()
    {
        if (!fake.start())
            return false;
        return watch();
    }
    /// Sign in on this computer and start the feed (after the fake has been set up).
    bool watch()
    {
        fake.writeSession(dir.path());
        ControllerFeed::Options o;
        o.runtimeDir = dir.path();
        o.reconnectMinMs = 100;
        o.reconnectMaxMs = 400;
        o.launcher = [this](const QString &program, const QStringList &args) {
            launched << (QStringList{program} + args).join(u' ');
            return true;
        };
        shown = std::make_unique<QSignalSpy>(&hub, &PresenterHub::shown);
        hidden = std::make_unique<QSignalSpy>(&hub, &PresenterHub::hidden);
        feed = std::make_unique<ControllerFeed>(&hub, o);
        feed->start();
        return true;
    }
    /// The newest toast shown whose summary or app matches.
    QJsonObject find(const QString &text)
    {
        for (qsizetype i = shown->size() - 1; i >= 0; --i) {
            const QJsonObject o = shown->at(i).first().toJsonObject();
            if (o[u"summary"_s].toString().contains(text) || o[u"body"_s].toString().contains(text))
                return o;
        }
        return {};
    }
    int count(const QString &text)
    {
        int n = 0;
        for (const auto &a : std::as_const(*shown))
            n += a.first().toJsonObject()[u"body"_s].toString().contains(text) ? 1 : 0;
        return n;
    }
    /// A message lands in `channel` and the controller ticks this person for it.
    void say(const QString &channel, const QString &text)
    {
        QVERIFY(fake.control(u"/__fake/chat"_s, {{u"add_message"_s, QJsonObject{{u"channel_id"_s, channel},
            {u"author_id"_s, u"alpha"_s}, {u"content"_s, text}}}}));
        QVERIFY(fake.control(u"/__fake/chat"_s, {{u"frame"_s, QJsonObject{{u"type"_s, u"unread_tick"_s}, {u"channel_id"_s, channel}}}}));
    }
    void me(const QJsonObject &user)
    {
        QVERIFY(fake.control(u"/__fake/chat"_s, {{u"users"_s, QJsonObject{{fake.token, user}}}}));
    }
    quint32 idOf(const QString &text) { return quint32(find(text)[u"id"_s].toInteger()); }
    QString lastOf(const QString &list) { return fake.chatLog()[list].toArray().last().toString(); }
    qsizetype sizeOf(const QString &list) { return fake.chatLog()[list].toArray().size(); }
    int asked(const QString &channel)
    {
        int n = 0;
        for (const QJsonValue &p : fake.chatLog()[u"gets"_s].toArray())
            n += p.toString().contains(u"/channels/"_s + channel + u'/') ? 1 : 0;
        return n;
    }
    int stat(const QString &key)
    {
        std::unique_ptr<QNetworkReply> r(fake.wait(fake.net.get(QNetworkRequest(QUrl(fake.base + u"/__fake/stats"_s)))));
        return QJsonDocument::fromJson(r->readAll()).object()[key].toInt();
    }
    bool wasHidden(quint32 id, quint32 reason)
    {
        for (const auto &a : std::as_const(*hidden))
            if (a.at(0).toUInt() == id && a.at(1).toUInt() == reason)
                return true;
        return false;
    }
};
} // namespace
