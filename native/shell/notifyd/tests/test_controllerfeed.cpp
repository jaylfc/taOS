// SPDX-License-Identifier: AGPL-3.0-or-later
// The controller feed against the shared fake controller (native/testing/fake_controller.py with the chat routes and
// /ws/chat of native/apps/messages/tests/fake_chat_controller.py), which enforces what the real one does: the
// taos_session cookie, the User-Agent the session is bound to, and the CSRF token on every POST. The feed reads the
// person's session from the same file the native apps use; nothing here touches a real controller or bus.
#include <QJsonArray>
#include <QJsonDocument>
#include <QNetworkAccessManager>
#include <QNetworkCookie>
#include <QNetworkReply>
#include <QProcess>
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
        return control(u"/__fake/chat"_s, {{u"seed"_s, true}}) && login();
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
        QFile f(runtime + u"/taos/session"_s);
        QVERIFY(f.open(QIODevice::WriteOnly | QIODevice::Truncate));
        f.write(QJsonDocument(QJsonObject{{u"v"_s, 1}, {u"base_url"_s, base}, {u"user_agent"_s, QString::fromLatin1(kUa)},
                                          {u"session"_s, token}, {u"csrf"_s, csrf}}).toJson());
        f.close();
        f.setPermissions(QFileDevice::ReadOwner | QFileDevice::WriteOwner);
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
QStringList keys(const QJsonObject &shown)
{
    QStringList k;
    for (const QJsonValue &a : shown[u"actions"_s].toArray())
        k << a[u"key"_s].toString();
    return k;
}
} // namespace

class TestControllerFeed : public QObject
{
    Q_OBJECT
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
        bool wasHidden(quint32 id, quint32 reason)
        {
            for (const auto &a : std::as_const(*hidden))
                if (a.at(0).toUInt() == id && a.at(1).toUInt() == reason)
                    return true;
            return false;
        }
    };

