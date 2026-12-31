// SPDX-License-Identifier: AGPL-3.0-or-later
// Messages side column, look 1/3: the list. Sections, rows, search and the pencil switcher.
#include "apphost.h"
#include "chatengine.h"

#include <QDateTime>
#include <QJsonArray>
#include <QJsonObject>
#include <QJsonValue>
#include <QPointF>
#include <QTemporaryDir>
#include <algorithm>
#include <QtTest>

using namespace Qt::StringLiterals;
using namespace Taos::Messages;

namespace {
QStringList s_warnings;
void messageHandler(QtMsgType, const QMessageLogContext &, const QString &str)
{
    if (str.contains(QStringLiteral("ChannelList.qml"), Qt::CaseInsensitive)
        || str.contains(QStringLiteral("qrc:/my.taos.messages"), Qt::CaseInsensitive)
        || str.contains(QStringLiteral("qml:"), Qt::CaseInsensitive)
        || str.contains(QStringLiteral("TypeError"), Qt::CaseInsensitive)
        || str.contains(QStringLiteral("ReferenceError"), Qt::CaseInsensitive)
        || str.contains(QStringLiteral("undefined"), Qt::CaseInsensitive))
        s_warnings << str;
}
} // namespace

class TstSideLook : public QObject
{
    Q_OBJECT
    QTemporaryDir m_config;
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    ChatEngine *m_engine = nullptr;
    QQuickWindow *m_win = nullptr;
    QQuickItem *m_list = nullptr;

    QQuickItem *contentItem() const { return m_list->property("contentItem").value<QQuickItem *>(); }
    QList<QQuickItem *> delegateRows() const
    {
        QList<QQuickItem *> out;
        for (QQuickItem *r : contentItem()->childItems())
            out << r;
        return out;
    }
    QQuickItem *person(const QString &channelId) const
    {
        for (QQuickItem *r : delegateRows())
            for (QQuickItem *c : r->childItems())
                if (c->objectName() == u"channel"_s + QLatin1Char('_') + channelId)
                    return c;
        return nullptr;
    }
    QQuickItem *header(const QString &section) const
    {
        for (QQuickItem *r : delegateRows())
            for (QQuickItem *c : r->childItems())
                if (c->objectName() == u"section"_s + QLatin1Char('_') + section)
                    return c;
        return nullptr;
    }
    void layout() { QMetaObject::invokeMethod(m_list, "forceLayout"); QTest::qWait(50); }
    void clickItem(QQuickItem *i)
    {
        QTest::mouseClick(m_win, Qt::LeftButton, {}, i->mapToScene(QPointF(i->width() / 2, i->height() / 2)).toPoint());
    }
    void openAllSections()
    {
        bool again = true;
        while (again) {
            again = false;
            layout();
            for (QQuickItem *r : delegateRows()) {
                for (QQuickItem *c : r->childItems()) {
                    if (c->objectName().startsWith(u"section_"_s) && !c->property("open").toBool()) {
                        QMetaObject::invokeMethod(c, "clicked");
                        again = true;
                        break;
                    }
                }
                if (again)
                    break;
            }
        }
    }
    bool rowFullyVisible(const QString &channelId) const
    {
        QQuickItem *p = person(channelId);
        if (!p)
            return false;
        const qreal top = p->mapToItem(m_list, QPointF(0, 0)).y(); // in the list as it is scrolled now
        const qreal bottom = top + p->height();
        return top >= -1 && bottom <= m_list->height() + 1;
    }

private Q_SLOTS:
    void initTestCase()
    {
        // The page keeps its sections in the config folder: here an empty one, never the person's own.
        QVERIFY(m_config.isValid());
        qputenv("XDG_CONFIG_HOME", m_config.path().toUtf8());
        qInstallMessageHandler(messageHandler);
        m_fake = new FakeHost;
        QVERIFY2(m_fake->ok(), "fake chat controller did not start");
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.messages"_s);
        QVERIFY(m_host->waitSignedIn());
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.messages/Main.qml"_s);
        QVERIFY(w);
        m_win = w;
        m_engine = w->findChild<ChatEngine *>(u"engine"_s);
        QVERIFY(m_engine);
        QVERIFY(m_engine->stateFile().startsWith(m_config.path()));
        QVERIFY(waitFor([&] { return m_engine->channelsLoaded() && m_engine->live(); }));
        m_list = findItem(w->contentItem(), [](QQuickItem *i) { return i->objectName() == u"channelListView"_s; });
        QVERIFY(m_list);
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }

