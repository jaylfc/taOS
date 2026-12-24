// SPDX-License-Identifier: AGPL-3.0-or-later
// Messages side column: section heads, rows, search, switcher and new message.
#include "apphost.h"
#include "chatengine.h"

#include <QFile>
#include <QJsonDocument>
#include <QMetaObject>
#include <QStandardPaths>
#include <QQuickItem>
#include <QQuickWindow>
#include <QModelIndex>
#include <QTest>
#include <QtGlobal>
#include <algorithm>

#include <QByteArray>
#include "touchwalk.h"

using namespace Qt::StringLiterals;
using namespace Taos::Messages;

namespace {
QStringList *g_warnings = nullptr;
void qmlWarningHandler(QtMsgType, const QMessageLogContext &, const QString &msg)
{
    if (g_warnings && (msg.startsWith(u"qrc:"_s) || msg.contains(u"QML"_s) || msg.contains(u"Glyph"_s)))
        g_warnings->append(msg);
}
}

class TstSideLook : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    QQuickWindow *m_win = nullptr;
    ChatEngine *m_engine = nullptr;
    QStringList *m_warnings = nullptr;
    QString m_stateFile;

    void clearState() { QFile::remove(m_stateFile); }

    void open(const QJsonObject &chat = {{u"seed"_s, true}})
    {
        if (!chat.isEmpty())
            m_fake->post("/__fake/chat", chat);
        m_win = m_host->load(u"qrc:/my.taos.messages/Main.qml"_s);
        QVERIFY(m_win);
        m_engine = m_win->findChild<ChatEngine *>(u"engine"_s);
        QVERIFY(m_engine);
        m_stateFile = m_engine->defaultStateFile();
        QVERIFY(waitFor([this] { return m_engine->channelsLoaded(); }));
        QTest::qWait(300); // let the rows build
    }
    QQuickItem *named(const QString &name)
    {
        return findItem(m_win->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); });
    }
    QQuickItem *childOf(QQuickItem *root, const QString &name)
    {
        return findItem(root, [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); });
    }
    QQuickItem *listView()
    {
        return findItem(m_win->contentItem(), [](QQuickItem *i) { return i->objectName() == u"channelListView"_s; });
    }
    QQuickItem *itemAt(QQuickItem *view, int i)
    {
        QQuickItem *it = nullptr;
        QMetaObject::invokeMethod(view, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, it), Q_ARG(int, i));
        return it;
    }
    void gone(const QString &name)
    {
        QVERIFY(waitFor([this, &name] { return findItem(m_win->contentItem(), [&](QQuickItem *i) { return i->objectName() == name; }) == nullptr; }, 5000));
    }
    bool hasRow(const QString &id)
    {
        return findItem(m_win->contentItem(), [&](QQuickItem *i) { return i->objectName() == u"channel_"_s + id; }) != nullptr;
    }
    QQuickItem *findRow(const QString &id)
    {
        return findItem(m_win->contentItem(), [&](QQuickItem *i) { return i->objectName() == u"channel_"_s + id; });
    }

    QStringList headerTitles()
    {
        QStringList out;
        ChannelModel *cm = m_engine->channelModel();
        if (!cm)
            return {};
        for (int i = 0; i < cm->rowCount(); ++i) {
            QModelIndex idx = cm->index(i, 0);
            if (idx.data(Qt::UserRole + 11).toBool()) // IsHeaderRole
                out << idx.data(Qt::UserRole + 15).toString(); // SectionLabelRole
        }
        return out;
    }
    int channelPosts()
    {
        int n = 0;
        const QJsonObject status = QJsonDocument::fromJson(m_fake->get("/__fake/chat")).object();
        for (const QJsonValue &v : status.value(u"posts"_s).toArray())
            if (v.toObject().value(u"path"_s).toString() == u"/api/chat/channels"_s)
                ++n;
        return n;
    }
    void switcherShow()
    {
        QTest::keyClick(m_win, Qt::Key_K, Qt::ControlModifier);
        QVERIFY(waitFor([this] { return named(u"switcherField"_s) != nullptr; }));
    }
    void switcherHide()
    {
        QTest::keyClick(m_win, Qt::Key_Escape);
    }

