// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QColor>
#include <QDir>
#include <QElapsedTimer>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QNetworkAccessManager>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QQmlPropertyMap>
#include <QQuickItem>
#include <QQuickWindow>
#include <QTest>
#include <QUrl>

#include "agentdirectory.h"
#include "apphost.h"

using namespace Qt::StringLiterals;
using namespace Taos::Apps;

static QQuickItem *findByName(QQuickItem *root, const QString &name)
{
    if (!root)
        return nullptr;
    if (root->objectName() == name)
        return root;
    for (QQuickItem *c : root->childItems()) {
        if (auto *hit = findByName(c, name))
            return hit;
    }
    return nullptr;
}

static QQuickItem *findVisibleByName(QQuickItem *root, const QString &name)
{
    if (!root)
        return nullptr;
    if (root->objectName() == name && root->isVisible())
        return root;
    for (QQuickItem *c : root->childItems()) {
        if (auto *hit = findVisibleByName(c, name))
            return hit;
    }
    return nullptr;
}

static QQuickItem *findAgentRow(QQuickItem *root, const QString &agentName)
{
    if (!root)
        return nullptr;
    if (root->property("agentName").toString() == agentName && root->objectName() != u"taosAgentRow"_s)
        return root;
    for (QQuickItem *c : root->childItems()) {
        if (auto *hit = findAgentRow(c, agentName))
            return hit;
    }
    return nullptr;
}

template <typename Pred>
static bool waitFor(Pred &&pred, int ms = 6000)
{
    QElapsedTimer t;
    t.start();
    while (t.elapsed() < ms) {
        if (pred())
            return true;
        QTest::qWait(25);
    }
    return pred();
}

static QJsonArray getJsonArray(const QString &url)
{
    QNetworkAccessManager nam;
    QNetworkReply *reply = nam.get(QNetworkRequest(QUrl(url)));
    waitFor([reply] { return reply->isFinished(); });
    const QByteArray raw = reply->readAll();
    reply->deleteLater();
    return QJsonDocument::fromJson(raw).array();
}

static void clickItem(QQuickWindow *win, QQuickItem *item)
{
    // A sheet that is still being laid out moves its rows: click only once the item holds still.
    const auto centre = [item] { return item->mapToScene(QPointF(item->width() / 2.0, item->height() / 2.0)); };
    QPointF pt = centre();
    for (int still = 0, tries = 0; still < 2 && tries < 100; ++tries) {
        QTest::qWait(10);
        const QPointF now = centre();
        still = now == pt ? still + 1 : 0;
        pt = now;
    }
    QTest::mouseClick(win, Qt::LeftButton, Qt::NoModifier, pt.toPoint());
}

