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
    QQuickItem *named(const QString &name)
    {
        return findItem(m_win->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); });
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
    void row_menu()
    {
        open();
        QObject *menu = m_win->findChild<QObject *>(u"channelMenu"_s);
        QVERIFY(menu);
        QQuickItem *row = nullptr;
        QVERIFY(waitFor([&] { return (row = named(u"channel_ch-alpha"_s)) != nullptr; }));
        QMetaObject::invokeMethod(row, "pressAndHold");
        QVERIFY(waitFor([&] { return menu->property("opened").toBool(); }));
        QVERIFY(menu->property("sheet").toBool());
        QTest::qWait(300);
        TOUCH_SHEET_PAGE(m_win, "messages", u"row-menu"_s);
    }
    void agent_info()
    {
        open();
        QObject *info = m_win->findChild<QObject *>(u"agentInfo"_s);
        QVERIFY(info);
        QMetaObject::invokeMethod(info, "show", Q_ARG(QVariant, u"alpha"_s));
        QVERIFY(waitFor([&] { return info->property("opened").toBool(); }));
        TOUCH_SHEET_PAGE(m_win, "messages", u"agent-info"_s);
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
            button = findItem(m_win->contentItem(), [](QQuickItem *i) { return i->objectName() == u"sideAction"_s && i->isVisible(); });
            return button != nullptr;
        }));
        QMetaObject::invokeMethod(button, "clicked");
        QVERIFY(waitFor([this] {
            return findItem(m_win->contentItem(), [](QQuickItem *i) { return i->objectName() == u"switcherField"_s && i->isVisible(); }) != nullptr;
        }));
        TOUCH_SHEET_PAGE(m_win, "messages", u"switcher"_s);
    }
    void composer_typed()
    {
        open();
        m_engine->openChannel(u"ch-beta"_s);
        read();
        QQuickItem *area = named(u"composerInput"_s);
        QVERIFY(area);
        area->setProperty("text", u"hello"_s);
        QTRY_VERIFY(named(u"sendButton"_s)->isEnabled());
        TOUCH_PAGE(m_win, "messages", u"composer-typed"_s);
    }
    void mention_list()
    {
        open();
        m_engine->openChannel(u"ch-beta"_s);
        read();
        QQuickItem *area = named(u"composerInput"_s);
        QVERIFY(area);
        area->setProperty("text", u"@"_s);
        area->setProperty("cursorPosition", 1);
        QTRY_VERIFY(named(u"mentionPopup"_s));
        TOUCH_SHEET_PAGE(m_win, "messages", u"mention-list"_s);
    }
    void jump_to_latest()
    {
        open();
        m_engine->openChannel(u"ch-build"_s);
        read();
        QQuickItem *view = findItem(m_win->contentItem(), [](QQuickItem *i) {
            return i->isVisible() && i->inherits("QQuickListView") && i->height() > 600;
        });
        QVERIFY(view);
        // The view goes to the newest message a moment after the load, however long the rows took to build.
        // Scrolling up before that is undone by it, and the button goes away again.
        QTRY_VERIFY_WITH_TIMEOUT(view->property("originY").toReal() + view->property("contentHeight").toReal()
                                         - view->property("contentY").toReal() - view->height() < 2, 30000);
        view->setProperty("contentY", view->property("contentY").toReal() - 900);
        QTRY_VERIFY(named(u"jumpToLatest"_s));
        QTest::qWait(400);
        TOUCH_PAGE(m_win, "messages", u"jump-to-latest"_s);
        // the label stands in the middle of the pill
        QQuickItem *pill = named(u"jumpToLatest"_s);
        QVERIFY2(pill, "the button went away during the walk");
        auto *label = pill->property("contentItem").value<QQuickItem *>();
        const qreal pw = label->property("paintedWidth").toReal(), ph = label->property("paintedHeight").toReal();
        const int h = label->property("horizontalAlignment").toInt(), v = label->property("verticalAlignment").toInt();
        const qreal x = h == Qt::AlignHCenter ? (label->width() - pw) / 2 : h == Qt::AlignRight ? label->width() - pw : 0;
        const qreal y = v == Qt::AlignVCenter ? (label->height() - ph) / 2 : v == Qt::AlignBottom ? label->height() - ph : 0;
        const QRectF text = label->mapRectToItem(pill, QRectF(x, y, pw, ph));
        const QString where = u"text %1,%2 %3x%4 in a pill %5x%6"_s.arg(text.x()).arg(text.y()).arg(text.width()).arg(text.height())
                                  .arg(pill->width()).arg(pill->height());
        QVERIFY2(qAbs(text.center().x() - pill->width() / 2) <= 1.5 && qAbs(text.center().y() - pill->height() / 2) <= 1.5,
                 qPrintable(u"the label is off centre: "_s + where));
        QVERIFY2(text.left() >= 8 && pill->width() - text.right() >= 8, qPrintable(u"the label is at the edge: "_s + where));
    }
    // the last result lies wholly inside the box, with one, with six (all of the seed) and with more than fit
    void switcher_results_data()
    {
        QTest::addColumn<int>("extra");
        QTest::addColumn<QString>("query");
        QTest::addColumn<int>("results");
        QTest::newRow("one") << 0 << u"build"_s << 1;
        QTest::newRow("six") << 0 << QString() << 6;
        QTest::newRow("many") << 20 << QString() << 26;
    }
    void switcher_results()
    {
        QFETCH(int, extra);
        QFETCH(QString, query);
        QFETCH(int, results);
        open(extra ? QJsonObject{{u"seed"_s, true}, {u"extra_channels"_s, extra}} : QJsonObject{{u"seed"_s, true}});
        QQuickItem *button = nullptr;
        QTRY_VERIFY((button = named(u"sideAction"_s)));
        QMetaObject::invokeMethod(button, "clicked");
        QQuickItem *field = nullptr;
        QTRY_VERIFY((field = named(u"switcherField"_s)));
        field->setProperty("text", query);
        QTest::qWait(300);
        QQuickItem *column = field->parentItem(), *box = column->parentItem();
        QQuickItem *list = findItem(column, [](QQuickItem *i) { return i->inherits("QQuickListView"); });
        QVERIFY(list);
        QCOMPARE(list->property("count").toInt(), results);
        if (extra)
            QMetaObject::invokeMethod(list, "positionViewAtEnd");
        QTest::qWait(300);
        QQuickItem *last = nullptr;
        QMetaObject::invokeMethod(list, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, last), Q_ARG(int, results - 1));
        QVERIFY(last);
        const QRectF b = touch::sceneRect(box), l = touch::sceneRect(last), v = touch::sceneRect(list);
        QVERIFY2(QRectF(0, 0, m_win->width(), m_win->height()).contains(b), "the box leaves the window");
        const auto said = u"last row %1..%2, list %3..%4, box %5..%6"_s.arg(l.top()).arg(l.bottom()).arg(v.top()).arg(v.bottom()).arg(b.top()).arg(b.bottom());
        QVERIFY2(b.contains(l) && v.adjusted(-0.5, -0.5, 0.5, 0.5).contains(l), qPrintable(said));
        TOUCH_SHEET_PAGE(m_win, "messages", u"switcher-"_s + QString::fromLatin1(QTest::currentDataTag()));
    }
    // New message offers an agent nobody has written to, and choosing it starts the conversation
    void new_message_starts_a_chat_with_an_agent()
    {
        open({{u"seed"_s, true}, {u"lonely_agent"_s, u"gamma"_s}});
        QTRY_VERIFY(!m_engine->searchPeople(u"gamma"_s).isEmpty());
        QMetaObject::invokeMethod(named(u"sideAction"_s), "clicked");
        QQuickItem *field = nullptr;
        QTRY_VERIFY((field = named(u"switcherField"_s)));
        field->setProperty("text", u"gamma"_s);
        TOUCH_SHEET_PAGE(m_win, "messages", u"new-message-agent"_s);
        QMetaObject::invokeMethod(named(u"switcher"_s), "pick");
        QTRY_COMPARE(m_engine->selectedName(), u"Gamma"_s);
        QTRY_VERIFY(named(u"composerInput"_s));
    }
    void an_agent_that_cannot_chat_is_said_on_screen()
    {
        open();
        m_engine->openAgent(u"nobody"_s);
        QQuickItem *said = nullptr;
        QTRY_VERIFY((said = named(u"openError"_s)));
        QCOMPARE(said->property("text").toString(), u"nobody cannot chat in taOS yet."_s);
        TOUCH_PAGE(m_win, "messages", u"agent-cannot-chat"_s);
    }
    // @taOS-dev 18289 (3): failed upload chip Try again + Remove buttons meet Look.minHit on phone
    void failed_upload_chip_buttons_meet_min_hit()
    {
        open();
        m_engine->openChannel(u"ch-alpha"_s);
        QTRY_COMPARE(m_engine->selectedId(), u"ch-alpha"_s);
        QTemporaryDir dir;
        QVERIFY(dir.isValid());
        const QString p = dir.filePath(u"fail.txt"_s);
        {
            QFile f(p);
            QVERIFY(f.open(QIODevice::WriteOnly));
            f.write("hello");
        }
        m_fake->config({{u"fail"_s, QJsonObject{{u"path"_s, u"/api/chat/upload"_s}, {u"status"_s, 500}, {u"times"_s, 1}}}});
        m_engine->attachFiles({p});
        QTRY_VERIFY(m_engine->hasFailedAttachments());
        QQuickItem *retryBtn = nullptr;
        QQuickItem *rmBtn = nullptr;
        QTRY_VERIFY((retryBtn = named(u"retryAttachment"_s)) != nullptr && retryBtn->isVisible());
        QTRY_VERIFY((rmBtn = named(u"removeAttachment"_s)) != nullptr && rmBtn->isVisible());
        QVERIFY2(retryBtn->height() >= 44 && retryBtn->width() >= 44,
                 qPrintable(QStringLiteral("retryAttachment %1x%2 < 44").arg(retryBtn->width()).arg(retryBtn->height())));
        QVERIFY2(rmBtn->height() >= 44 && rmBtn->width() >= 44,
                 qPrintable(QStringLiteral("removeAttachment %1x%2 < 44").arg(rmBtn->width()).arg(rmBtn->height())));
        TOUCH_PAGE(m_win, "messages", u"failed-upload-chip"_s);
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
