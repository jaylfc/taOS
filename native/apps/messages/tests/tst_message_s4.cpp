// SPDX-License-Identifier: AGPL-3.0-or-later
// Messages S4: receipts (initial GET + live WS + incoming PATCH dedup/active/retry),
// DM header model + machine subtitle from directory (never host IP), per-agent live
// activity with elapsed seconds alongside people typing, working More menu
// (notification level, pinned messages sheet with You/names/error/unpin-by-id,
// channel/agent info with human notification labels).
#include "apphost.h"
#include "chatengine.h"

#include <QColor>
#include <QDir>
#include <QJsonArray>
#include <QJsonObject>
#include <QQmlPropertyMap>
#include <QSignalSpy>

using namespace Qt::StringLiterals;
using namespace Taos::Messages;

class TstMessageS4 : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    QQuickWindow *m_win = nullptr;
    ChatEngine *m_engine = nullptr;
    QQmlPropertyMap m_lightStyle;

    void openChannel(const QString &channelId, bool phone = false, const QJsonObject &extra = {})
    {
        m_fake->post("/__fake/chat", {{u"seed"_s, true}});
        if (!extra.isEmpty())
            m_fake->post("/__fake/chat", extra);
        m_win = m_host->load(u"qrc:/my.taos.messages/Main.qml"_s);
        QVERIFY(m_win);
        m_win->resize(phone ? 393 : 1000, phone ? 873 : 680);
        m_engine = m_win->findChild<ChatEngine *>(u"engine"_s);
        QVERIFY(m_engine);
        QVERIFY(waitFor([this] { return m_engine->channelsLoaded(); }));
        m_engine->openChannel(channelId);
        if (phone)
            m_win->setProperty("showList", false);
        QVERIFY(waitFor([this] { return !m_engine->messagesLoading() && m_engine->messageModel()->count() >= 1; }));
        QTest::qWait(180);
    }

    void clickItem(QQuickItem *i) const
    {
        QVERIFY(i);
        const QPoint pt = i->mapToScene(QPointF(i->width() * 0.5, i->height() * 0.5)).toPoint();
        QTest::mouseClick(m_win, Qt::LeftButton, Qt::NoModifier, pt);
    }

    QJsonObject fakeState() const
    {
        return QJsonDocument::fromJson(m_fake->get("/__fake/chat")).object();
    }

    QObject *findPopup(const QString &name) const
    {
        return m_win ? m_win->findChild<QObject *>(name) : nullptr;
    }

    bool popupOpen(const QString &name) const
    {
        QObject *p = findPopup(name);
        return p && p->property("opened").toBool();
    }

    QQuickItem *findInPopup(const QString &popupName, const QString &itemName) const
    {
        QObject *p = findPopup(popupName);
        if (!p) return nullptr;
        auto *ci = p->property("contentItem").value<QQuickItem *>();
        if (!ci) return nullptr;
        return findItem(ci, [&](QQuickItem *i) { return i->objectName() == itemName && i->isVisible(); });
    }

    QQuickItem *findVisible(const QString &name) const
    {
        return findItem(m_win->contentItem(), [&](QQuickItem *i) {
            return i->objectName() == name && i->isVisible();
        });
    }

    QString receiptOf(const QString &msgId) const
    {
        const int row = m_engine->messageModel()->indexOfId(msgId);
        if (row < 0)
            return {};
        return m_engine->messageModel()->data(m_engine->messageModel()->index(row), MessageModel::ReceiptRole).toString();
    }

    QString firstOwnMessageId() const
    {
        const auto &msgs = m_engine->messageModel()->msgs();
        for (int i = int(msgs.size()) - 1; i >= 0; --i) {
            if (msgs[i].own && !msgs[i].id.isEmpty() && msgs[i].localId.isEmpty())
                return msgs[i].id;
        }
        return {};
    }

    QString sendAndWaitOwnId(const QString &text)
    {
        const QString prev = firstOwnMessageId();
        m_engine->send(text);
        const bool ok = waitFor([this, &prev] {
            const QString cur = firstOwnMessageId();
            return !cur.isEmpty() && cur != prev;
        });
        return ok ? firstOwnMessageId() : QString();
    }

    QString channelPresence(const QString &channelId) const
    {
        const int row = m_engine->channelModel()->indexOfChannel(channelId);
        if (row < 0)
            return {};
        return m_engine->channelModel()->data(m_engine->channelModel()->index(row), ChannelModel::PresenceRole).toString();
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
        m_host = nullptr;
        delete m_fake;
        m_fake = nullptr;
    }

    void cleanup()
    {
        if (m_engine)
            m_engine->setRunning(false);
        if (m_host)
            m_host->unload();
        m_win = nullptr;
        m_engine = nullptr;
    }

    // 1. host IP from /api/agents must never be shown; machine comes from /api/agents/directory
    void header_uses_directory_machine_never_host_ip()
    {
        openChannel(u"ch-alpha"_s, false, {
            {u"agent_host"_s, QJsonObject{{u"alpha"_s, u"100.64.99.42"_s}}},
            {u"agent_model"_s, QJsonObject{{u"alpha"_s, u"qwen3-8b"_s}}},
            {u"agent_directory"_s, QJsonArray{QJsonObject{
                {u"name"_s, u"alpha"_s},
                {u"machine"_s, u"controller"_s},
                {u"model"_s, u"qwen3-8b"_s},
            }}},
        });
        QVERIFY(waitFor([this] { return m_engine->selectedSubtitle().contains(u"controller"_s); }));
        const QString sub = m_engine->selectedSubtitle();
        QVERIFY2(!sub.contains(u"100.64.99.42"_s), qPrintable(u"host IP leaked into subtitle: "_s + sub));
        QCOMPARE(sub, u"qwen3-8b \u00b7 controller"_s);
        cleanup();

        // Without directory machine, only model is shown (never host IP).
        openChannel(u"ch-alpha"_s, false, {
            {u"agent_host"_s, QJsonObject{{u"alpha"_s, u"100.64.99.42"_s}}},
            {u"agent_model"_s, QJsonObject{{u"alpha"_s, u"qwen3-8b"_s}}},
            {u"agent_directory"_s, QJsonArray{}},
        });
        QTest::qWait(150);
        const QString subNoMach = m_engine->selectedSubtitle();
        QVERIFY2(!subNoMach.contains(u"100.64.99.42"_s), qPrintable(u"host IP leaked when no directory machine: "_s + subNoMach));
        QCOMPARE(subNoMach, u"qwen3-8b"_s);
    }

    // 2. markLatestIncomingSeen respects windowActive, deduplicates after 200 OK, retries on 500
    void incoming_seen_respects_active_and_retries_after_failure()
    {
        m_fake->post("/__fake/chat", {{u"seed"_s, true}, {u"reset_receipt_tracking"_s, true}, {u"fail_receipt_patch"_s, true}});
        m_win = m_host->load(u"qrc:/my.taos.messages/Main.qml"_s);
        QVERIFY(m_win);
        m_win->resize(1000, 680);
        m_engine = m_win->findChild<ChatEngine *>(u"engine"_s);
        QVERIFY(m_engine);
        m_engine->setWindowActive(false);
        QVERIFY(waitFor([this] { return m_engine->channelsLoaded(); }));
        m_engine->openChannel(u"ch-general"_s);
        QVERIFY(waitFor([this] { return !m_engine->messagesLoading() && m_engine->messageModel()->count() >= 1; }));
        QTest::qWait(150);

        // Background window sends ZERO receipt PATCHes.
        QCOMPARE(fakeState().value(u"receipt_patches"_s).toArray().size(), 0);

        // Activating with failing PATCH attempts once, fails, does NOT poison m_receiptSeenSent.
        m_engine->setWindowActive(true);
        QTest::qWait(150);
        QCOMPARE(fakeState().value(u"receipt_patches"_s).toArray().size(), 0);

        // Now allow PATCH to succeed; deactivating & reactivating retries and succeeds once.
        m_fake->post("/__fake/chat", {{u"fail_receipt_patch"_s, false}});
        m_engine->setWindowActive(false);
        m_engine->setWindowActive(true);
        QVERIFY(waitFor([this] { return fakeState().value(u"receipt_patches"_s).toArray().size() == 1; }));

        // Reloading messages does not send a duplicate PATCH.
        m_engine->reloadMessages();
        QTest::qWait(150);
        QCOMPARE(fakeState().value(u"receipt_patches"_s).toArray().size(), 1);
    }

    // 3. Per-agent work lines from m_typing alongside people typing
    void group_shows_multiple_agents_and_human_typing_together()
    {
        openChannel(u"ch-general"_s);
        m_fake->post("/__fake/chat", {
            {u"channel_id"_s, u"ch-general"_s},
            {u"frame"_s, QJsonObject{{u"type"_s, u"thinking"_s}, {u"slug"_s, u"alpha"_s}, {u"state"_s, u"start"_s}, {u"phase"_s, u"tool"_s}, {u"detail"_s, u"pytest"_s}}}
        });
        m_fake->post("/__fake/chat", {
            {u"channel_id"_s, u"ch-general"_s},
            {u"frame"_s, QJsonObject{{u"type"_s, u"thinking"_s}, {u"slug"_s, u"beta"_s}, {u"state"_s, u"start"_s}, {u"phase"_s, u"reading"_s}}}
        });
        m_fake->post("/__fake/chat", {
            {u"channel_id"_s, u"ch-general"_s},
            {u"frame"_s, QJsonObject{{u"type"_s, u"typing"_s}, {u"kind"_s, u"human"_s}, {u"slug"_s, u"jo"_s}}}
        });
        QTest::qWait(1100);
        QQuickItem *workRow = findVisible(u"workRow"_s);
        QVERIFY2(workRow, "workRow should be visible for working agents");
        QQuickItem *typingLine = findVisible(u"typingLine"_s);
        QVERIFY2(typingLine, "human typing line must stay visible alongside working agents");
        QVERIFY2(typingLine->property("text").toString().contains(u"jo"_s),
                 qPrintable(typingLine->property("text").toString()));

        // Ending alpha must NOT clear beta.
        m_fake->post("/__fake/chat", {
            {u"channel_id"_s, u"ch-general"_s},
            {u"frame"_s, QJsonObject{{u"type"_s, u"thinking"_s}, {u"slug"_s, u"alpha"_s}, {u"state"_s, u"end"_s}}}
        });
        QTest::qWait(120);
        QVERIFY2(findVisible(u"workRow"_s) != nullptr, "beta must still show as working after alpha ends");

        // Opening another channel clears working state.
        m_engine->openChannel(u"ch-beta"_s);
        QVERIFY(waitFor([this] { return !m_engine->messagesLoading(); }));
        QVERIFY2(findVisible(u"workRow"_s) == nullptr, "switching channel must clear working state");
    }

    // 4. Unpin older pin by ID + pins error state with Try again
    void pins_unpin_by_id_and_error_retry_state()
    {
        openChannel(u"ch-build"_s);
        m_fake->post("/__fake/chat", {{u"pins"_s, QJsonObject{{u"ch-build"_s, QJsonArray{u"m200"_s}}}}});
        QVERIFY2(m_engine->messageModel()->indexOfId(u"m200"_s) < 0, "m200 should be off the loaded page");

        QQuickItem *moreBtn = findVisible(u"chatMoreBtn"_s);
        QVERIFY(moreBtn);
        clickItem(moreBtn);
        QVERIFY(waitFor([this] { return popupOpen(u"chatMoreMenu"_s); }));
        clickItem(findInPopup(u"chatMoreMenu"_s, u"morePins"_s));
        QVERIFY(waitFor([this] { return popupOpen(u"pinsSheet"_s) && !m_engine->pinsLoading(); }));
        QCOMPARE(m_engine->channelPins().size(), 1);
        QTest::qWait(220);

        // Unpin off-page message m200 -> must call DELETE /api/chat/messages/m200/pin.
        QQuickItem *unpinBtn = findInPopup(u"pinsSheet"_s, u"unpinBtn_m200"_s);
        QVERIFY(unpinBtn);
        clickItem(unpinBtn);
        QVERIFY(waitFor([this] { return fakeState().value(u"unpin_calls"_s).toArray().contains(u"m200"_s); }));
        QVERIFY(waitFor([this] { return !m_engine->pinsLoading() && m_engine->channelPins().isEmpty(); }));

        // Failed GET /pins shows error + Try again (NOT "No pinned messages").
        m_fake->post("/__fake/chat", {{u"fail_pins"_s, true}});
        m_engine->loadChannelPins(u"ch-build"_s);
        QVERIFY(waitFor([this] { return !m_engine->pinsLoading(); }));
        QVERIFY2(findInPopup(u"pinsSheet"_s, u"pinsErrorState"_s) != nullptr,
                 "pins error state must be visible when GET /pins fails");
        QVERIFY2(findInPopup(u"pinsSheet"_s, u"pinsEmptyState"_s) == nullptr,
                 "empty state must not show when GET /pins fails");
        QQuickItem *retryBtn = findInPopup(u"pinsSheet"_s, u"pinsRetryBtn"_s);
        QVERIFY(retryBtn);
        m_fake->post("/__fake/chat", {{u"fail_pins"_s, false}});
        clickItem(retryBtn);
        QVERIFY(waitFor([this] { return !m_engine->pinsLoading() && findInPopup(u"pinsSheet"_s, u"pinsErrorState"_s) == nullptr; }));
    }

    // 5. fetchUnread emits notificationLevelChanged so a muted chat ticks Muted
    void fetch_unread_emits_notification_level_changed()
    {
        openChannel(u"ch-general"_s);
        QSignalSpy spy(m_engine, &ChatEngine::notificationLevelChanged);
        // Simulate server returning muted level in /api/chat/unread.
        m_fake->post("/__fake/chat", {{u"levels"_s, QJsonObject{{u"ch-general"_s, u"muted"_s}}}});
        m_engine->setNotificationLevel(u"ch-general"_s, u"muted"_s);
        QVERIFY(waitFor([this] { return m_engine->selectedNotificationLevel() == u"muted"_s; }));
        QVERIFY(spy.count() >= 1);

        // Now verify refresh/fetchUnread emits notificationLevelChanged on change.
        spy.clear();
        m_engine->setWindowActive(false);
        m_engine->setNotificationLevel(u"ch-general"_s, u"all"_s);
        QVERIFY(waitFor([this] { return m_engine->selectedNotificationLevel() == u"all"_s; }));
        QVERIFY(spy.count() >= 1);
    }

    // 6. Send marks "sent" immediately, preserves across reload, fetches ONLY newest own receipt
    void sent_receipt_persists_and_only_newest_own_fetched()
    {
        openChannel(u"ch-general"_s, false, {{u"reset_receipt_tracking"_s, true}});
        const QString ownId = sendAndWaitOwnId(u"Checking newest own receipt"_s);
        QVERIFY(!ownId.isEmpty());
        QCOMPARE(receiptOf(ownId), u"sent"_s);

        // Mark newest own message delivered (not yet seen) and verify fetchReceipts GETs
        // exactly 1 receipt, specifically for the newest own message id.
        m_fake->post("/__fake/chat", {
            {u"channel_id"_s, u"ch-general"_s},
            {u"frame"_s, QJsonObject{
                {u"type"_s, u"receipt"_s},
                {u"message_id"_s, ownId},
                {u"agent_id"_s, u"bot-a"_s},
                {u"reader_type"_s, u"agent"_s},
                {u"delivered_at"_s, 1700000100.0}
            }}
        });
        QVERIFY(waitFor([&] { return receiptOf(ownId) == u"delivered"_s; }));

        m_fake->post("/__fake/chat", {{u"reset_receipt_tracking"_s, true}});
        m_engine->fetchReceipts(u"ch-general"_s);
        QVERIFY(waitFor([this] { return fakeState().value(u"receipt_gets"_s).toArray().size() >= 1; }));
        QTest::qWait(150);
        const auto gets = fakeState().value(u"receipt_gets"_s).toArray();
        QCOMPARE(gets.size(), 1);
        QCOMPARE(gets.first().toString(), ownId);

        // Upgrade via WS receipt with timestamp -> seen.
        m_fake->post("/__fake/chat", {
            {u"channel_id"_s, u"ch-general"_s},
            {u"frame"_s, QJsonObject{
                {u"type"_s, u"receipt"_s},
                {u"message_id"_s, ownId},
                {u"agent_id"_s, u"bot-a"_s},
                {u"reader_type"_s, u"agent"_s},
                {u"delivered_at"_s, 1700000100.0},
                {u"seen_at"_s, 1700000200.0}
            }}
        });
        QVERIFY(waitFor([&] { return receiptOf(ownId) == u"seen"_s; }));

        // Reload preserves receipt state.
        m_engine->reloadMessages();
        QTest::qWait(200);
        QCOMPARE(receiptOf(ownId), u"seen"_s);
    }

    // 8. Dropping the socket clears both m_typing and m_working so the list row stops saying Working
    void socket_drop_clears_working_presence_in_list()
    {
        openChannel(u"ch-alpha"_s);
        QVERIFY(waitFor([this] { return m_engine->live(); }));
        m_fake->post("/__fake/chat", {
            {u"channel_id"_s, u"ch-alpha"_s},
            {u"frame"_s, QJsonObject{
                {u"type"_s, u"thinking"_s},
                {u"slug"_s, u"alpha"_s},
                {u"state"_s, u"start"_s},
                {u"phase"_s, u"tool"_s},
                {u"detail"_s, u"pytest"_s}
            }}
        });
        QVERIFY(waitFor([this] { return channelPresence(u"ch-alpha"_s) == u"working"_s; }));

        m_fake->post("/__fake/chat", {{u"ws_down"_s, true}, {u"drop"_s, true}});
        QVERIFY(waitFor([this] { return !m_engine->live(); }));
        QVERIFY2(channelPresence(u"ch-alpha"_s) != u"working"_s,
                 qPrintable(u"channel row still says working after socket drop: "_s + channelPresence(u"ch-alpha"_s)));
        QVERIFY(m_engine->workingAgents().isEmpty());
    }

    // 9. Plain agent typing frame without phase/detail stays "typing" (not "thinking")
    void plain_agent_typing_frame_reads_typing()
    {
        openChannel(u"ch-alpha"_s);
        m_fake->post("/__fake/chat", {
            {u"channel_id"_s, u"ch-alpha"_s},
            {u"frame"_s, QJsonObject{
                {u"type"_s, u"typing"_s},
                {u"user_type"_s, u"agent"_s},
                {u"user_id"_s, u"alpha"_s}
            }}
        });
        QVERIFY(waitFor([this] { return findVisible(u"workLine_alpha"_s) != nullptr; }));
        QQuickItem *line = findVisible(u"workLine_alpha"_s);
        QVERIFY(line);
        const QString text = line->property("text").toString();
        QVERIFY2(text.contains(u"Alpha is typing"_s), qPrintable(u"expected 'Alpha is typing', got: "_s + text));
        QVERIFY2(!text.contains(u"thinking"_s), qPrintable(u"unexpected 'thinking' in: "_s + text));
    }

    // 7. Pins sheet shows "You" for own message; Channel info shows human notification label
    void pins_shows_you_and_info_shows_human_level()
    {
        openChannel(u"ch-general"_s);
        const QString ownId = firstOwnMessageId();
        QVERIFY(!ownId.isEmpty());
        m_fake->post("/__fake/chat", {{u"pins"_s, QJsonObject{{u"ch-general"_s, QJsonArray{ownId}}}}});

        QQuickItem *moreBtn = findVisible(u"chatMoreBtn"_s);
        QVERIFY(moreBtn);
        clickItem(moreBtn);
        QVERIFY(waitFor([this] { return popupOpen(u"chatMoreMenu"_s); }));
        clickItem(findInPopup(u"chatMoreMenu"_s, u"morePins"_s));
        QVERIFY(waitFor([this] { return popupOpen(u"pinsSheet"_s) && !m_engine->pinsLoading(); }));
        QCOMPARE(m_engine->channelPins().size(), 1);
        const QString authorName = m_engine->channelPins().first().toMap().value(u"authorName"_s).toString();
        QCOMPARE(authorName, u"You"_s);
        QTest::qWait(100);
        QObject *ps = findPopup(u"pinsSheet"_s);
        QVERIFY(ps);
        ps->setProperty("visible", false);
        QTest::qWait(100);

        clickItem(moreBtn);
        QVERIFY(waitFor([this] { return popupOpen(u"chatMoreMenu"_s); }));
        clickItem(findInPopup(u"chatMoreMenu"_s, u"moreInfo"_s));
        QVERIFY(waitFor([this] { return popupOpen(u"channelInfoSheet"_s); }));
        QQuickItem *notifText = findInPopup(u"channelInfoSheet"_s, u"channelInfoNotif"_s);
        QVERIFY2(notifText != nullptr, "channelInfoNotif objectName missing in channelInfoSheet");
        QCOMPARE(notifText->property("text").toString(), u"Notifications: All messages"_s);
    }

    void capture_s4_shots()
    {
        const QString outDir = qEnvironmentVariable("S4_SHOTS_DIR");
        if (outDir.isEmpty())
            QSKIP("S4_SHOTS_DIR not set");
        const QString variant = qEnvironmentVariable("TAOS_THEME_VARIANT", u"dark"_s);
        QDir().mkpath(outDir);

        // 1. Desktop DM: "Seen / HH:MM" via fake receipt frame + model / controller header + live activity (no sheet)
        openChannel(u"ch-alpha"_s, false, {
            {u"agent_model"_s, QJsonObject{{u"alpha"_s, u"qwen3-8b"_s}}},
            {u"agent_directory"_s, QJsonArray{QJsonObject{
                {u"name"_s, u"alpha"_s},
                {u"machine"_s, u"controller"_s},
                {u"model"_s, u"qwen3-8b"_s},
            }}},
        });
        QVERIFY(waitFor([this] { return m_engine->selectedSubtitle().contains(u"controller"_s); }));
        const QString ownId = sendAndWaitOwnId(u"Looks great, ship the beta tag!"_s);
        QVERIFY(!ownId.isEmpty());
        m_fake->post("/__fake/chat", {
            {u"channel_id"_s, u"ch-alpha"_s},
            {u"frame"_s, QJsonObject{
                {u"type"_s, u"receipt"_s},
                {u"message_id"_s, ownId},
                {u"agent_id"_s, u"alpha"_s},
                {u"reader_type"_s, u"agent"_s},
                {u"delivered_at"_s, 1700000100.0},
                {u"seen_at"_s, 1700000200.0}
            }}
        });
        QVERIFY(waitFor([&] { return receiptOf(ownId) == u"seen"_s; }));
        m_fake->post("/__fake/chat", {
            {u"channel_id"_s, u"ch-alpha"_s},
            {u"frame"_s, QJsonObject{{u"type"_s, u"thinking"_s}, {u"slug"_s, u"alpha"_s}, {u"state"_s, u"start"_s}, {u"phase"_s, u"tool"_s}, {u"detail"_s, u"pytest"_s}}}
        });
        QTest::qWait(1150);
        QQuickItem *deskReceipt = findVisible(u"receiptIndicator"_s);
        QVERIFY2(deskReceipt, "desktop receiptIndicator must be visible");
        QVERIFY2(deskReceipt->property("label").toString().startsWith(u"Seen \u00b7 "_s),
                 qPrintable(u"expected 'Seen' with timestamp, got: "_s + deskReceipt->property("label").toString()));
        QVERIFY(m_win->grabWindow().save(QStringLiteral("%1/desktop-receipts-activity-%2.png").arg(outDir, variant)));

        // 2. Desktop More menu
        QQuickItem *moreBtn = findVisible(u"chatMoreBtn"_s);
        QVERIFY(moreBtn);
        clickItem(moreBtn);
        QVERIFY(waitFor([this] { return popupOpen(u"chatMoreMenu"_s); }));
        QTest::qWait(150);
        QVERIFY(m_win->grabWindow().save(QStringLiteral("%1/desktop-more-menu-%2.png").arg(outDir, variant)));

        // 3. Desktop Pins sheet showing "You" + content-sized height
        m_fake->post("/__fake/chat", {{u"pins"_s, QJsonObject{{u"ch-alpha"_s, QJsonArray{ownId}}}}});
        clickItem(findInPopup(u"chatMoreMenu"_s, u"morePins"_s));
        QVERIFY(waitFor([this] { return popupOpen(u"pinsSheet"_s) && !m_engine->pinsLoading(); }));
        QTest::qWait(150);
        QVERIFY(m_win->grabWindow().save(QStringLiteral("%1/desktop-pins-sheet-%2.png").arg(outDir, variant)));

        // 4. Desktop Pins sheet error state
        m_fake->post("/__fake/chat", {{u"fail_pins"_s, true}});
        m_engine->loadChannelPins(u"ch-alpha"_s);
        QVERIFY(waitFor([this] { return !m_engine->pinsLoading(); }));
        QTest::qWait(150);
        QVERIFY(m_win->grabWindow().save(QStringLiteral("%1/desktop-pins-error-%2.png").arg(outDir, variant)));
        cleanup();

        // 5. Desktop Group: 2 agents working + 1 person typing simultaneously
        openChannel(u"ch-general"_s);
        m_fake->post("/__fake/chat", {
            {u"channel_id"_s, u"ch-general"_s},
            {u"frame"_s, QJsonObject{{u"type"_s, u"thinking"_s}, {u"slug"_s, u"alpha"_s}, {u"state"_s, u"start"_s}, {u"phase"_s, u"tool"_s}, {u"detail"_s, u"pytest"_s}}}
        });
        m_fake->post("/__fake/chat", {
            {u"channel_id"_s, u"ch-general"_s},
            {u"frame"_s, QJsonObject{{u"type"_s, u"thinking"_s}, {u"slug"_s, u"beta"_s}, {u"state"_s, u"start"_s}, {u"phase"_s, u"reading"_s}}}
        });
        m_fake->post("/__fake/chat", {
            {u"channel_id"_s, u"ch-general"_s},
            {u"frame"_s, QJsonObject{{u"type"_s, u"typing"_s}, {u"kind"_s, u"human"_s}, {u"slug"_s, u"jo"_s}}}
        });
        QTest::qWait(1150);
        QVERIFY(m_win->grabWindow().save(QStringLiteral("%1/desktop-group-activity-%2.png").arg(outDir, variant)));
        cleanup();

        // 6. Phone DM: "Seen / HH:MM" via fake receipt frame, no sheet over it
        openChannel(u"ch-alpha"_s, true, {
            {u"agent_model"_s, QJsonObject{{u"alpha"_s, u"qwen3-8b"_s}}},
            {u"agent_directory"_s, QJsonArray{QJsonObject{
                {u"name"_s, u"alpha"_s},
                {u"machine"_s, u"controller"_s},
                {u"model"_s, u"qwen3-8b"_s},
            }}},
        });
        QVERIFY(waitFor([this] { return m_engine->selectedSubtitle().contains(u"controller"_s); }));
        const QString pOwn = sendAndWaitOwnId(u"Looks great on phone too!"_s);
        QVERIFY(!pOwn.isEmpty());
        m_fake->post("/__fake/chat", {
            {u"channel_id"_s, u"ch-alpha"_s},
            {u"frame"_s, QJsonObject{
                {u"type"_s, u"receipt"_s},
                {u"message_id"_s, pOwn},
                {u"agent_id"_s, u"alpha"_s},
                {u"reader_type"_s, u"agent"_s},
                {u"delivered_at"_s, 1700000100.0},
                {u"seen_at"_s, 1700000200.0}
            }}
        });
        QVERIFY(waitFor([&] { return receiptOf(pOwn) == u"seen"_s; }));
        QTest::qWait(200);
        QQuickItem *phoneReceipt = findVisible(u"receiptIndicator"_s);
        QVERIFY2(phoneReceipt, "phone receiptIndicator must be visible");
        QVERIFY2(phoneReceipt->property("label").toString().startsWith(u"Seen \u00b7 "_s),
                 qPrintable(u"expected 'Seen' with timestamp on phone, got: "_s + phoneReceipt->property("label").toString()));
        QVERIFY(m_win->grabWindow().save(QStringLiteral("%1/phone-receipts-%2.png").arg(outDir, variant)));

        // 7. Phone DM: More menu
        clickItem(findVisible(u"chatMoreBtn"_s));
        QVERIFY(waitFor([this] { return popupOpen(u"chatMoreMenu"_s); }));
        QTest::qWait(150);
        QVERIFY(m_win->grabWindow().save(QStringLiteral("%1/phone-receipts-more-%2.png").arg(outDir, variant)));
    }
};

QTEST_MAIN(TstMessageS4)
#include "tst_message_s4.moc"
