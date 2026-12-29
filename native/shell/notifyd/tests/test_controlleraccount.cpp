// SPDX-License-Identifier: AGPL-3.0-or-later
// Whose chats the controller feed shows, and what a change of the session file does (same fake controller).
#include "controllerfeed_rig.h"

class TestControllerAccount : public QObject
{
    Q_OBJECT

private Q_SLOTS:
    // ---- only conversations the person takes part in ----------------------------------------------------------
    void a_conversation_the_person_takes_no_part_in_is_never_read()
    {
        Rig r;
        QVERIFY(r.fake.start());
        r.me({{u"id"_s, u"usr_1"_s}, {u"is_admin"_s, true}});
        QVERIFY(r.fake.control(u"/__fake/chat"_s, {{u"channels"_s, QJsonArray{
            dm(u"ch-theirs"_s, {u"user"_s, u"gamma"_s}, u"usr_2"_s), dm(u"ch-theirs2"_s, {u"usr_2"_s, u"delta"_s}),
            dm(u"ch-unowned"_s, {u"user"_s, u"eta"_s}), dm(u"ch-mine"_s, {u"user"_s, u"alpha"_s}, u"usr_1"_s)}}}));
        QVERIFY(r.watch());
        QTRY_VERIFY_WITH_TIMEOUT(r.feed->chatting(), 5000);
        r.say(u"ch-theirs"_s, u"not-for-this-person"_s);
        r.say(u"ch-theirs2"_s, u"not-for-this-person-either"_s);
        r.say(u"ch-unowned"_s, u"nobody-named"_s);
        r.say(u"ch-mine"_s, u"sentinel-own"_s);
        QTRY_VERIFY_WITH_TIMEOUT(!r.find(u"sentinel-own"_s).isEmpty(), 5000);
        QTest::qWait(500);
        QCOMPARE(r.count(u"not-for-this-person"_s), 0);
        QCOMPARE(r.count(u"nobody-named"_s), 0);
        QCOMPARE(r.asked(u"ch-theirs"_s), 0);
        QCOMPARE(r.asked(u"ch-theirs2"_s), 0);
        QCOMPARE(r.asked(u"ch-unowned"_s), 0);
    }

    void the_persons_own_conversation_shows_by_membership_or_owner()
    {
        Rig r;
        QVERIFY(r.fake.start());
        QVERIFY(r.fake.control(u"/__fake/chat"_s, {{u"channels"_s, QJsonArray{
            dm(u"ch-member"_s, {u"usr_1"_s, u"eps"_s}), dm(u"ch-owned"_s, {u"user"_s, u"alpha"_s}, u"usr_1"_s)}}}));
        QVERIFY(r.watch());
        QTRY_VERIFY_WITH_TIMEOUT(r.feed->chatting(), 5000);
        r.say(u"ch-member"_s, u"by-membership"_s);
        r.say(u"ch-owned"_s, u"by-owner"_s);
        QTRY_VERIFY_WITH_TIMEOUT(!r.find(u"by-membership"_s).isEmpty(), 5000);
        QTRY_VERIFY_WITH_TIMEOUT(!r.find(u"by-owner"_s).isEmpty(), 5000);
    }

    void a_sign_in_without_ids_keeps_the_user_member_rule()
    {
        Rig r;
        QVERIFY(r.fake.start());
        r.me({{u"username"_s, u"admin"_s}, {u"legacy"_s, true}});
        QVERIFY(r.fake.control(u"/__fake/chat"_s, {{u"channels"_s, QJsonArray{
            dm(u"ch-agents"_s, {u"zeta"_s, u"eta"_s}), dm(u"ch-old"_s, {u"user"_s, u"alpha"_s})}}}));
        QVERIFY(r.watch());
        QTRY_VERIFY_WITH_TIMEOUT(r.feed->chatting(), 5000);
        r.say(u"ch-agents"_s, u"no-person-in-it"_s);
        r.say(u"ch-old"_s, u"old-install"_s);
        QTRY_VERIFY_WITH_TIMEOUT(!r.find(u"old-install"_s).isEmpty(), 5000);
        QCOMPARE(r.count(u"no-person-in-it"_s), 0);
        QCOMPARE(r.asked(u"ch-agents"_s), 0);
    }

