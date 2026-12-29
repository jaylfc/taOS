// SPDX-License-Identifier: AGPL-3.0-or-later
// A waiting question: it has no time limit, and it goes everywhere on this computer once it is answered or
// withdrawn anywhere else. Against the same fake controller as test_controllerfeed; nothing real is touched.
#include "controllerfeed_rig.h"

namespace {
QJsonObject decision(const QString &id, const QString &status = u"pending"_s, const QString &parent = {})
{
    QJsonObject d{{u"id"_s, id}, {u"type"_s, u"approve_deny"_s}, {u"status"_s, status},
                  {u"question"_s, u"Question %1?"_s.arg(id)}};
    if (!parent.isEmpty())
        d[u"parent_decision_id"_s] = parent;
    return d;
}
QJsonObject row(int rowId, const QString &decisionId)
{
    QJsonObject r = decisionRow(rowId, decisionId);
    r[u"message"_s] = u"alpha needs a decision: Question %1?"_s.arg(decisionId);
    return r;
}
QJsonObject frame(const QString &type, const QJsonObject &payload)
{
    static int n = 0;
    return {{u"type"_s, type}, {u"payload"_s, payload}, {u"id"_s, u"ev-%1"_s.arg(++n)},
            {u"ts"_s, QDateTime::currentMSecsSinceEpoch() / 1000.0}};
}
QJsonObject closedFrame(const QString &type, const QString &decisionId, const QString &status)
{
    return frame(type, {{u"id"_s, decisionId}, {u"decision_id"_s, decisionId}, {u"status"_s, status}});
}
void store(Rig &r, const QJsonObject &d) { QVERIFY(r.fake.control(u"/__fake/config"_s, {{u"add_decision"_s, d}})); }
/// The question is stored, its bell row added and announced; returns the toast's id.
quint32 ask(Rig &r, int rowId, const QString &decisionId, const QString &parent = {})
{
    store(r, decision(decisionId, u"pending"_s, parent));
    QJsonObject bell = row(rowId, decisionId);
    r.fake.control(u"/__fake/config"_s, {{u"add_notification"_s, bell}});
    r.fake.push(notificationFrame(u"tr-%1"_s.arg(rowId), bell));
    const QString text = u"Question %1?"_s.arg(decisionId);
    [&] { QTRY_VERIFY_WITH_TIMEOUT(!r.find(text).isEmpty(), 5000); }();
    return r.idOf(text);
}
bool unread(Rig &r, int rowId)
{
    std::unique_ptr<QNetworkReply> reply(r.fake.wait(r.fake.net.get([&] {
        QNetworkRequest q(QUrl(r.fake.base + u"/api/notifications"_s));
        q.setHeader(QNetworkRequest::UserAgentHeader, QString::fromLatin1(kUa));
        q.setRawHeader("Cookie", ("taos_session=" + r.fake.token).toLatin1());
        return q;
    }())));
    for (const QJsonValue &v : QJsonDocument::fromJson(reply->readAll()).array())
        if (v[u"id"_s].toInt() == rowId)
            return !v[u"read"_s].toBool();
    return false;
}
} // namespace

#define UP(r)                                                                                                        \
    QVERIFY(r.up());                                                                                                  \
    QTRY_VERIFY_WITH_TIMEOUT(r.feed->streaming(), 5000)

class TestControllerWaiting : public QObject
{
    Q_OBJECT

private Q_SLOTS:
    void a_question_has_no_time_limit_and_a_message_keeps_the_normal_one()
    {
        Rig r;
        UP(r);
        ask(r, 901, u"a"_s);
        QCOMPARE(r.find(u"Question a?"_s)[u"expire_ms"_s].toInt(), 0);
        // One that is answered in Decisions (no buttons here) is a question all the same, and is marked as one.
        store(r, QJsonObject{{u"id"_s, u"pick"_s}, {u"type"_s, u"single_select"_s}, {u"question"_s, u"Question pick?"_s}});
        r.fake.push(notificationFrame(u"tr-pick"_s, row(902, u"pick"_s)));
        QTRY_VERIFY_WITH_TIMEOUT(!r.find(u"Question pick?"_s).isEmpty(), 5000);
        QCOMPARE(r.find(u"Question pick?"_s)[u"expire_ms"_s].toInt(), 0);
        QVERIFY(r.find(u"Question pick?"_s)[u"question"_s].toBool());
        r.fake.push(notificationFrame(u"tr-plain"_s, {{u"id"_s, 903}, {u"title"_s, u"Backup"_s},
            {u"message"_s, u"Backup finished"_s}, {u"source"_s, u"backup"_s}}));
        QTRY_VERIFY_WITH_TIMEOUT(!r.find(u"Backup finished"_s).isEmpty(), 5000);
        QCOMPARE(r.find(u"Backup finished"_s)[u"expire_ms"_s].toInt(), -1);
        QVERIFY(!r.find(u"Backup finished"_s)[u"question"_s].toBool());
    }

    void answered_or_withdrawn_elsewhere_leaves_and_a_note_does_not()
    {
        Rig r;
        UP(r);
        const quint32 a = ask(r, 901, u"a"_s);
        const quint32 b = ask(r, 902, u"b"_s);
        r.fake.push(closedFrame(u"decision.note"_s, u"a"_s, u"pending"_s));
        r.fake.push(closedFrame(u"decision.answered"_s, u"b"_s, u"answered"_s));
        QTRY_VERIFY_WITH_TIMEOUT(!r.hub.isLive(b), 5000);
        QVERIFY(r.hub.isLive(a));
        QTRY_VERIFY_WITH_TIMEOUT(!unread(r, 902), 5000);
        QVERIFY(unread(r, 901));
        r.fake.push(closedFrame(u"decision.withdrawn"_s, u"a"_s, u"withdrawn"_s));
        QTRY_VERIFY_WITH_TIMEOUT(!r.hub.isLive(a), 5000);
        QTRY_VERIFY_WITH_TIMEOUT(!unread(r, 901), 5000);
    }

