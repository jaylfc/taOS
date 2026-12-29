// SPDX-License-Identifier: AGPL-3.0-or-later
// Questions that were already open when this computer signed in are asked for and shown. Against the shared fake
// controller; nothing real is touched.
#include "controllerfeed_rig.h"

namespace {
QJsonObject decision(const QString &id, const QString &status = u"pending"_s, const QString &user = u"usr_1"_s)
{
    return {{u"id"_s, id}, {u"type"_s, u"approve_deny"_s}, {u"status"_s, status}, {u"user_id"_s, user},
            {u"question"_s, u"Question %1?"_s.arg(id)}};
}
void store(Rig &r, const QJsonObject &d) { QVERIFY(r.fake.control(u"/__fake/config"_s, {{u"add_decision"_s, d}})); }
bool has(Rig &r, const QString &id) { return !r.find(u"Question %1?"_s.arg(id)).isEmpty(); }
int times(Rig &r, const QString &id)
{
    QSet<int> ids;
    for (const auto &call : std::as_const(*r.shown)) {
        const QJsonObject json = call.at(0).toJsonObject();
        if (json[u"body"_s].toString().contains(u"Question %1?"_s.arg(id)))
            ids.insert(json[u"id"_s].toInt());
    }
    return int(ids.size());
}
} // namespace

#define SIGN_IN(r)                                                                                                   \
    QVERIFY(r.watch());                                                                                              \
    QTRY_VERIFY_WITH_TIMEOUT(r.feed->streaming(), 5000)

class TestControllerOpen : public QObject
{
    Q_OBJECT

private Q_SLOTS:
    void a_question_older_than_the_connection_is_shown_with_its_buttons()
    {
        Rig r;
        QVERIFY(r.fake.start());
        store(r, decision(u"old"_s));
        SIGN_IN(r);
        QTRY_VERIFY_WITH_TIMEOUT(has(r, u"old"_s), 5000);
        const QJsonObject shown = r.find(u"Question old?"_s);
        QCOMPARE(keys(shown), (QStringList{u"approve"_s, u"deny"_s}));
        QVERIFY(shown[u"question"_s].toBool());
        QVERIFY(shown[u"awaits_answer"_s].toBool());
        QCOMPARE(shown[u"expire_ms"_s].toInt(), 0);
    }

    void closed_ones_and_other_peoples_are_not()
    {
        Rig r;
        QVERIFY(r.fake.start());
        store(r, decision(u"done"_s, u"answered"_s));
        store(r, decision(u"theirs"_s, u"pending"_s, u"usr_2"_s)); // an administrator is listed everybody's
        store(r, decision(u"mine"_s));
        SIGN_IN(r);
        QTRY_VERIFY_WITH_TIMEOUT(has(r, u"mine"_s), 5000);
        QTest::qWait(300);
        QVERIFY(!has(r, u"done"_s));
        QVERIFY(!has(r, u"theirs"_s));
    }

    void its_bell_row_is_marked_read_when_it_is_answered_elsewhere()
    {
        Rig r;
        QVERIFY(r.fake.start());
        store(r, decision(u"old"_s));
        QJsonObject bell = decisionRow(901, u"old"_s);
        bell[u"message"_s] = u"alpha needs a decision: Question old?"_s;
        QVERIFY(r.fake.control(u"/__fake/config"_s, {{u"add_notification"_s, bell}}));
        SIGN_IN(r);
        QTRY_VERIFY_WITH_TIMEOUT(has(r, u"old"_s), 5000);
        QVERIFY(r.find(u"Question old?"_s)[u"body"_s].toString().startsWith(u"alpha needs"_s)); // the row's words
        const quint32 id = r.idOf(u"Question old?"_s);
        r.fake.push({{u"type"_s, u"decision.answered"_s}, {u"payload"_s, QJsonObject{{u"decision_id"_s, u"old"_s}}},
                     {u"id"_s, u"ev-x"_s}, {u"ts"_s, QDateTime::currentMSecsSinceEpoch() / 1000.0}});
        QTRY_VERIFY_WITH_TIMEOUT(!r.hub.isLive(id), 5000);
        QTRY_VERIFY_WITH_TIMEOUT([&] {
            std::unique_ptr<QNetworkReply> reply(r.fake.wait(r.fake.net.get([&] {
                QNetworkRequest q(QUrl(r.fake.base + u"/api/notifications"_s));
                q.setHeader(QNetworkRequest::UserAgentHeader, QString::fromLatin1(kUa));
                q.setRawHeader("Cookie", ("taos_session=" + r.fake.token).toLatin1());
                return q;
            }())));
            for (const QJsonValue &v : QJsonDocument::fromJson(reply->readAll()).array())
                if (v[u"id"_s].toInt() == 901)
                    return v[u"read"_s].toBool();
            return false;
        }(), 5000);
    }

    void a_dismissed_one_does_not_come_back_on_reconnect()
    {
        Rig r;
        QVERIFY(r.fake.start());
        store(r, decision(u"old"_s));
        SIGN_IN(r);
        QTRY_VERIFY_WITH_TIMEOUT(has(r, u"old"_s), 5000);
        r.hub.dismiss(r.idOf(u"Question old?"_s), 2);
        QSignalSpy streaming(r.feed.get(), &ControllerFeed::streamingChanged);
        QVERIFY(r.fake.control(u"/__fake/config"_s, {{u"drop_sse"_s, true}}));
        QTRY_VERIFY_WITH_TIMEOUT(streaming.size() >= 2 && r.feed->streaming(), 8000);
        store(r, decision(u"new"_s)); // raised meanwhile, its event lost: the next connection finds it
        QVERIFY(r.fake.control(u"/__fake/config"_s, {{u"drop_sse"_s, true}}));
        QTRY_VERIFY_WITH_TIMEOUT(has(r, u"new"_s), 8000);
        QCOMPARE(times(r, u"old"_s), 1);
    }

    void the_replayed_frame_and_the_list_give_one_toast()
    {
        Rig r;
        QVERIFY(r.fake.start());
        store(r, decision(u"a"_s));
        SIGN_IN(r);
        QJsonObject bell = decisionRow(902, u"a"_s);
        bell[u"message"_s] = u"alpha needs a decision: Question a?"_s;
        r.fake.push(notificationFrame(u"tr-a"_s, bell));
        QTRY_VERIFY_WITH_TIMEOUT(has(r, u"a"_s), 5000);
        QTest::qWait(500);
        QCOMPARE(times(r, u"a"_s), 1);
    }

    void a_long_queue_brings_ten_of_the_newest()
    {
        Rig r;
        QVERIFY(r.fake.start());
        for (int i = 0; i < 12; ++i) // the fake lists in the order stored; the controller lists the newest first
            store(r, decision(u"q%1"_s.arg(i, 2, 10, u'0')));
        SIGN_IN(r);
        QTRY_VERIFY_WITH_TIMEOUT(has(r, u"q00"_s), 5000);
        QTest::qWait(500);
        int n = 0;
        for (int i = 0; i < 12; ++i)
            n += has(r, u"q%1"_s.arg(i, 2, 10, u'0'));
        QVERIFY(n <= 10);
        QVERIFY(!has(r, u"q11"_s));
    }
};

QTEST_GUILESS_MAIN(TestControllerOpen)
#include "test_controlleropen.moc"
