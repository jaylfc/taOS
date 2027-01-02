// SPDX-License-Identifier: AGPL-3.0-or-later
// Messages S4: receipts (initial GET + live WS + incoming PATCH dedup), DM header
// model + machine subtitle, live agent activity elapsed seconds, working More menu
// (notification level, pinned messages sheet, agent/channel info).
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

    void receipts_initial_live_ws_and_incoming_dedup()
    {
        openChannel(u"ch-general"_s);
        const QString ownId = firstOwnMessageId();
        if (!ownId.isEmpty()) {
            // Seed initial delivered receipt for our own message and re-fetch.
            QJsonObject receipts;
            receipts.insert(ownId, QJsonArray{QJsonObject{
                {u"message_id"_s, ownId}, {u"agent_id"_s, u"bot-a"_s},
                {u"reader_type"_s, u"agent"_s}, {u"delivered_at"_s, 1700000100.0}, {u"seen_at"_s, QJsonValue::Null}
            }});
            m_fake->post("/__fake/chat", {{u"receipts"_s, receipts}});
            m_engine->fetchReceipts(u"ch-general"_s);
            QVERIFY(waitFor([&] { return receiptOf(ownId) == u"delivered"_s; }));

            // Live WS receipt upgrades delivered -> seen.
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
        }

        // Verify incoming PATCH /api/chat/receipts is deduplicated per message id.
        const auto st = fakeState();
        const int countBefore = st.value(u"receipt_patches"_s).toArray().size();
        m_engine->markLatestIncomingSeen();
        QTest::qWait(120);
        const int countAfter = fakeState().value(u"receipt_patches"_s).toArray().size();
        QCOMPARE(countAfter, countBefore);
    }

    void dm_subtitle_shows_model_and_machine()
    {
        openChannel(u"ch-alpha"_s, false, {{u"agent_machine"_s, QJsonObject{{u"alpha"_s, u"controller"_s}}}});
        QVERIFY(waitFor([this] { return m_engine->selectedIsAgent(); }));
        const QString sub = m_engine->selectedSubtitle();
        QVERIFY2(sub.contains(u"controller"_s), qPrintable(sub));
        QQuickItem *subItem = findVisible(u"conversationSubtitle"_s);
        QVERIFY(subItem);
        QCOMPARE(subItem->property("text").toString(), sub);
    }

    void live_activity_ticks_elapsed_and_clears_on_end()
    {
        openChannel(u"ch-alpha"_s);
        m_fake->post("/__fake/chat", {
            {u"channel_id"_s, u"ch-alpha"_s},
            {u"frame"_s, QJsonObject{
                {u"type"_s, u"thinking"_s},
                {u"slug"_s, u"alpha"_s},
                {u"state"_s, u"start"_s},
                {u"phase"_s, u"tool"_s}
            }}
        });
        QVERIFY(waitFor([this] { return m_engine->agentWorking(); }));
        QCOMPARE(m_engine->workPhaseText(), u"Using a tool"_s);
        QQuickItem *workLine = findVisible(u"workLine"_s);
        QVERIFY(workLine);
        QVERIFY2(workLine->property("text").toString().startsWith(u"Using a tool ("_s),
                 qPrintable(workLine->property("text").toString()));

        QTest::qWait(1100);
        QVERIFY2(workLine->property("text").toString().contains(u"1s"_s)
                 || workLine->property("text").toString().contains(u"2s"_s),
                 qPrintable(workLine->property("text").toString()));

        m_fake->post("/__fake/chat", {
            {u"channel_id"_s, u"ch-alpha"_s},
            {u"frame"_s, QJsonObject{
                {u"type"_s, u"thinking"_s},
                {u"slug"_s, u"alpha"_s},
                {u"state"_s, u"end"_s}
            }}
        });
        QVERIFY(waitFor([this] { return !m_engine->agentWorking(); }));
    }

    void more_menu_notifications_pins_and_info()
    {
        openChannel(u"ch-general"_s);
        const auto &msgs = m_engine->messageModel()->msgs();
        QVERIFY(!msgs.isEmpty());
        const QString pinId = msgs.first().id;
        m_fake->post("/__fake/chat", {{u"pins"_s, QJsonObject{{u"ch-general"_s, QJsonArray{pinId}}}}});

        QQuickItem *moreBtn = findVisible(u"chatMoreBtn"_s);
        QVERIFY(moreBtn);
        clickItem(moreBtn);
        QVERIFY(waitFor([this] { return popupOpen(u"chatMoreMenu"_s); }));

        // Change notification level to mentions.
        QQuickItem *mentionsOpt = findInPopup(u"chatMoreMenu"_s, u"moreNotif_mentions"_s);
        QVERIFY(mentionsOpt);
        clickItem(mentionsOpt);
        QVERIFY(waitFor([this] { return m_engine->selectedNotificationLevel() == u"mentions"_s; }));
        QVERIFY(waitFor([this] {
            return fakeState().value(u"levels"_s).toObject().value(u"ch-general"_s).toString() == u"mentions"_s;
        }));

        // Open Pinned messages sheet.
        clickItem(moreBtn);
        QVERIFY(waitFor([this] { return popupOpen(u"chatMoreMenu"_s); }));
        QQuickItem *pinsOpt = findInPopup(u"chatMoreMenu"_s, u"morePins"_s);
        QVERIFY(pinsOpt);
        clickItem(pinsOpt);
        QVERIFY(waitFor([this] { return popupOpen(u"pinsSheet"_s) && !m_engine->pinsLoading(); }));
        QVERIFY(m_engine->channelPins().size() == 1);
        QCOMPARE(m_engine->channelPins().first().toMap().value(u"id"_s).toString(), pinId);
        QTest::qWait(220);
        QQuickItem *pinRow = findInPopup(u"pinsSheet"_s, u"pinRow_"_s + pinId);
        QVERIFY(pinRow);
        clickItem(pinRow);
        QVERIFY(waitFor([this] { return !popupOpen(u"pinsSheet"_s); }));

        // Open Channel info sheet.
        clickItem(moreBtn);
        QVERIFY(waitFor([this] { return popupOpen(u"chatMoreMenu"_s); }));
        QQuickItem *infoOpt = findInPopup(u"chatMoreMenu"_s, u"moreInfo"_s);
        QVERIFY(infoOpt);
        clickItem(infoOpt);
        QVERIFY(waitFor([this] { return popupOpen(u"channelInfoSheet"_s); }));
    }

    void capture_s4_shots()
    {
        const QString outDir = qEnvironmentVariable("S4_SHOTS_DIR");
        if (outDir.isEmpty())
            QSKIP("S4_SHOTS_DIR not set");
        const QString variant = qEnvironmentVariable("TAOS_THEME_VARIANT", u"dark"_s);
        QDir().mkpath(outDir);

        openChannel(u"ch-alpha"_s, false, {
            {u"agent_machine"_s, QJsonObject{{u"alpha"_s, u"controller"_s}}},
            {u"agent_model"_s, QJsonObject{{u"alpha"_s, u"qwen3-8b"_s}}},
        });
        m_engine->send(u"Looks great, ship the beta tag!"_s);
        QVERIFY(waitFor([this] { return !firstOwnMessageId().isEmpty(); }));
        const QString ownId = firstOwnMessageId();
        m_engine->messageModel()->setReceipt(ownId, u"seen"_s);
        m_fake->post("/__fake/chat", {
            {u"channel_id"_s, u"ch-alpha"_s},
            {u"frame"_s, QJsonObject{{u"type"_s, u"thinking"_s}, {u"slug"_s, u"alpha"_s}, {u"state"_s, u"start"_s}, {u"phase"_s, u"tool"_s}}}
        });
        QVERIFY(waitFor([this] { return m_engine->agentWorking(); }));
        QTest::qWait(1150);
        QVERIFY(m_win->grabWindow().save(QStringLiteral("%1/desktop-receipts-activity-%2.png").arg(outDir, variant)));

        QQuickItem *moreBtn = findVisible(u"chatMoreBtn"_s);
        QVERIFY(moreBtn);
        clickItem(moreBtn);
        QVERIFY(waitFor([this] { return popupOpen(u"chatMoreMenu"_s); }));
        QTest::qWait(150);
        QVERIFY(m_win->grabWindow().save(QStringLiteral("%1/desktop-more-menu-%2.png").arg(outDir, variant)));

        const auto &msgs = m_engine->messageModel()->msgs();
        if (!msgs.isEmpty()) {
            m_fake->post("/__fake/chat", {{u"pins"_s, QJsonObject{{u"ch-alpha"_s, QJsonArray{msgs.first().id}}}}});
        }
        clickItem(findInPopup(u"chatMoreMenu"_s, u"morePins"_s));
        QVERIFY(waitFor([this] { return popupOpen(u"pinsSheet"_s) && !m_engine->pinsLoading(); }));
        QTest::qWait(150);
        QVERIFY(m_win->grabWindow().save(QStringLiteral("%1/desktop-pins-sheet-%2.png").arg(outDir, variant)));
        cleanup();

        openChannel(u"ch-alpha"_s, true, {
            {u"agent_machine"_s, QJsonObject{{u"alpha"_s, u"controller"_s}}},
            {u"agent_model"_s, QJsonObject{{u"alpha"_s, u"qwen3-8b"_s}}},
        });
        const QString pOwn = firstOwnMessageId();
        if (!pOwn.isEmpty())
            m_engine->messageModel()->setReceipt(pOwn, u"seen"_s);
        clickItem(findVisible(u"chatMoreBtn"_s));
        QVERIFY(waitFor([this] { return popupOpen(u"chatMoreMenu"_s); }));
        QTest::qWait(150);
        QVERIFY(m_win->grabWindow().save(QStringLiteral("%1/phone-receipts-more-%2.png").arg(outDir, variant)));
    }
};

QTEST_MAIN(TstMessageS4)
#include "tst_message_s4.moc"
