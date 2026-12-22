// SPDX-License-Identifier: AGPL-3.0-or-later
// Messages: a reload (the socket coming up, a reconnect, refresh) or a switch of
// conversation that lands while something else is still in flight. Each test forces the
// overlap by calling both before the event loop runs, so no reply can arrive in between.
#include "apphost.h"
#include "chatengine.h"

using namespace Qt::StringLiterals;
using namespace Taos::Messages;

class TstHistory : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;

    void control(const QJsonObject &o) { m_fake->post("/__fake/chat", o); }
    static bool settled(const ChatEngine &e) { return !e.messagesLoading() && !e.loadingOlder(); }
    /// The long history, opened, with the socket up and whatever that reloads finished.
    static bool openHistory(ChatEngine &e)
    {
        e.setRunning(true);
        if (!waitFor([&] { return e.channelsLoaded(); }))
            return false;
        e.openChannel(u"ch-build"_s);
        return waitFor([&] { return e.live() && settled(e) && e.messageModel()->count() == 50; });
    }
    static bool pageToStart(ChatEngine &e)
    {
        // bounded: a history that never ends is a failure, not a hang
        for (int page = 0; e.hasOlder() && page < 20; ++page) {
            e.loadOlder();
            if (!waitFor([&] { return settled(e); }))
                return false;
        }
        return !e.hasOlder();
    }
    static bool olderShown(ChatEngine &e)
    {
        e.loadOlder();
        return waitFor([&] { return settled(e) && e.messageModel()->count() == 100; });
    }
    static bool confirmed(ChatEngine &e)
    {
        return waitFor([&] { return e.messageModel()->msgs().last().localId.isEmpty(); });
    }