    void an_archived_row_takes_its_item_and_nothing_else()
    {
        Rig r;
        UP(r);
        const quint32 a = ask(r, 901, u"a"_s);
        r.fake.push(notificationFrame(u"tr-p"_s, {{u"id"_s, 903}, {u"title"_s, u"Access"_s},
            {u"message"_s, u"A request waits"_s}, {u"source"_s, u"auth"_s}}));
        QTRY_VERIFY_WITH_TIMEOUT(!r.find(u"A request waits"_s).isEmpty(), 5000);
        const quint32 p = r.idOf(u"A request waits"_s);
        r.fake.push(frame(u"notification.archived"_s, {{u"ids"_s, QJsonArray{903}}}));
        QTRY_VERIFY_WITH_TIMEOUT(!r.hub.isLive(p), 5000);
        QVERIFY(r.hub.isLive(a));
    }

    void the_answer_arrives_before_the_question()
    {
        Rig r;
        UP(r);
        store(r, decision(u"a"_s)); // the read still says pending: only the event knows
        r.fake.push(closedFrame(u"decision.answered"_s, u"a"_s, u"answered"_s));
        r.fake.push(notificationFrame(u"tr-1"_s, row(901, u"a"_s)));
        ask(r, 902, u"b"_s); // a later one has arrived: the first has been handled by now
        QVERIFY(r.find(u"Question a?"_s).isEmpty());
    }

    void the_answer_arrives_while_the_question_is_being_read()
    {
        Rig r;
        UP(r);
        store(r, decision(u"a"_s));
        QVERIFY(r.fake.control(u"/__fake/config"_s, {{u"delay_ms"_s, 600}, {u"delay_path"_s, u"/api/decisions/a"_s}}));
        r.fake.push(notificationFrame(u"tr-1"_s, row(901, u"a"_s)));
        QTest::qWait(150);
        r.fake.push(closedFrame(u"decision.answered"_s, u"a"_s, u"answered"_s));
        QTest::qWait(1200);
        QVERIFY(r.find(u"Question a?"_s).isEmpty());
    }

    void answered_here_and_elsewhere_at_once_stays_gone()
    {
        Rig r;
        UP(r);
        const quint32 a = ask(r, 901, u"a"_s);
        store(r, decision(u"a"_s, u"answered"_s)); // another device was first; its event is still on the way
        const qsizetype before = r.shown->size();
        r.hub.invokeAction(a, u"approve"_s);
        QTRY_VERIFY_WITH_TIMEOUT(!r.hub.isLive(a), 5000);
        QTest::qWait(300);
        QCOMPARE(r.shown->size(), before); // never brought back as "could not send"
    }

    void a_question_answered_while_the_stream_was_down_leaves_on_reconnect()
    {
        Rig r;
        UP(r);
        const quint32 a = ask(r, 901, u"a"_s);
        const quint32 b = ask(r, 902, u"b"_s);
        store(r, decision(u"a"_s, u"answered"_s)); // no event: it is missed
        QVERIFY(r.fake.control(u"/__fake/config"_s, {{u"drop_sse"_s, true}}));
        QTRY_VERIFY_WITH_TIMEOUT(!r.hub.isLive(a), 5000);
        QVERIFY(r.hub.isLive(b));
        QTRY_VERIFY_WITH_TIMEOUT(!unread(r, 901), 5000);
    }

    void an_answer_that_cannot_be_read_keeps_the_question_and_is_asked_again()
    {
        Rig r;
        UP(r);
        const quint32 a = ask(r, 901, u"a"_s);
        store(r, decision(u"a"_s, u"answered"_s));
        QVERIFY(r.fake.control(u"/__fake/config"_s, {{u"fail"_s, QJsonObject{{u"path"_s, u"/api/decisions/a"_s},
            {u"status"_s, 503}, {u"times"_s, 1000}}}}));
        const int before = r.stat(u"sse_total"_s);
        QVERIFY(r.fake.control(u"/__fake/config"_s, {{u"drop_sse"_s, true}}));
        QTRY_VERIFY_WITH_TIMEOUT(r.stat(u"sse_total"_s) > before && r.feed->streaming(), 5000);
        QTest::qWait(1500); // several rechecks, each refused
        QVERIFY(r.hub.isLive(a)); // unknown is not gone
        QVERIFY(r.fake.control(u"/__fake/config"_s, {{u"fail"_s, QJsonValue()}}));
        QTRY_VERIFY_WITH_TIMEOUT(!r.hub.isLive(a), 5000); // and asked again until it is known
    }

    void a_question_replaced_by_a_newer_one_leaves()
    {
        Rig r;
        UP(r);
        const quint32 a = ask(r, 901, u"a"_s);
        store(r, decision(u"a"_s, u"superseded"_s)); // the controller sends no event for this
        const quint32 b = ask(r, 902, u"b"_s, u"a"_s);
        QTRY_VERIFY_WITH_TIMEOUT(!r.hub.isLive(a), 5000);
        QVERIFY(r.hub.isLive(b));
    }

    void signing_out_takes_the_question_and_forgets_what_was_closed()
    {
        Rig r;
        UP(r);
        const quint32 a = ask(r, 901, u"a"_s);
        QVERIFY(QFile::remove(r.dir.path() + u"/taos/session"_s));
        QTRY_VERIFY_WITH_TIMEOUT(!r.hub.isLive(a), 5000);
    }
};

QTEST_GUILESS_MAIN(TestControllerWaiting)
#include "test_controllerwaiting.moc"