private Q_SLOTS:
    // ---- the two tests the card asks for ----------------------------------------------------------------------
    void a_decision_approve_answers_via_the_persons_session()
    {
        Rig r;
        QVERIFY(r.up());
        QTRY_VERIFY_WITH_TIMEOUT(r.feed->streaming(), 5000);
        QVERIFY(r.fake.control(u"/__fake/config"_s, {{u"add_decision"_s, QJsonObject{{u"id"_s, u"dec_t1"_s}, {u"type"_s, u"approve_deny"_s},
            {u"question"_s, u"Ship the release?"_s}, {u"options"_s, QJsonArray{QJsonObject{{u"label"_s, u"Approve"_s}, {u"value"_s, u"approve"_s}},
                                                                             QJsonObject{{u"label"_s, u"Deny"_s}, {u"value"_s, u"deny"_s}}}}}}}));
        r.fake.push(notificationFrame(u"tr-1"_s, decisionRow(901, u"dec_t1"_s)));
        QTRY_VERIFY_WITH_TIMEOUT(!r.find(u"Ship the release"_s).isEmpty(), 5000);
        const QJsonObject t = r.find(u"Ship the release"_s);
        QCOMPARE(keys(t), (QStringList{u"approve"_s, u"deny"_s}));
        QCOMPARE(t[u"actions"_s].toArray()[0][u"style"_s].toString(), u"primary"_s);
        QCOMPARE(t[u"actions"_s].toArray()[1][u"style"_s].toString(), u"danger"_s);
        QCOMPARE(t[u"app_key"_s].toString(), u"decisions"_s);
        QCOMPARE(t[u"desktop_entry"_s].toString(), u"my.taos.decisions"_s); // its icon and its app
        QCOMPARE(t[u"location"_s].toString(), u"taOS controller"_s);
        const quint32 id = quint32(t[u"id"_s].toInteger());
        r.hub.invokeAction(id, u"approve"_s);
        // The fake took it only with the person's cookie, their User-Agent and the CSRF token.
        QTRY_COMPARE_WITH_TIMEOUT(r.fake.get(u"/api/decisions/dec_t1"_s)[u"status"_s].toString(), u"answered"_s, 5000);
        QCOMPARE(r.fake.get(u"/api/decisions/dec_t1"_s)[u"answer"_s][u"value"_s].toString(), u"approve"_s);
        QTRY_VERIFY_WITH_TIMEOUT(r.wasHidden(id, 2), 5000);
    }

    void an_inline_reply_posts_to_the_dm()
    {
        Rig r;
        QVERIFY(r.up());
        QTRY_VERIFY_WITH_TIMEOUT(r.feed->chatting(), 5000);
        QVERIFY(r.fake.control(u"/__fake/chat"_s, {{u"add_message"_s, QJsonObject{{u"channel_id"_s, u"ch-alpha"_s},
            {u"author_id"_s, u"alpha"_s}, {u"content"_s, u"The build is green. Merge it?"_s}}}}));
        QVERIFY(r.fake.control(u"/__fake/chat"_s, {{u"frame"_s, QJsonObject{{u"type"_s, u"unread_tick"_s},
            {u"channel_id"_s, u"ch-alpha"_s}, {u"mention"_s, false}}}}));
        QTRY_VERIFY_WITH_TIMEOUT(!r.find(u"The build is green"_s).isEmpty(), 5000);
        const QJsonObject t = r.find(u"The build is green"_s);
        QVERIFY(t[u"inline_reply"_s].toBool());
        QCOMPARE(t[u"app_key"_s].toString(), u"taostalk"_s);
        QCOMPARE(t[u"desktop_entry"_s].toString(), u"my.taos.messages"_s);
        QCOMPARE(t[u"reply_placeholder"_s].toString(), u"Reply to alpha"_s);
        QCOMPARE(t[u"summary"_s].toString(), u"alpha"_s);
        const quint32 id = quint32(t[u"id"_s].toInteger());
        r.hub.reply(id, u"Yes, merge it"_s);
        QTRY_VERIFY_WITH_TIMEOUT([&] {
            for (const QJsonValue &p : r.fake.chatLog()[u"posts"_s].toArray())
                if (p[u"channel_id"_s].toString() == u"ch-alpha"_s && p[u"content"_s].toString() == u"Yes, merge it"_s)
                    return true;
            return false;
        }(), 5000);
        QTRY_VERIFY_WITH_TIMEOUT(r.wasHidden(id, 2), 5000);
    }

    // ---- the rules around them --------------------------------------------------------------------------------
    void a_session_only_decision_opens_the_decisions_app_instead()
    {
        Rig r;
        QVERIFY(r.up());
        QTRY_VERIFY_WITH_TIMEOUT(r.feed->streaming(), 5000);
        QVERIFY(r.fake.control(u"/__fake/config"_s, {{u"add_decision"_s, QJsonObject{{u"id"_s, u"dec_t2"_s}, {u"type"_s, u"approve_deny"_s},
            {u"metadata"_s, QJsonObject{{u"kind"_s, u"node_signin_link"_s}}}}}}));
        QJsonObject row = decisionRow(902, u"dec_t2"_s);
        row[u"message"_s] = u"Sign in the new node?"_s;
        r.fake.push(notificationFrame(u"tr-2"_s, row));
        QTRY_VERIFY_WITH_TIMEOUT(!r.find(u"Sign in the new node"_s).isEmpty(), 5000);
        const QJsonObject t = r.find(u"Sign in the new node"_s);
        QVERIFY(keys(t).isEmpty());                    // no Approve here: only the Decisions app answers these
        QVERIFY(t[u"has_default"_s].toBool());
        r.hub.invokeAction(quint32(t[u"id"_s].toInteger()), u"approve"_s); // refused: not offered
        r.hub.invokeAction(quint32(t[u"id"_s].toInteger()), u"default"_s);
        QTRY_COMPARE_WITH_TIMEOUT(r.launched, QStringList{u"taos-decisions"_s}, 3000);
        QCOMPARE(r.fake.get(u"/api/decisions/dec_t2"_s)[u"status"_s].toString(), u"pending"_s);
    }

    void a_failed_answer_brings_the_toast_back_with_the_reason()
    {
        Rig r;
        QVERIFY(r.up());
        QTRY_VERIFY_WITH_TIMEOUT(r.feed->streaming(), 5000);
        QVERIFY(r.fake.control(u"/__fake/config"_s, {{u"add_decision"_s, QJsonObject{{u"id"_s, u"dec_t3"_s}, {u"type"_s, u"approve_deny"_s}}}}));
        QVERIFY(r.fake.control(u"/__fake/config"_s, {{u"fail"_s, QJsonObject{{u"path"_s, u"/api/decisions/dec_t3/answer"_s},
            {u"status"_s, 500}, {u"message"_s, u"database is locked"_s}, {u"times"_s, 1}}}}));
        r.fake.push(notificationFrame(u"tr-3"_s, decisionRow(903, u"dec_t3"_s)));
        QTRY_VERIFY_WITH_TIMEOUT(!r.find(u"Ship the release"_s).isEmpty(), 5000);
        const quint32 id = quint32(r.find(u"Ship the release"_s)[u"id"_s].toInteger());
        const qsizetype before = r.shown->size();
        r.hub.invokeAction(id, u"deny"_s);
        QTRY_VERIFY_WITH_TIMEOUT(r.shown->size() > before, 5000);     // shown again, same id, saying why
        const QJsonObject again = r.shown->last().first().toJsonObject();
        QCOMPARE(quint32(again[u"id"_s].toInteger()), id);
        QVERIFY2(again[u"body"_s].toString().contains(u"Could not send your answer"_s), qPrintable(again[u"body"_s].toString()));
        QVERIFY(!r.wasHidden(id, 2));
        QCOMPARE(r.fake.get(u"/api/decisions/dec_t3"_s)[u"status"_s].toString(), u"pending"_s);
    }

    void a_new_csrf_token_is_taken_and_the_answer_still_goes_through()
    {
        Rig r;
        QVERIFY(r.up());
        QTRY_VERIFY_WITH_TIMEOUT(r.feed->streaming(), 5000);
        QVERIFY(r.fake.control(u"/__fake/config"_s, {{u"add_decision"_s, QJsonObject{{u"id"_s, u"dec_t4"_s}, {u"type"_s, u"approve_deny"_s}}}}));
        QVERIFY(r.fake.control(u"/__fake/config"_s, {{u"csrf_rotate"_s, true}})); // the session file's token is now stale
        r.fake.push(notificationFrame(u"tr-8"_s, decisionRow(908, u"dec_t4"_s)));
        QTRY_VERIFY_WITH_TIMEOUT(!r.find(u"Ship the release"_s).isEmpty(), 5000);
        const quint32 id = quint32(r.find(u"Ship the release"_s)[u"id"_s].toInteger());
        r.hub.invokeAction(id, u"approve"_s);
        QTRY_COMPARE_WITH_TIMEOUT(r.fake.get(u"/api/decisions/dec_t4"_s)[u"status"_s].toString(), u"answered"_s, 5000);
        QTRY_VERIFY_WITH_TIMEOUT(r.wasHidden(id, 2), 5000);
    }

    void a_refusal_brings_it_back_even_if_it_was_dismissed_meanwhile()
    {
        Rig r;
        QVERIFY(r.up());
        QTRY_VERIFY_WITH_TIMEOUT(r.feed->streaming(), 5000);
        QVERIFY(r.fake.control(u"/__fake/config"_s, {{u"add_decision"_s, QJsonObject{{u"id"_s, u"dec_t5"_s}, {u"type"_s, u"approve_deny"_s}}}}));
        QVERIFY(r.fake.control(u"/__fake/config"_s, {{u"delay_ms"_s, 800}, {u"delay_path"_s, u"/api/decisions/dec_t5/answer"_s},
            {u"fail"_s, QJsonObject{{u"path"_s, u"/api/decisions/dec_t5/answer"_s}, {u"status"_s, 503}, {u"message"_s, u"busy"_s}, {u"times"_s, 1}}}}));
        r.fake.push(notificationFrame(u"tr-9"_s, decisionRow(909, u"dec_t5"_s)));
        QTRY_VERIFY_WITH_TIMEOUT(!r.find(u"Ship the release"_s).isEmpty(), 5000);
        const quint32 id = quint32(r.find(u"Ship the release"_s)[u"id"_s].toInteger());
        r.hub.invokeAction(id, u"approve"_s);
        r.hub.dismiss(id, 2);                                  // swiped away while the answer is on its way
        QVERIFY(!r.hub.isLive(id));
        QTRY_VERIFY_WITH_TIMEOUT(r.hub.isLive(id), 5000);      // refused: back, saying why
        QVERIFY(r.shown->last().first().toJsonObject()[u"body"_s].toString().contains(u"busy"_s));
    }

    void one_decision_is_one_toast()
    {
        Rig r;
        QVERIFY(r.up());
        QTRY_VERIFY_WITH_TIMEOUT(r.feed->streaming(), 5000);
        QVERIFY(r.fake.control(u"/__fake/config"_s, {{u"add_decision"_s, QJsonObject{{u"id"_s, u"dec_t6"_s}, {u"type"_s, u"approve_deny"_s}}}}));
        r.fake.push(notificationFrame(u"tr-12"_s, decisionRow(912, u"dec_t6"_s)));
        QTRY_VERIFY_WITH_TIMEOUT(!r.find(u"Ship the release"_s).isEmpty(), 5000);
        r.fake.push(notificationFrame(u"tr-13"_s, decisionRow(913, u"dec_t6"_s))); // announced twice
        QTRY_COMPARE_WITH_TIMEOUT(r.count(u"Ship the release"_s), 2, 5000);
        QCOMPARE(r.shown->at(0).first().toJsonObject()[u"id"_s], r.shown->at(1).first().toJsonObject()[u"id"_s]);
        QVERIFY(r.shown->at(0).first().toJsonObject()[u"awaits_answer"_s].toBool());
    }

    void echoes_replays_and_answered_decisions_are_not_shown()
    {
        Rig r;
        QVERIFY(r.up());
        QTRY_VERIFY_WITH_TIMEOUT(r.feed->streaming(), 5000);
        // this computer's own notifications, echoed back by the controller
        r.fake.push(notificationFrame(u"tr-4"_s, {{u"id"_s, 904}, {u"title"_s, u"Mail"_s}, {u"message"_s, u"echo-of-os"_s},
                                                  {u"source"_s, u"os:org.example.mail"_s}}));
        // the stream's replay of what happened before it connected
        r.fake.push(notificationFrame(u"tr-5"_s, {{u"id"_s, 905}, {u"title"_s, u"Old"_s}, {u"message"_s, u"replayed-old"_s},
                                                  {u"source"_s, u"tasks"_s}}, QDateTime::currentMSecsSinceEpoch() / 1000.0 - 600));
        // an answered decision (answered elsewhere before its row came through), and one that is gone (404)
        QVERIFY(r.fake.control(u"/__fake/config"_s, {{u"add_decision"_s, QJsonObject{{u"id"_s, u"dec_2"_s},
            {u"type"_s, u"approve_deny"_s}, {u"status"_s, u"answered"_s}}}}));
        r.fake.push(notificationFrame(u"tr-6"_s, decisionRow(906, u"dec_2"_s)));
        r.fake.push(notificationFrame(u"tr-6b"_s, decisionRow(916, u"dec_gone"_s)));
        // a new one, twice (a reconnect replays it)
        const QJsonObject fresh{{u"id"_s, 907}, {u"title"_s, u"Task done"_s}, {u"message"_s, u"fresh-task"_s}, {u"source"_s, u"tasks"_s}};
        r.fake.push(notificationFrame(u"tr-7"_s, fresh));
        r.fake.push(notificationFrame(u"tr-7"_s, fresh));
        QTRY_VERIFY_WITH_TIMEOUT(!r.find(u"fresh-task"_s).isEmpty(), 5000);
        QTest::qWait(500);
        QCOMPARE(r.count(u"fresh-task"_s), 1);
        QCOMPARE(r.count(u"echo-of-os"_s), 0);
        QCOMPARE(r.count(u"replayed-old"_s), 0);
        QVERIFY(r.find(u"Ship the release"_s).isEmpty());
        QCOMPARE(r.find(u"fresh-task"_s)[u"app_key"_s].toString(), u"tasks"_s);
    }

    void the_persons_own_messages_and_agent_to_agent_channels_are_not_shown()
    {
        Rig r;
        QVERIFY(r.up());
        QTRY_VERIFY_WITH_TIMEOUT(r.feed->chatting(), 5000);
        QVERIFY(r.fake.control(u"/__fake/chat"_s, {{u"add_message"_s, QJsonObject{{u"channel_id"_s, u"ch-beta"_s},
            {u"author_id"_s, u"user"_s}, {u"author_type"_s, u"user"_s}, {u"content"_s, u"mine-own"_s}}}}));
        QVERIFY(r.fake.control(u"/__fake/chat"_s, {{u"frame"_s, QJsonObject{{u"type"_s, u"unread_tick"_s}, {u"channel_id"_s, u"ch-beta"_s}}}}));
        QVERIFY(r.fake.control(u"/__fake/chat"_s, {{u"add_message"_s, QJsonObject{{u"channel_id"_s, u"ch-a2a"_s},
            {u"author_id"_s, u"alpha"_s}, {u"content"_s, u"agents-among-themselves"_s}}}}));
        QVERIFY(r.fake.control(u"/__fake/chat"_s, {{u"frame"_s, QJsonObject{{u"type"_s, u"unread_tick"_s}, {u"channel_id"_s, u"ch-a2a"_s}}}}));
        QVERIFY(r.fake.control(u"/__fake/chat"_s, {{u"add_message"_s, QJsonObject{{u"channel_id"_s, u"ch-beta"_s},
            {u"author_id"_s, u"beta"_s}, {u"content"_s, u"beta-says-hi"_s}}}}));
        QVERIFY(r.fake.control(u"/__fake/chat"_s, {{u"frame"_s, QJsonObject{{u"type"_s, u"unread_tick"_s}, {u"channel_id"_s, u"ch-beta"_s}}}}));
        QTRY_VERIFY_WITH_TIMEOUT(!r.find(u"beta-says-hi"_s).isEmpty(), 5000);
        QCOMPARE(r.count(u"mine-own"_s), 0);
        QCOMPARE(r.count(u"agents-among-themselves"_s), 0);
        // a click opens the conversation in Messages
        r.hub.invokeAction(quint32(r.find(u"beta-says-hi"_s)[u"id"_s].toInteger()), u"default"_s);
        QTRY_COMPARE_WITH_TIMEOUT(r.launched, QStringList{u"taos-messages --channel ch-beta"_s}, 3000);
    }

    void the_persons_notification_level_for_a_conversation_is_kept()
    {
        Rig r;
        QVERIFY(r.up());
        QTRY_VERIFY_WITH_TIMEOUT(r.feed->chatting(), 5000);
        QVERIFY(r.fake.control(u"/__fake/chat"_s, {{u"levels"_s, QJsonObject{{u"ch-alpha"_s, u"muted"_s}, {u"ch-beta"_s, u"mentions"_s}}}}));
        auto say = [&](const QString &ch, const QString &who, const QString &text, bool mention) {
            QVERIFY(r.fake.control(u"/__fake/chat"_s, {{u"add_message"_s, QJsonObject{{u"channel_id"_s, ch}, {u"author_id"_s, who}, {u"content"_s, text}}}}));
            QVERIFY(r.fake.control(u"/__fake/chat"_s, {{u"frame"_s, QJsonObject{{u"type"_s, u"unread_tick"_s}, {u"channel_id"_s, ch}, {u"mention"_s, mention}}}}));
        };
        say(u"ch-alpha"_s, u"alpha"_s, u"muted-one"_s, true);
        say(u"ch-beta"_s, u"beta"_s, u"no-mention"_s, false);
        say(u"ch-beta"_s, u"beta"_s, u"at-mention"_s, true);
        QTRY_VERIFY_WITH_TIMEOUT(!r.find(u"at-mention"_s).isEmpty(), 5000);
        QCOMPARE(r.count(u"muted-one"_s), 0);
        QCOMPARE(r.count(u"no-mention"_s), 0);
        QCOMPARE(r.find(u"at-mention"_s)[u"summary"_s].toString(), u"beta"_s); // the conversation's name
    }

    void it_reconnects_and_picks_up_a_new_sign_in()
    {
        Rig r;
        QVERIFY(r.up());
        QTRY_VERIFY_WITH_TIMEOUT(r.feed->streaming(), 5000);
        const QJsonObject first{{u"id"_s, 910}, {u"title"_s, u"T"_s}, {u"message"_s, u"before-the-drop"_s}, {u"source"_s, u"tasks"_s}};
        r.fake.push(notificationFrame(u"tr-10"_s, first));
        QTRY_VERIFY_WITH_TIMEOUT(!r.find(u"before-the-drop"_s).isEmpty(), 5000);
        // the session ends: refused until the person signs in again, then it carries on with the new session
        QVERIFY(r.fake.control(u"/__fake/config"_s, {{u"expire"_s, true}, {u"drop_sse"_s, true}}));
        QTRY_VERIFY_WITH_TIMEOUT(!r.feed->streaming(), 5000);
        QTest::qWait(600);
        QVERIFY(!r.feed->streaming());
        QVERIFY(r.fake.login());
        r.fake.writeSession(r.dir.path());
        QTRY_VERIFY_WITH_TIMEOUT(r.feed->streaming(), 5000);
        r.fake.push(notificationFrame(u"tr-10"_s, first)); // the replay of one already shown
        r.fake.push(notificationFrame(u"tr-11"_s, {{u"id"_s, 911}, {u"title"_s, u"T"_s}, {u"message"_s, u"after-the-drop"_s}, {u"source"_s, u"tasks"_s}}));
        QTRY_VERIFY_WITH_TIMEOUT(!r.find(u"after-the-drop"_s).isEmpty(), 5000);
        QCOMPARE(r.count(u"before-the-drop"_s), 1);
    }

    void the_controllers_clock_is_read_from_its_date_header()
    {
        QCOMPARE(SseStream::httpDate("Wed, 16 Dec 2026 10:00:00 GMT"), 1797415200.0);
        QCOMPARE(SseStream::httpDate("Wed, 16 Dec 2026 10:00:00 +0000"), 1797415200.0);
        QCOMPARE(SseStream::httpDate("yesterday"), 0.0);
        QCOMPARE(SseStream::httpDate(""), 0.0);
    }

    // ---- the WebSocket framing (RFC 6455) -----------------------------------------------------------------------
    void websocket_accept_key_is_the_rfc_example()
    {
        QCOMPARE(WsClient::acceptFor("dGhlIHNhbXBsZSBub25jZQ=="), QByteArray("s3pPLMBiTxaQ9kYGzzhZRbK+xOo="));
    }

    void websocket_frames_round_trip_at_every_length_form()
    {
        for (const int n : {0, 5, 125, 126, 300, 65535, 65536, 70000}) {
            const QByteArray payload(n, 'x');
            const QByteArray wire = WsClient::encode(0x1, payload, 0x37fa213d);
            QCOMPARE(quint8(wire[0]), quint8(0x81));
            QVERIFY(quint8(wire[1]) & 0x80); // a client always masks
            WsClient::Frame f;
            QCOMPARE(WsClient::decode(wire, &f), qsizetype(wire.size()));
            QCOMPARE(f.opcode, 1);
            QVERIFY(f.fin);
            QCOMPARE(f.payload, payload);
            QCOMPARE(WsClient::decode(wire.left(wire.size() - 1), &f), qsizetype(0)); // incomplete: wait for more
        }
        // the RFC's unmasked "Hello" from a server, and a fragment of it
        WsClient::Frame f;
        QCOMPARE(WsClient::decode(QByteArray::fromHex("810548656c6c6f"), &f), qsizetype(7));
        QCOMPARE(f.payload, QByteArray("Hello"));
        QCOMPARE(WsClient::decode(QByteArray::fromHex("010348656c"), &f), qsizetype(5));
        QVERIFY(!f.fin);
        QCOMPARE(f.opcode, 1);
    }

    void websocket_refuses_what_breaks_the_protocol()
    {
        WsClient::Frame f;
        QCOMPARE(WsClient::decode(QByteArray::fromHex("c10548656c6c6f"), &f), qsizetype(-1)); // a reserved bit
        QCOMPARE(WsClient::decode(QByteArray::fromHex("097e0080") + QByteArray(128, 'p'), &f), qsizetype(-1)); // long ping
        QCOMPARE(WsClient::decode(QByteArray::fromHex("0905") + "hello", &f), qsizetype(-1)); // fragmented ping
        QCOMPARE(WsClient::decode(QByteArray::fromHex("817f0000000000200000"), &f), qsizetype(-1)); // over the size cap
    }
};

QTEST_MAIN(TestControllerFeed)
#include "test_controllerfeed.moc"
