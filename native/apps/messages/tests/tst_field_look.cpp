// SPDX-License-Identifier: AGPL-3.0-or-later
// Messages: the header and the text field of the conversation pane, at desktop and at
// phone width. The harness and helpers are the ones tst_scroll.cpp and tst_messages_touch.cpp use.
#include "apphost.h"
#include "chatengine.h"
#include "touchwalk.h"

#include <QQmlProperty>

using namespace Taos::Messages;

class TstFieldLook : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    QQuickWindow *m_win = nullptr;
    ChatEngine *m_engine = nullptr;
    QQuickItem *m_input = nullptr;
    QQuickItem *m_send = nullptr;
    QQuickItem *m_typing = nullptr;
    QQuickItem *m_field = nullptr;
    QQuickItem *m_chip = nullptr;

    static QString qs(const char *s) { return QString::fromUtf8(s); }

    QQuickItem *any(const QString &name) { return findItem(m_win->contentItem(), [&](QQuickItem *i) { return i->objectName() == name; }); }
    // The header's 44 px avatar (the headerAvatar objectName set in Conversation.qml).
    QQuickItem *headerAvatar() { return named(qs("headerAvatar")); }
    QQuickItem *named(const QString &name)
    {
        return findItem(m_win->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); });
    }
    // The rectangle the field sits in (the composer's field box).
    QQuickItem *fieldBox()
    {
        // walk up from the input to the nearest radius-22 rectangle
        for (QQuickItem *p = m_input->parentItem(); p; p = p->parentItem()) {
            if (p->inherits("QQuickRectangle") && qRound(qmlRadius(p)) == 22 && p->width() > m_input->width() - 200)
                return p;
        }
        return nullptr;
    }
    qreal n(const char *prop) const { return m_input->property(QByteArray(prop)).toReal(); }
    qreal qmlFontSize(QQuickItem *i) { return QQmlProperty(i, QStringLiteral("font.pixelSize")).read().toReal(); }
    int qmlFontWeight(QQuickItem *i) { return QQmlProperty(i, QStringLiteral("font.weight")).read().toInt(); }
    qreal qmlRadius(QQuickItem *i) { return QQmlProperty(i, QStringLiteral("radius")).read().toReal(); }
    QString qmlText(QQuickItem *i) { return QQmlProperty(i, QStringLiteral("text")).read().toString(); }
    QString qmlAccessible(QQuickItem *i) { return QQmlProperty(i, QStringLiteral("accessibleName")).read().toString(); }
    void setText(const QString &t) { m_input->setProperty(QByteArrayLiteral("text"), t); QTest::qWait(80); }

    void openAt(bool phone)
    {
        if (phone)
            qputenv("TAOS_PHONE_CHROME", "1");
        else
            qunsetenv("TAOS_PHONE_CHROME");
        m_fake->post("/__fake/chat", QJsonObject{{qs("seed"), true}});
        m_win = m_host->load(QStringLiteral("qrc:/my.taos.messages/Main.qml"));
        QVERIFY(m_win);
        if (phone)
            touch::toPhone(m_win);
        else
            touch::settle(m_win);
        m_engine = m_win->findChild<ChatEngine *>(qs("engine"));
        QVERIFY(m_engine);
        QVERIFY(waitFor([this] { return m_engine->channelsLoaded(); }));
        m_engine->openChannel(qs("ch-general"));
        QVERIFY(waitFor([this] { return !m_engine->messagesLoading() && m_engine->messageModel()->count() > 0; }));
        // let the pane lay its column out: the header, transcript, footer and composer have real heights
        QVERIFY(waitFor([this] {
            QQuickItem *t = findItem(m_win->contentItem(), [](QQuickItem *i) { return i->objectName() == QStringLiteral("transcript"); });
            return t && t->height() > 100;
        }, 10000));
        QTest::qWait(200);
        m_input = named(qs("composerInput"));
        m_send = named(qs("sendButton"));
        m_typing = any(qs("typingLine"));
        m_chip = named(qs("pausedChip"));
        m_field = fieldBox();
        QVERIFY(m_input && m_send && m_field);
    }
    void open(const QJsonObject &chat = QJsonObject{{qs("seed"), true}})
    {
        Q_UNUSED(chat)
        openAt(false);
    }
    void reload()
    {
        m_host->unload();
        m_fake->post("/__fake/chat", QJsonObject{{qs("seed"), true}});
        m_win = m_host->load(QStringLiteral("qrc:/my.taos.messages/Main.qml"));
        m_engine = m_win->findChild<ChatEngine *>(qs("engine"));
        QVERIFY(m_engine);
        QVERIFY(waitFor([this] { return m_engine->channelsLoaded(); }));
        m_engine->openChannel(qs("ch-general"));
        QVERIFY(waitFor([this] { return !m_engine->messagesLoading() && m_engine->messageModel()->count() > 0; }));
        QVERIFY(waitFor([this] {
            QQuickItem *t = findItem(m_win->contentItem(), [](QQuickItem *i) { return i->objectName() == QStringLiteral("transcript"); });
            return t && t->height() > 100;
        }, 10000));
        QTest::qWait(200);
        m_input = named(qs("composerInput"));
        m_send = named(qs("sendButton"));
        m_typing = any(qs("typingLine"));
        m_chip = named(qs("pausedChip"));
        m_field = fieldBox();
        QVERIFY(m_input && m_send && m_field);
    }
    bool Look_phoneRoom() const
    {
        return m_win && m_win->width() < 720 && qEnvironmentVariable("TAOS_PHONE_CHROME") == QStringLiteral("1");
    }
    void phone()
    {
        qputenv("TAOS_PHONE_CHROME", "1"); // the form factor the phone apps run with
        touch::toPhone(m_win);
    }
    void desktop()
    {
        qunsetenv("TAOS_PHONE_CHROME");
        Taos::applyPhoneChrome(m_win); // not a phone: put the desktop chrome back before resizing
        m_win->resize(touch::Desktop);
        touch::settle(m_win);
    }
    void type(const QString &text) { setText(text); }