class TstAgentsViewActions : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    AgentDirectory *m_dir = nullptr;
    QQuickWindow *m_win = nullptr;
    QQmlPropertyMap m_lightStyle;

    QJsonObject outsideAgent(const QString &shownName = u"Helper"_s,
                             const QString &handle = u"@helper"_s,
                             const QString &id = u"ext-helper-01"_s,
                             bool hidden = false) const
    {
        return QJsonObject{
            {u"id"_s, id},
            {u"canonical_id"_s, id},
            {u"handle"_s, handle},
            {u"display_name"_s, shownName},
            {u"name"_s, u""_s},
            {u"bio"_s, u""_s},
            {u"bio_untrusted"_s, true},
            {u"role"_s, QJsonValue::Null},
            {u"title"_s, QJsonValue::Null},
            {u"projects"_s, QJsonArray{}},
            {u"is_pa"_s, false},
            {u"status"_s, u"active"_s},
            {u"framework"_s, u"claude-code"_s},
            {u"origin"_s, u"external-selfjoin"_s},
            {u"deployed"_s, false},
            {u"picture"_s, u""_s},
            {u"actions"_s, QJsonArray{u"view"_s, u"message"_s, u"permissions"_s}},
            {u"state"_s, u"idle"_s},
            {u"last_seen"_s, QJsonValue::Null},
            {u"machine"_s, u""_s},
            {u"shown_name"_s, shownName},
            {u"colour"_s, u""_s},
            {u"labels"_s, QJsonArray{}},
            {u"group_id"_s, QJsonValue::Null},
            {u"position"_s, QJsonValue::Null},
            {u"hidden"_s, hidden},
        };
    }

    QJsonArray makeManyHidden(int count) const
    {
        QJsonArray arr;
        arr.append(outsideAgent());
        for (int i = 1; i <= count; ++i) {
            arr.append(outsideAgent(u"Archived Helper %1"_s.arg(i),
                                    u"@hidden%1"_s.arg(i),
                                    u"ext-hidden-%1"_s.arg(i, 2, 10, QChar(u'0')),
                                    true));
        }
        return arr;
    }

    void teardown()
    {
        if (m_dir)
            m_dir->setRunning(false);
        m_dir = nullptr; // owned by QML root (Main.qml)
        m_win = nullptr;
        delete m_host;
        m_host = nullptr;
    }

    void startWindow(const QString &variant, int w, int h, const QJsonObject &extraConfig = {})
    {
        teardown();
        qputenv("TAOS_THEME", "graphite");
        qputenv("TAOS_THEME_VARIANT", variant.toUtf8());
        m_fake->config({{u"agents"_s, u"seed"_s}});
        QJsonObject cfg{{u"admin"_s, true},
                        {u"directory_404"_s, false},
                        {u"outside_agents"_s, QJsonArray{outsideAgent()}}};
        for (auto it = extraConfig.begin(); it != extraConfig.end(); ++it)
            cfg.insert(it.key(), it.value());
        m_fake->config(cfg);

        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.agents"_s);
        if (variant == u"light"_s) {
            if (m_lightStyle.isEmpty()) {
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
            }
            m_host->setStyle(&m_lightStyle);
        }
        QVERIFY(m_host->waitSignedIn());
        m_win = m_host->load(u"qrc:/my.taos.agents/Main.qml"_s);
        QVERIFY(m_win != nullptr);
        m_win->resize(w, h);
        m_dir = m_win->property("dir").value<AgentDirectory *>();
        QVERIFY(m_dir != nullptr);
        QVERIFY(waitFor([this] { return m_dir->loaded(); }));
    }

    QQuickItem *openOrganiseAndPick(const QString &choiceName)
    {
        QQuickItem *orgBtn = nullptr;
        if (!waitFor([&] {
                orgBtn = findVisibleByName(m_win->contentItem(), u"organiseButton"_s);
                return orgBtn != nullptr && orgBtn->width() > 0;
            }))
            return nullptr;
        QTest::qWait(150);
        clickItem(m_win, orgBtn);
        QQuickItem *choice = nullptr;
        if (!waitFor([&] {
                choice = findVisibleByName(m_win->contentItem(), choiceName);
                return choice != nullptr;
            }))
            return nullptr;
        clickItem(m_win, choice);
        return choice;
    }

