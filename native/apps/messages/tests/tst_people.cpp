// SPDX-License-Identifier: AGPL-3.0-or-later
// Messages: the engine half of the new look -- section labels and times, the
// channel-list filter, people search and starting a chat. Engine only, no QML.
#include "historyfixture.h"

#include <QFile>
#include <QSettings>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QVector>
#include <QVariantMap>

#include "chatlogic.h"
#include "chatmodels.h"

using namespace Qt::StringLiterals;
using namespace Taos::Messages;

namespace {
Msg msg(const QString &id, const QString &author, double at, const QString &content = u"x"_s, bool own = false,
        const QString &type = u"agent"_s)
{
    Msg m;
    m.id = id;
    m.authorId = author;
    m.authorType = own ? u"user"_s : type;
    m.createdAt = at;
    m.content = content;
    m.state = u"complete"_s;
    m.own = own;
    m.parts = MessageModel::partsFor(content, {});
    return m;
}
} // namespace

class TstPeople : public HistoryFixture
{
    Q_OBJECT

    QJsonArray posts()
    {
        return QJsonDocument::fromJson(m_fake->get("/__fake/chat")).object().value(u"posts"_s).toArray();
    }
    int heldLists()
    {
        return QJsonDocument::fromJson(m_fake->get("/__fake/chat")).object().value(u"held_lists"_s).toInt();
    }
    int channelPosts()
    {
        int n = 0;
        for (const QJsonValue &v : posts())
            if (v.toObject().value(u"path"_s).toString() == u"/api/chat/channels"_s)
                ++n;
        return n;
    }

private Q_SLOTS:
    void initTestCase() { QVERIFY2(startHost(), "fake chat controller or sign-in failed"); }
    void cleanupTestCase() { stopHost(); }
    void init()
    {
        control({{u"seed"_s, true}});
        m_fake->config({{u"fail"_s, QJsonValue()}}); // a failure one test asked for ends with it
    }

    // ---- section labels and order -------------------------------------

    void section_labels_and_order()
    {
        QCOMPARE(sectionLabel(u"Agents-DMs"_s), u"Agents"_s);
        QCOMPARE(sectionLabel(u"Channels"_s), u"Groups"_s);
        QCOMPARE(sectionLabel(u"Direct Messages"_s), u"People"_s);
        QCOMPARE(sectionLabel(u"Remote"_s), u"Remote"_s);
        QCOMPARE(sectionLabel(u"anything else"_s), u"anything else"_s);
        QCOMPARE(sectionOrder(u"Agents-DMs"_s), 0);
        QCOMPARE(sectionOrder(u"Channels"_s), 1);
        QCOMPARE(sectionOrder(u"Direct Messages"_s), 2);
        QCOMPARE(sectionOrder(u"Remote"_s), 3);
        QCOMPARE(sectionOrder(u"unknown"_s), 3);
    }

    // ---- whenText ------------------------------------------------------

    void whenText_marks_minutes_hours_days_and_weeks()
    {
        const qint64 now = QDateTime(QDate(2026, 6, 15), QTime(12, 0), Qt::UTC).toMSecsSinceEpoch();
        auto at = [&](double secs) { return now / 1000.0 - secs; };
        QCOMPARE(whenText(0, now), QString());
        QCOMPARE(whenText(at(59), now), u"now"_s);
        QCOMPARE(whenText(at(60), now), u"1 min"_s);
        QCOMPARE(whenText(at(59 * 60), now), u"59 min"_s);
        QCOMPARE(whenText(at(60 * 60), now), u"1 h"_s);
        QCOMPARE(whenText(at(23 * 3600), now), u"23 h"_s);
        QCOMPARE(whenText(at(24 * 3600), now), u"1 d"_s);
        QCOMPARE(whenText(at(6 * 86400), now), u"6 d"_s);
        QCOMPARE(whenText(at(7 * 86400), now), u"8 Jun"_s);
        QCOMPARE(whenText((now + 60000) / 1000.0, now), u"now"_s); // a time in the future
    }

    // ---- channel model roles -------------------------------------------