private Q_SLOTS:
    void initTestCase()
    {
        m_fake = new FakeHost;
        QVERIFY2(m_fake->ok(), "fake chat controller did not start");
        m_host = new AppHost(m_fake->url(), qs("alex"), qs("hunter2-secret-pw"), qs("my.taos.messages"));
        QVERIFY(m_host->waitSignedIn());
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }
    void cleanup() { m_host->unload(); }

    void the_field_is_44_high_and_grows_to_six_lines_then_scrolls()
    {
        openAt(false);
        QCOMPARE(qRound(m_field->height()), 44); // the Look.control field is 44 with one line
        QVERIFY2(n("height") <= m_field->height() + 0.5, "the text does not fit the 44 px field");
        QVERIFY2(n("width") < m_field->width(), "the text is wider than the field");
        QCOMPARE(qRound(qmlRadius(m_field)), 22);
        QCOMPARE(qRound(n("border.width")), 0);
        QCOMPARE(qRound(qmlFontSize(m_input)), 15); // Look.bodyLarge
        // the text stands 18 px in from both sides of the field, measured on the page
        const qreal left = m_input->mapToItem(m_field, QPointF(n("leftPadding"), 0)).x();
        const qreal right = m_field->width() - m_input->mapToItem(m_field, QPointF(m_input->width() - n("rightPadding"), 0)).x();
        QCOMPARE(qRound(left), 18);
        QCOMPARE(qRound(right), 18);
        // one line of text: 44 tall
        type(QStringLiteral("one"));
        QCOMPARE(qRound(m_field->height()), 44);
        // a long line that wraps: the field grows by the text
        type(QStringLiteral("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen"));
        QVERIFY2(m_field->height() > 44, "a wrapped line did not grow the field");
        // six lines is the most: it stops there and scrolls inside the field
        type(QStringLiteral("x\n").repeated(5)); // six lines
        const qreal six = m_field->height();
        QVERIFY2(six > 44, "six lines did not grow the field");
        // twenty lines: the field stays at the six-line height and scrolls inside it
        type(QStringLiteral("x\n").repeated(19));
        QCOMPARE(qRound(m_field->height()), qRound(six));
        QVERIFY2(m_input->height() > m_field->height() + 1,
                 "twenty lines did not scroll inside the six-line field");
        // the same at phone width
        openAt(true);
        QCOMPARE(qRound(m_field->height()), 44);
        type(QStringLiteral("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty"));
        QVERIFY2(m_field->height() > 44, "a wrapped line did not grow the field on a phone");
        type(QStringLiteral("x\n").repeated(19));
        QCOMPARE(qRound(m_field->height()), qRound(six));
        QVERIFY2(m_input->height() > m_field->height() + 1, "twenty lines did not scroll on a phone");
    }

    void one_line_stands_in_the_middle_of_the_field()
    {
        for (const bool phone : {false, true}) {
            openAt(phone);
            for (const QString &text : {QString(), QStringLiteral("one")}) {
                setText(text);
                QRectF line;
                QVERIFY(QMetaObject::invokeMethod(m_input, "positionToRectangle", Q_RETURN_ARG(QRectF, line), Q_ARG(int, 0)));
                const qreal off = m_input->mapToItem(m_field, line.center()).y() - m_field->height() / 2;
                QVERIFY2(qAbs(off) <= 1, qPrintable(QStringLiteral("the line is %1 px from the middle").arg(off)));
            }
        }
    }

    void the_send_button_stays_at_the_foot()
    {
        openAt(false);
        QCOMPARE(qRound(m_field->height()), 44);
        type(QStringLiteral("one"));
        QCOMPARE(qRound(m_field->height()), 44);
        type(QStringLiteral("x\n").repeated(7));
        const qreal composerBottom = m_field->y() + m_field->height();
        QVERIFY2(qAbs((m_send->y() + m_send->height()) - composerBottom) < 30,
                 "the send button is not at the foot of the composer");
        QVERIFY2(m_send->x() > m_field->x() + m_field->width() - m_send->width() - 8,
                 "the send button is not outside the field at its right");
        QVERIFY2(m_send->width() == 44 && m_send->height() == 44, "the send button is not 44 px");
        QVERIFY2(m_send->property(QByteArrayLiteral("primary")).toBool(), "the send button is not primary");
        QCOMPARE(qmlAccessible(m_send), QStringLiteral("Send message"));
        // off while there is nothing to send
        setText(QStringLiteral(""));
        QVERIFY2(!m_send->property(QByteArrayLiteral("enabled")).toBool(), "send is enabled with nothing in the field");
        setText(QStringLiteral("  \t  "));
        QVERIFY2(!m_send->property(QByteArrayLiteral("enabled")).toBool(), "send is enabled with only whitespace");
        setText(QStringLiteral("hi"));
        QVERIFY2(m_send->property(QByteArrayLiteral("enabled")).toBool(), "send is off with something to send");
        // still at the foot after the field grew
        type(QStringLiteral("x\n").repeated(7));
        QVERIFY2(qAbs((m_send->y() + m_send->height()) - (m_field->y() + m_field->height())) < 30,
                 "the send button left the foot when the field grew");
        // the same at phone width
        openAt(true);
        QCOMPARE(qRound(m_field->height()), 44);
        type(QStringLiteral("x\n").repeated(7));
        QVERIFY2(qAbs((m_send->y() + m_send->height()) - (m_field->y() + m_field->height())) < 30,
                 "the send button left the foot on a phone when the field grew");
        QVERIFY2(m_send->width() == 44 && m_send->height() == 44, "the send button is not 44 px on a phone");
    }

    void enter_sends_and_the_field_keeps_the_focus()
    {
        openAt(false);
        m_input->forceActiveFocus();
        QVERIFY(m_input->hasActiveFocus());
        setText(QStringLiteral("hello world"));
        QVERIFY(m_send->property(QByteArrayLiteral("enabled")).toBool());
        QTest::keyClick(m_win, Qt::Key_Return);
        QVERIFY(waitFor([this] { return m_engine->messageModel()->count() > 6; }, 10000));
        const int afterSend = m_engine->messageModel()->count();
        QVERIFY2(afterSend > 6, "the first message did not arrive");
        QCOMPARE(m_input->property(QByteArrayLiteral("text")).toString(), QStringLiteral(""));
        QVERIFY2(m_input->hasActiveFocus(), "Enter sent but the field lost the focus");
        QVERIFY2(!m_send->property(QByteArrayLiteral("enabled")).toBool(), "send was still enabled after sending an empty field");
        // Shift+Enter inserts a newline instead of sending
        m_input->forceActiveFocus();
        setText(QStringLiteral("one"));
        m_input->setProperty(QByteArrayLiteral("cursorPosition"), 3);
        QTest::qWait(60);
        QTest::keyClick(m_win, Qt::Key_Return, Qt::ShiftModifier);
        QVERIFY2(m_input->property(QByteArrayLiteral("text")).toString() == QStringLiteral("one\n"), "Shift+Enter did not insert a newline");
        QCOMPARE(m_engine->messageModel()->count(), afterSend);
        // the same at phone width: Enter sends and the field keeps the focus
        openAt(true);
        const int phoneBaseline = m_engine->messageModel()->count();
        m_input->forceActiveFocus();
        QVERIFY(m_input->hasActiveFocus());
        setText(QStringLiteral("phone hello"));
        QVERIFY(m_send->property(QByteArrayLiteral("enabled")).toBool());
        QVERIFY2(m_send->property(QByteArrayLiteral("enabled")).toBool(), "send is off on a phone with text");
        m_input->forceActiveFocus();
        QTest::qWaitForWindowActive(m_win);
        QTest::qWait(150);
        QTest::keyClick(m_win, Qt::Key_Return);
        QVERIFY(waitFor([this, phoneBaseline] { return m_engine->messageModel()->count() > phoneBaseline; }, 10000));
        QCOMPARE(m_input->property(QByteArrayLiteral("text")).toString(), QStringLiteral(""));
        QVERIFY2(m_input->hasActiveFocus(), "Send on a phone emptied the field but the field lost the focus");
    }

    void a_phone_does_not_take_the_focus_on_opening()
    {
        // a phone window from the start: opening a conversation must not bring up the keyboard
        qputenv("TAOS_PHONE_CHROME", "1");
        m_fake->post("/__fake/chat", QJsonObject{{qs("seed"), true}});
        m_win = m_host->load(QStringLiteral("qrc:/my.taos.messages/Main.qml"));
        QVERIFY(m_win);
        touch::toPhone(m_win);
        m_engine = m_win->findChild<ChatEngine *>(qs("engine"));
        QVERIFY(m_engine);
        QVERIFY(waitFor([this] { return m_engine->channelsLoaded(); }));
        m_engine->openChannel(qs("ch-general"));
        QVERIFY(waitFor([this] { return !m_engine->messagesLoading() && m_engine->messageModel()->count() > 0; }));
        QTest::qWait(200);
        m_input = named(qs("composerInput"));
        m_send = named(qs("sendButton"));
        m_field = fieldBox();
        QVERIFY2(m_input && m_send && m_field, "the phone page did not load");
        QVERIFY2(!m_input->hasActiveFocus(), "a phone took the focus when the conversation opened");
        QVERIFY2(!m_send->hasActiveFocus(), "a phone put the focus on the send button on open");
    }

    void a_desktop_does()
    {
        openAt(false);
        // drop the focus first: only opening a conversation may bring it back
        m_input->setFocus(false);
        QVERIFY(!m_input->hasActiveFocus());
        m_engine->openChannel(qs("ch-build"));
        QVERIFY(waitFor([this] { return !m_engine->messagesLoading() && m_engine->messageModel()->count() > 0; }));
        m_input = named(qs("composerInput"));
        QVERIFY2(m_input && m_input->hasActiveFocus(), "a desktop did not take the focus on open");
    }

    void ctrl_l_sets_it_on_both()
    {
        for (const bool phone : {true, false}) {
            openAt(phone);
            m_input->setFocus(false);
            QVERIFY(!m_input->hasActiveFocus());
            QTest::keyClick(m_win, Qt::Key_L, Qt::ControlModifier);
            QVERIFY2(m_input->hasActiveFocus(), phone ? "Ctrl+L did not focus on a phone" : "Ctrl+L did not focus on a desktop");
        }
    }

    void the_focus_ring_shows_only_with_focus()
    {
        openAt(false);
        m_input->setFocus(false);
        QVERIFY(!named(qs("fieldRing")));
        m_input->forceActiveFocus();
        QQuickItem *ring = named(qs("fieldRing"));
        QVERIFY(ring);
        QCOMPARE(qRound(QQmlProperty(ring, qs("border.width")).read().toReal()), 2);
        QCOMPARE(qRound(qmlRadius(ring)), 22);
        QCOMPARE(qRound(ring->width()), qRound(m_field->width()));
        QCOMPARE(qRound(ring->height()), qRound(m_field->height()));
    }

    void the_header_picture_says_who_it_is()
    {
        openAt(false);
        const auto picture = [this](const QString &channel, const QString &glyph, bool person) {
            m_engine->openChannel(channel);
            QVERIFY(waitFor([this] { return !m_engine->messagesLoading(); }));
            QQuickItem *a = headerAvatar();
            QVERIFY(a);
            QCOMPARE(a->property("glyph").toString(), glyph);
            QCOMPARE(a->property("person").toBool(), person);
            QVERIFY(a->property("filled").toBool());
        };
        picture(qs("ch-general"), qs("users"), false);   // a topic
        picture(qs("ch-build"), qs("users"), false);     // a group
        picture(qs("ch-alpha"), qs("bot"), false);       // an agent's
        picture(qs("ch-jo"), QString(), true);           // a person's
    }

    void the_list_of_names_opens_over_the_field()
    {
        for (const bool phone : {false, true}) {
            openAt(phone);
            m_input->forceActiveFocus();
            setText(QStringLiteral("@a"));
            m_input->setProperty(QByteArrayLiteral("cursorPosition"), 2);
            QVERIFY(waitFor([this] { return named(qs("mentionPopup")) != nullptr; }));
            QQuickItem *list = named(qs("mentionPopup"));
            const QPointF at = list->mapToItem(m_field, QPointF(0, 0));
            QVERIFY2(qAbs(at.x()) < 1, qPrintable(QStringLiteral("the list is %1 px from the field's left edge").arg(at.x())));
            QVERIFY2(at.y() + list->height() <= 0.5, "the list is not over the field");
        }
    }

    void the_paused_chip_shows_only_when_live_updates_stopped()
    {
        // seeded with the socket down, as the card says
        m_fake->post("/__fake/chat", QJsonObject{{qs("seed"), true}, {qs("ws_down"), true}});
        m_win = m_host->load(QStringLiteral("qrc:/my.taos.messages/Main.qml"));
        QVERIFY(m_win);
        m_engine = m_win->findChild<ChatEngine *>(qs("engine"));
        QVERIFY(m_engine);
        QVERIFY(waitFor([this] { return m_engine->channelsLoaded(); }));
        m_engine->openChannel(qs("ch-general"));
        QVERIFY(waitFor([this] { return !m_engine->messagesLoading() && m_engine->messageModel()->count() > 0; }));
        QTest::qWait(200);
        m_input = named(qs("composerInput"));
        m_send = named(qs("sendButton"));
        m_typing = any(qs("typingLine"));
        m_chip = named(qs("pausedChip"));
        m_field = fieldBox();
        QVERIFY2(!m_engine->live(), "the seeded socket was not down");
        QVERIFY2(m_chip != nullptr, "the paused chip is not shown while the socket is down");
        QCOMPARE(m_chip->objectName(), qs("pausedChip"));
        // then up again
        m_fake->post("/__fake/chat", QJsonObject{{qs("ws_down"), false}});
        QVERIFY(waitFor([this] { return m_engine->live(); }, 10000));
        QVERIFY2(named(qs("pausedChip")) == nullptr, "the paused chip stayed after the socket came back");
    }

    void the_header_names_the_conversation_and_its_topic()
    {
        open();
        QQuickItem *title = named(qs("conversationTitle"));
        QVERIFY(title);
        QCOMPARE(qmlText(title), QStringLiteral("general"));
        QCOMPARE(qRound(qmlFontSize(title)), 17);
        QCOMPARE(qmlFontWeight(title), int(QFont::Bold));
        // the topic line sits under it, left aligned, 13 px
        QQuickItem *topic = nullptr;
        for (QQuickItem *c : findItems(m_win->contentItem(), [](QQuickItem *) { return true; }))
            if (qmlText(c) == QStringLiteral("Release week") && c->y() > title->y())
                topic = c;
        QVERIFY2(topic != nullptr, "the topic line is not under the title");
        QVERIFY2(topic->y() > title->y(), "the topic is not under the title");
        QCOMPARE(qRound(qmlFontSize(topic)), 13);
        QVERIFY2(qAbs(topic->x() - title->x()) < 1, "the topic is not left aligned with the title");
        // the avatar is a filled 44 px tile, keyed to the conversation
        QQuickItem *avatar = headerAvatar();
        QVERIFY2(avatar != nullptr, "the header has no 44 px avatar");
        QVERIFY2(qRound(avatar->width()) == 44 && qRound(avatar->height()) == 44, "the avatar is not 44 px");
        QQuickItem *glyph = findItem(avatar, [](QQuickItem *) { return true; });
        QVERIFY2(glyph != nullptr, "the avatar has no glyph");
        // a topic is the "users" glyph; a group too
        QCOMPARE(m_engine->selectedType(), QStringLiteral("topic"));
        // the header's padding: the avatar is the leftmost tile and the name follows it by
        // the avatar width and the row spacing (44 + 10), on a desktop.
        const qreal ax = avatar->mapToScene(QPointF(0, 0)).x();
        const qreal tx = title->mapToScene(QPointF(0, 0)).x();
        QVERIFY2(qAbs(tx - ax - 54) < 1, "the name is not 44 + 10 after the avatar");
        QVERIFY2(ax < 400, "the avatar is not at the left of the header");
        // a dm: the title is the selected name, the topic line is left out, and no paused chip
        m_engine->openChannel(qs("ch-alpha"));
        QVERIFY(waitFor([this] { return !m_engine->messagesLoading() && m_engine->messageModel()->count() > 0; }));
        QVERIFY2(qmlText(named(qs("conversationTitle"))) == m_engine->selectedName(), "the dm title is not the selected name");
        QVERIFY2(m_engine->selectedTopic() == QStringLiteral(""), "the dm has a topic but the card says none");
        QVERIFY2(named(qs("pausedChip")) == nullptr, "the paused chip was shown for a dm");
        // a group: the "users" glyph again and the topic line is back
        m_engine->openChannel(qs("ch-build"));
        QVERIFY(waitFor([this] { return !m_engine->messagesLoading() && m_engine->messageModel()->count() > 0; }));
        QCOMPARE(m_engine->selectedType(), QStringLiteral("group"));
        QCOMPARE(qmlText(named(qs("conversationTitle"))), QStringLiteral("build-room"));
        m_engine->openChannel(qs("ch-alpha"));
        QVERIFY(waitFor([this] { return !m_engine->messagesLoading() && m_engine->messageModel()->count() > 0; }));
        QVERIFY2(qmlText(named(qs("conversationTitle"))) == m_engine->selectedName(), "the dm title is not the selected name");
        QVERIFY2(m_engine->selectedTopic() == QStringLiteral(""), "the dm has a topic but the card says none");
        QVERIFY2(named(qs("pausedChip")) == nullptr, "the paused chip was shown for a dm");
    }

    void the_header_is_padding_only_with_a_44_avatar()
    {
        auto sceneX = [](QQuickItem *i) { return i->mapToScene(QPointF(0, 0)).x(); };
        auto sceneY = [](QQuickItem *i) { return i->mapToScene(QPointF(0, 0)).y(); };
        openAt(false);
        QQuickItem *title = named(qs("conversationTitle"));
        QVERIFY(title);
        // the avatar is the first thing in the header, at the left padding, and the name
        // follows it by the avatar width and the row spacing.
        QQuickItem *avatar = headerAvatar();
        QVERIFY2(avatar != nullptr, "the header has no 44 px avatar");
        QVERIFY2(qRound(avatar->width()) == 44 && qRound(avatar->height()) == 44, "the avatar is not 44 px");
        const qreal gap = sceneX(title) - sceneX(avatar);
        QVERIFY2(qAbs(gap - 54) < 1, "the name is not 44 + 10 after the avatar");
        QVERIFY2(sceneY(title) >= 22 && sceneY(title) <= 70, "the name does not start at the 24 px top padding");
        // no rule under the header: no one-pixel full-pane-width rectangle in the header band
        for (QQuickItem *c : findItems(m_win->contentItem(), [](QQuickItem *) { return true; }))
            if (c->inherits("QQuickRectangle") && c->width() > 700 && c->width() < 730 && qRound(c->height()) == 1
                && c->y() < 140)
                QFAIL("the header draws a rule under it");
        // phone: 12 on every side, and the back button is there
        openAt(true);
        title = named(qs("conversationTitle"));
        QVERIFY(title);
        avatar = headerAvatar();
        QVERIFY2(avatar != nullptr, "the phone header has no avatar");
        QVERIFY2(qAbs(sceneX(title) - sceneX(avatar) - 54) < 1, "the phone name is not after the avatar");
        QQuickItem *back = named(qs("backBtn"));
        QVERIFY2(back != nullptr, "a phone has no back button");
        QVERIFY2(qRound(back->width()) == 44 && qRound(back->height()) == 44, "the back button is not 44 px");
        QCOMPARE(qmlAccessible(back), QStringLiteral("Back to conversations"));
        QVERIFY2(qAbs(back->mapToScene(QPointF(0, 0)).x() - (sceneX(avatar) - 54)) < 1,
                 "the back button is not before the avatar on a phone");
        // a desktop has no back button
        openAt(false);
        QVERIFY2(named(qs("backBtn")) == nullptr, "a desktop drew the back button");
    }

    void the_composer_row_keeps_its_margins_and_the_field_its_radius()
    {
        openAt(false);
        // the composer row and the header avatar share the left padding (36 desktop):
        // the [+] attach button sits at the left padding, the field is right of it
        // (44 tall, radius 22), and the send button sits outside the field at its right.
        const qreal pad = headerAvatar()->mapToScene(QPointF(0, 0)).x();
        QQuickItem *attach = named(qs("attachButton"));
        QVERIFY2(attach != nullptr, "the composer row has no attach button");
        QVERIFY2(qAbs(attach->mapToScene(QPointF(0, 0)).x() - pad) < 1,
                 "the attach button is not at the header's left padding");
        QVERIFY2(m_field->mapToScene(QPointF(0, 0)).x() > attach->mapToScene(QPointF(0, 0)).x() + attach->width(),
                 "the field is not to the right of the attach button");
        QCOMPARE(qRound(m_field->height()), 44);
        QCOMPARE(qRound(qmlRadius(m_field)), 22);
        QVERIFY2(m_send->mapToScene(QPointF(0, 0)).x() + m_send->width() > m_field->mapToScene(QPointF(0, 0)).x() + m_field->width(),
                 "the send button is not outside the field at its right");
        // phone: the attach button is at the window's 12 px side (there is no side column)
        // and the field is right of it, 44 tall, radius 22.
        openAt(true);
        attach = named(qs("attachButton"));
        QVERIFY2(attach != nullptr, "the phone composer row has no attach button");
        QVERIFY2(qAbs(attach->mapToScene(QPointF(0, 0)).x() - 12) < 1,
                 "the phone attach button is not at 12");
        QVERIFY2(m_field->mapToScene(QPointF(0, 0)).x() > attach->mapToScene(QPointF(0, 0)).x() + attach->width(),
                 "the phone field is not to the right of the attach button");
        QCOMPARE(qRound(m_field->height()), 44);
        QCOMPARE(qRound(qmlRadius(m_field)), 22);
    }

    void a_narrow_desktop_window_keeps_its_way_back()
    {
        // not a phone, only a small window: the page shows one part at a time, so it needs the button too
        openAt(false);
        m_win->resize(600, 800);
        touch::settle(m_win);
        m_engine->openChannel(qs("ch-build"));
        QVERIFY(waitFor([this] { return !m_engine->messagesLoading() && m_engine->messageModel()->count() > 0; }));
        QVERIFY(waitFor([this] { return named(qs("conversationTitle")) != nullptr; }));
        QTest::qWait(200);
        QQuickItem *back = named(qs("backBtn"));
        QVERIFY2(back != nullptr, "a small desktop window has no way back to the conversations");
        const QPointF at = back->mapToScene(QPointF(back->width() / 2, back->height() / 2));
        QTest::mouseClick(m_win, Qt::LeftButton, Qt::NoModifier, at.toPoint());
        QVERIFY2(waitFor([this] { return named(qs("conversationTitle")) == nullptr; }), "the button did not lead back");
    }

    void tab_takes_the_name_from_the_list_after_at()
    {
        openAt(false);
        m_input->forceActiveFocus();
        setText(QStringLiteral("ping @a"));
        m_input->setProperty(QByteArrayLiteral("cursorPosition"), 7);
        QVERIFY(waitFor([this] { return named(qs("mentionPopup")) != nullptr; }));
        QTest::keyClick(m_win, Qt::Key_Tab);
        QVERIFY2(m_input->hasActiveFocus(), "Tab left the field while the list of names was open");
        QVERIFY2(qmlText(m_input).startsWith(QStringLiteral("ping @alpha")), qPrintable(qmlText(m_input)));
        QVERIFY2(named(qs("mentionPopup")) == nullptr, "the list of names stayed open");
    }

    void nothing_says_session_search_or_more()
    {
        open();
        const QStringList forbidden{QStringLiteral("Session"), QStringLiteral("Search in this chat"),
                                   QStringLiteral("More"), QStringLiteral("Search")};
        // The conversation only: the list beside it has a search field of its own.
        QQuickItem *page = named(qs("conversation"));
        QVERIFY2(page != nullptr, "the conversation is not on the page");
        QVERIFY(!findItems(page, [](QQuickItem *i) { return i->objectName() == QLatin1String("conversationTitle"); }).isEmpty());
        for (const QString &want : forbidden) {
            const QList<QQuickItem *> hits = findItems(page, [&](QQuickItem *i) {
                return i->isVisible() && (qmlAccessible(i) == want || qmlText(i) == want);
            });
            QVERIFY2(hits.isEmpty(), qPrintable(QStringLiteral("the page says ") + want));
        }
        QVERIFY2(named(qs("backBtn")) == nullptr, "the header drew a back button that the card does not name");
        QVERIFY2(named(qs("sendButton")) != nullptr, "the send button is missing");
    }

    void the_activity_line_uses_the_name_and_goes_away()
    {
        open();
        QVERIFY2(!m_typing->property(QByteArrayLiteral("visible")).toBool(), "the activity line was shown with no text");
        auto push = [&](const QJsonObject &f) {
            m_fake->post("/__fake/chat", QJsonObject{{qs("frame"), f}, {qs("channel_id"), qs("ch-general")}});
        };
        push(QJsonObject{{qs("type"), qs("typing")}, {qs("kind"), qs("human")}, {qs("slug"), qs("ruth")}});
        QVERIFY(waitFor([this] { return m_engine->typingText().contains(qs("ruth is typing")); }, 10000));
        QVERIFY2(m_typing->property(QByteArrayLiteral("visible")).toBool(), "the activity line did not appear");
        QCOMPARE(m_typing->property(QByteArrayLiteral("text")).toString(), QStringLiteral("ruth is typing…"));
        push(QJsonObject{{qs("type"), qs("thinking")}, {qs("slug"), qs("alpha")}, {qs("state"), qs("start")},
                        {qs("phase"), qs("tool")}});
        QVERIFY(waitFor([this] { return m_engine->typingText().contains(qs("Alpha is using a tool")); }, 10000));
        push(QJsonObject{{qs("type"), qs("thinking")}, {qs("slug"), qs("alpha")}, {qs("state"), qs("end")}});
        QVERIFY(waitFor([this] { return !m_engine->typingText().contains(qs("alpha")); }, 10000));
        // the human typing times out on its own; only when the line is empty is it gone
        QVERIFY(waitFor([this] { return m_engine->typingText().isEmpty(); }, 15000));
        QVERIFY2(!m_typing->property(QByteArrayLiteral("visible")).toBool(), "the activity line did not go away");
    }

    void the_activity_line_takes_no_room_without_text()
    {
        open();
        QVERIFY(!m_typing->property(QByteArrayLiteral("visible")).toBool());
        // without text the row takes no room: the composer is one line and nothing is added above it
        const qreal composerH = m_field->height();
        QCOMPARE(qRound(composerH), 44);
        QCOMPARE(qRound(m_typing->parentItem()->parentItem()->height()), 0); // the column of status lines
        type(QStringLiteral("hello"));
        QCOMPARE(qRound(m_field->height()), 44); // typing in the field does not summon the activity row
        // with text the row appears above the composer and the composer keeps its height
        m_fake->post("/__fake/chat",
                     QJsonObject{{qs("frame"), QJsonObject{{qs("type"), qs("typing")}, {qs("kind"), qs("human")},
                                                   {qs("slug"), qs("ruth")}}},
                                 {qs("channel_id"), qs("ch-general")}});
        QVERIFY(waitFor([this] { return m_engine->typingText().contains(qs("ruth is typing")); }, 10000));
        QTest::qWait(300);
        m_typing = any(qs("typingLine"));
        m_field = fieldBox();
        QVERIFY2(m_typing && m_field, "the activity line or the field disappeared");
        QVERIFY2(m_typing->property(QByteArrayLiteral("visible")).toBool(), "the activity line did not appear");
        QCOMPARE(qRound(m_field->height()), 44); // the composer did not grow for the status row
        QVERIFY(m_typing->parentItem()->parentItem()->height() > 0);
        // the line leads with the success dot and is not italic, at the bubble left edge
        QQuickItem *dot = nullptr;
        for (QQuickItem *c : m_typing->parentItem()->childItems())
            if (c->inherits("QQuickRectangle") && qRound(QQmlProperty(c, QStringLiteral("radius")).read().toReal()) == 4)
                dot = c;
        QVERIFY2(dot != nullptr, "the activity line has no 8 px dot");
        QVERIFY2(qRound(dot->width()) == 8 && qRound(dot->height()) == 8, "the dot is not 8 px");
        QVERIFY2(qAbs((dot->y() + 4) - (m_typing->y() + m_typing->height() / 2)) <= 1, "the dot is not level with its line");
        QVERIFY2(!QQmlProperty(m_typing, QStringLiteral("font.italic")).read().toBool(), "the activity line is italic");
        QCOMPARE(qRound(QQmlProperty(m_typing, QStringLiteral("font.pixelSize")).read().toReal()), 13);
        // the status column starts at the bubbles' left edge (36 + 32 + 10 desktop, 12 phone)
        QQuickItem *typingCol = m_typing->parentItem()->parentItem(); // the Column that holds the row
        const qreal expectedX = Look_phoneRoom() ? 12 : 36 + 32 + 10;
        QVERIFY2(qAbs(typingCol->x() - expectedX) < 2, "the activity row is not at the bubbles' left edge");
    }

    void tab_goes_from_the_field_to_send()
    {
        open();
        setText(QStringLiteral("hi")); // send is only focusable once there is something to send
        m_input->forceActiveFocus();
        QVERIFY(m_input->hasActiveFocus());
        QTest::keyClick(m_win, Qt::Key_Tab);
        QVERIFY2(m_send->hasActiveFocus(), "Tab did not move from the field to the send button");
        QTest::keyClick(m_win, Qt::Key_Backtab);
        QVERIFY2(m_input->hasActiveFocus(), "Shift+Tab did not move back to the field");
    }

    void no_qml_warnings_on_the_page()
    {
        static QStringList seen;
        seen.clear();
        const QtMessageHandler previous = qInstallMessageHandler([](QtMsgType t, const QMessageLogContext &, const QString &m) {
            if (t != QtDebugMsg && t != QtInfoMsg)
                seen << m;
        });
        qWarning("control");
        openAt(false);
        setText(QStringLiteral("one\ntwo"));
        openAt(true);
        setText(QStringLiteral("ping @a"));
        QTest::qWait(200);
        qInstallMessageHandler(previous);
        QVERIFY2(seen.removeAll(QStringLiteral("control")) == 1, "the check does not see warnings");
        QVERIFY2(seen.isEmpty(), qPrintable(seen.join(QLatin1Char('\n'))));
    }
};

QTEST_MAIN(TstFieldLook)
#include "tst_field_look.moc"