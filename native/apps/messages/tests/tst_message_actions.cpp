// SPDX-License-Identifier: AGPL-3.0-or-later
// Messages S2: reactions, reply, edit own message, delete own message (soft-delete tombstone),
// pin/unpin, mark unread from here, and long-press/hover action sheet on desktop and phone.
#include "apphost.h"
#include "chatengine.h"

#include <QClipboard>
#include <QColor>
#include <QGuiApplication>
#include <QQmlPropertyMap>

using namespace Qt::StringLiterals;
using namespace Taos::Messages;

class TstMessageActions : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    QQuickWindow *m_win = nullptr;
    ChatEngine *m_engine = nullptr;
    QQmlPropertyMap m_lightStyle;

    void open(bool phone = false)
    {
        m_fake->post("/__fake/chat", {{u"seed"_s, true}});
        m_win = m_host->load(u"qrc:/my.taos.messages/Main.qml"_s);
        QVERIFY(m_win);
        if (phone)
            m_win->resize(393, 873);
        else
            m_win->resize(1000, 680);
        m_engine = m_win->findChild<ChatEngine *>(u"engine"_s);
        QVERIFY(m_engine);
        QVERIFY(waitFor([this] { return m_engine->channelsLoaded(); }));
        m_engine->openChannel(u"ch-general"_s);
        if (phone)
            m_win->setProperty("showList", false);
        QVERIFY(waitFor([this] { return !m_engine->messagesLoading() && m_engine->messageModel()->count() >= 2; }));
        QTest::qWait(200);
    }

    int findOwnRow() const
    {
        const auto &msgs = m_engine->messageModel()->msgs();
        for (int i = 0; i < msgs.size(); ++i)
            if (msgs[i].own && !msgs[i].deleted && msgs[i].localId.isEmpty())
                return i;
        return -1;
    }

    int findOtherRow() const
    {
        const auto &msgs = m_engine->messageModel()->msgs();
        for (int i = 0; i < msgs.size(); ++i)
            if (!msgs[i].own && !msgs[i].deleted && msgs[i].localId.isEmpty())
                return i;
        return -1;
    }