    void channel_rows_show_section_label_when_text_and_last_line()
    {
        ChatEngine e;
        e.setRunning(true);
        ChannelModel *cm = e.channelModel();
        auto hasRowNamed = [&](const QString &name) {
            for (const ChannelRow &r : cm->rows())
                if (!r.header && r.name == name)
                    return true;
            return false;
        };
        QVERIFY(waitFor([&] { return e.channelsLoaded() && !e.currentUserId().isEmpty() && hasRowNamed(u"Alpha"_s); }));
        auto atId = [&](const QString &id, int role) {
            return cm->data(cm->index(cm->indexOfChannel(id)), role);
        };
        auto atName = [&](const QString &name, int role) {
            for (int i = 0; i < cm->rowCount(); ++i)
                if (!cm->rows().at(i).header && cm->rows().at(i).name == name)
                    return cm->data(cm->index(i), role);
            return QVariant();
        };
        QCOMPARE(atId(u"ch-general"_s, ChannelModel::SectionLabelRole).toString(), u"Groups"_s);
        QCOMPARE(atId(u"ch-alpha"_s, ChannelModel::SectionLabelRole).toString(), u"Agents"_s);
        QCOMPARE(atId(u"ch-alpha"_s, ChannelModel::WhenTextRole).toString(), u"now"_s);
        QCOMPARE(atId(u"ch-general"_s, ChannelModel::WhenTextRole).toString(), u"1 min"_s);
        QCOMPARE(atId(u"ch-general"_s, ChannelModel::LastLineRole).toString(), u"Alpha: Shipping tonight"_s);
        QCOMPARE(atId(u"ch-alpha"_s, ChannelModel::LastLineRole).toString(), u"Here is the plan"_s);
        control({{u"extra_channels"_s, 1}});
        e.refresh();
        QVERIFY(waitFor([&] {
            for (const ChannelRow &r : cm->rows())
                if (!r.header && r.name == u"extra-0"_s)
                    return true;
            return false;
        }));
        QCOMPARE(atName(u"extra-0"_s, ChannelModel::LastLineRole).toString(), QString());
    }