    void while_the_person_is_unknown_no_conversation_is_read()
    {
        Rig r;
        QVERIFY(r.fake.start());
        QVERIFY(r.fake.control(u"/__fake/config"_s, {{u"fail"_s, QJsonObject{{u"path"_s, u"/auth/me"_s}, {u"status"_s, 500}, {u"times"_s, 1000}}}}));
        QVERIFY(r.watch());
        QTRY_VERIFY_WITH_TIMEOUT(r.feed->chatting(), 5000);
        r.say(u"ch-alpha"_s, u"who-am-i"_s);
        QTest::qWait(800);
        QCOMPARE(r.count(u"who-am-i"_s), 0);
        QCOMPARE(r.asked(u"ch-alpha"_s), 0);
        QVERIFY(r.fake.control(u"/__fake/config"_s, {{u"fail"_s, QJsonValue()}}));
        r.say(u"ch-alpha"_s, u"now-known"_s); // asked again at the next tick
        QTRY_VERIFY_WITH_TIMEOUT(!r.find(u"now-known"_s).isEmpty(), 5000);
    }

    // ---- a change of account ------------------------------------------------------------------------------------
    void another_account_takes_the_old_toasts_and_connections_away()
    {
        Rig r;
        QVERIFY(r.up());
        QTRY_VERIFY_WITH_TIMEOUT(r.feed->streaming() && r.feed->chatting(), 5000);
        r.say(u"ch-alpha"_s, u"alex-dm"_s);
        r.fake.push(notificationFrame(u"tr-20"_s, {{u"id"_s, 920}, {u"title"_s, u"T"_s}, {u"message"_s, u"alex-news"_s}, {u"source"_s, u"tasks"_s}}));
        QVERIFY(r.fake.control(u"/__fake/config"_s, {{u"add_decision"_s, QJsonObject{{u"id"_s, u"dec_t20"_s}, {u"type"_s, u"approve_deny"_s}, {u"user_id"_s, u"usr_1"_s}}}}));
        r.fake.push(notificationFrame(u"tr-21"_s, decisionRow(921, u"dec_t20"_s)));
        QTRY_VERIFY_WITH_TIMEOUT(!r.find(u"alex-dm"_s).isEmpty() && !r.find(u"alex-news"_s).isEmpty()
                                 && !r.find(u"Ship the release"_s).isEmpty(), 5000);
        const quint32 dmId = r.idOf(u"alex-dm"_s), news = r.idOf(u"alex-news"_s), decision = r.idOf(u"Ship the release"_s);
        // a refused answer and a message are both on their way when the account changes
        QVERIFY(r.fake.control(u"/__fake/config"_s, {{u"delay_ms"_s, 800}, {u"delay_path"_s, u"/api/decisions/dec_t20/answer"_s},
            {u"fail"_s, QJsonObject{{u"path"_s, u"/api/decisions/dec_t20/answer"_s}, {u"status"_s, 503}, {u"times"_s, 1}}}}));
        r.hub.invokeAction(decision, u"approve"_s);
        QVERIFY(r.fake.control(u"/__fake/chat"_s, {{u"hold_pages"_s, true}}));
        r.say(u"ch-beta"_s, u"alex-late"_s);
        QTRY_COMPARE_WITH_TIMEOUT(r.fake.chatLog()[u"held_pages"_s].toInt(), 1, 5000);
        const QString oldToken = r.fake.token;
        QVERIFY(r.fake.login());
        QVERIFY(r.fake.token != oldToken);
        r.me({{u"id"_s, u"usr_2"_s}});
        const qsizetype shownBefore = r.shown->size();
        r.fake.writeSession(r.dir.path());
        QTRY_VERIFY_WITH_TIMEOUT(!r.hub.isLive(dmId) && !r.hub.isLive(news), 5000);
        QTRY_COMPARE_WITH_TIMEOUT(r.lastOf(u"sse_tokens"_s), r.fake.token, 5000);
        QTRY_COMPARE_WITH_TIMEOUT(r.lastOf(u"ws_tokens"_s), r.fake.token, 5000);
        QVERIFY(r.fake.control(u"/__fake/chat"_s, {{u"hold_pages"_s, false}}));
        QTest::qWait(1200);
        QCOMPARE(r.shown->size(), shownBefore); // neither late answer shows anything
        QVERIFY(!r.hub.isLive(decision));
        QCOMPARE(r.stat(u"sse_open"_s), 1);
        QCOMPARE(r.fake.chatLog()[u"joined"_s].toArray().size(), 1);
        r.say(u"ch-alpha"_s, u"still-alexs"_s); // not a conversation of the new person's
        QTest::qWait(500);
        QCOMPARE(r.count(u"still-alexs"_s), 0);
    }

