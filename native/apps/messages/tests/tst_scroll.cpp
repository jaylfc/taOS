// SPDX-License-Identifier: AGPL-3.0-or-later
// Messages: where the reader is after the open conversation is reloaded (what a
// reconnect does). Kept apart from the large tst_messages.cpp.
#include "apphost.h"
#include "chatengine.h"

using namespace Qt::StringLiterals;
using namespace Taos::Messages;

class TstScroll : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    ChatEngine *m_engine = nullptr;
    QQuickItem *m_view = nullptr;

    qreal num(const char *p) const { return m_view->property(p).toReal(); }
    bool atEnd() const { return num("originY") + num("contentHeight") - num("contentY") - num("height") < 2; }
    /// The id and on-screen offset of the first row that starts inside the view.
    QPair<QString, qreal> topRow() const
    {
        for (qreal y = 0; y < num("height"); y += 4) {
            int i = -1;
            QMetaObject::invokeMethod(m_view, "indexAt", Q_RETURN_ARG(int, i), Q_ARG(qreal, 20.0),
                                      Q_ARG(qreal, num("contentY") + y));
            QQuickItem *row = nullptr;
            QMetaObject::invokeMethod(m_view, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, row), Q_ARG(int, i));
            if (row && row->y() >= num("contentY"))
                return {m_engine->messageModel()->msgs().at(i).id, row->y() - num("contentY")};
        }
        return {};
    }
    /// Missed messages arrive, the conversation reloads, the view comes to rest.
    void reloadWithMissed(int missed)
    {
        const int n = m_engine->messageModel()->count();
        m_fake->post("/__fake/chat", {{u"missed"_s, missed}, {u"channel_id"_s, u"ch-build"_s}});
        m_engine->reloadMessages();
        QVERIFY(waitFor([&] { return !m_engine->messagesLoading() && m_engine->messageModel()->count() == n + missed; }));
        QTest::qWait(300); // the deferred scroll
    }

private Q_SLOTS:
    void initTestCase()
    {
        m_fake = new FakeHost;
        QVERIFY2(m_fake->ok(), "fake chat controller did not start");
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.messages"_s);
        QVERIFY(m_host->waitSignedIn());
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.messages/Main.qml"_s);
        QVERIFY(w);
        m_engine = w->findChild<ChatEngine *>(u"engine"_s);
        QVERIFY(m_engine);
        QVERIFY(waitFor([&] { return m_engine->channelsLoaded() && m_engine->live(); }));
        m_view = findItem(w->contentItem(), [](QQuickItem *i) { return i->objectName() == u"transcript"_s; });
        QVERIFY(m_view);
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }
    void init()
    {
        m_engine->openChannel(u"ch-alpha"_s);
        m_fake->post("/__fake/chat", {{u"seed"_s, true}});
        m_engine->openChannel(u"ch-build"_s);
        QVERIFY(waitFor([&] { return !m_engine->messagesLoading() && m_engine->messageModel()->count() == 50; }));
        QVERIFY(waitFor([&] { return atEnd(); }));
        m_view->setProperty("heightBefore", num("contentHeight")); // as scrolling to the top does
        m_engine->loadOlder();
        QVERIFY(waitFor([&] { return !m_engine->loadingOlder() && m_engine->messageModel()->count() == 100; }));
        QTest::qWait(300);
    }
    void a_reader_in_the_middle_stays_on_the_same_message()
    {
        QMetaObject::invokeMethod(m_view, "positionViewAtIndex", Q_ARG(int, 20), Q_ARG(int, 0));
        QMetaObject::invokeMethod(m_view, "forceLayout");
        m_view->setProperty("contentY", num("contentY") + 7); // part way into a row
        QTest::qWait(300);
        const auto before = topRow();
        QVERIFY(!before.first.isEmpty());
        reloadWithMissed(10);
        QVERIFY(waitFor([&] { return topRow().first == before.first; }));
        QTest::qWait(300); // and stays there
        const auto after = topRow();
        QCOMPARE(after.first, before.first);
        QVERIFY2(qAbs(after.second - before.second) <= 2, "the row moved on screen");
    }
    void a_reader_at_the_bottom_stays_at_the_bottom()
    {
        QMetaObject::invokeMethod(m_view, "positionViewAtEnd");
        QVERIFY(waitFor([&] { return atEnd(); }));
        reloadWithMissed(10);
        QVERIFY(waitFor([&] { return atEnd(); }));
        QTest::qWait(300); // and stays there
        QVERIFY(atEnd());
    }
};

QTEST_MAIN(TstScroll)
#include "tst_scroll.moc"