private Q_SLOTS:
    void initTestCase()
    {
        m_warnings = new QStringList;
        g_warnings = m_warnings;
        qInstallMessageHandler(qmlWarningHandler);
        m_fake = new FakeHost;
        QVERIFY2(m_fake->ok(), "fake chat controller did not start");
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.messages"_s);
        QVERIFY(m_host->waitSignedIn());
        m_stateFile = QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation) + u"/taos/messages.ini"_s;
        clearState();
        m_fake->post("/__fake/chat", QJsonObject{{u"seed"_s, true}});
    }
    void cleanupTestCase()
    {
        qInstallMessageHandler(nullptr);
        QFile::remove(m_engine ? m_engine->defaultStateFile() : QString());
        delete m_host;
        delete m_fake;
        delete g_warnings;
        g_warnings = nullptr;
    }
    void init()
    {
        m_warnings->clear();
        // each test starts with the engine's saved state cleared, so a section a
        // previous test closed cannot leak into the next one (the closing test
        // reopens the same window on purpose and keeps its state)
        clearState();
    }
    void heads_say_agents_groups_people_in_that_order()
    {
        open();
        auto check = [this] { QCOMPARE(headerTitles(), (QStringList{u"Agents"_s, u"Groups"_s, u"People"_s})); };
        check();
        touch::toPhone(m_win);
        check();
    }
    void no_head_is_upper_case()
    {
        open();
        auto check = [this] {
            const QStringList titles = headerTitles();
            for (const QString &t : std::as_const(titles))
                QVERIFY2(t != t.toUpper(), qPrintable(u"head is upper case: "_s + t));
        };
        check();
        touch::toPhone(m_win);
        check();
    }
    void closing_a_section_hides_its_read_rows_and_survives_a_new_window()
    {
        open();
        QQuickItem *lv = listView();
        QCOMPARE(lv->property("count").toInt(), 9);
        m_engine->toggleSection(u"Channels"_s);
        QTest::qWait(100);
        QCOMPARE(lv->property("count").toInt(), 8);
        // a new window re-reads the closed sections and keeps them closed
        m_host->unload();
        open();
        lv = listView();
        QVERIFY(!hasRow(u"ch-build"_s));
        QCOMPARE(lv->property("count").toInt(), 8);
        touch::toPhone(m_win);
        QVERIFY(!hasRow(u"ch-build"_s));
    }
    void a_row_shows_who_wrote_last()
    {
        open();
        QQuickItem *lv = listView();
        QVERIFY(lv);
        QCOMPARE(lv->property("count").toInt(), 9);
        QVERIFY2(lv->property("height").toReal() > 0, "list has no height");
        QVERIFY2(lv->property("contentHeight").toReal() > 0, "list has no content height");
        QQuickItem *anychan = findItem(m_win->contentItem(), [](QQuickItem *i) { return i->objectName().contains(u"channel_"_s); });
        QVERIFY2(anychan, "no channel row item in scene");
        QVERIFY(waitFor([this] { return hasRow(u"ch-general"_s); }));
        QQuickItem *row = findRow(u"ch-general"_s);
        QVERIFY(row);
        QQuickItem *status = childOf(row, u"personStatus"_s);
        QVERIFY(status);
        QCOMPARE(status->property("text").toString(), u"Alpha: Shipping tonight"_s);
        m_engine->openChannel(u"ch-general"_s);
        QVERIFY(waitFor([this] { return m_engine->selectedId() == u"ch-general"_s; }));
        m_engine->send(u"it is shipping"_s);
        QVERIFY(waitFor([this] { return childOf(findRow(u"ch-general"_s), u"personStatus"_s)->property("text").toString() == u"You: it is shipping"_s; }));
        touch::toPhone(m_win);
        QCOMPARE(childOf(findRow(u"ch-general"_s), u"personStatus"_s)->property("text").toString(), u"You: it is shipping"_s);
    }