private Q_SLOTS:
    void initTestCase()
    {
        m_fake = new FakeHost;
        QVERIFY(m_fake->ok());
    }

    void cleanupTestCase()
    {
        teardown();
        delete m_fake;
        m_fake = nullptr;
    }

    void rename_sends_only_shown_name_and_resets_when_cleared()
    {
        startWindow(u"dark"_s, 1000, 680);
        QVERIFY(waitFor([this] { return findAgentRow(m_win->contentItem(), u"researcher"_s) != nullptr; }));
        m_win->setProperty("selected", u"researcher"_s);

        // Saving unchanged name sends NO PATCH.
        QVERIFY(openOrganiseAndPick(u"organise_rename"_s) != nullptr);
        QQuickItem *save = nullptr;
        QQuickItem *field = nullptr;
        QVERIFY(waitFor([&] {
            save = findVisibleByName(m_win->contentItem(), u"renameSave"_s);
            field = findVisibleByName(m_win->contentItem(), u"renameField"_s);
            return save != nullptr && field != nullptr && field->property("text").toString() == u"Researcher"_s;
        }));
        clickItem(m_win, save);
        QTest::qWait(150);
        const QJsonArray noPatches = getJsonArray(m_fake->url().toString() + u"/__fake/view_patches"_s);
        QVERIFY2(noPatches.isEmpty(), qPrintable(QString::fromUtf8(QJsonDocument(noPatches).toJson(QJsonDocument::Compact))));

        // Real rename sends ONLY shown_name.
        QVERIFY(openOrganiseAndPick(u"organise_rename"_s) != nullptr);
        QQuickItem *helper = nullptr;
        QVERIFY(waitFor([&] {
            helper = findVisibleByName(m_win->contentItem(), u"renameHelper"_s);
            field = findVisibleByName(m_win->contentItem(), u"renameField"_s);
            save = findVisibleByName(m_win->contentItem(), u"renameSave"_s);
            return helper && field && save;
        }));
        QVERIFY(helper->property("text").toString().contains(u"Only changes how it is shown."_s));
        QVERIFY(helper->property("text").toString().contains(u"@researcher stays the same."_s));

        field->setProperty("text", u"Lead Researcher"_s);
        clickItem(m_win, save);
        QVERIFY(waitFor([this] {
            return m_dir->agent(u"researcher"_s).value(u"shown_name"_s).toString() == u"Lead Researcher"_s;
        }));

        const QJsonArray patches = getJsonArray(m_fake->url().toString() + u"/__fake/view_patches"_s);
        QCOMPARE(patches.size(), 1);
        const QJsonObject firstPatch = patches.first().toObject();
        QCOMPARE(firstPatch.value(u"method"_s).toString(), u"PATCH"_s);
        QCOMPARE(firstPatch.value(u"path"_s).toString(), u"/api/agents/view/agents/researcher-20261101-100000"_s);
        const QJsonObject body = firstPatch.value(u"body"_s).toObject();
        QCOMPARE(body.keys(), QStringList{u"shown_name"_s});
        QCOMPARE(body.value(u"shown_name"_s).toString(), u"Lead Researcher"_s);

        // Typing ownName clears the custom rename (sends "").
        QVERIFY(openOrganiseAndPick(u"organise_rename"_s) != nullptr);
        QVERIFY(waitFor([&] {
            field = findVisibleByName(m_win->contentItem(), u"renameField"_s);
            save = findVisibleByName(m_win->contentItem(), u"renameSave"_s);
            return field && save;
        }));
        field->setProperty("text", u"Researcher"_s);
        clickItem(m_win, save);
        QVERIFY(waitFor([this] {
            return getJsonArray(m_fake->url().toString() + u"/__fake/view_patches"_s).size() == 2;
        }));
        const QJsonObject secondBody = getJsonArray(m_fake->url().toString() + u"/__fake/view_patches"_s)
                                           .at(1).toObject().value(u"body"_s).toObject();
        QCOMPARE(secondBody.keys(), QStringList{u"shown_name"_s});
        QCOMPARE(secondBody.value(u"shown_name"_s).toString(), u""_s);
    }

    void hide_moves_agent_to_hidden_footer_and_show_again_restores()
    {
        startWindow(u"dark"_s, 1000, 680);
        const QString cid = u"researcher-20261101-100000"_s;
        QVERIFY(waitFor([this] { return m_dir->agent(u"researcher"_s).contains(u"id"_s); }));
        m_win->setProperty("selected", u"researcher"_s);

        // Failed hide keeps selection and shows error.
        m_fake->config({{u"view_fail"_s, 500}});
        QVERIFY(openOrganiseAndPick(u"organise_hide"_s) != nullptr);
        QVERIFY(waitFor([this] { return !m_dir->viewActionError().isEmpty(); }));
        QCOMPARE(m_win->property("selected").toString(), u"researcher"_s);

        // Successful hide removes agent and clears selection only after 200.
        m_fake->config({{u"view_fail"_s, 0}});
        QVERIFY(openOrganiseAndPick(u"organise_hide"_s) != nullptr);
        QVERIFY(waitFor([this] {
            return m_dir->hiddenCount() == 1 && !m_dir->agent(u"researcher"_s).contains(u"name"_s);
        }));
        QCOMPARE(m_win->property("selected").toString(), u""_s);

        QQuickItem *footer = nullptr;
        QVERIFY(waitFor([&] {
            footer = findVisibleByName(m_win->contentItem(), u"hiddenFooterButton"_s);
            return footer != nullptr;
        }));
        QCOMPARE(footer->property("text").toString(), u"Hidden (1)"_s);
        clickItem(m_win, footer);

        // Failed Show again shows sideViewErrorBar.
        m_fake->config({{u"view_fail"_s, 500}});
        QQuickItem *showAgain = nullptr;
        QVERIFY(waitFor([&] {
            showAgain = findVisibleByName(m_win->contentItem(), u"showAgain_"_s + cid);
            return showAgain != nullptr;
        }));
        clickItem(m_win, showAgain);
        QVERIFY(waitFor([this] {
            return !m_dir->viewActionError().isEmpty()
                && findVisibleByName(m_win->contentItem(), u"sideViewErrorBar"_s) != nullptr;
        }));

        // Working Show again restores the agent (re-fetch button position after error bar shifted layout).
        m_fake->config({{u"view_fail"_s, 0}});
        QTest::qWait(100);
        showAgain = findVisibleByName(m_win->contentItem(), u"showAgain_"_s + cid);
        QVERIFY(showAgain != nullptr);
        clickItem(m_win, showAgain);
        QVERIFY(waitFor([this] {
            return m_dir->hiddenCount() == 0 && m_dir->agent(u"researcher"_s).contains(u"name"_s);
        }));

        // All hidden empty state does NOT mention "web app".
        m_fake->config({{u"agents"_s, u"empty"_s},
                        {u"outside_agents"_s, QJsonArray{}},
                        {u"directory_hidden_count"_s, 2}});
        m_dir->refresh();
        QVERIFY(waitFor([this] { return m_dir->totalCount() == 0 && m_dir->hiddenCount() == 2; }));
        QQuickItem *empty = findByName(m_win->contentItem(), u"emptyState"_s);
        QVERIFY(empty != nullptr && empty->isVisible());
        bool foundTitle = false;
        bool mentionsWebApp = false;
        std::function<void(QQuickItem *)> scan = [&](QQuickItem *it) {
            if (!it || it->objectName() == u"openWizard"_s) return;
            const QString txt = it->property("text").toString();
            if (txt.contains(u"All your agents are hidden"_s)) foundTitle = true;
            if (txt.contains(u"web app"_s, Qt::CaseInsensitive)) mentionsWebApp = true;
            const QString det = it->property("detail").toString();
            if (det.contains(u"web app"_s, Qt::CaseInsensitive)) mentionsWebApp = true;
            for (QQuickItem *c : it->childItems()) scan(c);
        };
        scan(empty);
        QVERIFY(foundTitle);
        QVERIFY(!mentionsWebApp);
    }

    void labels_sheet_reactive_limit_delete_confirm_and_stale_filter()
    {
        const QString cid = u"researcher-20261101-100000"_s;
        startWindow(u"dark"_s, 1000, 680, {
            {u"view_labels"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"text"_s, u"ops"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 0}},
                QJsonObject{{u"id"_s, 2}, {u"text"_s, u"a2"_s}, {u"colour"_s, u"green"_s}, {u"position"_s, 1}},
                QJsonObject{{u"id"_s, 3}, {u"text"_s, u"a3"_s}, {u"colour"_s, u"orange"_s}, {u"position"_s, 2}},
                QJsonObject{{u"id"_s, 4}, {u"text"_s, u"a4"_s}, {u"colour"_s, u"purple"_s}, {u"position"_s, 3}},
                QJsonObject{{u"id"_s, 5}, {u"text"_s, u"a5"_s}, {u"colour"_s, u"pink"_s}, {u"position"_s, 4}},
                QJsonObject{{u"id"_s, 6}, {u"text"_s, u"extra"_s}, {u"colour"_s, u"grey"_s}, {u"position"_s, 5}},
            }},
            {u"view_agent_labels"_s, QJsonObject{
                {cid, QJsonArray{1, 2, 3, 4}},
                {u"courier-20261101-100000"_s, QJsonArray{1}},
            }},
            {u"directory_hidden_names"_s, QJsonArray{u"courier"_s}},
        });
        QVERIFY(waitFor([this] { return m_dir->allLabels().size() == 6; }));
        // Usage count includes hidden courier!
        QCOMPARE(m_dir->labelUsageCount(1), 2);

        m_win->setProperty("selected", u"researcher"_s);
        QVERIFY(openOrganiseAndPick(u"organise_labels"_s) != nullptr);

        // Create a new label via the sheet while 4 are ticked -> ticks immediately reactively (5th label!).
        QQuickItem *newField = nullptr;
        QQuickItem *newBtn = nullptr;
        QVERIFY(waitFor([&] {
            newField = findVisibleByName(m_win->contentItem(), u"newLabelField"_s);
            newBtn = findVisibleByName(m_win->contentItem(), u"newLabelCreate"_s);
            return newField && newBtn;
        }));
        newField->setProperty("text", u"devices"_s);
        clickItem(m_win, newBtn);
        QVERIFY(waitFor([this, cid] {
            return m_dir->allLabels().size() == 7 && m_dir->agentLabelIds(cid).size() == 5;
        }));

        // At 5 labels, unticked "extra" checkbox is disabled and limit note is visible.
        QQuickItem *extraCheck = findVisibleByName(m_win->contentItem(), u"labelCheck_extra"_s);
        QQuickItem *limitNote = findVisibleByName(m_win->contentItem(), u"labelsLimitNote"_s);
        QVERIFY(extraCheck != nullptr && !extraCheck->isEnabled());
        QVERIFY(limitNote != nullptr);

        // Delete label "ops" opens ConfirmSheet showing 2 agents (includes hidden courier).
        // Wait briefly for labelsLimitNote layout shift before querying delOps position.
        QTest::qWait(200);
        QQuickItem *delOps = findVisibleByName(m_win->contentItem(), u"labelDelete_ops"_s);
        QVERIFY(delOps != nullptr);
        clickItem(m_win, delOps);
        QQuickItem *confirmTitle = nullptr;
        QQuickItem *confirmDetail = nullptr;
        QVERIFY(waitFor([&] {
            confirmTitle = findVisibleByName(m_win->contentItem(), u"confirmTitle"_s);
            confirmDetail = findVisibleByName(m_win->contentItem(), u"confirmDetail"_s);
            return confirmTitle != nullptr
                && confirmTitle->property("text").toString().contains(u"Delete label ops?"_s);
        }));
        if (confirmDetail)
            QVERIFY(confirmDetail->property("text").toString().contains(u"2 agents"_s));
        // Find and click the "Delete" button inside the ConfirmSheet box.
        QQuickItem *confirmBox = findVisibleByName(m_win->contentItem(), u"confirmBox"_s);
        QVERIFY(confirmBox != nullptr);
        QQuickItem *deleteBtn = nullptr;
        std::function<void(QQuickItem *)> findDel = [&](QQuickItem *it) {
            if (!it || deleteBtn) return;
            if (it->isVisible() && it->property("text").toString() == u"Delete"_s) {
                deleteBtn = it;
                return;
            }
            for (QQuickItem *c : it->childItems()) findDel(c);
        };
        findDel(confirmBox);
        QVERIFY(deleteBtn != nullptr);
        clickItem(m_win, deleteBtn);
        QVERIFY(waitFor([this] { return m_dir->allLabels().size() == 6; }));

        // Filter by label 2, then remove label 2 server-side -> stale labelFilter auto-clears on reload.
        m_dir->setLabelFilter(2);
        QCOMPARE(m_dir->labelFilter(), 2);
        m_fake->config({{u"view_labels"_s, QJsonArray{
            QJsonObject{{u"id"_s, 3}, {u"text"_s, u"a3"_s}, {u"colour"_s, u"orange"_s}, {u"position"_s, 0}},
        }}});
        m_dir->refresh();
        QVERIFY(waitFor([this] { return m_dir->labelFilter() == 0; }));
    }

    void rapid_label_ticks_and_create_compose_cleanly()
    {
        const QString cid = u"researcher-20261101-100000"_s;
        startWindow(u"dark"_s, 1000, 680, {
            {u"view_delay_ms"_s, 150},
            {u"view_labels"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"text"_s, u"ops"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 0}},
                QJsonObject{{u"id"_s, 2}, {u"text"_s, u"gpu"_s}, {u"colour"_s, u"green"_s}, {u"position"_s, 1}},
                QJsonObject{{u"id"_s, 3}, {u"text"_s, u"lab"_s}, {u"colour"_s, u"purple"_s}, {u"position"_s, 2}},
            }},
        });
        QVERIFY(waitFor([this] { return m_dir->allLabels().size() == 3; }));
        m_win->setProperty("selected", u"researcher"_s);
        QVERIFY(openOrganiseAndPick(u"organise_labels"_s) != nullptr);

        QQuickItem *checkOps = nullptr;
        QQuickItem *checkGpu = nullptr;
        QQuickItem *checkLab = nullptr;
        QQuickItem *newField = nullptr;
        QQuickItem *newBtn = nullptr;
        QVERIFY(waitFor([&] {
            checkOps = findVisibleByName(m_win->contentItem(), u"labelCheck_ops"_s);
            checkGpu = findVisibleByName(m_win->contentItem(), u"labelCheck_gpu"_s);
            checkLab = findVisibleByName(m_win->contentItem(), u"labelCheck_lab"_s);
            newField = findVisibleByName(m_win->contentItem(), u"newLabelField"_s);
            newBtn = findVisibleByName(m_win->contentItem(), u"newLabelCreate"_s);
            return checkOps && checkGpu && checkLab && newField && newBtn;
        }));

        // Click two checkboxes back-to-back while PATCH is delayed 150ms -> BOTH end up attached.
        clickItem(m_win, checkOps);
        clickItem(m_win, checkGpu);
        QVERIFY(waitFor([this, cid] {
            const QVariantList ids = m_dir->agentLabelIds(cid);
            return ids.contains(1) && ids.contains(2);
        }));
        // Wait for server PATCHes to settle and verify both persisted.
        QTest::qWait(600);
        const QVariantList afterTwo = m_dir->agentLabelIds(cid);
        QVERIFY(afterTwo.contains(1) && afterTwo.contains(2));

        // Create a new label AND immediately tick "lab" during the 150ms POST delay -> BOTH persist.
        newField->setProperty("text", u"edge"_s);
        clickItem(m_win, newBtn);
        clickItem(m_win, checkLab);
        QVERIFY(waitFor([this, cid] {
            return m_dir->allLabels().size() == 4 && m_dir->agentLabelIds(cid).size() == 4;
        }, 8000));
        QTest::qWait(600);
        QCOMPARE(m_dir->agentLabelIds(cid).size(), 4);
    }

    void refused_label_tick_reverts_checkbox()
    {
        const QString cid = u"researcher-20261101-100000"_s;
        startWindow(u"dark"_s, 1000, 680, {
            {u"view_fail_patch"_s, true},
            {u"view_labels"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"text"_s, u"ops"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 0}},
            }},
        });
        QVERIFY(waitFor([this] { return m_dir->allLabels().size() == 1; }));
        m_win->setProperty("selected", u"researcher"_s);
        QVERIFY(openOrganiseAndPick(u"organise_labels"_s) != nullptr);

        QQuickItem *checkOps = nullptr;
        QVERIFY(waitFor([&] {
            checkOps = findVisibleByName(m_win->contentItem(), u"labelCheck_ops"_s);
            return checkOps != nullptr;
        }));
        QCOMPARE(checkOps->property("checked").toBool(), false);
        clickItem(m_win, checkOps);
        QVERIFY(waitFor([this, checkOps] {
            return !m_dir->viewActionError().isEmpty() && !checkOps->property("checked").toBool();
        }));
        QVERIFY(!m_dir->agentLabelIds(cid).contains(1));
    }

    void older_controller_fallback_hides_organise()
    {
        startWindow(u"dark"_s, 1000, 680, {{u"directory_404"_s, true}, {u"outside_agents"_s, QJsonArray{}}});
        QVERIFY(!m_dir->viewSupported());
        m_win->setProperty("selected", u"researcher"_s);
        QTest::qWait(200);
        QQuickItem *orgBtn = findByName(m_win->contentItem(), u"organiseButton"_s);
        QVERIFY(!orgBtn || !orgBtn->isVisible());
    }

    void capture_5b_shots()
    {
        const QString outDir = qEnvironmentVariable("AGENTS_5B_SHOTS_DIR");
        if (outDir.isEmpty())
            QSKIP("AGENTS_5B_SHOTS_DIR not set");
        const QString variant = qEnvironmentVariable("TAOS_THEME_VARIANT", u"dark"_s);
        QDir().mkpath(outDir);

        const QJsonArray shotLabels{
            QJsonObject{{u"id"_s, 1}, {u"text"_s, u"devices"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}},
            QJsonObject{{u"id"_s, 2}, {u"text"_s, u"ops"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 1}},
        };
        const QJsonObject shotAgentLabels{
            {u"researcher-20261101-100000"_s, QJsonArray{1}},
            {u"analyst-20261101-100000"_s, QJsonArray{2}},
            {u"ext-hidden-01"_s, QJsonArray{1}},
        };

        // 1. Desktop: labels beside name, Organise menu open, 30 hidden agents scrolling in capped footer.
        startWindow(variant, 1000, 680, {
            {u"view_labels"_s, shotLabels},
            {u"view_agent_labels"_s, shotAgentLabels},
            {u"outside_agents"_s, makeManyHidden(30)},
        });
        QVERIFY(waitFor([this] { return m_dir->hiddenCount() == 30 && m_dir->allLabels().size() == 2; }));
        m_win->setProperty("selected", u"researcher"_s);
        QQuickItem *footer = findVisibleByName(m_win->contentItem(), u"hiddenFooterButton"_s);
        if (footer)
            clickItem(m_win, footer);
        QQuickItem *orgBtn = findVisibleByName(m_win->contentItem(), u"organiseButton"_s);
        if (orgBtn)
            clickItem(m_win, orgBtn);
        QTest::mouseMove(m_win, QPoint(500, 340));
        QTest::qWait(300);
        m_win->grabWindow().save(outDir + u"/desktop-organise-hidden-"_s + variant + u".png"_s);

        // 2. Desktop: Rename sheet open.
        QQuickItem *renameChoice = findVisibleByName(m_win->contentItem(), u"organise_rename"_s);
        if (renameChoice)
            clickItem(m_win, renameChoice);
        QTest::mouseMove(m_win, QPoint(500, 340));
        QTest::qWait(300);
        m_win->grabWindow().save(outDir + u"/desktop-rename-sheet-"_s + variant + u".png"_s);
        QQuickItem *cancelRename = findVisibleByName(m_win->contentItem(), u"renameCancel"_s);
        if (cancelRename)
            clickItem(m_win, cancelRename);
        QTest::qWait(200);

        // 3. Desktop: Labels sheet open.
        openOrganiseAndPick(u"organise_labels"_s);
        QTest::mouseMove(m_win, QPoint(500, 340));
        QTest::qWait(300);
        m_win->grabWindow().save(outDir + u"/desktop-labels-sheet-"_s + variant + u".png"_s);

        // 4. Desktop: Delete label confirm dialog.
        QQuickItem *delDevices = findVisibleByName(m_win->contentItem(), u"labelDelete_devices"_s);
        if (delDevices)
            clickItem(m_win, delDevices);
        QTest::mouseMove(m_win, QPoint(500, 340));
        QTest::qWait(300);
        m_win->grabWindow().save(outDir + u"/desktop-delete-label-"_s + variant + u".png"_s);

        // 5. Phone: list with labels and Hidden (1) footer.
        startWindow(variant, 393, 873, {
            {u"view_labels"_s, shotLabels},
            {u"view_agent_labels"_s, shotAgentLabels},
            {u"directory_hidden_names"_s, QJsonArray{u"courier"_s}},
        });
        QVERIFY(waitFor([this] { return m_dir->hiddenCount() == 1 && m_dir->allLabels().size() == 2; }));
        QTest::mouseMove(m_win, QPoint(200, 400));
        QTest::qWait(300);
        m_win->grabWindow().save(outDir + u"/phone-list-"_s + variant + u".png"_s);

        // 6. Phone: Organise bottom sheet.
        m_win->setProperty("selected", u"researcher"_s);
        QTest::qWait(250);
        QQuickItem *phoneOrg = findVisibleByName(m_win->contentItem(), u"organiseButton"_s);
        if (phoneOrg)
            clickItem(m_win, phoneOrg);
        QTest::mouseMove(m_win, QPoint(200, 400));
        QTest::qWait(300);
        m_win->grabWindow().save(outDir + u"/phone-organise-"_s + variant + u".png"_s);

        // 7. Phone: Labels sheet.
        QQuickItem *phoneLabels = findVisibleByName(m_win->contentItem(), u"organise_labels"_s);
        if (phoneLabels)
            clickItem(m_win, phoneLabels);
        QTest::mouseMove(m_win, QPoint(200, 400));
        QTest::qWait(300);
        m_win->grabWindow().save(outDir + u"/phone-labels-sheet-"_s + variant + u".png"_s);

        // 8. Phone: 40-char name + 3 labels eliding cleanly without horizontal overflow.
        startWindow(variant, 393, 873, {
            {u"view_labels"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"text"_s, u"devices"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}},
                QJsonObject{{u"id"_s, 2}, {u"text"_s, u"ops"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 1}},
                QJsonObject{{u"id"_s, 3}, {u"text"_s, u"priority"_s}, {u"colour"_s, u"orange"_s}, {u"position"_s, 2}},
            }},
            {u"view_agent_labels"_s, QJsonObject{
                {u"researcher-20261101-100000"_s, QJsonArray{1, 2, 3}},
            }},
            {u"view_shown_names"_s, QJsonObject{
                {u"researcher-20261101-100000"_s, u"Very Long Research Assistant Name Number"_s},
            }},
        });
        QVERIFY(waitFor([this] { return m_dir->allLabels().size() == 3; }));
        m_win->setProperty("selected", u"researcher"_s);
        QTest::mouseMove(m_win, QPoint(200, 400));
        QTest::qWait(300);
        m_win->grabWindow().save(outDir + u"/phone-long-name-labels-"_s + variant + u".png"_s);
    }
};

QTEST_MAIN(TstAgentsViewActions)
#include "tst_agents_view_actions.moc"