    void an_answer_never_goes_out_under_another_sign_in()
    {
        Rig r;
        QVERIFY(r.up());
        QTRY_VERIFY_WITH_TIMEOUT(r.feed->streaming(), 5000);
        QVERIFY(r.fake.control(u"/__fake/config"_s, {{u"add_decision"_s, QJsonObject{{u"id"_s, u"dec_t21"_s}, {u"type"_s, u"approve_deny"_s}}}}));
        r.fake.push(notificationFrame(u"tr-22"_s, decisionRow(922, u"dec_t21"_s)));
        QTRY_VERIFY_WITH_TIMEOUT(!r.find(u"Ship the release"_s).isEmpty(), 5000);
        const quint32 id = r.idOf(u"Ship the release"_s);
        QVERIFY(r.fake.login());
        r.me({{u"id"_s, u"usr_2"_s}});
        r.fake.writeSession(r.dir.path());
        r.hub.invokeAction(id, u"approve"_s); // before the change of the file has been noticed
        QTRY_VERIFY_WITH_TIMEOUT(!r.hub.isLive(id), 5000);
        QTest::qWait(500);
        QCOMPARE(r.fake.get(u"/api/decisions/dec_t21"_s)[u"status"_s].toString(), u"pending"_s);
    }

    void a_renewed_sign_in_of_the_same_person_keeps_the_toasts()
    {
        Rig r;
        QVERIFY(r.up());
        QTRY_VERIFY_WITH_TIMEOUT(r.feed->streaming() && r.feed->chatting(), 5000);
        r.say(u"ch-alpha"_s, u"keep-me"_s);
        QTRY_VERIFY_WITH_TIMEOUT(!r.find(u"keep-me"_s).isEmpty(), 5000);
        const quint32 id = r.idOf(u"keep-me"_s);
        QVERIFY(r.fake.login()); // the same person, a new token
        r.fake.writeSession(r.dir.path());
        QTRY_COMPARE_WITH_TIMEOUT(r.lastOf(u"sse_tokens"_s), r.fake.token, 5000);
        QTRY_COMPARE_WITH_TIMEOUT(r.lastOf(u"ws_tokens"_s), r.fake.token, 5000);
        const qsizetype streams = r.sizeOf(u"sse_tokens"_s), sockets = r.sizeOf(u"ws_tokens"_s);
        r.fake.writeSession(r.dir.path()); // rewritten as it was
        QTest::qWait(700);
        QCOMPARE(r.sizeOf(u"sse_tokens"_s), streams);
        QCOMPARE(r.sizeOf(u"ws_tokens"_s), sockets);
        QVERIFY(r.hub.isLive(id));
        QVERIFY(!r.wasHidden(id, 3));
        r.hub.reply(id, u"still me"_s);
        QTRY_VERIFY_WITH_TIMEOUT(r.wasHidden(id, 2), 5000);
    }

    void a_removed_session_file_takes_everything_down_until_it_is_back()
    {
        Rig r;
        QVERIFY(r.up());
        QTRY_VERIFY_WITH_TIMEOUT(r.feed->streaming() && r.feed->chatting(), 5000);
        r.say(u"ch-alpha"_s, u"gone-soon"_s);
        QTRY_VERIFY_WITH_TIMEOUT(!r.find(u"gone-soon"_s).isEmpty(), 5000);
        const quint32 id = r.idOf(u"gone-soon"_s);
        QVERIFY(QFile::remove(r.dir.path() + u"/taos/session"_s));
        QTRY_VERIFY_WITH_TIMEOUT(!r.hub.isLive(id), 5000);
        QTRY_VERIFY_WITH_TIMEOUT(!r.feed->streaming() && !r.feed->chatting(), 5000);
        QTRY_COMPARE_WITH_TIMEOUT(r.stat(u"sse_open"_s), 0, 5000);
        QTRY_COMPARE_WITH_TIMEOUT(r.fake.chatLog()[u"joined"_s].toArray().size(), 0, 5000);
        const int requests = r.stat(u"requests"_s);
        QTest::qWait(1000);
        QCOMPARE(r.stat(u"requests"_s), requests + 1); // only this look at the counter
        r.fake.writeSession(r.dir.path());
        QTRY_VERIFY_WITH_TIMEOUT(r.feed->streaming() && r.feed->chatting(), 5000);
    }
};

QTEST_MAIN(TestControllerAccount)
#include "test_controlleraccount.moc"
