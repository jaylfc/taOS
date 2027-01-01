// SPDX-License-Identifier: AGPL-3.0-or-later
// Messages S3: in-conversation search (GET /api/chat/search), jump-to-message
// with highlight and older-page loading, --message <id> deep link, phone targets.
#include "apphost.h"
#include "chatengine.h"

#include <QColor>
#include <QQmlPropertyMap>
#include <QSignalSpy>

using namespace Qt::StringLiterals;
using namespace Taos::Messages;

class TstMessageSearch : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    QQuickWindow *m_win = nullptr;
    ChatEngine *m_engine = nullptr;
    QQmlPropertyMap m_lightStyle;

    void open(bool phone = false, const QStringList &args = {})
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
        if (!args.isEmpty())
            m_engine->applyArguments(args);
        QVERIFY(waitFor([this] { return m_engine->channelsLoaded(); }));
        if (args.isEmpty())
            m_engine->openChannel(u"ch-general"_s);
        if (phone)
            m_win->setProperty("showList", false);
        QVERIFY(waitFor([this] { return !m_engine->messagesLoading() && m_engine->messageModel()->count() >= 2; }));
        QTest::qWait(150);
    }

    QQuickItem *findByName(const QString &name) const
    {
        return findItem(m_win->contentItem(), [&](QQuickItem *i) {
            return i->objectName() == name && i->isVisible();
        });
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

    void cleanup()
    {
        if (m_host)
            m_host->unload();
        m_win = nullptr;
        m_engine = nullptr;
    }

    void search_returns_channel_matches_and_ignores_short_query()
    {
        open(false);
        QQuickItem *btn = findByName(u"searchChatBtn"_s);
        QVERIFY(btn);
        QMetaObject::invokeMethod(btn, "clicked");
        QVERIFY(m_engine->searchOpen());
        QVERIFY(findByName(u"convSearchField"_s));

        // 1-char query does not return hits.
        m_engine->runSearch(u"t"_s);
        QTest::qWait(80);
        QVERIFY(!m_engine->searchLoading());
        QVERIFY(m_engine->searchResults().isEmpty());

        // Real match in ch-general.
        m_engine->runSearch(u"tag"_s);
        QVERIFY(waitFor([this] { return !m_engine->searchLoading() && !m_engine->searchResults().isEmpty(); }));
        const QVariantList hits = m_engine->searchResults();
        QVERIFY(hits.size() >= 1);
        for (const QVariant &v : hits) {
            const QVariantMap m = v.toMap();
            QCOMPARE(m.value(u"channelId"_s).toString(), u"ch-general"_s);
            QVERIFY(!m.value(u"id"_s).toString().isEmpty());
            QVERIFY(!m.value(u"preview"_s).toString().isEmpty());
            QVERIFY2(m.value(u"author"_s).toString() != u"Unknown"_s,
                     qPrintable(u"author fell back to Unknown"_s));
        }

        // Non-matching query shows empty state.
        m_engine->runSearch(u"zzznomatch999"_s);
        QVERIFY(waitFor([this] { return !m_engine->searchLoading() && m_engine->searchResults().isEmpty(); }));
        QVERIFY(findByName(u"convSearchEmpty"_s));
    }

    void jump_to_message_scrolls_and_highlights_row()
    {
        open(false);
        m_engine->openSearch();
        m_engine->runSearch(u"changelog"_s);
        QVERIFY(waitFor([this] { return !m_engine->searchLoading() && !m_engine->searchResults().isEmpty(); }));
        const QString targetId = m_engine->searchResults().first().toMap().value(u"id"_s).toString();
        QVERIFY(!targetId.isEmpty());

        QSignalSpy jumpSpy(m_engine, &ChatEngine::jumpRequested);
        QQuickItem *hit = findByName(u"convSearchHit_0"_s);
        QVERIFY(hit);
        QMetaObject::invokeMethod(hit, "clicked");

        QCOMPARE(jumpSpy.count(), 1);
        QCOMPARE(m_engine->highlightedMessageId(), targetId);

        // Switching channel clears search and highlight.
        m_engine->openChannel(u"ch-build"_s);
        QVERIFY(!m_engine->searchOpen());
        QVERIFY(m_engine->highlightedMessageId().isEmpty());
        QVERIFY(m_engine->searchResults().isEmpty());
    }

    void jump_to_older_message_loads_earlier_page()
    {
        open(false);
        // Seed 65 messages into ch-general so oldest message is on an earlier page.
        QJsonArray extra;
        for (int i = 0; i < 65; ++i) {
            extra.append(QJsonObject{
                {u"id"_s, QString(u"old-page-msg-%1"_s).arg(i)},
                {u"channel_id"_s, u"ch-general"_s},
                {u"sender_id"_s, u"alpha"_s},
                {u"sender_name"_s, u"Alpha"_s},
                {u"content"_s, i == 2 ? u"needle-ancient-milestone"_s : QString(u"filler line %1"_s).arg(i)},
                {u"created_at"_s, 1700000000.0 + i},
            });
        }
        m_fake->post("/__fake/chat", {{u"replace_messages"_s, QJsonObject{{u"ch-general"_s, extra}}}});
        m_engine->reloadMessages();
        QVERIFY(waitFor([this] { return !m_engine->messagesLoading() && m_engine->hasOlder(); }));
        QCOMPARE(m_engine->messageModel()->indexOfId(u"old-page-msg-2"_s), -1);

        QSignalSpy jumpSpy(m_engine, &ChatEngine::jumpRequested);
        m_engine->jumpToMessage(u"old-page-msg-2"_s);
        QVERIFY(waitFor([&] { return jumpSpy.count() == 1; }, 8000));
        QVERIFY(m_engine->messageModel()->indexOfId(u"old-page-msg-2"_s) >= 0);
        QCOMPARE(m_engine->highlightedMessageId(), u"old-page-msg-2"_s);
    }

    void deep_link_message_flag_jumps_on_open()
    {
        // First get a known message id from seeded ch-general.
        open(false);
        QVERIFY(m_engine->messageModel()->count() >= 2);
        const QString targetId = m_engine->messageModel()->msgs().first().id;
        m_host->unload();
        m_win = nullptr;
        m_engine = nullptr;

        open(false, {u"--channel"_s, u"ch-general"_s, u"--message"_s, targetId});
        QVERIFY(waitFor([&] { return m_engine->highlightedMessageId() == targetId; }, 5000));
        QVERIFY(!m_engine->hasPendingJump());

        // Missing --message target shows notice even while search bar is closed, and clears on openSearch.
        m_host->unload();
        m_win = nullptr;
        m_engine = nullptr;
        open(false, {u"--channel"_s, u"ch-general"_s, u"--message"_s, u"no-such-msg-id"_s});
        QVERIFY(waitFor([&] { return m_engine->jumpNotice() == u"Could not reach this message"_s; }, 5000));
        QVERIFY(!m_engine->searchOpen());
        QVERIFY(findByName(u"convJumpNotice"_s));
        m_engine->openSearch();
        QVERIFY(m_engine->jumpNotice().isEmpty());
    }

    void stale_search_response_after_channel_switch_is_dropped()
    {
        open(false);
        m_fake->post("/__fake/chat", {{u"hold_searchs"_s, true}});
        m_engine->openSearch();
        m_engine->runSearch(u"tag"_s);
        QVERIFY(m_engine->searchLoading());

        // Switch away before the held search response comes back.
        m_engine->openChannel(u"ch-build"_s);
        m_fake->post("/__fake/chat", {{u"hold_searchs"_s, false}});
        QTest::qWait(200);
        QVERIFY(!m_engine->searchLoading());
        QVERIFY(m_engine->searchResults().isEmpty());
    }

    void phone_touch_targets_and_escape_close()
    {
        open(true);
        QQuickItem *btn = findByName(u"searchChatBtn"_s);
        QVERIFY(btn);
        QVERIFY2(btn->width() >= 44 && btn->height() >= 44, "phone search button < 44px");
        QMetaObject::invokeMethod(btn, "clicked");
        QVERIFY(m_engine->searchOpen());

        QQuickItem *closeBtn = findByName(u"closeSearchBtn"_s);
        QVERIFY(closeBtn);
        QVERIFY2(closeBtn->width() >= 44 && closeBtn->height() >= 44, "phone close button < 44px");

        QQuickItem *field = findByName(u"convSearchField"_s);
        QVERIFY(field);
        field->forceActiveFocus();
        QTest::keyClick(m_win, Qt::Key_Escape);
        QVERIFY(!m_engine->searchOpen());
    }

    void pending_jump_clears_when_missing_or_load_fails()
    {
        open(false);
        // Case A: page shown, hasOlder == false, target missing -> must clear immediately.
        QVERIFY(!m_engine->hasOlder());
        m_engine->jumpToMessage(u"does-not-exist-anywhere"_s);
        QVERIFY(!m_engine->hasPendingJump());
        QCOMPARE(m_engine->jumpNotice(), u"Could not reach this message"_s);

        // Case B: hasOlder == true, loadOlder fails (HTTP 500) -> must clear pending jump.
        QJsonArray extra;
        for (int i = 0; i < 65; ++i) {
            extra.append(QJsonObject{
                {u"id"_s, QString(u"fail-old-%1"_s).arg(i)},
                {u"channel_id"_s, u"ch-general"_s},
                {u"author_id"_s, u"alpha"_s},
                {u"author_type"_s, u"agent"_s},
                {u"content"_s, QString(u"line %1"_s).arg(i)},
                {u"created_at"_s, 1700000000.0 + i},
            });
        }
        m_fake->post("/__fake/chat", {{u"replace_messages"_s, QJsonObject{{u"ch-general"_s, extra}}}});
        m_engine->reloadMessages();
        QVERIFY(waitFor([this] { return !m_engine->messagesLoading() && m_engine->hasOlder(); }));
        m_fake->post("/__fake/chat", {{u"fail_older"_s, true}});

        m_engine->jumpToMessage(u"fail-old-1"_s);
        QVERIFY(waitFor([this] { return !m_engine->loadingOlder() && !m_engine->hasPendingJump(); }, 5000));
        QCOMPARE(m_engine->jumpNotice(), u"Could not reach this message"_s);
    }

    void switching_channel_drops_pending_jump_from_previous_channel()
    {
        open(false);
        QJsonArray extra;
        for (int i = 0; i < 65; ++i) {
            extra.append(QJsonObject{
                {u"id"_s, QString(u"chan-a-old-%1"_s).arg(i)},
                {u"channel_id"_s, u"ch-general"_s},
                {u"author_id"_s, u"alpha"_s},
                {u"author_type"_s, u"agent"_s},
                {u"content"_s, QString(u"line %1"_s).arg(i)},
                {u"created_at"_s, 1700000000.0 + i},
            });
        }
        m_fake->post("/__fake/chat", {{u"replace_messages"_s, QJsonObject{{u"ch-general"_s, extra}}}});
        m_engine->reloadMessages();
        QVERIFY(waitFor([this] { return !m_engine->messagesLoading() && m_engine->hasOlder(); }));

        m_engine->jumpToMessage(u"chan-a-old-1"_s);
        QVERIFY(m_engine->hasPendingJump());

        // Switching to ch-build must drop ch-general's pending jump immediately.
        m_engine->openChannel(u"ch-build"_s);
        QVERIFY(!m_engine->hasPendingJump());
        QVERIFY(m_engine->jumpNotice().isEmpty());
    }

    void deep_jump_past_eight_pages_reports_progress_and_reaches_or_stops()
    {
        open(false);
        // 460 messages = 10 pages of 50 (past old 8-page cap).
        QJsonArray many;
        for (int i = 0; i < 460; ++i) {
            many.append(QJsonObject{
                {u"id"_s, QString(u"deep-msg-%1"_s).arg(i)},
                {u"channel_id"_s, u"ch-general"_s},
                {u"author_id"_s, u"alpha"_s},
                {u"author_type"_s, u"agent"_s},
                {u"content"_s, i == 3 ? u"very-ancient-needle"_s : QString(u"deep line %1"_s).arg(i)},
                {u"created_at"_s, 1700000000.0 + i},
            });
        }
        m_fake->post("/__fake/chat", {{u"replace_messages"_s, QJsonObject{{u"ch-general"_s, many}}}});
        m_engine->reloadMessages();
        QVERIFY(waitFor([this] { return !m_engine->messagesLoading() && m_engine->hasOlder(); }));

        m_engine->openSearch();
        m_engine->jumpToMessage(u"deep-msg-3"_s);
        QCOMPARE(m_engine->jumpNotice(), u"Loading older messages..."_s);
        QVERIFY(waitFor([this] { return m_engine->highlightedMessageId() == u"deep-msg-3"_s; }, 12000));
        QVERIFY(!m_engine->hasPendingJump());
        QVERIFY(m_engine->jumpNotice().isEmpty());
    }

    void enter_steps_through_matches_and_shift_enter_goes_back()
    {
        open(false);
        m_engine->openSearch();
        m_engine->runSearch(u"tag"_s);
        QVERIFY(waitFor([this] { return !m_engine->searchLoading() && m_engine->searchResults().size() >= 2; }));
        const QString id0 = m_engine->searchResults()[0].toMap().value(u"id"_s).toString();
        const QString id1 = m_engine->searchResults()[1].toMap().value(u"id"_s).toString();

        QQuickItem *field = findByName(u"convSearchField"_s);
        QVERIFY(field);
        field->forceActiveFocus();

        // First Enter jumps to match 0; second Enter advances to match 1; Shift+Enter goes back to match 0.
        QTest::keyClick(m_win, Qt::Key_Return);
        QCOMPARE(m_engine->highlightedMessageId(), id0);
        QTest::keyClick(m_win, Qt::Key_Return);
        QCOMPARE(m_engine->highlightedMessageId(), id1);
        QTest::keyClick(m_win, Qt::Key_Return, Qt::ShiftModifier);
        QCOMPARE(m_engine->highlightedMessageId(), id0);
    }

    void capture_s3_shots()
    {
        const QString outDir = qEnvironmentVariable("S3_SHOTS_DIR");
        if (outDir.isEmpty())
            QSKIP("S3_SHOTS_DIR not set");
        const QString variant = qEnvironmentVariable("TAOS_THEME_VARIANT", u"dark"_s);
        auto grab = [&](const QString &name) {
            QTest::qWait(200);
            const QImage img = m_win->grabWindow();
            QVERIFY(!img.isNull());
            QVERIFY(img.save(outDir + u"/"_s + name + u"-"_s + variant + u".png"_s));
        };

        // Desktop: search open with results + jumped highlighted message
        open(false);
        m_engine->openSearch();
        m_engine->runSearch(u"tag"_s);
        QVERIFY(waitFor([this] { return !m_engine->searchLoading() && !m_engine->searchResults().isEmpty(); }));
        const QString firstHit = m_engine->searchResults().first().toMap().value(u"id"_s).toString();
        m_engine->jumpToMessage(firstHit);
        grab(u"desktop-search-results"_s);
        m_host->unload();

        // Phone: search open with results + jumped highlighted message
        open(true);
        m_engine->openSearch();
        m_engine->runSearch(u"tag"_s);
        QVERIFY(waitFor([this] { return !m_engine->searchLoading() && !m_engine->searchResults().isEmpty(); }));
        grab(u"phone-search-results"_s);
        const QString phoneHit = m_engine->searchResults().first().toMap().value(u"id"_s).toString();
        m_engine->jumpToMessage(phoneHit);
        m_engine->closeSearch();
        grab(u"phone-search-jumped"_s);
    }
};

QTEST_MAIN(TstMessageSearch)
#include "tst_message_search.moc"
