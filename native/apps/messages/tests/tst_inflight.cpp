// SPDX-License-Identifier: AGPL-3.0-or-later
// Messages: what reaches the conversation while its newest page is on its way, and what
// a dropped socket missed. The fake reads the page and keeps it back until the test
// releases it, so every case happens in one fixed order, however slow the machine is.
#include "historyfixture.h"

class TstInflight : public HistoryFixture
{
    Q_OBJECT

    QJsonObject fake() { return QJsonDocument::fromJson(m_fake->get("/__fake/chat")).object(); }
    bool held(int pages)
    {
        return waitFor([&] { return fake().value(u"held_pages"_s).toInt() >= pages; });
    }
    bool joined(const QString &channel)
    {
        return waitFor([&] {
            const QJsonArray socks = fake().value(u"joined"_s).toArray();
            for (const auto &s : socks)
                if (s.toArray().contains(channel))
                    return true;
            return false;
        });
    }
    void hold() { control({{u"hold_pages"_s, true}}); }
    void release() { control({{u"hold_pages"_s, false}}); }
    void arrive(const QString &id, const QString &channel = u"ch-build"_s, const QString &text = u"live"_s,
                const QString &state = u"complete"_s)
    {
        control({{u"arrive"_s, id}, {u"channel_id"_s, channel}, {u"text"_s, text}, {u"state"_s, state}});
    }
    void frame(const QString &type, const QString &id, QJsonObject more)
    {
        more.insert(u"type"_s, type);
        more.insert(u"channel_id"_s, u"ch-build"_s);
        more.insert(u"message_id"_s, id);
        control({{u"channel_id"_s, u"ch-build"_s}, {u"frame"_s, more}});
    }
    bool dropSocket(ChatEngine &e)
    {
        control({{u"ws_down"_s, true}});
        control({{u"drop"_s, true}});
        return waitFor([&] { return !e.live(); });
    }
    bool socketBack(ChatEngine &e)
    {
        control({{u"ws_down"_s, false}});
        return waitFor([&] { return e.live(); }, 30000);
    }
    static bool has(ChatEngine &e, const QString &id) { return e.messageModel()->has(id); }
    static const Msg &msg(ChatEngine &e, const QString &id)
    {
        return e.messageModel()->msgs().at(e.messageModel()->indexOfId(id));
    }
    static int rowsWith(ChatEngine &e, const QString &text)
    {
        int n = 0;
        for (const Msg &m : e.messageModel()->msgs())
            n += m.content == text;
        return n;
    }
    /// Every stored row once, oldest first.
    static bool inOrder(ChatEngine &e)
    {
        double t = 0;
        QSet<QString> ids;
        for (const Msg &m : e.messageModel()->msgs()) {
            if (!m.localId.isEmpty())
                continue;
            if (m.createdAt < t || ids.contains(m.id))
                return false;
            t = m.createdAt;
            ids.insert(m.id);
        }
        return true;
    }
    /// The id of the row that carries the "New" line, empty when there is none.
    static QString newLine(ChatEngine &e)
    {
        MessageModel *m = e.messageModel();
        for (int i = 0; i < m->count(); ++i)
            if (m->data(m->index(i), MessageModel::DividerRole).toBool())
                return m->msgs().at(i).id;
        return {};
    }

private Q_SLOTS:
    void initTestCase() { QVERIFY2(startHost(), "fake chat controller or sign-in failed"); }
    void cleanupTestCase() { stopHost(); }
    void init() { control({{u"seed"_s, true}}); }