private Q_SLOTS:
    void initTestCase()
    {
        m_fake = new FakeHost;
        QVERIFY2(m_fake->ok(), "fake chat controller did not start");
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.messages"_s);
        QVERIFY(m_host->waitSignedIn());
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }
    void init() { control({{u"seed"_s, true}}); }

    void reload_while_paging_back_does_not_lose_the_page()
    {
        ChatEngine e;
        QVERIFY(openHistory(e));
        e.loadOlder();
        e.reloadMessages();
        QVERIFY(waitFor([&] { return settled(e); }));
        QCOMPARE(e.messageModel()->count(), 100);
    }
    void reload_keeps_the_older_pages_already_shown()
    {
        ChatEngine e;
        QVERIFY(openHistory(e));
        e.loadOlder();
        QVERIFY(waitFor([&] { return e.messageModel()->count() == 100; }));
        e.reloadMessages();
        QVERIFY(waitFor([&] { return settled(e); }));
        QCOMPARE(e.messageModel()->count(), 100);
        e.loadOlder();
        QVERIFY(waitFor([&] { return e.messageModel()->count() == 131; }));
        QVERIFY(!e.hasOlder());
        e.reloadMessages();
        QVERIFY(waitFor([&] { return settled(e); }));
        QVERIFY(!e.hasOlder());
    }
    void reload_after_missing_more_than_a_page_leaves_no_hole()
    {
        ChatEngine e;
        QVERIFY(openHistory(e));
        e.loadOlder();
        QVERIFY(waitFor([&] { return e.messageModel()->count() == 100; }));
        control({{u"missed"_s, 60}, {u"channel_id"_s, u"ch-build"_s}});
        e.reloadMessages();
        QVERIFY(waitFor([&] { return settled(e); }));
        QCOMPARE(e.messageModel()->count(), 50); // not 100 older rows, a gap, then these
        QVERIFY(e.hasOlder());
    }
    void switching_conversation_while_paging_back_does_not_wedge_paging()
    {
        ChatEngine e;
        QVERIFY(openHistory(e));
        e.loadOlder();
        e.openChannel(u"ch-alpha"_s);
        QVERIFY(!e.loadingOlder());
        e.openChannel(u"ch-build"_s);
        QVERIFY(waitFor([&] { return settled(e) && e.messageModel()->count() == 50; }));
        e.loadOlder();
        QVERIFY(waitFor([&] { return e.messageModel()->count() == 100; }));
    }
    void a_send_that_fails_during_a_reload_is_still_reported()
    {
        ChatEngine e;
        QVERIFY(openHistory(e));
        control({{u"fail_send"_s, u"hello"_s}});
        e.send(u"hello"_s);
        e.reloadMessages();
        QVERIFY(waitFor([&] {
            return settled(e) && e.messageModel()->data(e.messageModel()->index(e.messageModel()->count() - 1),
                                                        MessageModel::StateRole).toString() == u"failed"_s;
        }));
    }
    // 60 missed, then one message the client does know lands before the reload answers.
    void reload_after_an_own_send_leaves_no_hole()
    {
        ChatEngine e;
        QVERIFY(openHistory(e));
        control({{u"missed"_s, 60}, {u"channel_id"_s, u"ch-build"_s}});
        e.send(u"back online"_s);
        QVERIFY(confirmed(e));
        e.reloadMessages();
        QVERIFY(waitFor([&] { return settled(e); }));
        QVERIFY(pageToStart(e));
        QCOMPARE(e.messageModel()->count(), 131 + 60 + 1);
    }
    void reload_after_a_live_message_leaves_no_hole()
    {
        ChatEngine e;
        QVERIFY(openHistory(e));
        control({{u"missed"_s, 60}, {u"channel_id"_s, u"ch-build"_s}});
        const QJsonObject o{{u"type"_s, u"message"_s}, {u"id"_s, u"n160"_s}, {u"channel_id"_s, u"ch-build"_s},
                            {u"author_id"_s, u"alpha"_s}, {u"author_type"_s, u"agent"_s}, {u"content"_s, u"missed"_s},
                            {u"created_at"_s, double(QDateTime::currentMSecsSinceEpoch()) / 1000.0}};
        // sent again until it lands: the fake may not have read our join yet
        QVERIFY(waitFor([&] {
            control({{u"frame"_s, o}, {u"channel_id"_s, u"ch-build"_s}});
            return e.messageModel()->count() == 51;
        }));
        e.reloadMessages();
        QVERIFY(waitFor([&] { return settled(e); }));
        QVERIFY(pageToStart(e));
        QCOMPARE(e.messageModel()->count(), 131 + 60);
    }
    // The message sent while the socket is down is exactly the oldest of the newest page.
    void a_send_while_disconnected_does_not_hide_a_hole()
    {
        ChatEngine e;
        QVERIFY(openHistory(e));
        QVERIFY(olderShown(e));
        control({{u"ws_down"_s, true}});
        control({{u"drop"_s, true}});
        QVERIFY(waitFor([&] { return !e.live(); }));
        control({{u"missed"_s, 60}, {u"channel_id"_s, u"ch-build"_s}});
        e.send(u"back online"_s);
        QVERIFY(confirmed(e));
        control({{u"missed"_s, 49}, {u"channel_id"_s, u"ch-build"_s}});
        control({{u"ws_down"_s, false}}); // the reconnect reloads by itself
        QVERIFY(waitFor([&] { return e.live() && settled(e) && e.messageModel()->count() != 101; }, 30000));
        QVERIFY(pageToStart(e));
        QCOMPARE(e.messageModel()->count(), 131 + 60 + 1 + 49);
    }
    void reload_keeps_history_when_the_oldest_of_the_page_was_deleted()
    {
        ChatEngine e;
        QVERIFY(openHistory(e));
        QVERIFY(olderShown(e));
        control({{u"missed"_s, 49}, {u"channel_id"_s, u"ch-build"_s}});
        control({{u"delete"_s, u"m020"_s}, {u"channel_id"_s, u"ch-build"_s}}); // the newest shown
        e.reloadMessages();
        QVERIFY(waitFor([&] { return settled(e); }));
        QCOMPARE(e.messageModel()->count(), 149);
        QVERIFY(e.messageModel()->msgs().at(e.messageModel()->indexOfId(u"m020"_s)).deleted);
    }
    void reload_with_a_send_in_flight_leaves_no_hole()
    {
        ChatEngine e;
        QVERIFY(openHistory(e));
        control({{u"missed"_s, 60}, {u"channel_id"_s, u"ch-build"_s}});
        e.send(u"still sending"_s);
        e.reloadMessages();
        QVERIFY(confirmed(e));
        QVERIFY(waitFor([&] { return settled(e); }));
        // that reply may have been read before the send was stored: the next one has it
        e.reloadMessages();
        QVERIFY(waitFor([&] { return settled(e); }));
        QVERIFY(pageToStart(e));
        QCOMPARE(e.messageModel()->count(), 131 + 60 + 1);
    }
    void reload_keeps_a_message_with_the_same_time_as_the_page_oldest()
    {
        ChatEngine e;
        QVERIFY(openHistory(e));
        QVERIFY(olderShown(e));
        // two rows of the newest page get one time, then ten arrive: the next page starts between them
        control({{u"tie"_s, 40}, {u"channel_id"_s, u"ch-build"_s}});
        e.openChannel(u"ch-alpha"_s); // read the tied times afresh
        e.openChannel(u"ch-build"_s);
        QVERIFY(waitFor([&] { return settled(e) && e.messageModel()->count() == 50; }));
        QVERIFY(olderShown(e));
        control({{u"missed"_s, 10}, {u"channel_id"_s, u"ch-build"_s}});
        e.reloadMessages();
        QVERIFY(waitFor([&] { return settled(e); }));
        QCOMPARE(e.messageModel()->count(), 110);
    }
};

QTEST_MAIN(TstHistory)
#include "tst_history.moc"
