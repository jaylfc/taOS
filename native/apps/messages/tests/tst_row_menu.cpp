// SPDX-License-Identifier: AGPL-3.0-or-later
// The menu of a conversation's row: every way to open it, what each entry sends, and what a refusal says.
#include "apphost.h"
#include "chatengine.h"

#include <QTemporaryDir>

using namespace Qt::StringLiterals;
using namespace Taos::Messages;

class TstRowMenu : public QObject
{
    Q_OBJECT
    QTemporaryDir m_config;
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    ChatEngine *m_engine = nullptr;
    QQuickWindow *m_win = nullptr;
    QPointingDevice *m_finger = nullptr;

    QQuickItem *named(const QString &name) const
    {
        for (QQuickItem *root : {m_win->contentItem(), m_win->contentItem()->parentItem()})
            if (QQuickItem *i = findItem(root, [&](QQuickItem *x) { return x->objectName() == name && x->isVisible(); }))
                return i;
        return nullptr;
    }
    QQuickItem *row(const QString &id) const { return named(u"channel_"_s + id); }
    QPoint middle(QQuickItem *i) const { return i->mapToScene(QPointF(i->width() / 2, i->height() / 2)).toPoint(); }
    QObject *menu() const { return m_win->findChild<QObject *>(u"channelMenu"_s); }
    bool menuOpen() const { return menu()->property("opened").toBool(); }
    QStringList ids() const
    {
        QStringList out;
        for (const QVariant &v : menu()->property("options").toList())
            out << v.toMap().value(u"id"_s).toString();
        return out;
    }
    bool open(const QString &id)
    {
        if (!waitFor([&] { return row(id) != nullptr; }))
            return false;
        QTest::qWait(60); // a row that has just come stands in its place after the next frame
        QTest::mouseClick(m_win, Qt::RightButton, {}, middle(row(id)));
        return waitFor([&] { return menuOpen(); });
    }
    /// A press on the entry in the open menu, as a person does it.
    bool choose(const QString &id)
    {
        const int at = int(ids().indexOf(id));
        QQuickItem *list = named(u"moveMenuList"_s);
        if (at < 0 || !list)
            return false;
        QQuickItem *entry = nullptr;
        QMetaObject::invokeMethod(list, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, entry), Q_ARG(int, at));
        if (!entry)
            return false;
        QTest::mouseClick(m_win, Qt::LeftButton, {}, middle(entry));
        return waitFor([&] { return !menu()->property("visible").toBool(); });
    }
    QObject *confirm() const { return m_win->findChild<QObject *>(u"chatConfirm"_s); }
    bool answer(bool yes)
    {
        if (!waitFor([&] { return confirm()->property("opened").toBool(); }))
            return false;
        QMetaObject::invokeMethod(confirm(), yes ? "accepted" : "reject");
        return waitFor([&] { return !confirm()->property("visible").toBool(); });
    }
    QJsonArray changes() const // the requests that change something, reading marks aside
    {
        QJsonArray out;
        for (const QJsonValue &v : QJsonDocument::fromJson(m_fake->get("/__fake/chat")).object().value(u"posts"_s).toArray())
            if (v.toObject().contains(u"method"_s))
                out << v;
        return out;
    }
    QString error() const
    {
        QQuickItem *e = named(u"menuError"_s);
        return e ? e->property("text").toString() : QString();
    }
    QString focused() const { return m_win->activeFocusItem() ? m_win->activeFocusItem()->objectName() : QString(); }

