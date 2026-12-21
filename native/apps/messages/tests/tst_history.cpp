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
};

QTEST_MAIN(TstHistory)
#include "tst_history.moc"
