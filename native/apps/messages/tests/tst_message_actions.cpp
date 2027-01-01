// SPDX-License-Identifier: AGPL-3.0-or-later
// Messages S2: reactions, reply, edit own message, delete own message (soft-delete tombstone),
// pin/unpin, mark unread from here, and long-press/hover action sheet on desktop and phone.
#include "apphost.h"
#include "chatengine.h"

#include <QClipboard>
#include <QGuiApplication>

using namespace Qt::StringLiterals;
using namespace Taos::Messages;

class TstMessageActions : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    QQuickWindow *m_win = nullptr;
    ChatEngine *m_engine = nullptr;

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
        QMetaObject::invokeMethod(host, "openFor", Q_ARG(QVariant, modelMap));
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

        // Touch-target check on phone overlay: every quick reaction and action button >= 44px
        for (int i = 0; i < 6; ++i) {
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
};

QTEST_MAIN(TstMessageActions)
#include "tst_message_actions.moc"
