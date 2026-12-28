// SPDX-License-Identifier: AGPL-3.0-or-later
// Messages side column, look 1/3: the list. Sections, rows, search and the pencil switcher.
#include "apphost.h"
#include "chatengine.h"

#include <QPointF>
#include <QFile>
#include <algorithm>
#include <cstdio>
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
                if (c->objectName() == u"channel_" + channelId)
                    return c;
        return nullptr;
    }
    QQuickItem *header(const QString &section) const
    {
        for (QQuickItem *r : delegateRows())
            for (QQuickItem *c : r->childItems())
                if (c->objectName() == u"section_" + section)
                    return c;
        return nullptr;
    }
    void layout() { QMetaObject::invokeMethod(m_list, "forceLayout"); QTest::qWait(50); }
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

private Q_SLOTS:
void initTestCase()
    {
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
        // Clear persistent state file so tests start with fresh collapsed state
        QFile::remove(ChatEngine::defaultStateFile());
        m_engine->setStateFile(ChatEngine::defaultStateFile());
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
        QTest::mouseClick(p, Qt::LeftButton);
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
        fprintf(stderr, "DEBUG closing h=%p open=%s\n", (void*)h, (h->property("open").toBool()?"true":"false") : "null");
        QVERIFY(h);
        QTest::mouseClick(h, Qt::LeftButton);
        QVERIFY(waitFor([&] {
            QQuickItem *hh = header(u"Channels"_s);
            return hh && !hh->property("open").toBool();
        }));
        QVERIFY(person(u"ch-build"_s) == nullptr);
        QVERIFY(person(u"ch-general"_s) != nullptr);
    }
    void a_closed_section_stays_closed_in_a_new_window()
    {
        layout();
        QQuickItem *h = header(u"Direct Messages"_s);
        QVERIFY(h);
        // Only click if section is open; if already closed, skip click
        if (h->property("open").toBool()) {
            QTest::mouseClick(h, Qt::LeftButton);
            QVERIFY(waitFor([&] {
                QQuickItem *hh = header(u"Direct Messages"_s);
                return hh && !hh->property("open").toBool();
            }));
        }
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.messages/Main.qml"_s);
        QVERIFY(w);
        m_win = w;
        m_engine = w->findChild<ChatEngine *>(u"engine"_s);
fprintf(stderr, "DEBUG m_engine=%p\n", (void*)m_engine);
        QVERIFY(m_engine);
        QVERIFY(waitFor([&] { return m_engine->channelsLoaded() && m_engine->live(); }));
        QTest::qWait(500);
        fprintf(stderr, "DEBUG model about to check\n");
        m_list = findItem(w->contentItem(), [](QQuickItem *i) { return i->objectName() == u"channelListView"_s; });
        QVERIFY(m_list);
        fprintf(stderr, "DEBUG about to check model rows\n");
        const QList<ChannelRow> &rows = m_engine->channelModel()->rows();
        fprintf(stderr, "DEBUG row count: %d\n", rows.count());
        for (int i = 0; i < qMin(rows.count(), 5); i++) {
            fprintf(stderr, "DEBUG row %d: header=%s section=%s collapsed=%d\n", i, rows.at(i).header ? "true" : "false", qPrintable(rows.at(i).section), rows.at(i).collapsed);
        }
        QVERIFY(m_list);
        fprintf(stderr, "DEBUG before model check\n");
QVERIFY(waitFor([&] {
    QCoreApplication::processEvents();
    for (const ChannelRow &r : m_engine->channelModel()->rows())
        if (r.header && r.section == u"Direct Messages"_s)
            return r.collapsed;
    return false;
}));
        QVERIFY(h);
        QCOMPARE(h->property("open").toBool(), false);
    }
    void searching_finds_a_row_in_a_closed_section_and_clearing_brings_all_back()
    {
        layout();
        openAllSections();
        QVERIFY(m_list->property("count").toInt() == 9);

        QTest::mouseClick(header(u"Channels"_s), Qt::LeftButton);
        QVERIFY(waitFor([&] {
            QQuickItem *hh = header(u"Channels"_s);
            return hh && !hh->property("open").toBool();
        }));
        QVERIFY(person(u"ch-build"_s) == nullptr);

        QQuickItem *search = findItem(m_win->contentItem(), [](QQuickItem *i) { return i->objectName() == u"sideSearch"_s; });
        QVERIFY(search);
        search->setProperty("text", u"build"_s);
        QVERIFY(waitFor([&] { return person(u"ch-build"_s) != nullptr; }));

        search->setProperty("text", u""_s);
        QVERIFY(waitFor([&] { return m_engine->filter() == u""_s; }));
        layout();
        QTest::mouseClick(header(u"Channels"_s), Qt::LeftButton);
        QVERIFY(waitFor([&] { return m_list->property("count").toInt() == 9; }));
        QVERIFY(person(u"ch-build"_s) != nullptr);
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
