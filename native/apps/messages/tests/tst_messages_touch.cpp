// SPDX-License-Identifier: AGPL-3.0-or-later
// Messages: every pressable must have a 44 px touch reach in a phone window (tests/touchwalk.h).
#include "apphost.h"
#include "chatengine.h"
#include "touchwalk.h"

using namespace Qt::StringLiterals;
using namespace Taos::Messages;

class TstMessagesTouch : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    QQuickWindow *m_win = nullptr;
    ChatEngine *m_engine = nullptr;

    void open(const QJsonObject &chat = {{u"seed"_s, true}})
    {
        m_fake->post("/__fake/chat", chat);
        m_win = m_host->load(u"qrc:/my.taos.messages/Main.qml"_s);
        QVERIFY(m_win);
        touch::toPhone(m_win);
        m_engine = m_win->findChild<ChatEngine *>(u"engine"_s);
        QVERIFY(m_engine);
        QVERIFY(waitFor([this] { return m_engine->channelsLoaded(); }));
    }
    void read()
    {
        QVERIFY(waitFor([this] { return !m_engine->messagesLoading() && m_engine->messageModel()->count() > 0; }));
        QTest::qWait(500);
    }

private Q_SLOTS:
    void initTestCase()
    {
        m_fake = new FakeHost;
        QVERIFY2(m_fake->ok(), "fake chat controller did not start");
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.messages"_s);
        QVERIFY(m_host->waitSignedIn());
        open();
        const QString error = touch::controls(qmlEngine(m_win));
        QVERIFY2(error.isEmpty(), qPrintable(error));
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }
    void cleanup() { m_host->unload(); }

    void channel_list()
    {
        open();
        QTest::qWait(500);
        TOUCH_PAGE(m_win, "messages", u"channel-list"_s);
    }
    void conversation_data()
    {
        QTest::addColumn<QString>("channel");
        QTest::newRow("general") << u"ch-general"_s;
        QTest::newRow("build") << u"ch-build"_s;
    }
    void conversation()
    {
        QFETCH(QString, channel);
        open();
        m_engine->openChannel(channel);
        read();
        TOUCH_PAGE(m_win, "messages", u"conversation-"_s + QString::fromLatin1(QTest::currentDataTag()));
    }
    void agent_blocks()
    {
        open();
        m_engine->openAgent(u"alpha"_s);
        read();
        TOUCH_PAGE(m_win, "messages", u"agent-blocks"_s);
    }
    void switcher()
    {
        open();
        QQuickItem *button = nullptr;
        QVERIFY(waitFor([&] {
            button = findItem(m_win->contentItem(), [](QQuickItem *i) { return i->objectName() == u"switcherButton"_s && i->isVisible(); });
            return button != nullptr;
        }));
        QMetaObject::invokeMethod(button, "clicked");
        QVERIFY(waitFor([this] {
            return findItem(m_win->contentItem(), [](QQuickItem *i) { return i->objectName() == u"switcherField"_s && i->isVisible(); }) != nullptr;
        }));
        TOUCH_SHEET_PAGE(m_win, "messages", u"switcher"_s);
    }
    void empty()
    {
        open({{u"empty"_s, true}});
        QTest::qWait(500);
        TOUCH_PAGE(m_win, "messages", u"empty"_s);
    }
    // last: it ends the session
    void signed_out()
    {
        open();
        m_host->session().signOut();
        QVERIFY(waitFor([this] { return m_host->session().state() == Taos::Session::SignedOut; }));
        QTest::qWait(300);
        TOUCH_PAGE(m_win, "messages", u"sign-in"_s);
    }
};

TOUCH_MAIN(TstMessagesTouch)
#include "tst_messages_touch.moc"
