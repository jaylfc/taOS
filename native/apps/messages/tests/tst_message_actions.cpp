// SPDX-License-Identifier: AGPL-3.0-or-later
// Messages S2: reactions, reply, edit own message, delete own message (soft-delete tombstone),
// pin/unpin, mark unread from here, and long-press/hover action sheet on desktop and phone.
#include "apphost.h"
#include "chatengine.h"

#include <QClipboard>
#include <QColor>
#include <QGuiApplication>
#include <QPointingDevice>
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

    void touchLongPress(QQuickItem *item)
    {
        static QPointingDevice *touchDev = QTest::createTouchDevice();
        const QPoint center = item->mapToScene(QPointF(item->width() / 2.0, item->height() / 2.0)).toPoint();
        QTest::touchEvent(m_win, touchDev).press(0, center, m_win);
        QTest::qWait(650);
        QTest::touchEvent(m_win, touchDev).release(0, center, m_win);
    }

    QList<QQuickItem *> visibleBubbles() const
    {
        QList<QQuickItem *> out;
        std::function<void(QQuickItem *)> walk = [&](QQuickItem *it) {
            if (!it || !it->isVisible())
                return;
            if (it->objectName() == u"bubble"_s && it->width() > 20 && it->height() > 10) {
                const QPointF p = it->mapToScene(QPointF(0, 0));
                if (p.y() >= 85 && p.y() + it->height() / 2.0 < m_win->height() - 60)
                    out.append(it);
            }
            for (QQuickItem *c : it->childItems())
                walk(c);
        };
        walk(m_win->contentItem());
        std::sort(out.begin(), out.end(), [](QQuickItem *a, QQuickItem *b) {
            return a->mapToScene(QPointF(0, 0)).y() < b->mapToScene(QPointF(0, 0)).y();
        });
        return out;
    }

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
        const QList<QQuickItem *> bubbles = visibleBubbles();
        QVERIFY(!bubbles.isEmpty());
        // Real QTest touch long press (> 0.5s) on a real message bubble
        QQuickItem *targetBubble = bubbles.last();
        const QPointF bubbleScene = targetBubble->mapToScene(QPointF(0, 0));
        const qreal bubbleW = targetBubble->width();

        touchLongPress(targetBubble);
        QVERIFY(waitFor([&] { return sheet->property("opened").toBool(); }));
        QTest::qWait(150);

        // Original bubble hidden underneath while open
        QCOMPARE(targetBubble->opacity(), 0.0);

        // Touch-target check on phone overlay: all 5 quick reactions >= 44px,
        // preview matches bubble's x & width, bar above preview, all inside window.
        QQuickItem *bar = findItem(m_win->contentItem(), [](QQuickItem *i) {
            return i->objectName() == u"quickReactionBar"_s && i->isVisible();
        });
        QQuickItem *preview = findItem(m_win->contentItem(), [](QQuickItem *i) {
            return i->objectName() == u"actionPreviewBubble"_s && i->isVisible();
        });
        QVERIFY(bar && preview);
        QVERIFY2(qAbs(preview->x() - bubbleScene.x()) <= 2.0,
                 qPrintable(u"preview.x=%1 bubble.x=%2"_s.arg(preview->x()).arg(bubbleScene.x())));
        QVERIFY2(qAbs(preview->width() - bubbleW) <= 2.0,
                 qPrintable(u"preview.w=%1 bubble.w=%2"_s.arg(preview->width()).arg(bubbleW)));
        QVERIFY(bar->y() >= 0 && bar->y() + bar->height() <= preview->y());
        QVERIFY(preview->y() + preview->height() <= m_win->height());

        for (int i = 0; i < 5; ++i) {
            const QString nm = u"quickReaction_"_s + QString::number(i);
            QQuickItem *rxBtn = findItem(m_win->contentItem(), [&](QQuickItem *it) {
                return it->objectName() == nm && it->isVisible();
            });
            QVERIFY2(rxBtn, qPrintable(nm));
            QVERIFY2(rxBtn->width() >= 44.0 && rxBtn->height() >= 44.0, qPrintable(nm));
        }

        // Tap Copy -> closes sheet, restores original bubble opacity to 1.0, copies text
        QQuickItem *copyBtn = findItem(m_win->contentItem(), [](QQuickItem *i) {
            return i->objectName() == u"msgAction_copy"_s && i->isVisible();
        });
        QVERIFY(copyBtn);
        QMetaObject::invokeMethod(copyBtn, "clicked");
        QVERIFY(waitFor([&] { return !sheet->property("opened").toBool(); }));
        QCOMPARE(targetBubble->opacity(), 1.0);
        QVERIFY(!QGuiApplication::clipboard()->text().isEmpty());
    }

    void low_window_menu_fits_and_desktop_context_menu_no_dim()
    {
        // Landscape phone (873x393): menu stays inside window and scrolls
        open(true);
        m_win->resize(873, 393);
        QTest::qWait(200);
        m_engine->send(u"Landscape own msg"_s);
        QVERIFY(waitFor([&] {
            for (const Msg &m : m_engine->messageModel()->msgs())
                if (m.content == u"Landscape own msg"_s && m.localId.isEmpty())
                    return true;
            return false;
        }));
        QTest::qWait(200);
        const QList<QQuickItem *> lb = visibleBubbles();
        QVERIFY(!lb.isEmpty());
        touchLongPress(lb.last());
        QObject *sheet = m_win->findChild<QObject *>(u"messageActionSheet"_s);
        QVERIFY(sheet && waitFor([&] { return sheet->property("opened").toBool(); }));
        QQuickItem *card = findItem(m_win->contentItem(), [](QQuickItem *i) {
            return i->objectName() == u"messageActionCard"_s && i->isVisible();
        });
        QVERIFY(card);
        QVERIFY(card->y() >= 0 && card->y() + card->height() <= m_win->height());
        QQuickItem *delAction = findItem(m_win->contentItem(), [](QQuickItem *i) {
            return i->objectName() == u"msgAction_delete"_s;
        });
        QVERIFY(delAction != nullptr);
        QMetaObject::invokeMethod(sheet, "close");
        m_host->unload();

        // Short desktop (1000x480): compact non-dimming menu at button, no preview bubble, fits in window
        open(false);
        m_win->resize(1000, 480);
        QTest::qWait(200);
        QQuickItem *moreBtn = findItem(m_win->contentItem(), [](QQuickItem *i) {
            return i->objectName() == u"moreMessageActions"_s && i->isVisible();
        });
        QVERIFY(moreBtn);
        QMetaObject::invokeMethod(moreBtn, "clicked");
        QObject *dSheet = m_win->findChild<QObject *>(u"messageActionSheet"_s);
        QVERIFY(dSheet && waitFor([&] { return dSheet->property("opened").toBool(); }));
        QCOMPARE(dSheet->property("dim").toBool(), false);
        QQuickItem *preview = findItem(m_win->contentItem(), [](QQuickItem *i) {
            return i->objectName() == u"actionPreviewBubble"_s && i->isVisible();
        });
        QVERIFY(!preview);
        QQuickItem *dCard = findItem(m_win->contentItem(), [](QQuickItem *i) {
            return i->objectName() == u"messageActionCard"_s && i->isVisible();
        });
        QVERIFY(dCard);
        QVERIFY(dCard->y() >= 0 && dCard->y() + dCard->height() <= m_win->height());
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
        QVERIFY2(distFromEnd() < 2.0, qPrintable(QString::number(distFromEnd())));
        m_engine->startReply(id1);
        QTest::qWait(150);
        QVERIFY2(distFromEnd() < 2.0, qPrintable(QString::number(distFromEnd())));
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

    void pinned_badge_keeps_row_height_outside_viewport()
    {
        open(false);
        const int otherRow = findOtherRow();
        QVERIFY(otherRow >= 0);
        const QString otherId = m_engine->messageModel()->msgs()[otherRow].id;
        m_engine->togglePin(otherId);
        QVERIFY(waitFor([&] { return m_engine->messageModel()->isPinned(otherId); }));

        QQuickItem *view = findItem(m_win->contentItem(), [](QQuickItem *i) {
            return i->objectName() == u"transcript"_s && i->isVisible();
        });
        QVERIFY(view);
        const qreal originY = view->property("originY").toReal();
        view->setProperty("contentY", originY);
        QTest::qWait(120);

        QQuickItem *badge = findItem(view, [](QQuickItem *i) {
            return i->objectName() == u"pinnedBadge"_s && i->isVisible();
        });
        QVERIFY(badge);
        QQuickItem *row = badge->parentItem();
        while (row && row->objectName() != u"messageRow"_s)
            row = row->parentItem();
        QVERIFY(row);

        const qreal pinTop = badge->property("pinTop").toReal();
        const qreal rowHInside = row->height();
        QCOMPARE(badge->opacity(), 1.0);

        // Scroll past the badge's top while keeping the row instantiated in the ListView.
        view->setProperty("contentY", pinTop + 4.0);
        QTest::qWait(120);

        QCOMPARE(badge->opacity(), 0.0);
        QVERIFY2(qAbs(row->height() - rowHInside) < 0.5,
                 qPrintable(QString(u"row height jumped from %1 to %2"_s)
                                .arg(rowHInside).arg(row->height())));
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

        // Desktop compact non-dimming menu at button
        if (QQuickItem *mb = findItem(m_win->contentItem(), [](QQuickItem *i) {
                return i->objectName() == u"moreMessageActions"_s && i->isVisible();
            })) {
            QMetaObject::invokeMethod(mb, "clicked");
            QTest::qWait(200);
            grab(u"desktop-context-menu"_s);
        }

        m_host->unload();

        // 2. Phone: real touch long-press on own message + delete confirmation + real touch long-press on top message
        open(true);
        const int pOther = findOtherRow();
        QVERIFY(pOther >= 0);
        const QString pOtherId = m_engine->messageModel()->msgs()[pOther].id;
        m_engine->togglePin(pOtherId);
        m_engine->toggleReaction(pOtherId, QString::fromUtf8("\xF0\x9F\x91\x8D"));
        m_engine->toggleReaction(pOtherId, QString::fromUtf8("\xE2\x9D\xA4\xEF\xB8\x8F"));
        m_engine->send(u"My phone message"_s);
        QVERIFY(waitFor([&] {
            for (const Msg &m : m_engine->messageModel()->msgs())
                if (m.content == u"My phone message"_s && m.localId.isEmpty())
                    return true;
            return false;
        }));
        QVERIFY(waitFor([&] { return m_engine->messageModel()->isPinned(pOtherId); }));
        m_engine->startReply(pOtherId);
        grab(u"phone-pinned-reactions-reply"_s);
        m_engine->cancelReply();

        QObject *sheet = m_win->findChild<QObject *>(u"messageActionSheet"_s);
        QVERIFY(sheet);
        const QList<QQuickItem *> pBubbles = visibleBubbles();
        QVERIFY(pBubbles.size() >= 2);
        touchLongPress(pBubbles.last());
        QVERIFY(waitFor([&] { return sheet->property("opened").toBool(); }));
        grab(u"phone-long-press"_s);

        QQuickItem *delBtn = findItem(m_win->contentItem(), [](QQuickItem *i) {
            return i->objectName() == u"msgAction_delete"_s && i->isVisible();
        });
        QVERIFY(delBtn);
        QMetaObject::invokeMethod(delBtn, "clicked");
        QTest::qWait(250);
        grab(u"phone-delete-confirm"_s);

        if (QObject *dc = m_win->findChild<QObject *>(u"deleteMessageConfirm"_s))
            QMetaObject::invokeMethod(dc, "close");
        QTest::qWait(150);
        // Real touch long-press on the top-most visible message (markdown bullets/code)
        touchLongPress(pBubbles.first());
        QVERIFY(waitFor([&] { return sheet->property("opened").toBool(); }));
        grab(u"phone-long-press-top"_s);
    }
};

QTEST_MAIN(TstMessageActions)
#include "tst_message_actions.moc"