private Q_SLOTS:
    void initTestCase()
    {
        m_fake = new FakeHost;
        QVERIFY2(m_fake->ok(), "fake chat controller did not start");
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.messages"_s);
        if (qEnvironmentVariable("TAOS_THEME_VARIANT") == u"light"_s) {
            const std::pair<const char *, const char *> colours[] = {
                {"ground", "#F6F7F9"}, {"surface", "#FFFFFF"}, {"raised", "#ECEEF2"}, {"text", "#1A1D23"}, {"textSecondary", "#5A6270"},
                {"textTertiary", "#6A7280"}, {"accent", "#2F6FDB"}, {"accentText", "#FFFFFF"}, {"focusRing", "#2F6FDB"},
                {"danger", "#C44A42"}, {"warning", "#B07A1A"}, {"ok", "#1E8E54"}, {"live", "#2F6FDB"}, {"hairline", "#14000000"},
                {"stroke", "#14000000"}, {"scrim", "#331A1D23"}, {"scrollbar", "#401A1D23"}, {"selection", "#292F6FDB"},
                {"series1", "#2F6FDB"}, {"series2", "#801A1D23"}, {"track", "#141A1D23"}, {"glassTint", "#85FFFFFF"},
                {"glassStroke", "#3D1A1D23"}, {"glassVeil", "#40FFFFFF"}, {"glassHighlight", "#38FFFFFF"}};
            for (const auto &[name, value] : colours)
                m_lightStyle.insert(QString::fromLatin1(name), QColor(QString::fromLatin1(value)));
            m_lightStyle.insert(u"dark"_s, false);
            m_lightStyle.insert(u"blurRadius"_s, 64.0);
            m_lightStyle.insert(u"reduceMotion"_s, true);
            m_lightStyle.insert(u"windowButtons"_s, u"left"_s);
            m_host->setStyle(&m_lightStyle);
        }
        QVERIFY(m_host->waitSignedIn());
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }
    void cleanup() { m_host->unload(); }

    void reaction_toggle_adds_and_removes()
    {
        open(false);
        const int row = findOtherRow();
        QVERIFY(row >= 0);
        const QString mid = m_engine->messageModel()->msgs()[row].id;
        const QString emoji = QString::fromUtf8("\xF0\x9F\x91\x8D"); // thumbs up

        m_engine->toggleReaction(mid, emoji);
        QVERIFY(waitFor([&] {
            const auto rx = m_engine->messageModel()->data(
                m_engine->messageModel()->index(m_engine->messageModel()->indexOfId(mid)),
                MessageModel::ReactionsRole).toList();
            for (const QVariant &v : rx) {
                const auto m = v.toMap();
                if (m.value(u"emoji"_s).toString() == emoji && m.value(u"reacted"_s).toBool())
                    return true;
            }
            return false;
        }));

        // Toggling again removes the reaction
        m_engine->toggleReaction(mid, emoji);
        QVERIFY(waitFor([&] {
            const auto rx = m_engine->messageModel()->data(
                m_engine->messageModel()->index(m_engine->messageModel()->indexOfId(mid)),
                MessageModel::ReactionsRole).toList();
            for (const QVariant &v : rx) {
                const auto m = v.toMap();
                if (m.value(u"emoji"_s).toString() == emoji && m.value(u"reacted"_s).toBool())
                    return false;
            }
            return true;
        }));
    }

    void reply_banner_and_send_passes_thread_id()
    {
        open(false);
        const int row = findOtherRow();
        QVERIFY(row >= 0);
        const QString targetId = m_engine->messageModel()->msgs()[row].id;

        m_engine->startReply(targetId);
        QCOMPARE(m_engine->replyToId(), targetId);
        QQuickItem *banner = findItem(m_win->contentItem(), [](QQuickItem *i) {
            return i->objectName() == u"composerModeBanner"_s && i->isVisible();
        });
        QVERIFY(banner);

        m_engine->send(u"Replying directly to you"_s);
        QVERIFY(m_engine->replyToId().isEmpty());
        QVERIFY(waitFor([&] {
            for (const Msg &m : m_engine->messageModel()->msgs())
                if (m.content == u"Replying directly to you"_s && m.localId.isEmpty() && m.threadId == targetId)
                    return true;
            return false;
        }));
    }

    void edit_and_delete_own_message_and_block_others()
    {
        open(false);
        const int otherRow = findOtherRow();
        QVERIFY(otherRow >= 0);
        const QString otherId = m_engine->messageModel()->msgs()[otherRow].id;
        // Editing another user's message is a no-op
        m_engine->startEdit(otherId);
        QVERIFY(m_engine->editingId().isEmpty());

        // Send an own message so we definitely have a fresh own message
        m_engine->send(u"Original own text"_s);
        QString ownId;
        QVERIFY(waitFor([&] {
            for (const Msg &m : m_engine->messageModel()->msgs())
                if (m.content == u"Original own text"_s && m.localId.isEmpty()) {
                    ownId = m.id;
                    return true;
                }
            return false;
        }));

        // Edit own message
        m_engine->startEdit(ownId);
        QCOMPARE(m_engine->editingId(), ownId);
        QCOMPARE(m_engine->editingOriginal(), u"Original own text"_s);
        m_engine->submitEdit(u"Updated own text"_s);
        QVERIFY(waitFor([&] {
            const int r = m_engine->messageModel()->indexOfId(ownId);
            return r >= 0 && m_engine->messageModel()->msgs()[r].content == u"Updated own text"_s
                   && m_engine->messageModel()->msgs()[r].editedAt > 0
                   && m_engine->editingId().isEmpty();
        }));

        // Soft-delete own message -> tombstone
        m_engine->deleteMessage(ownId);
        QVERIFY(waitFor([&] {
            const int r = m_engine->messageModel()->indexOfId(ownId);
            return r >= 0 && m_engine->messageModel()->msgs()[r].deleted;
        }));
    }

    void pin_unpin_and_mark_unread()
    {
        open(false);
        const int row = findOtherRow();
        QVERIFY(row >= 0);
        const QString mid = m_engine->messageModel()->msgs()[row].id;

        m_engine->togglePin(mid);
        QVERIFY(waitFor([&] { return m_engine->messageModel()->isPinned(mid); }));

        m_engine->togglePin(mid);
        QVERIFY(waitFor([&] { return !m_engine->messageModel()->isPinned(mid); }));

        m_engine->markUnreadFrom(mid);
        QVERIFY(waitFor([&] {
            const int r = m_engine->messageModel()->indexOfId(mid);
            return r >= 0 && m_engine->messageModel()->data(
                m_engine->messageModel()->index(r), MessageModel::DividerRole).toBool();
        }));
    }

    void phone_action_sheet_touch_targets_and_copy()
    {
        open(true);
        QObject *sheet = m_win->findChild<QObject *>(u"messageActionSheet"_s);
        QVERIFY(sheet);
        const int row = findOtherRow();
        QVERIFY(row >= 0);
        const Msg &m = m_engine->messageModel()->msgs()[row];

        // Open the sheet via the conversation's MessageActionSheet
        QObject *host = sheet->parent();
        QVERIFY(host);
        QVariantMap modelMap{
            {u"msgId"_s, m.id},
            {u"content"_s, m.content},
            {u"authorName"_s, u"Alpha"_s},
            {u"own"_s, false},
            {u"pinned"_s, false},
            {u"deleted"_s, false},
            {u"isLocal"_s, false},
            {u"reactions"_s, QVariantList{}},
        };
        QMetaObject::invokeMethod(host, "openFor", Q_ARG(QVariant, modelMap), Q_ARG(QVariant, QVariant()));
        QVERIFY(waitFor([&] { return sheet->property("opened").toBool(); }));
        QTest::qWait(200);

        // Non-own message hides Edit and Delete
        QQuickItem *editBtn = findItem(m_win->contentItem(), [](QQuickItem *i) {
            return i->objectName() == u"msgAction_edit"_s && i->isVisible();
        });
        QQuickItem *delBtn = findItem(m_win->contentItem(), [](QQuickItem *i) {
            return i->objectName() == u"msgAction_delete"_s && i->isVisible();
        });
        QVERIFY(!editBtn);
        QVERIFY(!delBtn);

        // Touch-target check on phone overlay: all 5 quick reactions and action buttons >= 44px,
        // and both quickReactionBar and actionPreviewBubble stay inside window with bar above preview.
        for (int i = 0; i < 5; ++i) {
            const QString nm = u"quickReaction_"_s + QString::number(i);
            QQuickItem *rxBtn = findItem(m_win->contentItem(), [&](QQuickItem *it) {
                return it->objectName() == nm && it->isVisible();
            });
            QVERIFY2(rxBtn, qPrintable(nm));
            QVERIFY2(
                rxBtn->width() >= 44.0 && rxBtn->height() >= 44.0,
                qPrintable(u"%1 w=%2 h=%3 phone=%4 winW=%5"_s.arg(nm)
                    .arg(rxBtn->width()).arg(rxBtn->height())
                    .arg(host->property("phone").toBool())
                    .arg(m_win->width())));
        }
        QQuickItem *bar = findItem(m_win->contentItem(), [](QQuickItem *i) {
            return i->objectName() == u"quickReactionBar"_s && i->isVisible();
        });
        QQuickItem *preview = findItem(m_win->contentItem(), [](QQuickItem *i) {
            return i->objectName() == u"actionPreviewBubble"_s && i->isVisible();
        });
        QVERIFY(bar && preview);
        QVERIFY(bar->y() >= 0 && bar->y() + bar->height() <= preview->y());
        QVERIFY(preview->y() + preview->height() <= m_win->height());
        for (const QString &act : {u"msgAction_reply"_s, u"msgAction_copy"_s, u"msgAction_pin"_s, u"msgAction_unread"_s}) {
            QQuickItem *ab = findItem(m_win->contentItem(), [&](QQuickItem *it) {
                return it->objectName() == act && it->isVisible();
            });
            QVERIFY2(ab, qPrintable(act));
            QVERIFY2(ab->width() >= 44.0 && ab->height() >= 44.0, qPrintable(act));
        }

        // Tap Copy action -> copies message content to clipboard
        QQuickItem *copyBtn = findItem(m_win->contentItem(), [](QQuickItem *i) {
            return i->objectName() == u"msgAction_copy"_s && i->isVisible();
        });
        QVERIFY(copyBtn);
        QMetaObject::invokeMethod(copyBtn, "clicked");
        QVERIFY(waitFor([&] { return QGuiApplication::clipboard()->text() == m.content; }));
    }

    void banner_keeps_end_only_when_at_end_and_edit_race_preserves_new_draft()
    {
        open(false);
        // Send two own messages so we can test edit race (Point 5) and scroll stick (Point 3).
        m_engine->send(u"First own message"_s);
        m_engine->send(u"Second own message"_s);
        QString id1, id2;
        QVERIFY(waitFor([&] {
            for (const Msg &m : m_engine->messageModel()->msgs()) {
                if (m.content == u"First own message"_s && m.localId.isEmpty()) id1 = m.id;
                if (m.content == u"Second own message"_s && m.localId.isEmpty()) id2 = m.id;
            }
            return !id1.isEmpty() && !id2.isEmpty();
        }));
        QTest::qWait(250);

        // Point 3: at bottom -> opening reply banner keeps list at end.
        QQuickItem *view = findItem(m_win->contentItem(), [](QQuickItem *i) {
            return i->objectName() == u"transcript"_s && i->isVisible();
        });
        QVERIFY(view);
        const auto distFromEnd = [&] {
            return view->property("originY").toReal()
                   + view->property("contentHeight").toReal()
                   - view->property("contentY").toReal()
                   - view->height();
        };
        QVERIFY2(distFromEnd() < 60.0, qPrintable(QString::number(distFromEnd())));
        m_engine->startReply(id1);
        QTest::qWait(150);
        QVERIFY2(distFromEnd() < 60.0, qPrintable(QString::number(distFromEnd())));
        m_engine->cancelReply();

        // Point 3: scrolled up -> opening reply banner does NOT jump to bottom.
        view->setProperty("contentY", view->property("originY").toReal());
        QTest::qWait(100);
        const qreal yBefore = view->property("contentY").toReal();
        m_engine->startReply(id1);
        QTest::qWait(150);
        QCOMPARE(view->property("contentY").toReal(), yBefore);
        m_engine->cancelReply();

        // Point 5: submitEdit on id1, then immediately switch to editing id2 ->
        // id1's reply must NOT cancel id2's edit session.
        m_engine->startEdit(id1);
        m_engine->submitEdit(u"First edited"_s);
        m_engine->startEdit(id2);
        QCOMPARE(m_engine->editingId(), id2);
        QVERIFY(waitFor([&] {
            const int r = m_engine->messageModel()->indexOfId(id1);
            return r >= 0 && m_engine->messageModel()->msgs()[r].content == u"First edited"_s;
        }));
        QCOMPARE(m_engine->editingId(), id2);
        m_engine->cancelEdit();
    }

    void capture_s2_shots()
    {
        const QString outDir = qEnvironmentVariable("S2_SHOTS_DIR");
        if (outDir.isEmpty())
            QSKIP("S2_SHOTS_DIR not set");
        const QString variant = qEnvironmentVariable("TAOS_THEME_VARIANT", u"dark"_s);
        auto grab = [&](const QString &name) {
            QTest::qWait(250);
            const QImage img = m_win->grabWindow();
            QVERIFY(!img.isNull());
            QVERIFY(img.save(outDir + u"/"_s + name + u"-"_s + variant + u".png"_s));
        };

        // 1. Desktop: pinned + reactions + hover bar + reply banner + edit mode
        open(false);
        const int otherRow = findOtherRow();
        QVERIFY(otherRow >= 0);
        const QString otherId = m_engine->messageModel()->msgs()[otherRow].id;
        m_engine->togglePin(otherId);
        m_engine->toggleReaction(otherId, QString::fromUtf8("\xF0\x9F\x91\x8D"));
        m_engine->send(u"Looks great, let's ship it!"_s);
        QString ownId;
        QVERIFY(waitFor([&] {
            for (const Msg &m : m_engine->messageModel()->msgs())
                if (m.content == u"Looks great, let's ship it!"_s && m.localId.isEmpty()) {
                    ownId = m.id;
                    return true;
                }
            return false;
        }));
        QVERIFY(waitFor([&] { return m_engine->messageModel()->isPinned(otherId); }));
        QTest::qWait(250);
        if (QQuickItem *hb = findItem(m_win->contentItem(), [](QQuickItem *i) {
                return i->objectName() == u"messageHoverBar"_s && i->isVisible();
            })) {
            hb->setOpacity(1.0);
        }
        grab(u"desktop-hover-pinned"_s);

        m_engine->startReply(otherId);
        grab(u"desktop-reply-banner"_s);
        m_engine->cancelReply();

        m_engine->startEdit(ownId);
        grab(u"desktop-edit-mode"_s);
        m_engine->cancelEdit();

        m_host->unload();

        // 2. Phone: long-press overlay (own message with Edit & Delete) + delete confirmation + pinned/reactions
        open(true);
        const int pOther = findOtherRow();
        QVERIFY(pOther >= 0);
        const QString pOtherId = m_engine->messageModel()->msgs()[pOther].id;
        m_engine->togglePin(pOtherId);
        m_engine->toggleReaction(pOtherId, QString::fromUtf8("\xF0\x9F\x91\x8D"));
        m_engine->toggleReaction(pOtherId, QString::fromUtf8("\xE2\x9D\xA4\xEF\xB8\x8F"));
        m_engine->send(u"My phone message"_s);
        QString pOwnId;
        QVERIFY(waitFor([&] {
            for (const Msg &m : m_engine->messageModel()->msgs())
                if (m.content == u"My phone message"_s && m.localId.isEmpty()) {
                    pOwnId = m.id;
                    return true;
                }
            return false;
        }));
        QVERIFY(waitFor([&] { return m_engine->messageModel()->isPinned(pOtherId); }));
        m_engine->startReply(pOtherId);
        grab(u"phone-pinned-reactions-reply"_s);
        m_engine->cancelReply();

        QObject *sheet = m_win->findChild<QObject *>(u"messageActionSheet"_s);
        QVERIFY(sheet && sheet->parent());
        QVariantMap ownMap{
            {u"msgId"_s, pOwnId},
            {u"content"_s, u"My phone message"_s},
            {u"authorName"_s, u"You"_s},
            {u"own"_s, true},
            {u"pinned"_s, false},
            {u"deleted"_s, false},
            {u"isLocal"_s, false},
            {u"reactions"_s, QVariantList{}},
        };
        QMetaObject::invokeMethod(sheet->parent(), "openFor", Q_ARG(QVariant, ownMap), Q_ARG(QVariant, QVariant()));
        QVERIFY(waitFor([&] { return sheet->property("opened").toBool(); }));
        grab(u"phone-long-press"_s);

        QQuickItem *delBtn = findItem(m_win->contentItem(), [](QQuickItem *i) {
            return i->objectName() == u"msgAction_delete"_s && i->isVisible();
        });
        QVERIFY(delBtn);
        QMetaObject::invokeMethod(delBtn, "clicked");
        QTest::qWait(250);
        grab(u"phone-delete-confirm"_s);

        // Close confirm sheet and open long-press on a message at the very top of the screen
        if (QObject *dc = m_win->findChild<QObject *>(u"deleteMessageConfirm"_s))
            QMetaObject::invokeMethod(dc, "close");
        QTest::qWait(150);
        QVariantMap topMap{
            {u"msgId"_s, pOtherId},
            {u"content"_s, m_engine->messageModel()->msgs()[pOther].content},
            {u"authorName"_s, u"Alpha"_s},
            {u"own"_s, false},
            {u"pinned"_s, true},
            {u"deleted"_s, false},
            {u"isLocal"_s, false},
            {u"reactions"_s, QVariantList{}},
        };
        sheet->parent()->setProperty("anchorY", 0);
        QMetaObject::invokeMethod(sheet->parent(), "openFor", Q_ARG(QVariant, topMap), Q_ARG(QVariant, QVariant()));
        sheet->parent()->setProperty("anchorY", 8);
        QVERIFY(waitFor([&] { return sheet->property("opened").toBool(); }));
        grab(u"phone-long-press-top"_s);
    }
};

QTEST_MAIN(TstMessageActions)
#include "tst_message_actions.moc"