    void heads_say_agents_groups_people_in_that_order()
    {
        layout();
        QList<QPair<qreal, QString>> heads;
        for (QQuickItem *r : delegateRows())
            for (QQuickItem *c : r->childItems())
                if (c->objectName().startsWith(u"section_"_s))
                    heads << qMakePair(c->mapToItem(contentItem(), QPointF(0, 0)).y(), c->property("title").toString());
        std::sort(heads.begin(), heads.end());
        QStringList titles;
        for (const QPair<qreal, QString> &h : heads)
            titles << h.second;
        QCOMPARE(titles, (QStringList{u"Agents"_s, u"Groups"_s, u"People"_s}));
    }
    void a_press_on_a_row_opens_it()
    {
        layout();
        QQuickItem *p = person(u"ch-general"_s);
        QVERIFY(p);
        clickItem(p);
        QVERIFY(waitFor([&] { return m_engine->selectedId() == u"ch-general"_s; }));
    }
    void a_row_shows_who_wrote_last()
    {
        layout();
        QQuickItem *p = person(u"ch-general"_s);
        QVERIFY(p);
        QCOMPARE(p->property("status").toString(), u"Alpha: Shipping tonight"_s);
    }
    void the_open_one_has_no_number()
    {
        layout();
        QQuickItem *p = person(u"ch-general"_s);
        QVERIFY(p);
        QCOMPARE(p->property("newCount").toInt(), 0);
    }
    void closing_a_section_hides_its_read_rows()
    {
        layout();
        QQuickItem *h = header(u"Channels"_s);
        QVERIFY(h);
        clickItem(h);
        QVERIFY(waitFor([&] {
            QQuickItem *hh = header(u"Channels"_s);
            return hh && !hh->property("open").toBool();
        }));
        QVERIFY(waitFor([&] { return person(u"ch-build"_s) == nullptr; })); // the row goes with the next frame
        QVERIFY(person(u"ch-general"_s) != nullptr);
    }
    void a_closed_section_stays_closed_in_a_new_window()
    {
        layout();
        QQuickItem *h = header(u"Direct Messages"_s);
        QVERIFY(h);
        // Only click if section is open; if already closed, skip click
        if (h->property("open").toBool()) {
            clickItem(h);
            QVERIFY(waitFor([&] {
                QQuickItem *hh = header(u"Direct Messages"_s);
                return hh && !hh->property("open").toBool();
            }));
        }
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.messages/Main.qml"_s);
        QVERIFY(w);
        m_win = w;
        m_engine = w->findChild<ChatEngine *>(u"engine"_s);
        QVERIFY(m_engine);
        QVERIFY(waitFor([&] { return m_engine->channelsLoaded() && m_engine->live(); }));
        QTest::qWait(500);
        m_list = findItem(w->contentItem(), [](QQuickItem *i) { return i->objectName() == u"channelListView"_s; });
        QVERIFY(m_list);
        QVERIFY(waitFor([&] {
            QCoreApplication::processEvents();
            for (const ChannelRow &r : m_engine->channelModel()->rows())
                if (r.header && r.section == u"Direct Messages"_s)
                    return r.collapsed;
            return false;
        }));
        // The header of the NEW window (the old one is gone with the first window).
        QQuickItem *h2 = header(u"Direct Messages"_s);
        QVERIFY(h2);
        QCOMPARE(h2->property("open").toBool(), false);
    }
    void searching_finds_a_row_in_a_closed_section_and_clearing_brings_all_back()
    {
        layout();
        openAllSections();
        QVERIFY(m_list->property("count").toInt() == 9);

        clickItem(header(u"Channels"_s));
        QVERIFY(waitFor([&] {
            QQuickItem *hh = header(u"Channels"_s);
            return hh && !hh->property("open").toBool();
        }));
        QVERIFY(waitFor([&] { return person(u"ch-build"_s) == nullptr; })); // the row goes with the next frame

        QQuickItem *search = findItem(m_win->contentItem(), [](QQuickItem *i) { return i->objectName() == u"sideSearch"_s; });
        QVERIFY(search);
        search->setProperty("text", u"build"_s);
        QVERIFY(waitFor([&] { return person(u"ch-build"_s) != nullptr; }));

        search->setProperty("text", u""_s);
        QVERIFY(waitFor([&] { return m_engine->filter() == u""_s; }));
        layout();
        clickItem(header(u"Channels"_s));
        QVERIFY(waitFor([&] { return m_list->property("count").toInt() == 9; }));
        QVERIFY(waitFor([&] { return person(u"ch-build"_s) != nullptr; })); // a new row is drawn with the next frame
    }
    void nothing_found_is_said()
    {
        layout();
        QQuickItem *search = findItem(m_win->contentItem(), [](QQuickItem *i) { return i->objectName() == u"sideSearch"_s; });
        QVERIFY(search);
        search->setProperty("text", u"zzz"_s);
        QVERIFY(waitFor([&] { return m_list->property("count").toInt() == 0; }));
        QVERIFY(findItem(m_win->contentItem(), [](QQuickItem *i) { return i->objectName() == u"searchNothing"_s && i->isVisible(); }));
        QVERIFY(!findItem(m_win->contentItem(), [](QQuickItem *i) { return i->objectName() == u"channelsEmpty"_s && i->isVisible(); }));
        search->setProperty("text", u""_s);
    }
    void the_pencil_opens_the_switcher()
    {
        layout();
        QQuickItem *button = findItem(m_win->contentItem(), [](QQuickItem *i) { return i->objectName() == u"sideAction"_s && i->isVisible(); });
        QVERIFY(button);
        QQuickItem *switcher = findItem(m_win->contentItem(), [](QQuickItem *i) { return i->objectName() == u"switcher"_s; });
        QVERIFY(switcher);
        QMetaObject::invokeMethod(button, "clicked");
        QVERIFY(waitFor([&] { return switcher->property("open").toBool(); }));
        QMetaObject::invokeMethod(switcher, "hide");
        button->forceActiveFocus(Qt::TabFocusReason);
        QTest::keyClick(m_win, Qt::Key_Return);
        QVERIFY(waitFor([&] { return switcher->property("open").toBool(); }));
        QMetaObject::invokeMethod(switcher, "hide");
    }
    void opening_by_agent_scrolls_row_into_view()
    {
        for (int w : {1240, 390}) {
            m_win->setWidth(w);
            m_win->setHeight(w == 1240 ? 800 : 844);
            layout();
            openAllSections();
            m_fake->post("/__fake/chat", {{u"seed"_s, true}});
            QJsonArray chans;
            const double now = double(QDateTime::currentSecsSinceEpoch());
            for (int i = 0; i < 17; ++i) {
                chans.append(QJsonObject{{u"id"_s, u"ch-%1"_s.arg(i)}, {u"name"_s, u"old-%1"_s.arg(i, 2, 10, QChar(u'0'))},
                                         {u"type"_s, u"topic"_s}, {u"members"_s, QJsonArray{u"user"_s}},
                                         {u"created_at"_s, now - 10000 + i}, {u"last_message_at"_s, now - 10000 + i},
                                         {u"last_preview"_s, u"hi"_s}, {u"settings"_s, QJsonObject{}}});
            }
            chans.append(QJsonObject{{u"id"_s, u"ch-alpha"_s}, {u"name"_s, u"alpha"_s}, {u"type"_s, u"dm"_s},
                                     {u"members"_s, QJsonArray{u"user"_s, u"alpha"_s}}, {u"created_at"_s, now},
                                     {u"last_message_at"_s, QJsonValue()},
                                     {u"last_preview"_s, u""_s}, {u"settings"_s, QJsonObject{}}});
            m_fake->post("/__fake/chat", {{u"channels"_s, chans}, {u"agents"_s, QJsonArray{
                QJsonObject{{u"name"_s, u"alpha"_s}, {u"display_name"_s, u"Alpha"_s}, {u"status"_s, u"running"_s}}
            }}, {u"unread"_s, QJsonObject{}}});
            m_engine->refresh();
            QVERIFY(waitFor([&] { return m_engine->channelsLoaded() && m_engine->channelModel()->indexOfChannel(u"ch-alpha"_s) >= 0; }));
            layout();
            m_list->setProperty("contentY", m_list->property("contentHeight").toReal());
            QTest::qWait(50);
            m_engine->openAgent(u"alpha"_s);
            QVERIFY(waitFor([&] { return m_engine->selectedId() == u"ch-alpha"_s; }));
            QVERIFY(waitFor([&] { layout(); return rowFullyVisible(u"ch-alpha"_s); }));
        }
    }
    void row_that_comes_after_the_opening_is_shown_too()
    {
        m_win->setWidth(1000);
        m_win->setHeight(680);
        const double now = double(QDateTime::currentSecsSinceEpoch());
        QJsonArray chans;
        const auto chat = [](const QString &id, double at) {
            return QJsonObject{{u"id"_s, id}, {u"name"_s, id}, {u"type"_s, u"topic"_s}, {u"members"_s, QJsonArray{u"user"_s}},
                               {u"created_at"_s, at}, {u"settings"_s, QJsonObject{}}};
        };
        for (int i = 0; i < 30; ++i)
            chans.append(chat(u"ch-%1"_s.arg(i), now - 1000 + i));
        m_fake->post("/__fake/chat", {{u"channels"_s, chans}, {u"agents"_s, QJsonArray{}}, {u"unread"_s, QJsonObject{}}});
        m_engine->refresh();
        QVERIFY(waitFor([&] { return m_engine->channelModel()->indexOfChannel(u"ch-29"_s) >= 0; }));
        openAllSections();
        QMetaObject::invokeMethod(m_list, "positionViewAtEnd");
        QTest::qWait(100);
        m_engine->openChannel(u"ch-just-made"_s);
        QTest::qWait(100);
        chans.append(chat(u"ch-just-made"_s, now));
        m_fake->post("/__fake/chat", {{u"channels"_s, chans}});
        m_engine->refresh();
        QVERIFY(waitFor([&] { return m_engine->channelModel()->indexOfChannel(u"ch-just-made"_s) >= 0; }));
        QVERIFY(waitFor([&] { layout(); return rowFullyVisible(u"ch-just-made"_s); }));
    }
    void message_for_open_chat_leaves_the_list_alone()
    {
        m_win->setWidth(1000);
        m_win->setHeight(680);
        m_fake->post("/__fake/chat", {{u"seed"_s, true}, {u"extra_channels"_s, 20}});
        m_engine->refresh();
        QVERIFY(waitFor([&] { return m_engine->channelsLoaded() && m_engine->channelModel()->indexOfChannel(u"ch-alpha"_s) >= 0; }));
        layout();
        openAllSections();
        m_engine->openChannel(u"ch-alpha"_s);
        QVERIFY(waitFor([&] { return m_engine->selectedId() == u"ch-alpha"_s && m_engine->live(); }));
        QVERIFY(waitFor([&] { layout(); return rowFullyVisible(u"ch-alpha"_s); })); // opened: in sight
        QMetaObject::invokeMethod(m_list, "positionViewAtEnd");
        QTest::qWait(100);
        QVERIFY(!rowFullyVisible(u"ch-alpha"_s));
        m_fake->post("/__fake/chat", {{u"frame"_s, QJsonObject{
            {u"type"_s, u"message"_s}, {u"id"_s, u"m-open-arrive"_s}, {u"channel_id"_s, u"ch-alpha"_s},
            {u"author_id"_s, u"beta"_s}, {u"author_type"_s, u"agent"_s}, {u"content"_s, u"ping"_s},
            {u"created_at"_s, double(QDateTime::currentSecsSinceEpoch())}, {u"state"_s, u"complete"_s}
        }}});
        QVERIFY(waitFor([&] {
            for (const ChannelRow &r : m_engine->channelModel()->rows())
                if (r.id == u"ch-alpha"_s)
                    return r.preview == u"ping"_s;
            return false;
        }));
        QTest::qWait(200);
        QVERIFY(!rowFullyVisible(u"ch-alpha"_s));
        // pressed again in another place: in sight again
        m_engine->openChannel(u"ch-alpha"_s);
        QVERIFY(waitFor([&] { layout(); return rowFullyVisible(u"ch-alpha"_s); }));
    }
    void scrolled_list_does_not_jump_on_other_channel_update()
    {
        m_win->setWidth(1000);
        m_win->setHeight(680);
        m_fake->post("/__fake/chat", {{u"seed"_s, true}, {u"extra_channels"_s, 20}});
        m_engine->refresh();
        QVERIFY(waitFor([&] { return m_engine->channelsLoaded() && m_engine->channelModel()->indexOfChannel(u"ch-alpha"_s) >= 0; }));
        layout();
        openAllSections();
        m_engine->openChannel(u"ch-alpha"_s);
        QVERIFY(waitFor([&] { return m_engine->selectedId() == u"ch-alpha"_s && m_engine->live(); }));
        layout();
        m_list->setProperty("contentY", m_list->property("contentHeight").toReal());
        QTest::qWait(100);
        const qreal maxY = m_list->property("contentY").toReal();
        QVERIFY(maxY > 100);
        const qreal mid = maxY / 2.0;
        m_list->setProperty("contentY", mid);
        QTest::qWait(100);
        const qreal y = m_list->property("contentY").toReal();
        QVERIFY(qAbs(y - mid) < 2.0);
        m_fake->post("/__fake/chat", {{u"frame"_s, QJsonObject{
            {u"type"_s, u"message"_s}, {u"id"_s, u"m-other"_s}, {u"channel_id"_s, u"ch-general"_s},
            {u"author_id"_s, u"alpha"_s}, {u"author_type"_s, u"agent"_s}, {u"content"_s, u"update"_s},
            {u"created_at"_s, double(QDateTime::currentSecsSinceEpoch())}, {u"state"_s, u"complete"_s}
        }}});
        QVERIFY(waitFor([&] {
            for (const ChannelRow &r : m_engine->channelModel()->rows())
                if (r.id == u"ch-general"_s)
                    return r.preview == u"update"_s;
            return false;
        }));
        QTest::qWait(200);
        QCOMPARE(m_list->property("contentY").toReal(), y);
    }
    void no_qml_warnings_on_the_page()
    {
        s_warnings.clear();
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.messages/Main.qml"_s);
        QVERIFY(w);
        QVERIFY(waitFor([&] {
            ChatEngine *e = w->findChild<ChatEngine *>(u"engine"_s);
            return e && e->channelsLoaded() && e->live();
        }));
        QTest::qWait(200);
        QVERIFY(s_warnings.isEmpty());
    }
};

QTEST_MAIN(TstSideLook)
#include "tst_side_look.moc"