    void refresh_times_emits_when_text_only_for_all_rows()
    {
        ChatEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return e.channelsLoaded() && e.channelModel()->rowCount() > 0; }));
        ChannelModel *cm = e.channelModel();
        QSignalSpy spy(cm,
                       static_cast<void (QAbstractItemModel::*)(const QModelIndex &, const QModelIndex &,
                                                                const QVector<int> &)>(&QAbstractItemModel::dataChanged));
        cm->refreshTimes();
        QVERIFY(!spy.isEmpty());
        bool ok = false;
        for (int i = 0; i < spy.size() && !ok; ++i) {
            QModelIndex a = spy.at(i).at(0).value<QModelIndex>();
            QModelIndex b = spy.at(i).at(1).value<QModelIndex>();
            QVariantList roles = spy.at(i).at(2).toList();
            ok = a.row() == 0 && b.row() == cm->rowCount() - 1 && roles.size() == 1
                 && roles.at(0).toInt() == int(ChannelModel::WhenTextRole);
        }
        QVERIFY(ok);
    }

    // ---- filter ---------------------------------------------------------

    void the_filter_does_not_hide_from_the_switcher()
    {
        ChatEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return e.channelsLoaded() && e.channelModel()->rowCount() == 9; })); // 3 section heads + 6 channels, once agents are known
        e.setFilter(u"build"_s);
        QCOMPARE(e.channelModel()->rowCount(), 1); // build-room alone, no section head
        QStringList left;
        for (const ChannelRow &r : e.channelModel()->rows())
            if (!r.header)
                left << r.id;
        QCOMPARE(left, (QStringList{u"ch-build"_s}));
        // the switcher searches the unfiltered rows, closed sections included
        QCOMPARE(e.searchChannels(u"gen"_s).size(), 1);
        QCOMPARE(e.searchChannels(u""_s).size(), 6);
        QCOMPARE(e.searchChannels(u"gen"_s).first().toMap().value(u"agent"_s).toString(), u""_s);
        // open, name and unread still use the unfiltered rows
        e.openChannel(u"ch-general"_s);
        QVERIFY(waitFor([&] { return e.selectedId() == u"ch-general"_s; }));
        QCOMPARE(e.selectedName(), u"general"_s);
        QCOMPARE(e.totalUnread(), 3);
        e.setFilter(u""_s);
        QCOMPARE(e.channelModel()->rowCount(), 9);
    }

    // ---- closed sections survive a restart ------------------------------

    void a_closed_section_is_closed_in_a_second_engine_with_the_same_file()
    {
        QTemporaryDir dir;
        QString file = dir.filePath(u"messages.ini"_s);
        {
            ChatEngine e1;
            e1.setStateFile(file);
            e1.setRunning(true);
            QVERIFY(waitFor([&] { return e1.channelsLoaded(); }));
            e1.toggleSection(u"Channels"_s);
            QVERIFY(waitFor([&] {
                for (const ChannelRow &r : e1.channelModel()->rows())
                    if (r.header && r.section == u"Channels"_s)
                        return r.collapsed;
                return false;
            }));
        }
        {
            ChatEngine e2;
            e2.setStateFile(file);
            e2.setRunning(true);
            QVERIFY(waitFor([&] { return e2.channelsLoaded(); }));
            bool collapsed = false;
            for (const ChannelRow &r : e2.channelModel()->rows())
                if (r.header && r.section == u"Channels"_s)
                    collapsed = r.collapsed;
            QVERIFY(collapsed);
        }
    }

    void an_engine_without_a_file_writes_nothing()
    {
        ChatEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return e.channelsLoaded(); }));
        e.toggleSection(u"Channels"_s);
        QVERIFY(e.stateFile().isEmpty());
        QVERIFY(!QFile::exists(e.defaultStateFile()));
    }

    // ---- selected section ----------------------------------------------

    void selected_section_follows_the_open_conversation()
    {
        ChatEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return e.channelsLoaded(); }));
        QCOMPARE(e.selectedSection(), QString());
        QSignalSpy spy(&e, &ChatEngine::selectedChanged);
        e.openChannel(u"ch-general"_s);
        QVERIFY(waitFor([&] { return e.selectedId() == u"ch-general"_s && e.selectedSection() == u"Channels"_s; }));
        QCOMPARE(e.selectedSection(), u"Channels"_s);
        QVERIFY(!spy.isEmpty());
        e.openChannel(u"ch-alpha"_s);
        QVERIFY(waitFor([&] { return e.selectedId() == u"ch-alpha"_s && e.selectedSection() == u"Agents-DMs"_s; }));
        QCOMPARE(e.selectedSection(), u"Agents-DMs"_s);
    }

    void the_header_hears_of_the_agent_when_the_agents_come_later()
    {
        ChatEngine e;
        e.setRunning(true);
        // Opened as a notification does it: before the list of agents is there.
        QString toldName, toldSection;
        connect(&e, &ChatEngine::selectedInfoChanged, &e, [&] { toldName = e.selectedName(); toldSection = e.selectedSection(); });
        e.openChannel(u"ch-alpha"_s);
        QSignalSpy opened(&e, &ChatEngine::selectedChanged);
        QVERIFY(waitFor([&] { return e.channelsLoaded() && e.selectedName() == u"Alpha"_s && e.selectedSection() == u"Agents-DMs"_s; }));
        QCOMPARE(toldName, u"Alpha"_s);
        QCOMPARE(toldSection, u"Agents-DMs"_s);
        QCOMPARE(opened.count(), 0); // the same conversation: the text being written and the focus stay
    }

    // ---- typing ---------------------------------------------------------

    void update_typing_says_the_agent_s_display_name()
    {
        ChatEngine e;
        e.setRunning(true);
        ChannelModel *cm = e.channelModel();
        auto hasRowNamed = [&](const QString &name) {
            for (const ChannelRow &r : cm->rows())
                if (!r.header && r.name == name)
                    return true;
            return false;
        };
        QVERIFY(waitFor([&] { return e.channelsLoaded() && e.live() && hasRowNamed(u"Alpha"_s); }));
        e.openChannel(u"ch-alpha"_s);
        QVERIFY(waitFor([&] { return e.messageModel()->count() == 4 && e.live(); }));
        auto push = [&](const QJsonObject &f) {
            control({{u"frame"_s, f}, {u"channel_id"_s, u"ch-alpha"_s}});
        };
        push({{u"type"_s, u"thinking"_s}, {u"slug"_s, u"alpha"_s}, {u"state"_s, u"start"_s}, {u"phase"_s, u"tool"_s}});
        QVERIFY(waitFor([&] { return e.typingText().contains(u"Alpha is using a tool"_s); }));
        QVERIFY(!e.typingText().contains(u"@"_s));
        push({{u"type"_s, u"thinking"_s}, {u"slug"_s, u"alpha"_s}, {u"state"_s, u"end"_s}});
        QVERIFY(waitFor([&] { return e.typingText().isEmpty(); }));
    }

    // ---- people search --------------------------------------------------

    void search_people_lists_agents_without_a_dm()
    {
        control({{u"lonely_agent"_s, u"gamma"_s}});
        ChatEngine e;
        e.setRunning(true);
        // refresh() re-fetches agents, so the agent added after seeding is known
        e.refresh();
        QVERIFY(waitFor([&] { return e.searchPeople(u""_s).size() == 7; })); // 6 channels plus gamma
        QVariantList people = e.searchPeople(u""_s);
        bool foundGamma = false;
        for (const QVariant &v : people) {
            const QVariantMap m = v.toMap();
            if (m.value(u"agent"_s).toString() == u"gamma"_s) {
                foundGamma = true;
                QCOMPARE(m.value(u"channelId"_s).toString(), u""_s);
                QCOMPARE(m.value(u"name"_s).toString(), u"Gamma"_s);
                QCOMPARE(m.value(u"section"_s).toString(), u"Agents-DMs"_s);
                QCOMPARE(m.value(u"unread"_s).toInt(), 0);
            } else {
                QCOMPARE(m.value(u"agent"_s).toString(), u""_s);
            }
        }
        QVERIFY(foundGamma);
        QCOMPARE(e.searchPeople(u"am"_s).size(), 1); // matched by display name
        QCOMPARE(e.searchPeople(u"am"_s).first().toMap().value(u"name"_s).toString(), u"Gamma"_s);
    }

    // ---- starting a chat ------------------------------------------------

    void start_dm_posts_once_and_opens_it()
    {
        ChatEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return e.channelsLoaded(); }));
        const int before = channelPosts();
        e.startDm(u"gamma"_s);
        e.startDm(u"gamma"_s); // while the first is on its way: nothing
        QVERIFY(waitFor([&] { return channelPosts() == before + 1; }));
        QString newId;
        QVERIFY(waitFor([&] {
            newId.clear();
            for (const ChannelRow &r : e.channelModel()->rows())
                if (!r.header && r.type == u"dm"_s && r.id != u"ch-alpha"_s && r.id != u"ch-beta"_s
                    && r.id != u"ch-jo"_s && r.id != u"ch-a2a"_s) {
                    newId = r.id;
                    return true;
                }
            return false;
        }));
        QCOMPARE(e.selectedId(), newId);
        QCOMPARE(channelPosts(), before + 1);
    }

    void start_dm_opens_the_existing_one_without_a_post()
    {
        ChatEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return e.channelsLoaded(); }));
        const int before = channelPosts();
        e.startDm(u"alpha"_s); // ch-alpha already exists: members user and alpha
        QVERIFY(waitFor([&] { return e.selectedId() == u"ch-alpha"_s; }));
        QCOMPARE(channelPosts(), before);
    }

    // the agents island starts "--agent <name>" for agents nobody has written to yet
    void open_agent_starts_the_first_conversation()
    {
        control({{u"lonely_agent"_s, u"gamma"_s}});
        ChatEngine e;
        const int before = channelPosts();
        e.applyArguments({u"--agent"_s, u"gamma"_s}); // before anything is loaded
        e.setRunning(true);
        QVERIFY(waitFor([&] { return e.selectedName() == u"Gamma"_s; }));
        QCOMPARE(channelPosts(), before + 1);
        QVERIFY(e.messagesError().isEmpty());
        e.openAgent(u"gamma"_s); // pressed again: the same one
        QTest::qWait(200);
        QCOMPARE(channelPosts(), before + 1);
    }

    void open_agent_that_is_not_there_makes_nothing_and_says_so()
    {
        ChatEngine e;
        e.setRunning(true);
        const int before = channelPosts();
        e.openAgent(u"nobody"_s);
        QVERIFY(waitFor([&] { return !e.messagesError().isEmpty(); }));
        QCOMPARE(e.messagesError(), u"nobody cannot chat in taOS yet."_s);
        QCOMPARE(e.selectedId(), QString());
        QCOMPARE(channelPosts(), before);
    }

    void open_agent_when_the_agents_cannot_be_read_says_so()
    {
        m_fake->config({{u"fail"_s, QJsonObject{{u"path"_s, u"/api/agents"_s}, {u"status"_s, 500},
                                          {u"times"_s, 100}, {u"message"_s, u"busy"_s}}}});
        ChatEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return e.channelsLoaded(); }));
        QTest::qWait(200); // the agents have been refused before the wish comes
        e.openAgent(u"gamma"_s);
        QVERIFY(waitFor([&] { return e.messagesError().contains(u"busy"_s); }));
        QCOMPARE(e.selectedId(), QString());
    }

    void open_agent_does_not_open_an_archived_conversation()
    {
        control({{u"archive_channel"_s, u"ch-alpha"_s}});
        ChatEngine e;
        const int before = channelPosts();
        e.applyArguments({u"--agent"_s, u"alpha"_s});
        e.setRunning(true);
        QVERIFY(waitFor([&] { return !e.selectedId().isEmpty(); }));
        QVERIFY(e.selectedId() != u"ch-alpha"_s);
        QCOMPARE(channelPosts(), before + 1);
    }

    void a_refused_start_says_so()
    {
        ChatEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return e.channelsLoaded(); }));
        m_fake->config({{u"fail"_s, QJsonObject{{u"path"_s, u"/api/chat/channels"_s}, {u"status"_s, 500},
                                          {u"times"_s, 100}, {u"message"_s, u"database is locked"_s}}}});
        e.startDm(u"gamma"_s);
        QVERIFY(waitFor([&] { return !e.sendError().isEmpty(); }));
        QCOMPARE(e.sendError(), u"The controller had a problem: database is locked"_s);
        QCOMPARE(e.messagesError(), e.sendError()); // no composer is on screen: the list says it
        QCOMPARE(e.selectedId(), QString());
    }

    void an_older_list_does_not_take_a_new_conversation_away()
    {
        ChatEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return e.channelsLoaded() && e.live(); }));
        e.openChannel(u"ch-general"_s);
        QVERIFY(waitFor([&] { return !e.messagesLoading(); }));
        QTest::qWait(200); // the lists asked for at the start are in
        control({{u"hold_lists"_s, true}});
        e.send(u"hello"_s); // asks for the list again: read now, answered after the new conversation
        QVERIFY(waitFor([&] { return heldLists() >= 1; }));
        e.startDm(u"gamma"_s);
        QVERIFY(waitFor([&] { return e.selectedName() == u"gamma"_s; }));
        QStringList told;
        connect(&e, &ChatEngine::selectedInfoChanged, &e, [&] { told << e.selectedName(); });
        QVERIFY(waitFor([&] { return heldLists() >= 2; }));
        control({{u"hold_lists"_s, false}});
        QTest::qWait(400);
        QCOMPARE(told, QStringList());
        QCOMPARE(e.selectedName(), u"gamma"_s);
    }

    void start_dm_before_the_list_is_there_posts_once()
    {
        ChatEngine e;
        e.setRunning(true);
        const int before = channelPosts();
        e.startDm(u"gamma"_s); // kept until the conversations are known
        QVERIFY(waitFor([&] { return e.channelsLoaded(); }));
        e.startDm(u"gamma"_s); // the kept one is on its way: nothing
        QVERIFY(waitFor([&] { return !e.selectedId().isEmpty(); }));
        QCOMPARE(e.selectedName(), u"gamma"_s);
        QTest::qWait(300);
        QCOMPARE(channelPosts(), before + 1);
    }

    void start_dm_works_when_the_list_cannot_be_read_again()
    {
        ChatEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return e.channelsLoaded() && e.live() && e.channelModel()->rowCount() == 9; }));
        QTest::qWait(300); // the socket's own refresh is over
        // the new conversation is made, but every read of the list fails from now on
        m_fake->config({{u"fail"_s, QJsonObject{{u"path"_s, u"/api/chat/channels"_s}, {u"method"_s, u"GET"_s},
                                          {u"status"_s, 500}, {u"times"_s, 100}, {u"message"_s, u"busy"_s}}}});
        e.startDm(u"gamma"_s);
        QVERIFY(waitFor([&] { return e.selectedName() == u"gamma"_s; }));
        const int after = channelPosts();
        e.openChannel(u"ch-alpha"_s);
        e.startDm(u"gamma"_s); // known by now: opened, not made again
        QVERIFY(waitFor([&] { return e.selectedName() == u"gamma"_s; }));
        QCOMPARE(channelPosts(), after);
    }

    // ---- what the switcher and the state file must keep -----------------

    void the_switcher_lists_in_the_order_of_the_side_column()
    {
        ChatEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return e.channelsLoaded() && e.channelModel()->rowCount() == 9; }));
        QStringList side, switcher;
        for (const ChannelRow &r : e.channelModel()->rows())
            if (!r.header)
                side << r.id;
        for (const QVariant &v : e.searchChannels(QString()))
            switcher << v.toMap().value(u"channelId"_s).toString();
        QCOMPARE(switcher, side);
    }

    void every_section_stays_closed_and_the_file_may_come_late()
    {
        QTemporaryDir dir;
        const QString file = dir.filePath(u"messages.ini"_s);
        {
            QSettings s(file, QSettings::IniFormat);
            s.setValue(u"closedSections"_s, QStringList{u"Remote"_s, u"Agents-DMs"_s, u"nonsense"_s});
        }
        ChatEngine e;
        e.setRunning(true); // QML may set running first
        QVERIFY(waitFor([&] { return e.channelsLoaded() && e.channelModel()->rowCount() == 9; }));
        e.setStateFile(file);
        bool agents = false;
        for (const ChannelRow &r : e.channelModel()->rows())
            if (r.header && r.section == u"Agents-DMs"_s)
                agents = r.collapsed;
        QVERIFY(agents);
        e.toggleSection(u"Channels"_s);
        QSettings s(file, QSettings::IniFormat);
        QCOMPARE(s.value(u"closedSections"_s).toStringList(),
                 (QStringList{u"Agents-DMs"_s, u"Channels"_s, u"Remote"_s}));
    }

    void refreshing_the_times_of_an_empty_list_says_nothing()
    {
        ChannelModel m;
        QSignalSpy spy(&m, &QAbstractItemModel::dataChanged);
        m.refreshTimes();
        QCOMPARE(spy.size(), 0);
    }

    // ---- group end ------------------------------------------------------

    void a_message_that_arrives_moves_group_end()
    {
        MessageModel m;
        m.setAll({msg(u"a"_s, u"x"_s, 100), msg(u"b"_s, u"x"_s, 200)}, 0);
        auto groupEnd = [&](int r) { return m.data(m.index(r), MessageModel::GroupEndRole).toBool(); };
        QVERIFY(!groupEnd(0));
        QVERIFY(groupEnd(1));
        QSignalSpy spy(&m,
                       static_cast<void (QAbstractItemModel::*)(const QModelIndex &, const QModelIndex &,
                                                                const QVector<int> &)>(&QAbstractItemModel::dataChanged));
        m.add(msg(u"c"_s, u"x"_s, 300));
        QVERIFY(!spy.isEmpty());
        bool rowBeforeTouched = false;
        for (int i = 0; i < spy.size(); ++i) {
            QModelIndex a = spy.at(i).at(0).value<QModelIndex>();
            QModelIndex b = spy.at(i).at(1).value<QModelIndex>();
            QVariantList roles = spy.at(i).at(2).toList();
            bool hasEnd = false;
            for (const QVariant &v : roles)
                if (v.toInt() == int(MessageModel::GroupEndRole))
                    hasEnd = true;
            if (hasEnd && a.row() <= 1 && 1 <= b.row())
                rowBeforeTouched = true;
        }
        QVERIFY(rowBeforeTouched);
        QVERIFY(!groupEnd(0));
        QVERIFY(!groupEnd(1));
        QVERIFY(groupEnd(2));
    }
};

QTEST_MAIN(TstPeople)
#include "tst_people.moc"