    void a_live_message_during_a_reload_is_kept()
    {
        ChatEngine e;
        QVERIFY(openHistory(e));
        QVERIFY(joined(u"ch-build"_s));
        hold();
        e.reloadMessages();
        QVERIFY(held(1));
        arrive(u"live1"_s);
        QVERIFY(waitFor([&] { return has(e, u"live1"_s); }));
        release();
        QVERIFY(waitFor([&] { return settled(e); }));
        QCOMPARE(rowsWith(e, u"live"_s), 1);
        QCOMPARE(msg(e, u"live1"_s).state, u"complete"_s);
        QCOMPARE(e.messageModel()->msgs().last().id, u"live1"_s);
        QVERIFY(inOrder(e));
    }
    void a_live_message_during_an_open_is_kept()
    {
        ChatEngine e;
        QVERIFY(openHistory(e));
        hold();
        e.openChannel(u"ch-alpha"_s);
        QVERIFY(held(1));
        QVERIFY(joined(u"ch-alpha"_s));
        arrive(u"live1"_s, u"ch-alpha"_s);
        QVERIFY(waitFor([&] { return has(e, u"live1"_s); }));
        release();
        QVERIFY(waitFor([&] { return settled(e); }));
        QCOMPARE(e.messageModel()->count(), 5);
        QCOMPARE(rowsWith(e, u"live"_s), 1);
        QCOMPARE(msg(e, u"live1"_s).state, u"complete"_s);
        QCOMPARE(e.messageModel()->msgs().last().id, u"live1"_s);
        QVERIFY(inOrder(e));
        QCOMPARE(newLine(e), u"m013"_s); // one was unread at the open: still that one
    }
    void an_own_send_confirmed_during_a_reload_is_kept()
    {
        ChatEngine e;
        QVERIFY(openHistory(e));
        hold();
        e.reloadMessages();
        QVERIFY(held(1));
        e.send(u"mine"_s);
        QVERIFY(confirmed(e));
        release();
        QVERIFY(waitFor([&] { return settled(e); }));
        QCOMPARE(rowsWith(e, u"mine"_s), 1);
        QCOMPARE(e.messageModel()->msgs().last().content, u"mine"_s);
        QCOMPARE(e.messageModel()->msgs().last().state, u"complete"_s);
        QVERIFY(e.messageModel()->msgs().last().localId.isEmpty());
        QVERIFY(inOrder(e));
    }
    // The broadcast lands during the reload, the send's own reply only after the page.
    void an_own_send_whose_reply_comes_after_the_page_shows_once()
    {
        ChatEngine e;
        QVERIFY(openHistory(e));
        QVERIFY(joined(u"ch-build"_s));
        hold();
        control({{u"hold_sends"_s, true}});
        e.reloadMessages();
        QVERIFY(held(1));
        e.send(u"mine"_s);
        QVERIFY(waitFor([&] { return rowsWith(e, u"mine"_s) == 2; }));
        release();
        QVERIFY(waitFor([&] { return settled(e); }));
        QCOMPARE(rowsWith(e, u"mine"_s), 2); // the stored row is kept, the reply still owed
        control({{u"hold_sends"_s, false}});
        QVERIFY(confirmed(e));
        QCOMPARE(rowsWith(e, u"mine"_s), 1);
        QCOMPARE(e.messageModel()->msgs().last().state, u"complete"_s);
        QVERIFY(inOrder(e));
    }
    void the_final_agent_text_during_a_reload_is_kept()
    {
        ChatEngine e;
        QVERIFY(openHistory(e));
        QVERIFY(joined(u"ch-build"_s));
        arrive(u"st"_s, u"ch-build"_s, u""_s, u"streaming"_s);
        QVERIFY(waitFor([&] { return has(e, u"st"_s); }));
        hold();
        e.reloadMessages();
        QVERIFY(held(1));
        frame(u"message_edit"_s, u"st"_s, {{u"content"_s, u"the whole answer"_s}, {u"edited_at"_s, 1.0}});
        frame(u"message_state"_s, u"st"_s, {{u"state"_s, u"complete"_s}});
        QVERIFY(waitFor([&] { return msg(e, u"st"_s).state == u"complete"_s; }));
        release();
        QVERIFY(waitFor([&] { return settled(e); }));
        QCOMPARE(rowsWith(e, u"the whole answer"_s), 1);
        QCOMPARE(msg(e, u"st"_s).state, u"complete"_s);
        QCOMPARE(e.messageModel()->msgs().last().id, u"st"_s);
        QVERIFY(inOrder(e));
    }
    void the_text_streamed_so_far_survives_a_reload()
    {
        ChatEngine e;
        QVERIFY(openHistory(e));
        QVERIFY(joined(u"ch-build"_s));
        arrive(u"st"_s, u"ch-build"_s, u""_s, u"streaming"_s);
        frame(u"message_delta"_s, u"st"_s, {{u"delta"_s, u"one, "_s}});
        QVERIFY(waitFor([&] { return rowsWith(e, u"one, "_s) == 1; }));
        hold();
        e.reloadMessages();
        QVERIFY(held(1));
        frame(u"message_delta"_s, u"st"_s, {{u"delta"_s, u"two, "_s}});
        QVERIFY(waitFor([&] { return rowsWith(e, u"one, two, "_s) == 1; }));
        release();
        QVERIFY(waitFor([&] { return settled(e); }));
        frame(u"message_delta"_s, u"st"_s, {{u"delta"_s, u"three"_s}});
        QVERIFY(waitFor([&] { return msg(e, u"st"_s).content.endsWith(u"three"_s); }));
        QCOMPARE(msg(e, u"st"_s).content, u"one, two, three"_s);
        QCOMPARE(msg(e, u"st"_s).state, u"streaming"_s);
    }
    void a_delete_and_a_reaction_during_a_reload_are_kept()
    {
        ChatEngine e;
        QVERIFY(openHistory(e));
        QVERIFY(joined(u"ch-build"_s));
        hold();
        e.reloadMessages();
        QVERIFY(held(1));
        frame(u"message_delete"_s, u"m329"_s, {{u"deleted_at"_s, 1.0}});
        frame(u"reaction_update"_s, u"m328"_s, {{u"reactions"_s, QJsonObject{{u"+1"_s, QJsonArray{u"user"_s}}}}});
        QVERIFY(waitFor([&] { return msg(e, u"m329"_s).deleted && msg(e, u"m328"_s).reactions.isObject(); }));
        release();
        QVERIFY(waitFor([&] { return settled(e); }));
        QVERIFY(msg(e, u"m329"_s).deleted);
        QVERIFY(msg(e, u"m328"_s).reactions.toObject().contains(u"+1"_s));
    }
    // More than a page was missed: the page replaces what is shown (setAll).
    void a_live_message_on_a_page_that_does_not_join_is_kept()
    {
        ChatEngine e;
        QVERIFY(openHistory(e));
        QVERIFY(joined(u"ch-build"_s));
        control({{u"missed"_s, 60}, {u"channel_id"_s, u"ch-build"_s}});
        arrive(u"st"_s, u"ch-build"_s, u""_s, u"streaming"_s); // an agent's answer, not finished
        QVERIFY(waitFor([&] { return has(e, u"st"_s); }));
        hold();
        e.reloadMessages();
        QVERIFY(held(1));
        frame(u"message_edit"_s, u"st"_s, {{u"content"_s, u"the whole answer"_s}, {u"edited_at"_s, 1.0}});
        frame(u"message_state"_s, u"st"_s, {{u"state"_s, u"complete"_s}});
        QVERIFY(waitFor([&] { return msg(e, u"st"_s).state == u"complete"_s; }));
        arrive(u"live1"_s);
        QVERIFY(waitFor([&] { return has(e, u"live1"_s); }));
        e.send(u"mine"_s);
        QVERIFY(confirmed(e));
        release();
        QVERIFY(waitFor([&] { return settled(e); }));
        QCOMPARE(rowsWith(e, u"the whole answer"_s), 1);
        QCOMPARE(msg(e, u"st"_s).state, u"complete"_s);
        QCOMPARE(e.messageModel()->count(), 52);
        QCOMPARE(e.messageModel()->msgs().at(49).id, u"st"_s);
        QCOMPARE(rowsWith(e, u"live"_s), 1);
        QCOMPARE(rowsWith(e, u"mine"_s), 1);
        QCOMPARE(msg(e, u"live1"_s).state, u"complete"_s);
        QCOMPARE(e.messageModel()->msgs().at(50).id, u"live1"_s);
        QCOMPARE(e.messageModel()->msgs().last().content, u"mine"_s);
        QVERIFY(inOrder(e));
        QVERIFY(pageToStart(e));
        QCOMPARE(e.messageModel()->count(), 131 + 60 + 3);
    }
    void the_new_line_is_on_the_right_row_when_a_message_arrives_during_the_open()
    {
        // set before the engine asks: a count changed later could be overtaken by an older reply
        control({{u"unread"_s, QJsonObject{{u"ch-alpha"_s, 2}}}});
        ChatEngine e;
        QVERIFY(openHistory(e));
        QVERIFY(waitFor([&] { return e.totalUnread() == 2; }));
        hold();
        const int before = fake().value(u"held_pages"_s).toInt();
        e.openChannel(u"ch-alpha"_s);
        QVERIFY(held(before + 1));
        QVERIFY(joined(u"ch-alpha"_s));
        arrive(u"live1"_s, u"ch-alpha"_s);
        e.send(u"mine"_s);
        QVERIFY(waitFor([&] { return has(e, u"live1"_s) && confirmed(e); }));
        release();
        QVERIFY(waitFor([&] { return settled(e); }));
        QCOMPARE(e.messageModel()->count(), 6);
        QCOMPARE(newLine(e), u"m012"_s);
        QVERIFY(inOrder(e));
    }
    void an_empty_conversation_shows_the_first_message_sent_while_offline()
    {
        ChatEngine e;
        control({{u"wipe"_s, u"ch-beta"_s}});
        QVERIFY(openHistory(e));
        e.openChannel(u"ch-beta"_s);
        QVERIFY(waitFor([&] { return settled(e); }));
        QCOMPARE(e.messageModel()->count(), 0);
        QVERIFY(dropSocket(e));
        arrive(u"first"_s, u"ch-beta"_s, u"hello there"_s);
        QVERIFY(socketBack(e));
        QVERIFY(waitFor([&] { return has(e, u"first"_s) && settled(e); }));
        QCOMPARE(e.messageModel()->count(), 1);
        QCOMPARE(msg(e, u"first"_s).content, u"hello there"_s);
        QCOMPARE(msg(e, u"first"_s).state, u"complete"_s);
    }
    void a_drop_while_the_first_page_is_loading_loses_neither_the_message_nor_the_new_line()
    {
        ChatEngine e;
        QVERIFY(openHistory(e));
        hold();
        e.openChannel(u"ch-alpha"_s); // one unread: m013
        QVERIFY(held(1));
        QVERIFY(dropSocket(e));
        arrive(u"miss"_s, u"ch-alpha"_s, u"missed me"_s);
        control({{u"unread"_s, QJsonObject{{u"ch-alpha"_s, 2}}}}); // as the controller counts it
        QVERIFY(socketBack(e));
        release();
        QVERIFY(waitFor([&] { return has(e, u"miss"_s) && settled(e); }));
        QCOMPARE(rowsWith(e, u"missed me"_s), 1);
        QCOMPARE(e.messageModel()->msgs().last().id, u"miss"_s);
        QVERIFY(inOrder(e));
        QCOMPARE(newLine(e), u"m013"_s);
    }
    // The hole guard starts from the page, not from the rows kept on top of it.
    void rows_kept_on_top_of_a_page_do_not_hide_a_hole()
    {
        ChatEngine e;
        QVERIFY(openHistory(e));
        QVERIFY(olderShown(e));
        QVERIFY(dropSocket(e));
        hold();
        e.reloadMessages();
        QVERIFY(held(1));
        control({{u"missed"_s, 60}, {u"channel_id"_s, u"ch-build"_s}}); // after the page was read
        e.send(u"mine"_s);
        QVERIFY(confirmed(e));
        release();
        QVERIFY(waitFor([&] { return settled(e); }));
        control({{u"missed"_s, 49}, {u"channel_id"_s, u"ch-build"_s}});
        QVERIFY(socketBack(e));
        QVERIFY(waitFor([&] { return settled(e) && e.messageModel()->count() == 50; }, 30000));
        QVERIFY(pageToStart(e));
        QCOMPARE(e.messageModel()->count(), 131 + 60 + 1 + 49);
        QVERIFY(inOrder(e));
    }
};

QTEST_MAIN(TstInflight)
#include "tst_inflight.moc"