private Q_SLOTS:
    void initTestCase()
    {
        QVERIFY(m_config.isValid());
        qputenv("XDG_CONFIG_HOME", m_config.path().toUtf8());
        m_finger = QTest::createTouchDevice();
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
    void init()
    {
        QFile::remove(m_config.path() + u"/taos/messages.ini"_s);
        m_fake->post("/__fake/chat", {{u"seed"_s, true}});
        QVERIFY(load(true));
    }
    void cleanup() { m_host->unload(); }

    bool load(bool admin)
    {
        m_fake->post("/__fake/chat", {{u"admin"_s, admin}});
        m_win = m_host->load(u"qrc:/my.taos.messages/Main.qml"_s);
        if (!m_win)
            return false;
        m_win->requestActivate();
        m_engine = m_win->findChild<ChatEngine *>(u"engine"_s);
        const auto missing = [&]() -> QString {
            if (!m_win->isActive())
                return u"active window"_s;
            if (!m_engine->channelsLoaded() || !m_engine->live() || !row(u"ch-beta"_s))
                return u"channels"_s;
            if (m_engine->isAdmin() != admin)
                return u"who the person is"_s;
            return m_engine->agentInfo(u"alpha"_s).value(u"state"_s).toString().isEmpty() ? u"agents"_s : QString();
        };
        if (waitFor([&] { return missing().isEmpty(); }))
            return true;
        qWarning() << "still waiting for" << missing();
        return false;
    }

    // ---- ways to open it ------------------------------------------------

    void right_click_opens_it_where_the_pointer_is()
    {
        const QPoint at = middle(row(u"ch-alpha"_s));
        QVERIFY(open(u"ch-alpha"_s));
        QQuickItem *list = named(u"moveMenuList"_s);
        QVERIFY(list);
        const QPointF top = list->mapToScene({0, 0});
        QVERIFY2(qAbs(top.x() - at.x()) < 20 && qAbs(top.y() - at.y()) < 20, "not at the pointer");
        QCOMPARE(m_engine->selectedId(), QString()); // looking at the menu opens no conversation
    }
    void a_menu_low_in_the_window_stays_inside_it()
    {
        m_win->resize(1000, 460);
        QVERIFY(waitFor([&] { return m_win->height() == 460; }));
        QTest::qWait(100);
        QVERIFY(open(u"ch-beta"_s));
        QQuickItem *list = named(u"moveMenuList"_s);
        QVERIFY(list);
        QVERIFY(list->mapToScene({0, list->height()}).y() <= m_win->height());
    }
    void press_and_hold_with_a_finger_opens_it_and_does_not_open_the_chat()
    {
        const QPoint at = middle(row(u"ch-alpha"_s));
        QTest::touchEvent(m_win, m_finger).press(0, at, m_win);
        QVERIFY(waitFor([&] { return menuOpen(); }, 3000));
        QTest::touchEvent(m_win, m_finger).release(0, at, m_win);
        QTest::qWait(150);
        QVERIFY(menuOpen());
        QCOMPARE(m_engine->selectedId(), QString());
    }
    void news_in_the_list_break_off_neither_a_press_nor_the_focus()
    {
        QQuickItem *alpha = row(u"ch-alpha"_s);
        QMetaObject::invokeMethod(alpha, "forceFocusInside");
        const QPoint at = middle(alpha);
        QTest::touchEvent(m_win, m_finger).press(0, at, m_win);
        QTest::qWait(200);
        m_fake->post("/__fake/chat", {{u"unread"_s, QJsonObject{{u"ch-beta"_s, 7}}}});
        m_engine->refresh();
        const auto beta = [&] {
            for (const ChannelRow &r : m_engine->channelModel()->rows())
                if (r.id == u"ch-beta"_s)
                    return r.unread;
            return 0;
        };
        QVERIFY(waitFor([&] { return beta() == 7; }));
        QCOMPARE(row(u"ch-alpha"_s), alpha); // still the same row on the screen
        QVERIFY(waitFor([&] { return menuOpen(); }, 3000));
        QTest::touchEvent(m_win, m_finger).release(0, at, m_win);
        QTest::keyClick(m_win, Qt::Key_Escape);
        QVERIFY(waitFor([&] { return focused() == u"channel_ch-alpha"_s; }));
    }
    void a_short_touch_opens_the_chat_and_no_menu()
    {
        const QPoint at = middle(row(u"ch-alpha"_s));
        QTest::touchEvent(m_win, m_finger).press(0, at, m_win);
        QTest::touchEvent(m_win, m_finger).release(0, at, m_win);
        QVERIFY(waitFor([&] { return m_engine->selectedId() == u"ch-alpha"_s; }));
        QVERIFY(!menuOpen());
    }
    void scrolling_does_not_open_it()
    {
        m_win->resize(1000, 460);
        QVERIFY(waitFor([&] { return m_win->height() == 460; }));
        QQuickItem *list = named(u"channelListView"_s);
        QVERIFY(waitFor([&] { return list->property("contentHeight").toReal() > 0; }));
        list->setProperty("height", 150); // enough rows to scroll
        list->setProperty("boundsBehavior", 1 /* DragOverBounds */);
        QPoint at = middle(row(u"ch-alpha"_s));
        QTest::touchEvent(m_win, m_finger).press(0, at, m_win);
        for (int i = 0; i < 6; ++i) {
            at.ry() -= 12;
            QTest::qWait(16);
            QTest::touchEvent(m_win, m_finger).move(0, at, m_win);
        }
        QVERIFY2(list->property("dragging").toBool(), "the list did not scroll: this test would prove nothing");
        QTest::qWait(1200); // well past a press and hold
        QVERIFY(!menuOpen());
        QTest::touchEvent(m_win, m_finger).release(0, at, m_win);
    }
    void the_menu_key_and_shift_f10_open_it_and_escape_gives_the_focus_back()
    {
        for (const bool f10 : {false, true}) {
            QMetaObject::invokeMethod(row(u"ch-alpha"_s), "forceFocusInside");
            QCOMPARE(focused(), u"channel_ch-alpha"_s);
            QTest::keyClick(m_win, f10 ? Qt::Key_F10 : Qt::Key_Menu, f10 ? Qt::ShiftModifier : Qt::NoModifier);
            QVERIFY(waitFor([&] { return menuOpen(); }));
            QTest::keyClick(m_win, Qt::Key_Escape);
            QVERIFY(waitFor([&] { return !menu()->property("visible").toBool(); }));
            QCOMPARE(focused(), u"channel_ch-alpha"_s);
        }
    }

    // ---- what is offered ------------------------------------------------

    void each_kind_of_chat_offers_what_fits_it()
    {
        QVERIFY(open(u"ch-alpha"_s));
        QCOMPARE(ids(), (QStringList{u"open"_s, u"mute"_s, u"info"_s, u"settings"_s, u"delete"_s}));
        QTest::keyClick(m_win, Qt::Key_Escape);
        QVERIFY(waitFor([&] { return !menu()->property("visible").toBool(); }));
        QVERIFY(open(u"ch-general"_s));
        QCOMPARE(ids(), (QStringList{u"open"_s, u"mute"_s, u"delete"_s}));
        QTest::keyClick(m_win, Qt::Key_Escape);
        QVERIFY(waitFor([&] { return !menu()->property("visible").toBool(); }));
        QVERIFY(open(u"ch-a2a"_s)); // the agents' own channel is nobody's to delete
        QVERIFY(!ids().contains(u"delete"_s));
    }
    void only_an_administrator_may_delete()
    {
        m_host->unload();
        QVERIFY(load(false));
        QVERIFY(open(u"ch-alpha"_s));
        QCOMPARE(ids(), (QStringList{u"open"_s, u"mute"_s, u"info"_s, u"settings"_s}));
    }
    void open_opens_the_chat()
    {
        QVERIFY(open(u"ch-general"_s));
        QVERIFY(choose(u"open"_s));
        QVERIFY(waitFor([&] { return m_engine->selectedId() == u"ch-general"_s; }));
        QTest::qWait(300);
        QVERIFY2(focused() != u"channel_ch-general"_s, "the row took the focus back from the message field");
    }
    void info_says_who_the_agent_is()
    {
        QVERIFY(open(u"ch-alpha"_s));
        QVERIFY(choose(u"info"_s));
        QVERIFY(waitFor([&] { return named(u"agentInfoName"_s) != nullptr; }));
        QCOMPARE(named(u"agentInfoName"_s)->property("text").toString(), u"Alpha"_s);
        const QVariantList facts = m_win->findChild<QObject *>(u"agentInfo"_s)->property("facts").toList();
        QStringList said;
        for (const QVariant &f : facts)
            said << f.toMap().value(u"value"_s).toString();
        QCOMPARE(said, (QStringList{u"@alpha"_s, u"Running"_s, u"openclaw"_s}));
        QVERIFY(waitFor([&] { return focused() == u"agentInfoClose"_s; }));
        QTest::keyClick(m_win, Qt::Key_Escape);
        QVERIFY(waitFor([&] { return focused() == u"channel_ch-alpha"_s; }));
    }
    void settings_start_the_agents_app_on_that_agent()
    {
        const QByteArray path = qgetenv("PATH"), runtime = qgetenv("XDG_RUNTIME_DIR");
        QTemporaryDir bin;
        QFile app(bin.filePath(u"taos-agents"_s));
        QVERIFY(app.open(QIODevice::WriteOnly));
        app.write("#!/bin/sh\necho \"$@\" > " + bin.filePath(u"said"_s).toUtf8() + "\n");
        app.close();
        app.setPermissions(QFile::ReadOwner | QFile::WriteOwner | QFile::ExeOwner);
        qputenv("PATH", bin.path().toUtf8() + ":" + path);
        qunsetenv("XDG_RUNTIME_DIR"); // no user manager here: started directly
        QVERIFY(open(u"ch-alpha"_s));
        const bool chosen = choose(u"settings"_s);
        const bool said = waitFor([&] { QFile f(bin.filePath(u"said"_s)); return f.open(QIODevice::ReadOnly) && f.readAll().endsWith('\n'); });
        qputenv("PATH", bin.path().toUtf8() + "/none"); // and when it is not there, the list says so
        m_engine->openAgentSettings(u"alpha"_s);
        qputenv("PATH", path);
        qputenv("XDG_RUNTIME_DIR", runtime);
        QVERIFY(chosen && said);
        QFile f(bin.filePath(u"said"_s));
        QVERIFY(f.open(QIODevice::ReadOnly));
        QCOMPARE(f.readAll().trimmed(), QByteArray("--agent alpha"));
        QVERIFY(waitFor([&] { return error() == u"Could not open the Agents app."_s; }));
    }

    // ---- mute -----------------------------------------------------------

    void mute_is_the_persons_own_notifications_and_outlives_a_refresh()
    {
        QVERIFY(open(u"ch-alpha"_s));
        QVERIFY(choose(u"mute"_s));
        QVERIFY(waitFor([&] { return changes().size() == 1; }));
        const QJsonObject sent = changes().first().toObject();
        QCOMPARE(sent.value(u"method"_s).toString(), u"PUT"_s);
        QCOMPARE(sent.value(u"path"_s).toString(), u"/api/chat/channels/ch-alpha/notification-level"_s);
        QCOMPARE(sent.value(u"body"_s).toObject(), (QJsonObject{{u"level"_s, u"muted"_s}}));
        const auto muted = [&] {
            for (const ChannelRow &r : m_engine->channelModel()->rows())
                if (r.id == u"ch-alpha"_s)
                    return r.muted;
            return false;
        };
        QVERIFY(muted());
        m_host->unload(); // a fresh start knows it only from the controller
        QVERIFY(load(true));
        QVERIFY(waitFor(muted));
        QVERIFY(open(u"ch-alpha"_s));
        QCOMPARE(menu()->property("options").toList().at(1).toMap().value(u"text"_s).toString(), u"Unmute"_s);
        QVERIFY(choose(u"mute"_s));
        QVERIFY(waitFor([&] { return changes().size() == 2; }));
        QCOMPARE(changes().last().toObject().value(u"body"_s).toObject(), (QJsonObject{{u"level"_s, u"all"_s}}));
        QVERIFY(!muted());
    }

    // ---- delete, archived, restore ----------------------------------------

    void delete_asks_first_with_the_focus_on_cancel()
    {
        QVERIFY(open(u"ch-alpha"_s));
        QVERIFY(choose(u"delete"_s));
        QVERIFY(waitFor([&] { return confirm()->property("opened").toBool(); }));
        QTest::qWait(300); // the menu has faded out by now
        QVERIFY(m_win->activeFocusItem());
        QCOMPARE(m_win->activeFocusItem()->property("text").toString(), u"Cancel"_s);
        QVERIFY(changes().isEmpty());
        QVERIFY(answer(false));
        QTest::qWait(100);
        QVERIFY(changes().isEmpty());
        QVERIFY(row(u"ch-alpha"_s));
        QVERIFY(waitFor([&] { return focused() == u"channel_ch-alpha"_s; }));
    }
    void delete_moves_the_chat_to_archived_and_restore_brings_it_back()
    {
        m_engine->openChannel(u"ch-alpha"_s);
        QVERIFY(waitFor([&] { return !m_engine->messagesLoading() && m_engine->messageModel()->count() > 0; }));
        QVERIFY(open(u"ch-alpha"_s));
        QVERIFY(choose(u"delete"_s));
        QVERIFY(answer(true));
        QVERIFY(waitFor([&] { return m_engine->selectedId().isEmpty(); })); // the open chat closes
        QCOMPARE(changes().size(), 1);
        QCOMPARE(changes().first().toObject().value(u"method"_s).toString(), u"PATCH"_s);
        QCOMPARE(changes().first().toObject().value(u"body"_s).toObject(), (QJsonObject{{u"archived"_s, true}}));
        QVERIFY(waitFor([&] { return !row(u"ch-alpha"_s); }));
        QCOMPARE(error(), QString());
        QVERIFY(m_engine->searchChannels(u"alpha"_s).isEmpty()
                || m_engine->searchChannels(u"alpha"_s).first().toMap().value(u"channelId"_s).toString() != u"ch-alpha"_s);
        QVERIFY(named(u"section_Archived"_s)); // closed until it is opened
        m_engine->toggleSection(u"Archived"_s);
        QVERIFY(waitFor([&] { return row(u"ch-alpha"_s) != nullptr; }));

        m_engine->openChannel(u"ch-alpha"_s); // it can be read, not written in
        QVERIFY(waitFor([&] { return named(u"archivedStrip"_s) != nullptr; }));
        QVERIFY(!named(u"composerInput"_s));
        QCOMPARE(m_engine->selectedName(), u"Alpha"_s);
        QCOMPARE(row(u"ch-alpha"_s)->property("glyph").toString(), u"bot"_s); // still an agent, in the list and on top
        QCOMPARE(named(u"headerAvatar"_s)->property("glyph").toString(), u"bot"_s);

        QVERIFY(open(u"ch-alpha"_s));
        QCOMPARE(ids(), (QStringList{u"open"_s, u"restore"_s, u"erase"_s}));
        QVERIFY(choose(u"restore"_s));
        QVERIFY(waitFor([&] { return m_engine->selectedSection() == u"Agents-DMs"_s; }));
        QCOMPARE(changes().last().toObject().value(u"body"_s).toObject(), (QJsonObject{{u"archived"_s, false}}));
        QVERIFY(waitFor([&] { return named(u"composerInput"_s) != nullptr; }));
        QVERIFY(waitFor([&] { return !named(u"section_Archived"_s); }));
    }
    void a_refusal_is_said_and_the_row_stays()
    {
        m_fake->post("/__fake/chat", {{u"row_fail"_s, true}});
        QVERIFY(open(u"ch-alpha"_s));
        QVERIFY(choose(u"delete"_s));
        QVERIFY(answer(true));
        QVERIFY(waitFor([&] { return !error().isEmpty(); }));
        QVERIFY(row(u"ch-alpha"_s));
        QVERIFY(open(u"ch-beta"_s)); // the next menu starts clean
        QCOMPARE(error(), QString());
        QVERIFY(choose(u"mute"_s));
        QVERIFY(waitFor([&] { return !error().isEmpty(); }));
        for (const ChannelRow &r : m_engine->channelModel()->rows())
            QVERIFY2(!r.muted, "a refused mute stays shown");
    }
    void an_older_controller_that_does_nothing_is_not_taken_for_success()
    {
        m_fake->post("/__fake/chat", {{u"old_controller"_s, true}});
        QVERIFY(open(u"ch-alpha"_s));
        QVERIFY(choose(u"delete"_s));
        QVERIFY(answer(true));
        QVERIFY(waitFor([&] { return error().contains(u"Update it first"_s); }));
        QVERIFY(row(u"ch-alpha"_s));
    }
    void delete_for_ever_asks_and_erases_an_archived_chat()
    {
        m_engine->archiveChannel(u"ch-jo"_s);
        QVERIFY(waitFor([&] { return named(u"section_Archived"_s) != nullptr; }));
        m_engine->toggleSection(u"Archived"_s);
        QVERIFY(open(u"ch-jo"_s));
        QVERIFY(choose(u"erase"_s));
        QCOMPARE(changes().size(), 1);
        QVERIFY(confirm()->property("detail").toString().contains(u"cannot be undone"_s));
        QVERIFY(answer(true));
        QVERIFY(waitFor([&] { return !row(u"ch-jo"_s) && !named(u"section_Archived"_s); }));
        QCOMPARE(changes().last().toObject().value(u"method"_s).toString(), u"DELETE"_s);
        QCOMPARE(changes().last().toObject().value(u"path"_s).toString(), u"/api/chat/channels/ch-jo"_s);
    }
    void a_chat_archived_with_its_agent_comes_back_with_it()
    {
        m_fake->post("/__fake/chat", {{u"settings"_s, QJsonObject{{u"ch-beta"_s,
            QJsonObject{{u"archived"_s, true}, {u"archived_agent_id"_s, u"arch-1"_s}}}}}});
        m_engine->refresh();
        QVERIFY(waitFor([&] { return named(u"section_Archived"_s) != nullptr; }));
        m_engine->toggleSection(u"Archived"_s);
        QVERIFY(open(u"ch-beta"_s));
        QCOMPARE(menu()->property("options").toList().at(1).toMap().value(u"text"_s).toString(), u"Restore chat and agent"_s);
        QVERIFY(choose(u"restore"_s));
        QVERIFY(waitFor([&] { return !changes().isEmpty(); }));
        QCOMPARE(changes().first().toObject().value(u"path"_s).toString(), u"/api/agents/archived/arch-1/restore"_s);
        QVERIFY(waitFor([&] { return m_engine->selectedArchived() == false && !named(u"section_Archived"_s); }));
    }
};

QTEST_MAIN(TstRowMenu)
#include "tst_row_menu.moc"