void the_open_one_has_no_number()
    {
        open();
        // wait for the unread counts to arrive, then the row carries the number
        QVERIFY(waitFor([this] {
            QQuickItem *r = findRow(u"ch-alpha"_s);
            return r && r->property("newCount").toInt() == 1;
        }));
        QCOMPARE(findRow(u"ch-alpha"_s)->property("newCount").toInt(), 1);
        m_engine->openChannel(u"ch-alpha"_s);
        QVERIFY(waitFor([this] { return m_engine->selectedId() == u"ch-alpha"_s; }));
        QVERIFY(waitFor([this] {
            QQuickItem *r = findRow(u"ch-alpha"_s);
            return r && r->property("newCount").toInt() == 0;
        }));
        QCOMPARE(findRow(u"ch-alpha"_s)->property("newCount").toInt(), 0);
        touch::toPhone(m_win);
        QCOMPARE(findRow(u"ch-alpha"_s)->property("newCount").toInt(), 0);
        // on a phone the open conversation still shows no number and an unread one still shows it
        QCOMPARE(findRow(u"ch-general"_s)->property("newCount").toInt() > 0, true);
    }
    void searching_finds_a_row_in_a_closed_section_and_escape_brings_all_back()
    {
        open();
        m_engine->toggleSection(u"Channels"_s);
        gone(u"channel_ch-build"_s);
        QQuickItem *search = named(u"sideSearch"_s);
        QVERIFY(search);
        search->setProperty("text", u"build"_s);
        QTest::qWait(100);
        QVERIFY(waitFor([this] { return listView()->property("count").toInt() == 1; }));
        QVERIFY(waitFor([this] { return hasRow(u"ch-build"_s); }));
        m_engine->toggleSection(u"Channels"_s); // back open, so "all" is every row
        QVERIFY(waitFor([this] { return hasRow(u"ch-build"_s); }));
        search->forceActiveFocus();
        QTest::keyClick(m_win, Qt::Key_Escape);
        QVERIFY(waitFor([this] { return listView()->property("count").toInt() == 9; }));
        touch::toPhone(m_win);
        m_engine->toggleSection(u"Channels"_s);
        gone(u"channel_ch-build"_s);
        search->setProperty("text", u"build"_s);
        QTest::qWait(100);
        QVERIFY(waitFor([this] { return listView()->property("count").toInt() == 1; }));
        QVERIFY(waitFor([this] { return hasRow(u"ch-build"_s); }));
    }
    void the_switcher_still_finds_all_while_a_search_is_typed()
    {
        open();
        QQuickItem *search = named(u"sideSearch"_s);
        QVERIFY(search);
        search->setProperty("text", u"build"_s);
        QTest::qWait(100);
        QCOMPARE(listView()->property("count").toInt(), 1);
        switcherShow();
        QQuickItem *sw = findItem(m_win->contentItem(), [](QQuickItem *i) { return i->objectName() == u"switcher"_s && i->isVisible(); });
        QVERIFY(sw);
        QQuickItem *slist = findItem(sw, [](QQuickItem *i) { return i->inherits("QQuickListView"); });
        QVERIFY(slist);
        QCOMPARE(slist->property("count").toInt(), 6);
        switcherHide();
        // on a phone the switcher still finds every conversation while a search is typed
        touch::toPhone(m_win);
        search->setProperty("text", u"build"_s);
        QTest::qWait(100);
        QCOMPARE(listView()->property("count").toInt(), 1);
        switcherShow();
        QQuickItem *slist2 = findItem(m_win->contentItem(), [](QQuickItem *i) { return i->objectName() == u"switcher"_s && i->isVisible(); });
        QVERIFY(slist2);
        QQuickItem *sl = findItem(slist2, [](QQuickItem *i) { return i->inherits("QQuickListView"); });
        QVERIFY(sl);
        QCOMPARE(sl->property("count").toInt(), 6);
        switcherHide();
    }
    void new_message_starts_a_chat()
    {
        m_fake->post("/__fake/chat", QJsonObject{{u"empty"_s, true}, {u"lonely_agent"_s, u"gamma"_s}});
        open(QJsonObject{});
        QVERIFY(channelPosts() == 0);
        QQuickItem *btn = named(u"emptyNewMessage"_s);
        QVERIFY(btn);
        QMetaObject::invokeMethod(btn, "clicked");
        QQuickItem *sw = findItem(m_win->contentItem(), [](QQuickItem *i) { return i->objectName() == u"switcher"_s && i->isVisible(); });
        QVERIFY(sw);
        QQuickItem *field = named(u"switcherField"_s);
        QVERIFY(field);
        field->setProperty("text", u"gamma"_s);
        QMetaObject::invokeMethod(sw, "refilter");
        QTest::qWait(200);
        QQuickItem *slist = findItem(sw, [](QQuickItem *i) { return i->inherits("QQuickListView"); });
        QVERIFY(slist);
        QCOMPARE(slist->property("count").toInt(), 1);
        QTest::keyClick(m_win, Qt::Key_Return);
        QVERIFY(waitFor([this] { return !m_engine->selectedId().isEmpty(); }, 15000));
        QCOMPARE(channelPosts(), 1);
        touch::toPhone(m_win);
        QVERIFY(!m_engine->selectedId().isEmpty());
    }
    void new_message_opens_the_switcher()
    {
        open();
        auto openSwitcher = [this]() {
            QMetaObject::invokeMethod(named(u"sideAction"_s), "clicked");
            QVERIFY(waitFor([this] { return named(u"switcherField"_s) != nullptr; }));
            QTest::keyClick(m_win, Qt::Key_Escape);
        };
        openSwitcher(); // click on the title button
        QQuickItem *btn = named(u"sideAction"_s);
        QVERIFY(btn);
        btn->forceActiveFocus(Qt::TabFocusReason);
        QTest::keyClick(m_win, Qt::Key_Return);
        QVERIFY(waitFor([this] { return named(u"switcherField"_s) != nullptr; })); // Return on the title button
        QTest::keyClick(m_win, Qt::Key_Escape);
    }
    void arrows_reach_the_last_row_of_a_long_list()
    {
        open(QJsonObject{{u"seed"_s, true}, {u"extra_channels"_s, 40}});
        QQuickItem *lv = listView();
        QVERIFY(lv);
        int count = lv->property("count").toInt();
        QVERIFY(count > 40);
        QQuickItem *first = nullptr;
        QVERIFY(waitFor([&] { first = itemAt(lv, 0); return first != nullptr; }, 5000));
        QVERIFY(first);
        first->forceActiveFocus(Qt::TabFocusReason);
        // the row is reached when the window's active focus is inside its delegate
        auto reached = [this](QQuickItem *row) {
            QQuickItem *active = m_win->activeFocusItem();
            return row && active && (active == row || row->isAncestorOf(active));
        };
        QVERIFY(waitFor([&] { return reached(first); }, 5000));
        // press Down through the whole list; the keyboard nav scrolls each row into
        // view and moves the focus, so walking to the end reaches the last row
        for (int i = 0; i < count + 5; ++i) {
            QTest::keyClick(m_win, Qt::Key_Down);
            QTest::qWait(20);
        }
        QQuickItem *last = nullptr;
        QVERIFY(waitFor([&] { last = itemAt(lv, count - 1); return last != nullptr; }, 10000));
        QVERIFY(last);
        QVERIFY(waitFor([&] { return reached(last); }, 15000));
        const qreal cy = lv->property("contentY").toReal();
        const qreal h = lv->property("height").toReal();
        QTest::qWait(300);
        QVERIFY2(last->y() >= cy - 1 && last->y() < cy + h, "the last row is scrolled into view");
    }
    void no_qml_warnings_on_the_page()
    {
        open();
        switcherShow();
        switcherHide();
        QMetaObject::invokeMethod(named(u"sideAction"_s), "clicked");
        QVERIFY(waitFor([this] { return named(u"switcherField"_s) != nullptr; }));
        QTest::keyClick(m_win, Qt::Key_Escape);
        QVERIFY2(m_warnings->isEmpty(), qPrintable(u"QML warnings: "_s + m_warnings->join(u" | "_s)));
    }
};

QTEST_MAIN(TstSideLook)
#include "tst_side_look.moc"
