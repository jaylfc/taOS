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

static QJsonObject getJsonObject(const QString &url)
{
    QNetworkAccessManager nam;
    QNetworkReply *reply = nam.get(QNetworkRequest(QUrl(url)));
    waitFor([reply] { return reply->isFinished(); });
    const QByteArray raw = reply->readAll();
    reply->deleteLater();
    return QJsonDocument::fromJson(raw).object();
}

static int countPutLayouts(const QString &fakeUrl)
{
    int count = 0;
    for (const QJsonValue &v : getJsonArray(fakeUrl + u"/__fake/view_patches"_s)) {
        const QJsonObject o = v.toObject();
        if (o.value(u"method"_s).toString() == u"PUT"_s && o.value(u"path"_s).toString() == u"/api/agents/view/layout"_s)
            ++count;
    }
    return count;
}

static QJsonObject serverAgent(const QString &fakeUrl, const QString &agentId)
{
    const QJsonObject snap = getJsonObject(fakeUrl + u"/__fake/view_snapshot"_s);
    for (const QJsonValue &v : snap.value(u"agents"_s).toArray()) {
        const QJsonObject o = v.toObject();
        if (o.value(u"agent_id"_s).toString() == agentId)
            return o;
    }
    return {};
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

        // Let LabelsSheet enter / OrganiseMenu exit transitions settle before clicking checkboxes.
        QTest::qWait(250);
        // Click two checkboxes back-to-back while PATCH is delayed 150ms -> BOTH end up attached.
        clickItem(m_win, checkOps);
        QTest::qWait(20);
        clickItem(m_win, checkGpu);
        QVERIFY2(waitFor([this, cid] {
            const QVariantList ids = m_dir->agentLabelIds(cid);
            return ids.contains(1) && ids.contains(2);
        }), qPrintable(u"got labels=%1 err=%2"_s
                           .arg(QString::number(m_dir->agentLabelIds(cid).size()),
                                m_dir->viewActionError())));
        // Wait for server PATCHes to settle and verify both persisted.
        QTest::qWait(600);
        const QVariantList afterTwo = m_dir->agentLabelIds(cid);
        QVERIFY(afterTwo.contains(1) && afterTwo.contains(2));

        // Create a new label AND immediately tick "lab" during the 150ms POST delay -> BOTH persist.
        QVERIFY(waitFor([&] {
            checkLab = findVisibleByName(m_win->contentItem(), u"labelCheck_lab"_s);
            newField = findVisibleByName(m_win->contentItem(), u"newLabelField"_s);
            newBtn = findVisibleByName(m_win->contentItem(), u"newLabelCreate"_s);
            return checkLab && newField && newBtn;
        }));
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

    void group_crud_and_collapse_survives_reload()
    {
        const QString cid = u"researcher-20261101-100000"_s;
        startWindow(u"dark"_s, 1000, 680);
        m_dir->createGroup(u"Research"_s, u"teal"_s, QVariantList{cid});
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 1; }));
        const QVariantMap g = m_dir->groups().first().toMap();
        const int gid = g.value(u"id"_s).toInt();
        QCOMPARE(g.value(u"name"_s).toString(), u"Research"_s);
        QCOMPARE(g.value(u"colour"_s).toString(), u"teal"_s);
        QCOMPARE(g.value(u"count"_s).toInt(), 1);
        QCOMPARE(g.value(u"collapsed"_s).toBool(), false);

        m_dir->renameGroup(gid, u"Lab"_s);
        m_dir->setGroupColour(gid, u"blue"_s);
        m_dir->setGroupCollapsed(gid, true);
        QVERIFY(waitFor([this, gid] {
            if (m_dir->groups().isEmpty()) return false;
            const QVariantMap gm = m_dir->groups().first().toMap();
            return gm.value(u"id"_s).toInt() == gid
                && gm.value(u"name"_s).toString() == u"Lab"_s
                && gm.value(u"colour"_s).toString() == u"blue"_s
                && gm.value(u"collapsed"_s).toBool() == true;
        }));
        m_dir->refresh();
        QVERIFY(waitFor([this] {
            return m_dir->groups().size() == 1 && m_dir->groups().first().toMap().value(u"collapsed"_s).toBool() == true;
        }));

        m_dir->deleteGroup(gid);
        QVERIFY(waitFor([this] {
            return m_dir->groups().isEmpty() && m_dir->agent(u"researcher"_s).value(u"group_id"_s).isNull();
        }));
    }

    void agent_colour_set_and_clear()
    {
        const QString cid = u"researcher-20261101-100000"_s;
        startWindow(u"dark"_s, 1000, 680);
        m_dir->setAgentColour(cid, u"orange"_s);
        QVERIFY(waitFor([this] {
            return m_dir->agent(u"researcher"_s).value(u"colour"_s).toString() == u"orange"_s;
        }));
        m_dir->setAgentColour(cid, u""_s);
        QVERIFY(waitFor([this] {
            return m_dir->agent(u"researcher"_s).value(u"colour"_s).toString().isEmpty();
        }));
    }

    void add_and_remove_agent_group()
    {
        const QString rId = u"researcher-20261101-100000"_s;
        const QString bId = u"builder-20261101-100000"_s;
        startWindow(u"dark"_s, 1000, 680);
        m_dir->createGroup(u"Core"_s, u"blue"_s, QVariantList{rId});
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 1; }));
        const int gid = m_dir->groups().first().toMap().value(u"id"_s).toInt();

        m_dir->addAgentToGroup(bId, gid);
        QVERIFY(waitFor([this, gid] {
            return m_dir->agent(u"builder"_s).value(u"group_id"_s).toInt() == gid
                && m_dir->groups().first().toMap().value(u"count"_s).toInt() == 2;
        }));

        m_dir->removeAgentFromGroup(bId);
        QVERIFY(waitFor([this] {
            return m_dir->agent(u"builder"_s).value(u"group_id"_s).isNull()
                && m_dir->groups().first().toMap().value(u"count"_s).toInt() == 1;
        }));
    }

    void move_agent_and_group_up_down_excludes_taos()
    {
        const QString rId = u"researcher-20261101-100000"_s;
        const QString aId = u"analyst-20261101-100000"_s;
        startWindow(u"dark"_s, 1000, 680);
        m_dir->createGroup(u"First"_s, u"teal"_s, QVariantList{rId, aId});
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 1; }));
        const int g1 = m_dir->groups().first().toMap().value(u"id"_s).toInt();
        m_dir->createGroup(u"Second"_s, u"purple"_s, QVariantList{});
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 2; }));
        const int g2 = m_dir->groups().at(1).toMap().value(u"id"_s).toInt();

        QVERIFY(!m_dir->canMoveAgentUp(u"taos-agent"_s));
        QVERIFY(!m_dir->canMoveAgentDown(u"taos-agent"_s));
        QVERIFY(m_dir->canMoveAgentDown(rId));
        QVERIFY(!m_dir->canMoveAgentUp(rId));
        QVERIFY(m_dir->canMoveGroupDown(g1));
        QVERIFY(m_dir->canMoveGroupUp(g2));

        m_dir->moveAgentDown(rId);
        QVERIFY(waitFor([this] {
            return m_dir->agent(u"analyst"_s).value(u"position"_s).toInt()
                 < m_dir->agent(u"researcher"_s).value(u"position"_s).toInt();
        }));
        m_dir->moveGroupUp(g2);
        QVERIFY(waitFor([this, g2] {
            return m_dir->groups().first().toMap().value(u"id"_s).toInt() == g2;
        }));

        // Verify no PUT layout body ever included "taos-agent".
        const QJsonArray calls = getJsonArray(m_fake->url().toString() + u"/__fake/view_patches"_s);
        for (const QJsonValue &v : calls) {
            const QJsonObject c = v.toObject();
            if (c.value(u"method"_s).toString() != u"PUT"_s)
                continue;
            const QJsonObject body = c.value(u"body"_s).toObject();
            for (const QJsonValue &u : body.value(u"ungrouped"_s).toArray())
                QVERIFY(u.toString() != u"taos-agent"_s);
            for (const QJsonValue &g : body.value(u"groups"_s).toArray()) {
                for (const QJsonValue &m : g.toObject().value(u"agents"_s).toArray())
                    QVERIFY(m.toString() != u"taos-agent"_s);
            }
        }
    }

    void rename_then_move_up_chains_revision_without_409()
    {
        const QString rId = u"researcher-20261101-100000"_s;
        const QString aId = u"analyst-20261101-100000"_s;
        startWindow(u"dark"_s, 1000, 680, {{u"view_delay_ms"_s, 100}});
        m_dir->createGroup(u"Chain"_s, u"green"_s, QVariantList{aId, rId});
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 1; }));

        // Enqueue rename immediately followed by moveAgentUp while server delays 100ms.
        m_dir->renameAgent(rId, u"Chief Researcher"_s);
        m_dir->moveAgentUp(rId);
        QVERIFY(waitFor([this] {
            return m_dir->agent(u"researcher"_s).value(u"shown_name"_s).toString() == u"Chief Researcher"_s
                && m_dir->agent(u"researcher"_s).value(u"position"_s).toInt()
                 < m_dir->agent(u"analyst"_s).value(u"position"_s).toInt();
        }, 8000));
        QCOMPARE(m_dir->viewActionError(), QString());
    }

    void stale_revision_layout_409_reloads_current()
    {
        const QString rId = u"researcher-20261101-100000"_s;
        const QString aId = u"analyst-20261101-100000"_s;
        startWindow(u"dark"_s, 1000, 680);
        const int staleRev = m_dir->viewRevision();

        // Simulate another device reordering and bumping revision.
        m_fake->config({{u"external_reorder"_s, QJsonObject{{u"ungrouped"_s, QJsonArray{rId, aId}}}}});
        QTest::qWait(100);

        // Send a layout with the stale revision -> 409 reloads current and sets viewActionError.
        m_dir->putLayout(staleRev, QVariantList{}, QVariantList{aId, rId});
        QVERIFY(waitFor([this] {
            return m_dir->viewActionError().contains(u"another device"_s);
        }));
        QVERIFY(waitFor([this] {
            return m_dir->agent(u"researcher"_s).value(u"position"_s).toInt() == 0
                && m_dir->agent(u"analyst"_s).value(u"position"_s).toInt() == 1;
        }));
    }

    void incomplete_blocks_layout_503()
    {
        const QString rId = u"researcher-20261101-100000"_s;
        const QString aId = u"analyst-20261101-100000"_s;
        startWindow(u"dark"_s, 1000, 680);
        const int rev = m_dir->viewRevision();
        m_fake->config({{u"directory_incomplete"_s, QJsonArray{u"registry"_s}}});
        m_dir->putLayout(rev, QVariantList{}, QVariantList{rId, aId});
        QVERIFY(waitFor([this] {
            return !m_dir->viewActionError().isEmpty();
        }));
        QVERIFY(m_dir->viewActionError().contains(u"incomplete"_s, Qt::CaseInsensitive));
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

    void groups_ui_organise_menu_and_disabled_reason()
    {
        const QString rId = u"researcher-20261101-100000"_s;
        const QString aId = u"analyst-20261101-100000"_s;
        startWindow(u"dark"_s, 1000, 680);

        // With 0 groups: no customGroupHeader or notGroupedSection headings visible.
        QVERIFY(findVisibleByName(m_win->contentItem(), u"notGroupedSection"_s) == nullptr);

        // Create 2 groups -> headings and "Not grouped" appear in unified flatModel ListView.
        m_dir->createGroup(u"Research"_s, u"teal"_s, QVariantList{rId});
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 1; }));
        const int g1 = m_dir->groups().first().toMap().value(u"id"_s).toInt();
        m_dir->createGroup(u"Ops"_s, u"blue"_s, QVariantList{aId});
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 2; }));

        QVERIFY(waitFor([&] {
            return findVisibleByName(m_win->contentItem(), u"customGroupHeader_"_s + QString::number(g1)) != nullptr
                && findVisibleByName(m_win->contentItem(), u"notGroupedSection"_s) != nullptr;
        }));

        // Verify Accessible.name contains expanded/collapsed state on group heading.
        QQuickItem *gToggle = findVisibleByName(m_win->contentItem(), u"customGroupToggle_"_s + QString::number(g1));
        QVERIFY(gToggle != nullptr);
        QVERIFY(gToggle->property("text").toString() == u"Research"_s);

        // Open Organise menu and verify exact items (no Choose picture).
        m_win->setProperty("selected", u"researcher"_s);
        QQuickItem *orgBtn = nullptr;
        QVERIFY(waitFor([&] {
            orgBtn = findVisibleByName(m_win->contentItem(), u"organiseButton"_s);
            return orgBtn != nullptr && orgBtn->width() > 0;
        }));
        QTest::qWait(150);
        clickItem(m_win, orgBtn);
        QVERIFY(waitFor([this] {
            return findVisibleByName(m_win->contentItem(), u"organise_rename"_s) != nullptr;
        }));
        for (const QString &name : {u"organise_rename"_s, u"organise_group"_s, u"organise_labels"_s,
                                    u"organise_colour"_s, u"organise_moveUp"_s, u"organise_moveDown"_s,
                                    u"organise_hide"_s}) {
            QVERIFY2(findVisibleByName(m_win->contentItem(), name) != nullptr, qPrintable(name));
        }
        QVERIFY(findVisibleByName(m_win->contentItem(), u"organise_picture"_s) == nullptr);

        // When groupByDevice is active, reorder reason line appears.
        m_dir->setGroupByDevice(true);
        QVERIFY(waitFor([this] {
            QQuickItem *reason = findVisibleByName(m_win->contentItem(), u"organiseReorderReason"_s);
            return reason != nullptr && reason->property("text").toString().contains(u"group by device"_s);
        }));
        m_dir->setGroupByDevice(false);
        QTest::qWait(200);

        // Collapsing a group updates collapsed state on server.
        QQuickItem *toggle = nullptr;
        QVERIFY(waitFor([&] {
            toggle = findVisibleByName(m_win->contentItem(), u"customGroupToggle_"_s + QString::number(g1));
            return toggle != nullptr && toggle->width() > 0;
        }));
        clickItem(m_win, toggle);
        QVERIFY(waitFor([this, g1] {
            return m_dir->groups().first().toMap().value(u"id"_s).toInt() == g1
                && m_dir->groups().first().toMap().value(u"collapsed"_s).toBool() == true;
        }));

        // When incomplete is true, re-open OrganiseMenu and verify Add to group is disabled with waiting reason.
        m_fake->config({{u"directory_incomplete"_s, QJsonArray{u"registry"_s}}});
        m_dir->refresh();
        QVERIFY(waitFor([this] { return m_dir->isIncomplete(); }));
        QVERIFY(waitFor([&] {
            orgBtn = findVisibleByName(m_win->contentItem(), u"organiseButton"_s);
            return orgBtn != nullptr && orgBtn->width() > 0;
        }));
        clickItem(m_win, orgBtn);
        QVERIFY(waitFor([&] {
            QQuickItem *grp = findVisibleByName(m_win->contentItem(), u"organise_group"_s);
            QQuickItem *reason = findVisibleByName(m_win->contentItem(), u"organiseReorderReason"_s);
            return grp && !grp->isEnabled() && reason && reason->property("text").toString().contains(u"Waiting"_s);
        }));
    }

    void move_up_twice_and_add_then_move_compose_cleanly()
    {
        const QString aId = u"analyst-20261101-100000"_s;
        const QString bId = u"builder-20261101-100000"_s;
        const QString rId = u"researcher-20261101-100000"_s;
        const QString cId = u"courier-20261101-100000"_s;
        startWindow(u"dark"_s, 1000, 680, {{u"view_delay_ms"_s, 150}});
        m_dir->createGroup(u"TeamA"_s, u"teal"_s, QVariantList{aId, bId, rId});
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 1; }));
        const int gid = m_dir->groups().first().toMap().value(u"id"_s).toInt();

        // Move researcher up TWICE back-to-back while server delays 150ms -> lands at position 0!
        m_dir->moveAgentUp(rId);
        m_dir->moveAgentUp(rId);
        QVERIFY(waitFor([this] {
            return m_dir->agent(u"researcher"_s).value(u"position"_s).toInt() == 0;
        }, 8000));
        QTest::qWait(400);
        m_dir->refresh();
        QVERIFY(waitFor([this] {
            return m_dir->agent(u"researcher"_s).value(u"position"_s).toInt() == 0;
        }));

        // Add courier to group AND immediately move it up -> stays in group and moves above builder!
        m_dir->addAgentToGroup(cId, gid);
        m_dir->moveAgentUp(cId);
        QVERIFY(waitFor([this, gid] {
            return m_dir->agent(u"courier"_s).value(u"group_id"_s).toInt() == gid
                && m_dir->agent(u"courier"_s).value(u"position"_s).toInt()
                 < m_dir->agent(u"builder"_s).value(u"position"_s).toInt();
        }, 8000));
    }

    void external_revision_bump_during_rename_drops_queued_layout_like_409()
    {
        const QString rId = u"researcher-20261101-100000"_s;
        const QString aId = u"analyst-20261101-100000"_s;
        startWindow(u"dark"_s, 1000, 680, {{u"view_delay_ms"_s, 150}});
        m_dir->createGroup(u"G"_s, u"blue"_s, QVariantList{aId, rId});
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 1; }));

        // Bump revision on server when the rename PATCH lands so newRev != revBefore + 1.
        m_fake->config({{u"bump_rev_on_next_patch"_s, true}});
        m_dir->renameAgent(rId, u"Lead"_s);
        m_dir->moveAgentUp(rId);

        QVERIFY(waitFor([this] {
            return m_dir->viewActionError().contains(u"another device"_s);
        }, 8000));
        // Server order was NOT overwritten: analyst stays before researcher.
        QVERIFY(waitFor([this] {
            return m_dir->agent(u"analyst"_s).value(u"position"_s).toInt()
                 < m_dir->agent(u"researcher"_s).value(u"position"_s).toInt();
        }));
    }

    void focus_survives_polls_and_keyboard_walks_headings_and_skips_folded()
    {
        const QString rId = u"researcher-20261101-100000"_s;
        const QString aId = u"analyst-20261101-100000"_s;
        startWindow(u"dark"_s, 1000, 680, {
            {u"view_groups"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"name"_s, u"Research"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}, {u"collapsed"_s, false}},
                QJsonObject{{u"id"_s, 2}, {u"name"_s, u"Ops"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 1}, {u"collapsed"_s, true}},
            }},
            {u"view_group_ids"_s, QJsonObject{{rId, 1}, {aId, 2}}},
            {u"view_positions"_s, QJsonObject{{rId, 0}, {aId, 1}}},
        });
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 2; }));

        // Focus researcher row and run 2 refreshes -> exact same QQuickItem* keeps activeFocus!
        QQuickItem *row = nullptr;
        QVERIFY(waitFor([&] {
            row = findAgentRow(m_win->contentItem(), u"researcher"_s);
            return row != nullptr && row->isVisible();
        }));
        row->forceActiveFocus(Qt::TabFocusReason);
        QQuickItem *focusedBefore = m_win->activeFocusItem();
        QVERIFY(focusedBefore != nullptr);
        m_dir->refresh();
        QTest::qWait(200);
        m_dir->refresh();
        QTest::qWait(200);
        QCOMPARE(m_win->activeFocusItem(), focusedBefore);

        // Folded Ops group hides analyst from flatModel!
        bool analystPresent = false;
        const int n = m_dir->flatModel()->rowCount();
        for (int i = 0; i < n; ++i) {
            const QModelIndex idx = m_dir->flatModel()->index(i, 0);
            if (idx.data(AgentListModel::NameRole).toString() == u"analyst"_s)
                analystPresent = true;
        }
        QVERIFY(!analystPresent);

        // Real keyboard walk (Down / Up) over heading -> row -> folded Ops heading -> Not grouped heading.
        QQuickItem *g1Toggle = findVisibleByName(m_win->contentItem(), u"customGroupToggle_1"_s);
        QVERIFY(g1Toggle != nullptr);
        QQuickItem *listView = findVisibleByName(m_win->contentItem(), u"agentList"_s);
        QVERIFY(listView != nullptr);
        listView->setProperty("currentIndex", 0); // Research heading
        g1Toggle->forceActiveFocus(Qt::TabFocusReason);
        QCOMPARE(m_win->activeFocusItem()->objectName(), u"customGroupToggle_1"_s);
        QTest::keyClick(m_win, Qt::Key_Down);
        QTest::qWait(50);
        QVERIFY(m_win->activeFocusItem() != nullptr);
        QCOMPARE(m_win->activeFocusItem()->property("agentName").toString(), u"researcher"_s);
        QTest::keyClick(m_win, Qt::Key_Down);
        QTest::qWait(50);
        QCOMPARE(m_win->activeFocusItem()->objectName(), u"customGroupToggle_2"_s); // Ops (folded)
        QTest::keyClick(m_win, Qt::Key_Down);
        QTest::qWait(50);
        // Folded analyst is skipped: lands straight on "Not grouped" heading.
        QCOMPARE(m_win->activeFocusItem()->objectName(), u"notGroupedToggle"_s);
        QTest::keyClick(m_win, Qt::Key_Up);
        QTest::qWait(50);
        QCOMPARE(m_win->activeFocusItem()->objectName(), u"customGroupToggle_2"_s);
        QTest::keyClick(m_win, Qt::Key_Up);
        QTest::qWait(50);
        QCOMPARE(m_win->activeFocusItem()->property("agentName").toString(), u"researcher"_s);

        // Persist notGroupedCollapsed via QSettings across a new AgentDirectory instance.
        m_dir->setNotGroupedCollapsed(true);
        QCOMPARE(m_dir->notGroupedCollapsed(), true);
        AgentDirectory fresh;
        QCOMPARE(fresh.notGroupedCollapsed(), true);
        m_dir->setNotGroupedCollapsed(false);
    }

    void foreign_order_survives_rename_then_move_before_refresh()
    {
        const QString rId = u"researcher-20261101-100000"_s;
        const QString aId = u"analyst-20261101-100000"_s;
        const QString bId = u"builder-20261101-100000"_s;
        startWindow(u"dark"_s, 1000, 680);

        // Foreign device reorders [builder, researcher, analyst] before our rename lands.
        m_fake->config({
            {u"external_reorder"_s, QJsonObject{{u"ungrouped"_s, QJsonArray{bId, rId, aId}}}},
            {u"dir_delay_ms"_s, 400},
        });
        // Rename answers with the full snapshot containing the foreign order (no layout queued).
        m_dir->renameAgent(rId, u"Lead Researcher"_s);
        QVERIFY(waitFor([this] {
            return m_dir->agent(u"researcher"_s).value(u"shown_name"_s).toString() == u"Lead Researcher"_s;
        }, 6000));
        // BEFORE the delayed directory refresh completes, move analyst up once:
        // base order must already be [builder, researcher, analyst] -> [builder, analyst, researcher].
        m_dir->moveAgentUp(aId);
        m_fake->config({{u"dir_delay_ms"_s, 0}});
        QVERIFY(waitFor([this] {
            return m_dir->agent(u"builder"_s).value(u"position"_s).toInt()
                 < m_dir->agent(u"analyst"_s).value(u"position"_s).toInt()
                && m_dir->agent(u"analyst"_s).value(u"position"_s).toInt()
                 < m_dir->agent(u"researcher"_s).value(u"position"_s).toInt();
        }, 8000));
    }

    void create_group_with_agent_then_move_other_keeps_agent_in_group()
    {
        const QString aId = u"analyst-20261101-100000"_s;
        const QString rId = u"researcher-20261101-100000"_s;
        const QString base = m_fake->url().toString();
        startWindow(u"dark"_s, 1000, 680);

        const int putsBefore = countPutLayouts(base);
        m_fake->config({{u"dir_delay_ms"_s, 400}});
        m_dir->createGroup(u"Squad"_s, u"teal"_s, QVariantList{aId});
        QVERIFY(waitFor([this] {
            return m_dir->groups().size() == 1 && m_dir->groups().first().toMap().value(u"name"_s).toString() == u"Squad"_s;
        }, 6000));
        const int squadId = m_dir->groups().first().toMap().value(u"id"_s).toInt();
        // Right after createGroup's 200 answer (before directory refresh completes), move researcher (not at index 0!).
        m_dir->moveAgentUp(rId);
        QVERIFY(waitFor([&] { return countPutLayouts(base) == putsBefore + 1; }, 6000));
        m_fake->config({{u"dir_delay_ms"_s, 0}});
        const QJsonObject srvA = serverAgent(base, aId);
        const QJsonObject srvR = serverAgent(base, rId);
        QCOMPARE(srvA.value(u"group_id"_s).toInt(), squadId);
        QVERIFY(srvR.value(u"position"_s).toInt() >= 0);
    }

    void move_up_then_create_group_then_move_keeps_agent_in_group_on_server()
    {
        const QString aId = u"analyst-20261101-100000"_s;
        const QString bId = u"builder-20261101-100000"_s;
        const QString base = m_fake->url().toString();
        startWindow(u"dark"_s, 1000, 680, {{u"view_delay_ms"_s, 150}, {u"dir_delay_ms"_s, 500}});

        // Queue moveAgentUp(B) + createGroup("Squad", "teal", [A]) at once.
        m_dir->moveAgentUp(bId);
        m_dir->createGroup(u"Squad"_s, u"teal"_s, QVariantList{aId});

        // Wait until createGroup's 200 answer has bumped server revision past the initial layout PUT.
        QVERIFY(waitFor([&] {
            const QJsonObject snap = getJsonObject(base + u"/__fake/view_snapshot"_s);
            return snap.value(u"groups"_s).toArray().size() == 1;
        }, 6000));
        const int squadId = getJsonObject(base + u"/__fake/view_snapshot"_s)
                                .value(u"groups"_s).toArray().first().toObject().value(u"id"_s).toInt();
        const int putsAfterCreate = countPutLayouts(base);
        // Right after createGroup's 200 (before the delayed directory read completes), call moveAgentDown(B).
        QTest::qWait(40);
        m_dir->moveAgentDown(bId);
        QVERIFY2(waitFor([&] { return countPutLayouts(base) == putsAfterCreate + 1; }, 4000),
                 "second moveAgentDown did not send PUT /api/agents/view/layout");
        const QJsonObject srvA = serverAgent(base, aId);
        QVERIFY2(srvA.value(u"group_id"_s).toInt() == squadId,
                 qPrintable(u"expected analyst in Squad (%1), got group_id=%2"_s
                                .arg(squadId).arg(srvA.value(u"group_id"_s).toVariant().toString())));
    }

    void move_up_then_rename_with_foreign_order_then_move_uses_foreign_base()
    {
        const QString rId = u"researcher-20261101-100000"_s;
        const QString aId = u"analyst-20261101-100000"_s;
        const QString bId = u"builder-20261101-100000"_s;
        const QString base = m_fake->url().toString();
        startWindow(u"dark"_s, 1000, 680, {{u"view_delay_ms"_s, 150}, {u"dir_delay_ms"_s, 500}});

        // Queue moveAgentUp(bId) + renameAgent(rId) at once.
        m_dir->moveAgentUp(bId);
        // Wait for moveAgentUp(bId) to finish on the server, THEN inject foreign reorder before rename lands.
        m_dir->renameAgent(rId, u"Lead Researcher"_s);
        QTest::qWait(200);
        m_fake->config({{u"external_reorder"_s, QJsonObject{{u"ungrouped"_s, QJsonArray{bId, rId, aId}}}}});

        // Wait until rename has completed on the server (still before delayed directory read finishes).
        QVERIFY(waitFor([&] {
            return serverAgent(base, rId).value(u"shown_name"_s).toString() == u"Lead Researcher"_s;
        }, 6000));
        QTest::qWait(40);
        const int putsBefore = countPutLayouts(base);
        const int revBeforeMove = getJsonObject(base + u"/__fake/view_snapshot"_s).value(u"revision"_s).toInt();
        // Now move analyst up once: must use foreign order [b, r, a] -> [b, a, r]!
        m_dir->moveAgentUp(aId);
        QVERIFY2(waitFor([&] {
            return countPutLayouts(base) == putsBefore + 1
                && getJsonObject(base + u"/__fake/view_snapshot"_s).value(u"revision"_s).toInt() > revBeforeMove;
        }, 4000),
                 "moveAgentUp after rename did not complete PUT /api/agents/view/layout");
        const int posB = serverAgent(base, bId).value(u"position"_s).toInt();
        const int posA = serverAgent(base, aId).value(u"position"_s).toInt();
        const int posR = serverAgent(base, rId).value(u"position"_s).toInt();
        QVERIFY2(posB < posA && posA < posR,
                 qPrintable(u"expected b < a < r on server, got b=%1 a=%2 r=%3"_s.arg(posB).arg(posA).arg(posR)));
    }

    void stale_directory_read_started_before_write_dropped_whole()
    {
        const QString rId = u"researcher-20261101-100000"_s;
        startWindow(u"dark"_s, 1000, 680);
        const int initialRev = m_dir->viewRevision();

        // Start a slow directory read (350ms).
        m_fake->config({{u"dir_delay_ms"_s, 350}});
        m_dir->refresh();
        QTest::qWait(40);

        // Perform a write while the stale directory read is still in flight.
        m_fake->config({{u"dir_delay_ms"_s, 0}});
        m_dir->renameAgent(rId, u"Fresh Name"_s);
        QVERIFY(waitFor([this, initialRev] {
            return m_dir->viewRevision() > initialRev
                && m_dir->agent(u"researcher"_s).value(u"shown_name"_s).toString() == u"Fresh Name"_s;
        }, 6000));
        const int afterWriteRev = m_dir->viewRevision();

        // Wait past the slow read completing: neither revision nor shown_name may roll back!
        QTest::qWait(500);
        QVERIFY(m_dir->viewRevision() >= afterWriteRev);
        QCOMPARE(m_dir->agent(u"researcher"_s).value(u"shown_name"_s).toString(), u"Fresh Name"_s);
    }

    void real_touch_tap_group_more_opens_menu_without_folding()
    {
        const QString rId = u"researcher-20261101-100000"_s;
        const QString aId = u"analyst-20261101-100000"_s;
        startWindow(u"dark"_s, 393, 873, {
            {u"view_groups"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"name"_s, u"Research"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}, {u"collapsed"_s, false}},
                QJsonObject{{u"id"_s, 2}, {u"name"_s, u"Ops"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 1}, {u"collapsed"_s, false}},
            }},
            {u"view_group_ids"_s, QJsonObject{{rId, 1}, {aId, 2}}},
            {u"view_positions"_s, QJsonObject{{rId, 0}, {aId, 1}}},
        });
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 2; }));
        QQuickItem *moreBtn = nullptr;
        QVERIFY(waitFor([&] {
            moreBtn = findVisibleByName(m_win->contentItem(), u"customGroupMore_1"_s);
            return moreBtn != nullptr;
        }));
        const QPoint pt = moreBtn->mapToScene(QPointF(moreBtn->width() * 0.5, moreBtn->height() * 0.5)).toPoint();
        QObject *groupMenu = m_win->findChild<QObject *>(u"groupMenu"_s);
        QVERIFY(groupMenu);

        std::unique_ptr<QPointingDevice> touch(QTest::createTouchDevice());
        QTest::touchEvent(m_win, touch.get()).press(0, pt, m_win);
        QTest::qWait(40);
        QTest::touchEvent(m_win, touch.get()).release(0, pt, m_win);

        QVERIFY2(waitFor([groupMenu] { return groupMenu->property("visible").toBool(); }, 1500),
                 "touch tap on customGroupMore_1 did not open groupMenu");
        QTest::qWait(150);
        const bool collapsed = m_dir->groups().first().toMap().value(u"collapsed"_s).toBool();
        QVERIFY2(!collapsed, "group 1 folded when tapping its ... button!");
    }

    void real_touch_fast_swipe_has_momentum_after_release()
    {
        QJsonArray outside;
        QJsonObject groupIds;
        QJsonObject positions;
        for (int i = 0; i < 60; ++i) {
            const QString id = u"mom-%1"_s.arg(i, 2, 10, QLatin1Char('0'));
            const int gid = (i / 20) + 1;
            outside.append(QJsonObject{
                {u"id"_s, id}, {u"handle"_s, u"@"_s + id}, {u"display_name"_s, u"Mom "_s + QString::number(i)},
                {u"shown_name"_s, u"Mom "_s + QString::number(i)}, {u"origin"_s, u"external"_s},
                {u"deployed"_s, false}, {u"state"_s, u"online"_s}, {u"status"_s, u"active"_s},
            });
            groupIds.insert(id, gid);
            positions.insert(id, i % 20);
        }
        const QString base = m_fake->url().toString();
        startWindow(u"dark"_s, 393, 873, {
            {u"outside_agents"_s, outside},
            {u"view_groups"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"name"_s, u"Alpha"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}, {u"collapsed"_s, false}},
                QJsonObject{{u"id"_s, 2}, {u"name"_s, u"Beta"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 1}, {u"collapsed"_s, false}},
                QJsonObject{{u"id"_s, 3}, {u"name"_s, u"Gamma"_s}, {u"colour"_s, u"orange"_s}, {u"position"_s, 2}, {u"collapsed"_s, false}},
            }},
            {u"view_group_ids"_s, groupIds},
            {u"view_positions"_s, positions},
        });
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 3 && m_dir->totalCount() >= 60; }));
        QQuickItem *agentList = findVisibleByName(m_win->contentItem(), u"agentList"_s);
        QVERIFY(agentList);
        const QPoint startPt = agentList->mapToScene(QPointF(agentList->width() * 0.5, agentList->height() * 0.75)).toPoint();
        const int putsBefore = countPutLayouts(base);
        const QString selBefore = m_win->property("selected").toString();

        std::unique_ptr<QPointingDevice> touch(QTest::createTouchDevice());
        QTest::touchEvent(m_win, touch.get()).press(0, startPt, m_win);
        for (int dy = 25; dy <= 200; dy += 25) {
            QTest::touchEvent(m_win, touch.get()).move(0, QPoint(startPt.x(), startPt.y() - dy), m_win);
            QTest::qWait(8);
        }
        QTest::touchEvent(m_win, touch.get()).release(0, QPoint(startPt.x(), startPt.y() - 200), m_win);
        const double atRelease = agentList->property("contentY").toDouble();
        QTest::qWait(250);
        const double afterRelease = agentList->property("contentY").toDouble();
        QVERIFY2(afterRelease > atRelease + 5.0,
                 qPrintable(u"no momentum after release: atRelease=%1 afterRelease=%2"_s
                                .arg(atRelease).arg(afterRelease)));
        QCOMPARE(countPutLayouts(base), putsBefore);
        QCOMPARE(m_win->property("selected").toString(), selBefore);
    }

    void real_touch_tap_device_heading_folds_device()
    {
        startWindow(u"dark"_s, 393, 873);
        QVERIFY(waitFor([this] { return m_dir->totalCount() >= 3; }));
        m_dir->setGroupByDevice(true);
        QQuickItem *devHead = nullptr;
        QVERIFY(waitFor([&] {
            devHead = findVisibleByName(m_win->contentItem(), u"deviceGroup"_s);
            return devHead != nullptr;
        }));
        QVERIFY(devHead->property("open").toBool());
        const QPoint pt = devHead->mapToScene(QPointF(devHead->width() * 0.5, devHead->height() * 0.5)).toPoint();

        std::unique_ptr<QPointingDevice> touch(QTest::createTouchDevice());
        QTest::touchEvent(m_win, touch.get()).press(0, pt, m_win);
        QTest::qWait(40);
        QTest::touchEvent(m_win, touch.get()).release(0, pt, m_win);

        QVERIFY2(waitFor([devHead] { return !devHead->property("open").toBool(); }, 1500),
                 "touch tap on device heading did not fold device group");
    }

    void real_touch_hold_then_move_with_filter_opens_no_menu()
    {
        const QString rId = u"researcher-20261101-100000"_s;
        const QString aId = u"analyst-20261101-100000"_s;
        startWindow(u"dark"_s, 393, 873, {
            {u"view_groups"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"name"_s, u"Research"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}, {u"collapsed"_s, false}},
                QJsonObject{{u"id"_s, 2}, {u"name"_s, u"Ops"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 1}, {u"collapsed"_s, false}},
            }},
            {u"view_group_ids"_s, QJsonObject{{rId, 1}, {aId, 2}}},
            {u"view_positions"_s, QJsonObject{{rId, 0}, {aId, 1}}},
        });
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 2; }));
        m_dir->setFilterText(u"res"_s);
        QQuickItem *agentList = findVisibleByName(m_win->contentItem(), u"agentList"_s);
        QVERIFY(agentList);
        QQuickItem *srcItem = nullptr;
        QVERIFY(waitFor([&] {
            const int n = agentList->property("count").toInt();
            for (int i = 0; i < n; ++i) {
                QQuickItem *it = nullptr;
                QMetaObject::invokeMethod(agentList, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, it), Q_ARG(int, i));
                if (it && it->property("name").toString() == u"researcher"_s) {
                    srcItem = it;
                    return true;
                }
            }
            return false;
        }));
        const QPoint startPt = srcItem->mapToScene(QPointF(srcItem->width() * 0.5, srcItem->height() * 0.5)).toPoint();
        QObject *agentMenu = m_win->findChild<QObject *>(u"agentMenu"_s);
        QVERIFY(agentMenu);

        std::unique_ptr<QPointingDevice> touch(QTest::createTouchDevice());
        QTest::touchEvent(m_win, touch.get()).press(0, startPt, m_win);
        QTest::qWait(450);
        for (int dy = 6; dy <= 30; dy += 6) {
            QTest::touchEvent(m_win, touch.get()).move(0, QPoint(startPt.x(), startPt.y() + dy), m_win);
            QTest::qWait(15);
        }
        QTest::touchEvent(m_win, touch.get()).release(0, QPoint(startPt.x(), startPt.y() + 30), m_win);
        QTest::qWait(200);
        QVERIFY2(!agentMenu->property("visible").toBool(),
                 "touch hold + move with active filter opened menu!");
    }

    void real_touch_escape_mid_drag_then_move_and_lift_no_jump_no_select()
    {
        const QString rId = u"researcher-20261101-100000"_s;
        const QString aId = u"analyst-20261101-100000"_s;
        const QString base = m_fake->url().toString();
        startWindow(u"dark"_s, 393, 873, {
            {u"view_groups"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"name"_s, u"Research"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}, {u"collapsed"_s, false}},
                QJsonObject{{u"id"_s, 2}, {u"name"_s, u"Ops"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 1}, {u"collapsed"_s, false}},
            }},
            {u"view_group_ids"_s, QJsonObject{{rId, 1}, {aId, 2}}},
            {u"view_positions"_s, QJsonObject{{rId, 0}, {aId, 1}}},
        });
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 2; }));
        QQuickItem *agentList = findVisibleByName(m_win->contentItem(), u"agentList"_s);
        QVERIFY(agentList);
        QQuickItem *srcItem = nullptr;
        QVERIFY(waitFor([&] {
            QMetaObject::invokeMethod(agentList, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, srcItem), Q_ARG(int, 1));
            return srcItem != nullptr;
        }));
        const QPoint startPt = srcItem->mapToScene(QPointF(srcItem->width() * 0.5, srcItem->height() * 0.5)).toPoint();
        const int putsBefore = countPutLayouts(base);
        const QString selBefore = m_win->property("selected").toString();
        const double cyBefore = agentList->property("contentY").toDouble();
        QObject *agentMenu = m_win->findChild<QObject *>(u"agentMenu"_s);
        QVERIFY(agentMenu);

        std::unique_ptr<QPointingDevice> touch(QTest::createTouchDevice());
        QTest::touchEvent(m_win, touch.get()).press(0, startPt, m_win);
        QTest::qWait(500);
        for (int dy = 6; dy <= 24; dy += 6) {
            QTest::touchEvent(m_win, touch.get()).move(0, QPoint(startPt.x(), startPt.y() + dy), m_win);
            QTest::qWait(15);
        }
        QVERIFY2(waitFor([this] { return m_dir->isDragging(); }, 1000), "touch drag did not start");

        // Escape cancels drag while finger is STILL DOWN.
        QTest::keyClick(m_win, Qt::Key_Escape);
        QVERIFY2(!m_dir->isDragging(), "Escape did not cancel drag!");

        // Move finger 40px and lift: no contentY jump, no selection, no menu, no PUT.
        for (int dy = 34; dy <= 64; dy += 10) {
            QTest::touchEvent(m_win, touch.get()).move(0, QPoint(startPt.x(), startPt.y() + dy), m_win);
            QTest::qWait(15);
        }
        QTest::touchEvent(m_win, touch.get()).release(0, QPoint(startPt.x(), startPt.y() + 64), m_win);
        QTest::qWait(200);
        QCOMPARE(agentList->property("contentY").toDouble(), cyBefore);
        QCOMPARE(m_win->property("selected").toString(), selBefore);
        QVERIFY(!agentMenu->property("visible").toBool());
        QCOMPARE(countPutLayouts(base), putsBefore);
    }

    void real_mouse_drag_60_agents_edge_scroll_destroys_source_row()
    {
        QJsonArray outside;
        QJsonObject groupIds;
        QJsonObject positions;
        for (int i = 0; i < 60; ++i) {
            const QString id = u"mbot-%1"_s.arg(i, 2, 10, QLatin1Char('0'));
            const int gid = (i / 20) + 1;
            outside.append(QJsonObject{
                {u"id"_s, id}, {u"handle"_s, u"@"_s + id}, {u"display_name"_s, u"MBot "_s + QString::number(i)},
                {u"shown_name"_s, u"MBot "_s + QString::number(i)}, {u"origin"_s, u"external"_s},
                {u"deployed"_s, false}, {u"state"_s, u"online"_s}, {u"status"_s, u"active"_s},
            });
            groupIds.insert(id, gid);
            positions.insert(id, i % 20);
        }
        const QString base = m_fake->url().toString();
        startWindow(u"dark"_s, 1000, 680, {
            {u"outside_agents"_s, outside},
            {u"view_groups"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"name"_s, u"Alpha"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}, {u"collapsed"_s, false}},
                QJsonObject{{u"id"_s, 2}, {u"name"_s, u"Beta"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 1}, {u"collapsed"_s, false}},
                QJsonObject{{u"id"_s, 3}, {u"name"_s, u"Gamma"_s}, {u"colour"_s, u"orange"_s}, {u"position"_s, 2}, {u"collapsed"_s, false}},
            }},
            {u"view_group_ids"_s, groupIds},
            {u"view_positions"_s, positions},
        });
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 3 && m_dir->totalCount() >= 60; }));
        QQuickItem *agentList = findVisibleByName(m_win->contentItem(), u"agentList"_s);
        QVERIFY(agentList);
        // Find row 1 (mbot-00, right below Alpha heading at index 0).
        QQuickItem *srcItem = nullptr;
        QVERIFY(waitFor([&] {
            QMetaObject::invokeMethod(agentList, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, srcItem), Q_ARG(int, 1));
            return srcItem != nullptr;
        }));
        const QPoint startPt = srcItem->mapToScene(QPointF(srcItem->width() * 0.5, srcItem->height() * 0.5)).toPoint();
        const QPoint edgePt = agentList->mapToScene(QPointF(agentList->width() * 0.5, agentList->height() - 10.0)).toPoint();
        const int putsBefore = countPutLayouts(base);

        // Real mouse press -> drag to bottom edge -> wait until Gamma is in view AND source row 1 delegate is destroyed.
        QTest::mousePress(m_win, Qt::LeftButton, Qt::NoModifier, startPt);
        for (int s = 1; s <= 12; ++s) {
            const QPoint p(startPt.x(), startPt.y() + (edgePt.y() - startPt.y()) * s / 12);
            QMouseEvent mv(QEvent::MouseMove, QPointF(p), QPointF(p), Qt::NoButton, Qt::LeftButton, Qt::NoModifier);
            QCoreApplication::sendEvent(m_win, &mv);
            QTest::qWait(10);
        }
        QVERIFY2(waitFor([this] { return m_dir->isDragging(); }, 1000), "real mouse drag did not start");
        const bool scrolled = waitFor([agentList] {
            QQuickItem *srcNow = nullptr;
            QMetaObject::invokeMethod(agentList, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, srcNow), Q_ARG(int, 1));
            if (srcNow != nullptr)
                return false;
            const QPointF listTopLeft = agentList->mapToScene(QPointF(0, 0));
            const qreal listBottom = listTopLeft.y() + agentList->height();
            const int gn = agentList->property("count").toInt();
            for (int i = 0; i < gn; ++i) {
                QQuickItem *it = nullptr;
                QMetaObject::invokeMethod(agentList, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, it), Q_ARG(int, i));
                if (it && it->property("name").toString().startsWith(u"mbot-5"_s)) {
                    const QPointF c = it->mapToScene(QPointF(it->width() * 0.5, it->height() * 0.5));
                    if (c.y() > listTopLeft.y() + 10 && c.y() < listBottom - 10)
                        return true;
                }
            }
            return false;
        }, 5000);
        QVERIFY2(scrolled, "edge scroll did not destroy source row 1 and reach last group");

        // Move onto a visible Gamma row (mbot-5x) strictly inside the viewport and release.
        const QPointF listTopLeft = agentList->mapToScene(QPointF(0, 0));
        const qreal listBottom = listTopLeft.y() + agentList->height();
        QQuickItem *gammaItem = nullptr;
        const int gn = agentList->property("count").toInt();
        for (int i = 0; i < gn; ++i) {
            QQuickItem *it = nullptr;
            QMetaObject::invokeMethod(agentList, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, it), Q_ARG(int, i));
            if (it && it->property("name").toString().startsWith(u"mbot-5"_s)) {
                const QPointF c = it->mapToScene(QPointF(it->width() * 0.5, it->height() * 0.5));
                if (c.y() > listTopLeft.y() + 10 && c.y() < listBottom - 10) {
                    gammaItem = it;
                    break;
                }
            }
        }
        QVERIFY(gammaItem);
        const QPoint dropPt = gammaItem->mapToScene(QPointF(gammaItem->width() * 0.5, gammaItem->height() * 0.5)).toPoint();
        QMouseEvent mvDrop(QEvent::MouseMove, QPointF(dropPt), QPointF(dropPt), Qt::NoButton, Qt::LeftButton, Qt::NoModifier);
        QCoreApplication::sendEvent(m_win, &mvDrop);
        QTest::qWait(30);
        QTest::mouseRelease(m_win, Qt::LeftButton, Qt::NoModifier, dropPt);

        QVERIFY2(waitFor([&] { return !m_dir->isDragging() && countPutLayouts(base) == putsBefore + 1; }, 4000),
                 "real mouse drop after source row destroyed did not send PUT");
        const int srvGid = serverAgent(base, u"mbot-00"_s).value(u"group_id"_s).toInt();
        QVERIFY2(srvGid == 3, qPrintable(u"expected mbot-00 in group 3 (Gamma), got group_id=%1"_s.arg(srvGid)));
        // Next poll applies cleanly.
        const int revBefore = m_dir->viewRevision();
        m_fake->config({{u"external_reorder"_s, QJsonObject{{u"ungrouped"_s, QJsonArray{u"mbot-01"_s}}}}});
        m_dir->refresh();
        QVERIFY(waitFor([this, revBefore] { return m_dir->viewRevision() > revBefore; }, 3000));
    }

    void real_touch_hold_drag_60_agents_edge_scroll_destroys_source_row()
    {
        QJsonArray outside;
        QJsonObject groupIds;
        QJsonObject positions;
        for (int i = 0; i < 60; ++i) {
            const QString id = u"tbot-%1"_s.arg(i, 2, 10, QLatin1Char('0'));
            const int gid = (i / 20) + 1;
            outside.append(QJsonObject{
                {u"id"_s, id}, {u"handle"_s, u"@"_s + id}, {u"display_name"_s, u"TBot "_s + QString::number(i)},
                {u"shown_name"_s, u"TBot "_s + QString::number(i)}, {u"origin"_s, u"external"_s},
                {u"deployed"_s, false}, {u"state"_s, u"online"_s}, {u"status"_s, u"active"_s},
            });
            groupIds.insert(id, gid);
            positions.insert(id, i % 20);
        }
        const QString base = m_fake->url().toString();
        startWindow(u"dark"_s, 393, 873, {
            {u"outside_agents"_s, outside},
            {u"view_groups"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"name"_s, u"Alpha"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}, {u"collapsed"_s, false}},
                QJsonObject{{u"id"_s, 2}, {u"name"_s, u"Beta"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 1}, {u"collapsed"_s, false}},
                QJsonObject{{u"id"_s, 3}, {u"name"_s, u"Gamma"_s}, {u"colour"_s, u"orange"_s}, {u"position"_s, 2}, {u"collapsed"_s, false}},
            }},
            {u"view_group_ids"_s, groupIds},
            {u"view_positions"_s, positions},
        });
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 3 && m_dir->totalCount() >= 60; }));
        QQuickItem *agentList = findVisibleByName(m_win->contentItem(), u"agentList"_s);
        QVERIFY(agentList);
        QQuickItem *srcItem = nullptr;
        QVERIFY(waitFor([&] {
            QMetaObject::invokeMethod(agentList, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, srcItem), Q_ARG(int, 1));
            return srcItem != nullptr;
        }));
        const QPoint startPt = srcItem->mapToScene(QPointF(srcItem->width() * 0.5, srcItem->height() * 0.5)).toPoint();
        const QPoint edgePt = agentList->mapToScene(QPointF(agentList->width() * 0.5, agentList->height() - 10.0)).toPoint();
        const int putsBefore = countPutLayouts(base);

        std::unique_ptr<QPointingDevice> touch(QTest::createTouchDevice());
        QTest::touchEvent(m_win, touch.get()).press(0, startPt, m_win);
        QTest::qWait(500);
        for (int s = 1; s <= 12; ++s) {
            const QPoint p(startPt.x(), startPt.y() + (edgePt.y() - startPt.y()) * s / 12);
            QTest::touchEvent(m_win, touch.get()).move(0, p, m_win);
            QTest::qWait(10);
        }
        QVERIFY2(waitFor([this] { return m_dir->isDragging(); }, 1000), "real touch hold+drag did not start");
        const bool scrolled = waitFor([agentList] {
            QQuickItem *srcNow = nullptr;
            QMetaObject::invokeMethod(agentList, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, srcNow), Q_ARG(int, 1));
            if (srcNow != nullptr)
                return false;
            const QPointF listTopLeft = agentList->mapToScene(QPointF(0, 0));
            const qreal listBottom = listTopLeft.y() + agentList->height();
            const int gn = agentList->property("count").toInt();
            for (int i = 0; i < gn; ++i) {
                QQuickItem *it = nullptr;
                QMetaObject::invokeMethod(agentList, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, it), Q_ARG(int, i));
                if (it && it->property("name").toString().startsWith(u"tbot-5"_s)) {
                    const QPointF c = it->mapToScene(QPointF(it->width() * 0.5, it->height() * 0.5));
                    if (c.y() > listTopLeft.y() + 10 && c.y() < listBottom - 10)
                        return true;
                }
            }
            return false;
        }, 6000);
        QVERIFY2(scrolled, "touch edge scroll did not destroy source row 1 and reach last group");

        const QPointF listTopLeft = agentList->mapToScene(QPointF(0, 0));
        const qreal listBottom = listTopLeft.y() + agentList->height();
        QQuickItem *gammaItem = nullptr;
        const int gn = agentList->property("count").toInt();
        for (int i = 0; i < gn; ++i) {
            QQuickItem *it = nullptr;
            QMetaObject::invokeMethod(agentList, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, it), Q_ARG(int, i));
            if (it && it->property("name").toString().startsWith(u"tbot-5"_s)) {
                const QPointF c = it->mapToScene(QPointF(it->width() * 0.5, it->height() * 0.5));
                if (c.y() > listTopLeft.y() + 10 && c.y() < listBottom - 10) {
                    gammaItem = it;
                    break;
                }
            }
        }
        QVERIFY(gammaItem);
        const QPoint dropPt = gammaItem->mapToScene(QPointF(gammaItem->width() * 0.5, gammaItem->height() * 0.5)).toPoint();
        QTest::touchEvent(m_win, touch.get()).move(0, dropPt, m_win);
        QTest::qWait(30);
        QTest::touchEvent(m_win, touch.get()).release(0, dropPt, m_win);

        QVERIFY2(waitFor([&] { return !m_dir->isDragging() && countPutLayouts(base) == putsBefore + 1; }, 4000),
                 "real touch drop after source row destroyed did not send PUT");
        const int srvGid = serverAgent(base, u"tbot-00"_s).value(u"group_id"_s).toInt();
        QVERIFY2(srvGid == 3, qPrintable(u"expected tbot-00 in group 3 (Gamma), got group_id=%1"_s.arg(srvGid)));
        const int revBefore = m_dir->viewRevision();
        m_fake->config({{u"external_reorder"_s, QJsonObject{{u"ungrouped"_s, QJsonArray{u"tbot-01"_s}}}}});
        m_dir->refresh();
        QVERIFY(waitFor([this, revBefore] { return m_dir->viewRevision() > revBefore; }, 3000));
    }

    void real_touch_cancel_mid_drag_sends_no_put_and_clears_held()
    {
        const QString rId = u"researcher-20261101-100000"_s;
        const QString aId = u"analyst-20261101-100000"_s;
        const QString base = m_fake->url().toString();
        startWindow(u"dark"_s, 393, 873, {
            {u"view_groups"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"name"_s, u"Research"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}, {u"collapsed"_s, false}},
                QJsonObject{{u"id"_s, 2}, {u"name"_s, u"Ops"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 1}, {u"collapsed"_s, false}},
            }},
            {u"view_group_ids"_s, QJsonObject{{rId, 1}, {aId, 2}}},
            {u"view_positions"_s, QJsonObject{{rId, 0}, {aId, 1}}},
        });
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 2; }));
        QQuickItem *agentList = findVisibleByName(m_win->contentItem(), u"agentList"_s);
        QVERIFY(agentList);
        QQuickItem *srcItem = nullptr;
        QVERIFY(waitFor([&] {
            QMetaObject::invokeMethod(agentList, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, srcItem), Q_ARG(int, 1));
            return srcItem != nullptr;
        }));
        const QPoint startPt = srcItem->mapToScene(QPointF(srcItem->width() * 0.5, srcItem->height() * 0.5)).toPoint();
        const int putsBefore = countPutLayouts(base);

        std::unique_ptr<QPointingDevice> touch(QTest::createTouchDevice());
        QTest::touchEvent(m_win, touch.get()).press(0, startPt, m_win);
        QTest::qWait(500);
        for (int dy = 6; dy <= 36; dy += 6) {
            QTest::touchEvent(m_win, touch.get()).move(0, QPoint(startPt.x(), startPt.y() + dy), m_win);
            QTest::qWait(15);
        }
        QVERIFY2(waitFor([this] { return m_dir->isDragging(); }, 1000), "touch drag did not start before TouchCancel");

        // Send a genuine QEvent::TouchCancel.
        QTouchEvent cancelEv(QEvent::TouchCancel, touch.get(), Qt::NoModifier);
        QCoreApplication::sendEvent(m_win, &cancelEv);
        QTest::qWait(200);
        QVERIFY2(!m_dir->isDragging(), "isDragging still true after TouchCancel!");
        QCOMPARE(agentList->property("heldRowKey").toString(), QString());
        QCOMPARE(countPutLayouts(base), putsBefore);

        // Next tap must select/open normally.
        QTest::mouseClick(m_win, Qt::LeftButton, Qt::NoModifier, startPt);
        QVERIFY(waitFor([this] { return !m_win->property("selected").toString().isEmpty(); }, 1500));
    }

    void real_touch_drag_then_mouse_click_selects_row()
    {
        const QString rId = u"researcher-20261101-100000"_s;
        const QString aId = u"analyst-20261101-100000"_s;
        const QString base = m_fake->url().toString();
        startWindow(u"dark"_s, 393, 873, {
            {u"view_groups"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"name"_s, u"Research"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}, {u"collapsed"_s, false}},
                QJsonObject{{u"id"_s, 2}, {u"name"_s, u"Ops"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 1}, {u"collapsed"_s, false}},
            }},
            {u"view_group_ids"_s, QJsonObject{{rId, 1}, {aId, 2}}},
            {u"view_positions"_s, QJsonObject{{rId, 0}, {aId, 1}}},
        });
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 2; }));
        QQuickItem *agentList = findVisibleByName(m_win->contentItem(), u"agentList"_s);
        QVERIFY(agentList);
        QQuickItem *srcItem = nullptr;
        QQuickItem *dstItem = nullptr;
        QVERIFY(waitFor([&] {
            QMetaObject::invokeMethod(agentList, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, srcItem), Q_ARG(int, 1));
            QMetaObject::invokeMethod(agentList, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, dstItem), Q_ARG(int, 3));
            return srcItem != nullptr && dstItem != nullptr;
        }));
        const QPoint startPt = srcItem->mapToScene(QPointF(srcItem->width() * 0.5, srcItem->height() * 0.5)).toPoint();
        const QPoint endPt = dstItem->mapToScene(QPointF(dstItem->width() * 0.5, dstItem->height() * 0.75)).toPoint();
        const int putsBefore = countPutLayouts(base);

        std::unique_ptr<QPointingDevice> touch(QTest::createTouchDevice());
        QTest::touchEvent(m_win, touch.get()).press(0, startPt, m_win);
        QTest::qWait(500);
        for (int s = 1; s <= 5; ++s) {
            const QPoint pt(startPt.x() + (endPt.x() - startPt.x()) * s / 5,
                            startPt.y() + (endPt.y() - startPt.y()) * s / 5);
            QTest::touchEvent(m_win, touch.get()).move(0, pt, m_win);
            QTest::qWait(15);
        }
        QVERIFY2(waitFor([this] { return m_dir->isDragging(); }, 1000), "touch drag did not start");
        QTest::touchEvent(m_win, touch.get()).release(0, endPt, m_win);
        QVERIFY2(waitFor([&] { return !m_dir->isDragging() && countPutLayouts(base) == putsBefore + 1; }, 2000),
                 "touch drag did not commit");
        QCOMPARE(agentList->property("suppressNextClick").toBool(), false);

        // Immediately after a finger drag, a real mouseClick on an agent row must select/open it.
        QQuickItem *rowItem = nullptr;
        QVERIFY(waitFor([&] {
            const int cnt = agentList->property("count").toInt();
            for (int i = 0; i < cnt; ++i) {
                QVariantMap info;
                QMetaObject::invokeMethod(m_dir, "flatRowInfo", Q_RETURN_ARG(QVariantMap, info), Q_ARG(int, i));
                if (info.value(u"rowKind"_s).toString() == u"agent"_s && info.value(u"name"_s).toString() != u"taos-agent"_s) {
                    QMetaObject::invokeMethod(agentList, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, rowItem), Q_ARG(int, i));
                    if (rowItem)
                        return true;
                }
            }
            return false;
        }));
        const QPoint clickPt = rowItem->mapToScene(QPointF(rowItem->width() * 0.5, rowItem->height() * 0.5)).toPoint();
        QTest::mouseClick(m_win, Qt::LeftButton, Qt::NoModifier, clickPt);
        QVERIFY2(waitFor([this] { return !m_win->property("selected").toString().isEmpty(); }, 1500),
                 "mouseClick after touch drag did not select a row");
    }

    void real_touch_release_and_immediate_press_sends_one_put()
    {
        const QString rId = u"researcher-20261101-100000"_s;
        const QString aId = u"analyst-20261101-100000"_s;
        const QString base = m_fake->url().toString();
        startWindow(u"dark"_s, 393, 873, {
            {u"view_groups"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"name"_s, u"Research"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}, {u"collapsed"_s, false}},
                QJsonObject{{u"id"_s, 2}, {u"name"_s, u"Ops"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 1}, {u"collapsed"_s, false}},
            }},
            {u"view_group_ids"_s, QJsonObject{{rId, 1}, {aId, 2}}},
            {u"view_positions"_s, QJsonObject{{rId, 0}, {aId, 1}}},
        });
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 2; }));
        QQuickItem *agentList = findVisibleByName(m_win->contentItem(), u"agentList"_s);
        QVERIFY(agentList);
        QQuickItem *srcItem = nullptr;
        QQuickItem *dstItem = nullptr;
        QVERIFY(waitFor([&] {
            QMetaObject::invokeMethod(agentList, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, srcItem), Q_ARG(int, 1));
            QMetaObject::invokeMethod(agentList, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, dstItem), Q_ARG(int, 3));
            return srcItem != nullptr && dstItem != nullptr;
        }));
        const QPoint startPt = srcItem->mapToScene(QPointF(srcItem->width() * 0.5, srcItem->height() * 0.5)).toPoint();
        const QPoint endPt = dstItem->mapToScene(QPointF(dstItem->width() * 0.5, dstItem->height() * 0.75)).toPoint();
        const int putsBefore = countPutLayouts(base);

        std::unique_ptr<QPointingDevice> touch(QTest::createTouchDevice());
        QTest::touchEvent(m_win, touch.get()).press(0, startPt, m_win);
        QTest::qWait(500);
        for (int s = 1; s <= 5; ++s) {
            const QPoint pt(startPt.x() + (endPt.x() - startPt.x()) * s / 5,
                            startPt.y() + (endPt.y() - startPt.y()) * s / 5);
            QTest::touchEvent(m_win, touch.get()).move(0, pt, m_win);
            QTest::qWait(15);
        }
        QVERIFY2(waitFor([this] { return m_dir->isDragging(); }, 1000), "touch drag did not start");

        // Release and immediately press again WITHOUT running the event loop in between.
        QTest::touchEvent(m_win, touch.get()).release(0, endPt, m_win);
        QTest::touchEvent(m_win, touch.get()).press(0, startPt, m_win);
        QTest::touchEvent(m_win, touch.get()).release(0, startPt, m_win);
        QTest::qWait(300);

        QVERIFY2(!m_dir->isDragging(), "isDragging still true after release+immediate press");
        QCOMPARE(countPutLayouts(base), putsBefore + 1);
    }

    void real_mouse_hold_1500ms_no_menu_then_move_drags()
    {
        const QString rId = u"researcher-20261101-100000"_s;
        const QString aId = u"analyst-20261101-100000"_s;
        startWindow(u"dark"_s, 1000, 680, {
            {u"view_groups"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"name"_s, u"Research"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}, {u"collapsed"_s, false}},
                QJsonObject{{u"id"_s, 2}, {u"name"_s, u"Ops"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 1}, {u"collapsed"_s, false}},
            }},
            {u"view_group_ids"_s, QJsonObject{{rId, 1}, {aId, 2}}},
            {u"view_positions"_s, QJsonObject{{rId, 0}, {aId, 1}}},
        });
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 2; }));
        QQuickItem *agentList = findVisibleByName(m_win->contentItem(), u"agentList"_s);
        QVERIFY(agentList);
        QQuickItem *srcItem = nullptr;
        QVERIFY(waitFor([&] {
            QMetaObject::invokeMethod(agentList, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, srcItem), Q_ARG(int, 1));
            return srcItem != nullptr;
        }));
        const QPoint startPt = srcItem->mapToScene(QPointF(srcItem->width() * 0.5, srcItem->height() * 0.5)).toPoint();
        QObject *agentMenu = m_win->findChild<QObject *>(u"agentMenu"_s);
        QVERIFY(agentMenu);

        QTest::mousePress(m_win, Qt::LeftButton, Qt::NoModifier, startPt);
        QTest::qWait(1500);
        QVERIFY2(!agentMenu->property("visible").toBool(), "mouse hold opened menu!");
        for (int dy = 6; dy <= 30; dy += 6) {
            QMouseEvent mv(QEvent::MouseMove, QPointF(startPt.x(), startPt.y() + dy),
                           QPointF(startPt.x(), startPt.y() + dy), Qt::NoButton, Qt::LeftButton, Qt::NoModifier);
            QCoreApplication::sendEvent(m_win, &mv);
            QTest::qWait(15);
        }
        QVERIFY2(waitFor([this] { return m_dir->isDragging(); }, 1000), "mouse move after 1500ms hold did not drag!");
        QTest::mouseRelease(m_win, Qt::LeftButton, Qt::NoModifier, QPoint(startPt.x(), startPt.y() + 30));
    }

    void real_touch_hold_1500ms_no_menu_while_down_then_menu_on_release()
    {
        const QString rId = u"researcher-20261101-100000"_s;
        const QString aId = u"analyst-20261101-100000"_s;
        startWindow(u"dark"_s, 393, 873, {
            {u"view_groups"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"name"_s, u"Research"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}, {u"collapsed"_s, false}},
                QJsonObject{{u"id"_s, 2}, {u"name"_s, u"Ops"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 1}, {u"collapsed"_s, false}},
            }},
            {u"view_group_ids"_s, QJsonObject{{rId, 1}, {aId, 2}}},
            {u"view_positions"_s, QJsonObject{{rId, 0}, {aId, 1}}},
        });
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 2; }));
        QQuickItem *agentList = findVisibleByName(m_win->contentItem(), u"agentList"_s);
        QVERIFY(agentList);
        QQuickItem *srcItem = nullptr;
        QVERIFY(waitFor([&] {
            QMetaObject::invokeMethod(agentList, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, srcItem), Q_ARG(int, 1));
            return srcItem != nullptr;
        }));
        const QPoint startPt = srcItem->mapToScene(QPointF(srcItem->width() * 0.5, srcItem->height() * 0.5)).toPoint();
        QObject *agentMenu = m_win->findChild<QObject *>(u"agentMenu"_s);
        QVERIFY(agentMenu);

        std::unique_ptr<QPointingDevice> touch(QTest::createTouchDevice());
        QTest::touchEvent(m_win, touch.get()).press(0, startPt, m_win);
        QTest::qWait(1500);
        QVERIFY2(!agentMenu->property("visible").toBool(), "menu opened while finger was still down!");
        QVERIFY2(!agentList->property("heldRowKey").toString().isEmpty(),
                 qPrintable(u"row not lifted! touchActive=%1 start=%2,%3 wasCanceled=%4 dragKind=%5"_s
                                .arg(agentList->property("touchActive").toBool())
                                .arg(agentList->property("touchStartX").toDouble())
                                .arg(agentList->property("touchStartY").toDouble())
                                .arg(agentList->property("touchWasCanceled").toBool())
                                .arg(agentList->property("dragKind").toString())));
        QTest::touchEvent(m_win, touch.get()).release(0, startPt, m_win);
        QVERIFY2(waitFor([agentMenu] { return agentMenu->property("opened").toBool(); }, 1500),
                 "menu did not open on release after touch hold!");
        QCOMPARE(agentList->property("heldRowKey").toString(), QString());
    }

    void real_fast_touch_swipe_scrolls_at_1000px_and_393px()
    {
        QJsonArray outside;
        QJsonObject groupIds;
        QJsonObject positions;
        for (int i = 0; i < 60; ++i) {
            const QString id = u"fbot-%1"_s.arg(i, 2, 10, QLatin1Char('0'));
            const int gid = (i / 20) + 1;
            outside.append(QJsonObject{
                {u"id"_s, id}, {u"handle"_s, u"@"_s + id}, {u"display_name"_s, u"FBot "_s + QString::number(i)},
                {u"shown_name"_s, u"FBot "_s + QString::number(i)}, {u"origin"_s, u"external"_s},
                {u"deployed"_s, false}, {u"state"_s, u"online"_s}, {u"status"_s, u"active"_s},
            });
            groupIds.insert(id, gid);
            positions.insert(id, i % 20);
        }
        for (const QSize sz : {QSize(1000, 680), QSize(393, 873)}) {
            const QString base = m_fake->url().toString();
            startWindow(u"dark"_s, sz.width(), sz.height(), {
                {u"outside_agents"_s, outside},
                {u"view_groups"_s, QJsonArray{
                    QJsonObject{{u"id"_s, 1}, {u"name"_s, u"Alpha"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}, {u"collapsed"_s, false}},
                    QJsonObject{{u"id"_s, 2}, {u"name"_s, u"Beta"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 1}, {u"collapsed"_s, false}},
                    QJsonObject{{u"id"_s, 3}, {u"name"_s, u"Gamma"_s}, {u"colour"_s, u"orange"_s}, {u"position"_s, 2}, {u"collapsed"_s, false}},
                }},
                {u"view_group_ids"_s, groupIds},
                {u"view_positions"_s, positions},
            });
            QVERIFY(waitFor([this] { return m_dir->groups().size() == 3 && m_dir->totalCount() >= 60; }));
            QQuickItem *agentList = findVisibleByName(m_win->contentItem(), u"agentList"_s);
            QVERIFY(agentList);
            const QPoint startPt = agentList->mapToScene(QPointF(agentList->width() * 0.5, agentList->height() * 0.7)).toPoint();
            const double startY = agentList->property("contentY").toDouble();
            const int putsBefore = countPutLayouts(base);
            const QString selBefore = m_win->property("selected").toString();

            std::unique_ptr<QPointingDevice> touch(QTest::createTouchDevice());
            QTest::touchEvent(m_win, touch.get()).press(0, startPt, m_win);
            for (int dy = 20; dy <= 200; dy += 20) {
                QTest::touchEvent(m_win, touch.get()).move(0, QPoint(startPt.x(), startPt.y() - dy), m_win);
                QTest::qWait(8);
            }
            QTest::touchEvent(m_win, touch.get()).release(0, QPoint(startPt.x(), startPt.y() - 200), m_win);
            QVERIFY2(waitFor([agentList, startY] { return agentList->property("contentY").toDouble() > startY + 20.0; }, 1500),
                     qPrintable(u"fast touch swipe at %1x%2 did not scroll contentY (start=%3 now=%4)"_s
                                    .arg(sz.width()).arg(sz.height()).arg(startY)
                                    .arg(agentList->property("contentY").toDouble())));
            QCOMPARE(countPutLayouts(base), putsBefore);
            QCOMPARE(m_win->property("selected").toString(), selBefore);
        }
    }

    void scrolled_60_agents_drop_uses_flatmodel_group_and_index()
    {
        QJsonArray outside;
        QJsonObject groupIds;
        QJsonObject positions;
        for (int i = 0; i < 60; ++i) {
            const QString id = u"bot-%1"_s.arg(i, 2, 10, QLatin1Char('0'));
            const int gid = (i / 20) + 1;
            outside.append(QJsonObject{
                {u"id"_s, id}, {u"handle"_s, u"@"_s + id}, {u"display_name"_s, u"Bot "_s + QString::number(i)},
                {u"shown_name"_s, u"Bot "_s + QString::number(i)}, {u"origin"_s, u"external"_s},
                {u"deployed"_s, false}, {u"state"_s, u"online"_s}, {u"status"_s, u"active"_s},
            });
            groupIds.insert(id, gid);
            positions.insert(id, i % 20);
        }
        const QString base = m_fake->url().toString();
        startWindow(u"dark"_s, 1000, 680, {
            {u"outside_agents"_s, outside},
            {u"view_groups"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"name"_s, u"Alpha"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}, {u"collapsed"_s, false}},
                QJsonObject{{u"id"_s, 2}, {u"name"_s, u"Beta"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 1}, {u"collapsed"_s, false}},
                QJsonObject{{u"id"_s, 3}, {u"name"_s, u"Gamma"_s}, {u"colour"_s, u"orange"_s}, {u"position"_s, 2}, {u"collapsed"_s, false}},
            }},
            {u"view_group_ids"_s, groupIds},
            {u"view_positions"_s, positions},
        });
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 3 && m_dir->totalCount() >= 60; }));
        QQuickItem *agentList = findVisibleByName(m_win->contentItem(), u"agentList"_s);
        QVERIFY(agentList);
        // Scroll far down into group 3 (Gamma) so group 1 & 2 headings are destroyed / outside viewport.
        QMetaObject::invokeMethod(agentList, "positionViewAtIndex", Q_ARG(int, 55), Q_ARG(int, 2)); // ListView.Center
        QTest::qWait(150);
        QQuickItem *targetItem = nullptr;
        QMetaObject::invokeMethod(agentList, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, targetItem), Q_ARG(int, 55));
        QVERIFY(targetItem);
        const qreal viewY = targetItem->y() - agentList->property("contentY").toDouble() + 4.0;
        const QString movingId = u"bot-00"_s;
        const int putsBefore = countPutLayouts(base);
        QMetaObject::invokeMethod(agentList, "startAgentDrag",
                                  Q_ARG(QVariant, movingId), Q_ARG(QVariant, movingId), Q_ARG(QVariant, u"Bot 0"_s));
        QMetaObject::invokeMethod(agentList, "updateDropAtY", Q_ARG(QVariant, viewY));
        QMetaObject::invokeMethod(agentList, "commitDrop");
        QVERIFY(waitFor([&] { return countPutLayouts(base) == putsBefore + 1; }, 4000));
        // Must land in group 3 (Gamma), NOT group 0 (ungrouped)!
        const int srvGid = serverAgent(base, movingId).value(u"group_id"_s).toInt();
        QVERIFY2(srvGid == 3, qPrintable(u"expected bot-00 in group 3 (Gamma), got group_id=%1"_s.arg(srvGid)));
    }

    void edge_scroll_during_drag_reaches_last_group()
    {
        QJsonArray outside;
        QJsonObject groupIds;
        QJsonObject positions;
        for (int i = 0; i < 40; ++i) {
            const QString id = u"sbot-%1"_s.arg(i, 2, 10, QLatin1Char('0'));
            const int gid = (i / 20) + 1;
            outside.append(QJsonObject{
                {u"id"_s, id}, {u"handle"_s, u"@"_s + id}, {u"display_name"_s, u"SBot "_s + QString::number(i)},
                {u"shown_name"_s, u"SBot "_s + QString::number(i)}, {u"origin"_s, u"external"_s},
                {u"deployed"_s, false}, {u"state"_s, u"online"_s}, {u"status"_s, u"active"_s},
            });
            groupIds.insert(id, gid);
            positions.insert(id, i % 20);
        }
        startWindow(u"dark"_s, 1000, 680, {
            {u"outside_agents"_s, outside},
            {u"view_groups"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"name"_s, u"Top"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}, {u"collapsed"_s, false}},
                QJsonObject{{u"id"_s, 2}, {u"name"_s, u"Bottom"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 1}, {u"collapsed"_s, false}},
            }},
            {u"view_group_ids"_s, groupIds},
            {u"view_positions"_s, positions},
        });
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 2 && m_dir->totalCount() >= 40; }));
        QQuickItem *agentList = findVisibleByName(m_win->contentItem(), u"agentList"_s);
        QVERIFY(agentList);
        const qreal startY = agentList->property("contentY").toDouble();
        QMetaObject::invokeMethod(agentList, "startAgentDrag",
                                  Q_ARG(QVariant, u"sbot-00"_s), Q_ARG(QVariant, u"sbot-00"_s), Q_ARG(QVariant, u"SBot 0"_s));
        // Hold drag pointer within 48px of the bottom edge of ListView.
        const qreal edgeY = agentList->height() - 12.0;
        QMetaObject::invokeMethod(agentList, "updateDropAtY", Q_ARG(QVariant, edgeY));
        QVERIFY2(waitFor([agentList, startY] { return agentList->property("contentY").toDouble() > startY + 20.0; }, 1500),
                 "edge auto-scroll did not scroll contentY downward during drag");
        QMetaObject::invokeMethod(agentList, "cancelActiveDrag");
    }

    void row_destroyed_mid_drag_cancels_cleanly_and_applies_poll()
    {
        const QString rId = u"researcher-20261101-100000"_s;
        const QString aId = u"analyst-20261101-100000"_s;
        startWindow(u"dark"_s, 1000, 680, {
            {u"view_groups"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"name"_s, u"Research"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}, {u"collapsed"_s, false}},
                QJsonObject{{u"id"_s, 2}, {u"name"_s, u"Ops"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 1}, {u"collapsed"_s, false}},
            }},
            {u"view_group_ids"_s, QJsonObject{{rId, 1}, {aId, 2}}},
            {u"view_positions"_s, QJsonObject{{rId, 0}, {aId, 1}}},
        });
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 2; }));
        QQuickItem *agentList = findVisibleByName(m_win->contentItem(), u"agentList"_s);
        QVERIFY(agentList);
        QMetaObject::invokeMethod(agentList, "startAgentDrag",
                                  Q_ARG(QVariant, rId), Q_ARG(QVariant, u"researcher"_s), Q_ARG(QVariant, u"Researcher"_s));
        QVERIFY(m_dir->isDragging());
        // Turning filter on makes canReorder false mid-drag: drag must cancel cleanly and deferred poll applies.
        const int revBefore = m_dir->viewRevision();
        m_fake->config({{u"external_reorder"_s, QJsonObject{{u"ungrouped"_s, QJsonArray{aId, rId}}}}});
        m_dir->refresh();
        QTest::qWait(150);
        m_dir->setFilterText(u"res"_s);
        QVERIFY2(waitFor([this] { return !m_dir->isDragging(); }, 1000),
                 "drag did not cancel when canReorder became false mid-drag");
        QVERIFY(waitFor([this, revBefore] { return m_dir->viewRevision() > revBefore; }, 2000));
    }

    void finger_swipe_at_1000px_width_scrolls_and_sends_no_put()
    {
        const QString rId = u"researcher-20261101-100000"_s;
        const QString aId = u"analyst-20261101-100000"_s;
        const QString base = m_fake->url().toString();
        startWindow(u"dark"_s, 1000, 680, {
            {u"view_groups"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"name"_s, u"Research"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}, {u"collapsed"_s, false}},
                QJsonObject{{u"id"_s, 2}, {u"name"_s, u"Ops"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 1}, {u"collapsed"_s, false}},
            }},
            {u"view_group_ids"_s, QJsonObject{{rId, 1}, {aId, 2}}},
            {u"view_positions"_s, QJsonObject{{rId, 0}, {aId, 1}}},
        });
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 2; }));
        QQuickItem *agentList = findVisibleByName(m_win->contentItem(), u"agentList"_s);
        QVERIFY(agentList);
        QQuickItem *rowItem = nullptr;
        const int n = agentList->property("count").toInt();
        for (int i = 0; i < n; ++i) {
            QQuickItem *it = nullptr;
            QMetaObject::invokeMethod(agentList, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, it), Q_ARG(int, i));
            if (it && it->property("name").toString() == u"researcher"_s) {
                rowItem = it;
                break;
            }
        }
        QVERIFY(rowItem);
        const QPoint startPt = rowItem->mapToScene(QPointF(rowItem->width() * 0.5, rowItem->height() * 0.5)).toPoint();
        const int putsBefore = countPutLayouts(base);

        // Quick touch swipe at 1000px desktop width (no hold): must NOT start drag and must send NO PUT.
        std::unique_ptr<QPointingDevice> touch(QTest::createTouchDevice());
        QTest::touchEvent(m_win, touch.get()).press(0, startPt, m_win);
        for (int dy = 8; dy <= 48; dy += 8) {
            QTest::touchEvent(m_win, touch.get()).move(0, QPoint(startPt.x(), startPt.y() + dy), m_win);
            QTest::qWait(10);
        }
        QVERIFY2(!m_dir->isDragging(), "quick touch swipe at 1000px width started a drag!");
        QTest::touchEvent(m_win, touch.get()).release(0, QPoint(startPt.x(), startPt.y() + 48), m_win);
        QTest::qWait(150);
        QCOMPARE(countPutLayouts(base), putsBefore);
    }

    void rename_then_drag_at_once_chains_base_without_409()
    {
        const QString rId = u"researcher-20261101-100000"_s;
        const QString aId = u"analyst-20261101-100000"_s;
        const QString base = m_fake->url().toString();
        startWindow(u"dark"_s, 1000, 680, {
            {u"view_delay_ms"_s, 150},
            {u"view_groups"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"name"_s, u"Research"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}, {u"collapsed"_s, false}},
                QJsonObject{{u"id"_s, 2}, {u"name"_s, u"Ops"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 1}, {u"collapsed"_s, false}},
            }},
            {u"view_group_ids"_s, QJsonObject{{rId, 1}, {aId, 2}}},
            {u"view_positions"_s, QJsonObject{{rId, 0}, {aId, 1}}},
        });
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 2; }));

        // Queue rename AND immediately start a drag + drop while rename is still in flight.
        m_dir->renameAgent(rId, u"Lead Researcher"_s);
        m_dir->beginDrag();
        m_dir->dropAgentAt(rId, 2, 0);

        QVERIFY2(waitFor([&] {
            return serverAgent(base, rId).value(u"shown_name"_s).toString() == u"Lead Researcher"_s
                && serverAgent(base, rId).value(u"group_id"_s).toInt() == 2;
        }, 4000), qPrintable(u"rename+drag failed; viewActionError=%1 gid=%2"_s
                               .arg(m_dir->viewActionError())
                               .arg(serverAgent(base, rId).value(u"group_id"_s).toInt())));
        QCOMPARE(m_dir->viewActionError(), QString());
    }

    void two_drags_at_once_undo_reverts_only_last()
    {
        const QString rId = u"researcher-20261101-100000"_s;
        const QString aId = u"analyst-20261101-100000"_s;
        const QString bId = u"builder-20261101-100000"_s;
        const QString base = m_fake->url().toString();
        startWindow(u"dark"_s, 1000, 680, {
            {u"view_delay_ms"_s, 150},
            {u"view_groups"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"name"_s, u"Research"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}, {u"collapsed"_s, false}},
                QJsonObject{{u"id"_s, 2}, {u"name"_s, u"Ops"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 1}, {u"collapsed"_s, false}},
            }},
            {u"view_group_ids"_s, QJsonObject{{rId, 1}, {aId, 2}, {bId, 2}}},
            {u"view_positions"_s, QJsonObject{{rId, 0}, {aId, 1}, {bId, 2}}},
        });
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 2; }));
        const int putsBefore = countPutLayouts(base);

        // Two drags back-to-back while the first PUT is in flight:
        // 1) Move Researcher -> Ops (group 2)
        // 2) Move Analyst -> Research (group 1)
        m_dir->beginDrag();
        m_dir->dropAgentAt(rId, 2, 0);
        m_dir->beginDrag();
        m_dir->dropAgentAt(aId, 1, 0);

        QVERIFY(waitFor([&] { return countPutLayouts(base) == putsBefore + 2 && m_dir->undoAvailable(); }, 4000));
        QVERIFY2(m_dir->undoLabel().contains(u"Analyst"_s),
                 qPrintable(u"expected undoLabel to mention Analyst, got: %1"_s.arg(m_dir->undoLabel())));
        // Wait briefly to confirm undo wasn't overwritten by the 1st drag.
        QTest::qWait(50);
        // Undo must revert ONLY the 2nd drag (Analyst back to Ops; Researcher stays in Ops).
        m_dir->undoLastDrag();
        QVERIFY(waitFor([&] {
            return serverAgent(base, aId).value(u"group_id"_s).toInt() == 2
                && serverAgent(base, rId).value(u"group_id"_s).toInt() == 2;
        }, 4000));
    }

    void all_rows_opacity_one_after_drop()
    {
        const QString rId = u"researcher-20261101-100000"_s;
        const QString aId = u"analyst-20261101-100000"_s;
        const QString bId = u"builder-20261101-100000"_s;
        startWindow(u"dark"_s, 393, 873, {
            {u"view_groups"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"name"_s, u"Research"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}, {u"collapsed"_s, false}},
                QJsonObject{{u"id"_s, 2}, {u"name"_s, u"Ops"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 1}, {u"collapsed"_s, false}},
            }},
            {u"view_group_ids"_s, QJsonObject{{rId, 1}, {aId, 2}, {bId, 2}}},
            {u"view_positions"_s, QJsonObject{{rId, 0}, {aId, 1}, {bId, 2}}},
        });
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 2; }));
        m_dir->beginDrag();
        m_dir->dropAgentAt(rId, 2, 0);
        QVERIFY(waitFor([this] { return m_dir->undoAvailable(); }));
        QTest::qWait(1000);
        QQuickItem *agentList = findVisibleByName(m_win->contentItem(), u"agentList"_s);
        QVERIFY(agentList);
        const int n = agentList->property("count").toInt();
        for (int i = 0; i < n; ++i) {
            QQuickItem *it = nullptr;
            QMetaObject::invokeMethod(agentList, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, it), Q_ARG(int, i));
            if (it && it->isVisible()) {
                QVERIFY2(qFuzzyCompare(it->opacity(), 1.0),
                         qPrintable(u"row %1 opacity=%2 != 1.0"_s.arg(i).arg(it->opacity())));
            }
        }
    }

    void drag_agent_between_groups_sends_one_put_and_undo_restores()
    {
        const QString rId = u"researcher-20261101-100000"_s;
        const QString aId = u"analyst-20261101-100000"_s;
        const QString bId = u"builder-20261101-100000"_s;
        const QString base = m_fake->url().toString();
        startWindow(u"dark"_s, 1000, 680, {
            {u"view_groups"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"name"_s, u"Research"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}, {u"collapsed"_s, false}},
                QJsonObject{{u"id"_s, 2}, {u"name"_s, u"Ops"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 1}, {u"collapsed"_s, false}},
            }},
            {u"view_group_ids"_s, QJsonObject{{rId, 1}, {aId, 2}, {bId, 2}}},
            {u"view_positions"_s, QJsonObject{{rId, 0}, {aId, 1}, {bId, 2}}},
        });
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 2; }));
        const int putsBefore = countPutLayouts(base);

        // Drag Researcher from group 1 into group 2 at index 1.
        m_dir->beginDrag();
        QVERIFY(m_dir->isDragging());
        m_dir->dropAgentAt(rId, 2, 1);
        QVERIFY(!m_dir->isDragging());
        QVERIFY(waitFor([this, &base, putsBefore] {
            return countPutLayouts(base) == putsBefore + 1 && m_dir->undoAvailable();
        }));
        QCOMPARE(countPutLayouts(base), putsBefore + 1);
        QVERIFY(m_dir->undoLabel().contains(u"Researcher"_s));
        QCOMPARE(serverAgent(base, rId).value(u"group_id"_s).toInt(), 2);

        const int putRev = getJsonObject(base + u"/__fake/view_snapshot"_s).value(u"revision"_s).toInt();
        // Undo sends exactly ONE PUT with the PUT's returned revision and restores Researcher to group 1.
        m_dir->undoLastDrag();
        QVERIFY(!m_dir->undoAvailable());
        QVERIFY(waitFor([&] {
            return countPutLayouts(base) == putsBefore + 2
                && serverAgent(base, rId).value(u"group_id"_s).toInt() == 1;
        }));
        const QJsonArray patches = QJsonDocument::fromJson(m_fake->get("/__fake/view_patches")).array();
        QJsonObject undoPut;
        for (const QJsonValue &v : patches) {
            const QJsonObject p = v.toObject();
            if (p.value(u"method"_s).toString() == u"PUT"_s && p.value(u"path"_s).toString() == u"/api/agents/view/layout"_s)
                undoPut = p.value(u"body"_s).toObject();
        }
        QCOMPARE(undoPut.value(u"revision"_s).toInt(), putRev);
    }

    void drag_group_reorders_groups_and_undo_restores()
    {
        const QString rId = u"researcher-20261101-100000"_s;
        const QString aId = u"analyst-20261101-100000"_s;
        const QString base = m_fake->url().toString();
        startWindow(u"dark"_s, 1000, 680, {
            {u"view_groups"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"name"_s, u"Research"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}, {u"collapsed"_s, false}},
                QJsonObject{{u"id"_s, 2}, {u"name"_s, u"Ops"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 1}, {u"collapsed"_s, false}},
            }},
            {u"view_group_ids"_s, QJsonObject{{rId, 1}, {aId, 2}}},
            {u"view_positions"_s, QJsonObject{{rId, 0}, {aId, 1}}},
        });
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 2; }));
        const int putsBefore = countPutLayouts(base);

        // Drag Ops (id 2) to index 0 (before Research).
        m_dir->beginDrag();
        m_dir->dropGroupAt(2, 0);
        QVERIFY(waitFor([this, &base, putsBefore] {
            return countPutLayouts(base) == putsBefore + 1
                && m_dir->undoAvailable()
                && m_dir->groups().first().toMap().value(u"id"_s).toInt() == 2;
        }));
        QVERIFY(m_dir->undoLabel().contains(u"Ops"_s));

        m_dir->undoLastDrag();
        QVERIFY(waitFor([this, &base, putsBefore] {
            return countPutLayouts(base) == putsBefore + 2
                && m_dir->groups().first().toMap().value(u"id"_s).toInt() == 1;
        }));
    }

    void poll_raises_revision_during_drag_returns_409_and_reloads_nothing_overwritten()
    {
        const QString rId = u"researcher-20261101-100000"_s;
        const QString aId = u"analyst-20261101-100000"_s;
        const QString bId = u"builder-20261101-100000"_s;
        const QString base = m_fake->url().toString();
        startWindow(u"dark"_s, 1000, 680, {
            {u"view_groups"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"name"_s, u"Research"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}, {u"collapsed"_s, false}},
                QJsonObject{{u"id"_s, 2}, {u"name"_s, u"Ops"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 1}, {u"collapsed"_s, false}},
            }},
            {u"view_group_ids"_s, QJsonObject{{rId, 1}, {aId, 2}, {bId, 2}}},
            {u"view_positions"_s, QJsonObject{{rId, 0}, {aId, 1}, {bId, 2}}},
        });
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 2; }));
        const int revAtStart = m_dir->viewRevision();

        // Start drag at revAtStart.
        m_dir->beginDrag();
        QVERIFY(m_dir->isDragging());

        // External device bumps revision and moves Analyst to group 1 while drag is active.
        m_fake->config({{u"external_reorder"_s, QJsonObject{
            {u"groups"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"agents"_s, QJsonArray{aId, rId}}},
                QJsonObject{{u"id"_s, 2}, {u"agents"_s, QJsonArray{bId}}},
            }},
            {u"ungrouped"_s, QJsonArray{}},
        }}});
        // Trigger a poll during the drag: it must be deferred (viewRevision stays revAtStart).
        m_dir->refresh();
        QTest::qWait(250);
        QCOMPARE(m_dir->viewRevision(), revAtStart);

        // Now drop Researcher into group 2: must send revAtStart -> 409, reload external order, set error!
        m_dir->dropAgentAt(rId, 2, 0);
        QVERIFY(waitFor([this] { return !m_dir->viewActionError().isEmpty(); }));
        QVERIFY(m_dir->viewActionError().contains(u"another device"_s, Qt::CaseInsensitive));
        QCOMPARE(serverAgent(base, rId).value(u"group_id"_s).toInt(), 1);
        QCOMPARE(serverAgent(base, aId).value(u"group_id"_s).toInt(), 1);
        QVERIFY(!m_dir->undoAvailable());
    }

    void undo_disappears_after_external_or_local_view_change()
    {
        const QString rId = u"researcher-20261101-100000"_s;
        const QString aId = u"analyst-20261101-100000"_s;
        const QString bId = u"builder-20261101-100000"_s;
        startWindow(u"dark"_s, 1000, 680, {
            {u"view_groups"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"name"_s, u"Research"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}, {u"collapsed"_s, false}},
                QJsonObject{{u"id"_s, 2}, {u"name"_s, u"Ops"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 1}, {u"collapsed"_s, false}},
            }},
            {u"view_group_ids"_s, QJsonObject{{rId, 1}, {aId, 2}, {bId, 2}}},
            {u"view_positions"_s, QJsonObject{{rId, 0}, {aId, 1}, {bId, 2}}},
        });
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 2; }));

        // Case 1: external bump + poll clears undo.
        m_dir->beginDrag();
        m_dir->dropAgentAt(rId, 2, 0);
        QVERIFY(waitFor([this] { return m_dir->undoAvailable(); }));
        m_fake->config({{u"external_reorder"_s, QJsonObject{{u"ungrouped"_s, QJsonArray{bId, aId, rId}}}}});
        m_dir->refresh();
        QVERIFY(waitFor([this] { return !m_dir->undoAvailable(); }));

        // Case 2: local rename clears undo immediately.
        m_dir->beginDrag();
        m_dir->dropAgentAt(aId, 1, 0);
        QVERIFY(waitFor([this] { return m_dir->undoAvailable(); }));
        m_dir->renameAgent(rId, u"Chief Researcher"_s);
        QVERIFY(!m_dir->undoAvailable());
    }

    void phone_hold_release_opens_menu_and_hold_move_drags()
    {
        const QString rId = u"researcher-20261101-100000"_s;
        const QString aId = u"analyst-20261101-100000"_s;
        const QString bId = u"builder-20261101-100000"_s;
        startWindow(u"dark"_s, 393, 873, {
            {u"view_groups"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"name"_s, u"Research"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}, {u"collapsed"_s, false}},
                QJsonObject{{u"id"_s, 2}, {u"name"_s, u"Ops"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 1}, {u"collapsed"_s, false}},
            }},
            {u"view_group_ids"_s, QJsonObject{{rId, 1}, {aId, 2}, {bId, 2}}},
            {u"view_positions"_s, QJsonObject{{rId, 0}, {aId, 1}, {bId, 2}}},
        });
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 2; }));
        // Verify no drag handle exists anywhere in the phone list.
        QVERIFY(!findVisibleByName(m_win->contentItem(), u"dragHandle"_s));

        QQuickItem *agentList = findVisibleByName(m_win->contentItem(), u"agentList"_s);
        QVERIFY(agentList);
        auto findRowByName = [agentList](const QString &targetName) -> QQuickItem * {
            const int n = agentList->property("count").toInt();
            for (int i = 0; i < n; ++i) {
                QQuickItem *it = nullptr;
                QMetaObject::invokeMethod(agentList, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, it), Q_ARG(int, i));
                if (it && it->property("name").toString() == targetName)
                    return it;
            }
            return nullptr;
        };
        QQuickItem *rowItem = findRowByName(u"researcher"_s);
        QVERIFY(rowItem);
        const QPointF rowCenter = rowItem->mapToScene(QPointF(rowItem->width() * 0.5, rowItem->height() * 0.5));

        // Hold + release opens the menu (no drag) via touch device.
        std::unique_ptr<QPointingDevice> touch(QTest::createTouchDevice());
        QTest::touchEvent(m_win, touch.get()).press(0, rowCenter.toPoint(), m_win);
        QTest::qWait(550);
        QVERIFY(!m_dir->isDragging());
        QTest::touchEvent(m_win, touch.get()).release(0, rowCenter.toPoint(), m_win);
        QObject *agentMenu = m_win->findChild<QObject *>(u"agentMenu"_s);
        QVERIFY(agentMenu);
        QVERIFY(waitFor([agentMenu] { return agentMenu->property("opened").toBool(); }, 3000));
        // Dismiss menu and wait until the phone bottom-sheet overlay is fully gone.
        QTest::keyClick(m_win, Qt::Key_Escape);
        QVERIFY(waitFor([agentMenu] { return !agentMenu->property("visible").toBool(); }, 2000));
        QTest::qWait(300);

        // Hold + move starts drag and reorders via touch device.
        rowItem = findRowByName(u"researcher"_s);
        QVERIFY(rowItem);
        const QPoint startPt = rowItem->mapToScene(QPointF(rowItem->width() * 0.5, rowItem->height() * 0.5)).toPoint();
        QQuickItem *opsRow = findRowByName(u"analyst"_s);
        QVERIFY(opsRow);
        const QPoint endPt = opsRow->mapToScene(QPointF(opsRow->width() * 0.5, opsRow->height() * 0.5)).toPoint();

        QTest::touchEvent(m_win, touch.get()).press(0, startPt, m_win);
        QTest::qWait(650);
        const QString heldAfterWait = agentList->property("heldRowKey").toString();
        for (int dy = 4; dy <= 28; dy += 4) {
            QTest::touchEvent(m_win, touch.get()).move(0, QPoint(startPt.x(), startPt.y() + dy), m_win);
            QTest::qWait(15);
        }
        QVERIFY2(waitFor([this] { return m_dir->isDragging(); }, 1500),
                 qPrintable(u"isDragging=false canReorder=%1 dragKind=%2 heldAfterWait=%3 heldNow=%4"_s
                                .arg(agentList->property("canReorder").toBool())
                                .arg(agentList->property("dragKind").toString())
                                .arg(heldAfterWait)
                                .arg(agentList->property("heldRowKey").toString())));
        QTest::touchEvent(m_win, touch.get()).move(0, endPt, m_win);
        QTest::qWait(50);
        QTest::touchEvent(m_win, touch.get()).release(0, endPt, m_win);
        QVERIFY(waitFor([this] { return m_dir->undoAvailable(); }, 4000));
    }

    void capture_5c2_shots()
    {
        const QString outDir = qEnvironmentVariable("AGENTS_5C2_SHOTS_DIR");
        if (outDir.isEmpty())
            QSKIP("AGENTS_5C2_SHOTS_DIR not set");
        const QString variant = qEnvironmentVariable("TAOS_THEME_VARIANT", u"dark"_s);
        QDir().mkpath(outDir);

        const QString rId = u"researcher-20261101-100000"_s;
        const QString aId = u"analyst-20261101-100000"_s;
        const QString bId = u"builder-20261101-100000"_s;

        // 1. Desktop: mid-drag with dimmed row and crisp accent drop line between groups.
        startWindow(variant, 1000, 680, {
            {u"view_groups"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"name"_s, u"Research"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}, {u"collapsed"_s, false}},
                QJsonObject{{u"id"_s, 2}, {u"name"_s, u"Ops"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 1}, {u"collapsed"_s, false}},
            }},
            {u"view_group_ids"_s, QJsonObject{{rId, 1}, {aId, 2}, {bId, 2}}},
            {u"view_positions"_s, QJsonObject{{rId, 0}, {aId, 1}, {bId, 2}}},
        });
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 2; }));
        m_win->setProperty("selected", u"analyst"_s);
        QQuickItem *agentList = findVisibleByName(m_win->contentItem(), u"agentList"_s);
        QVERIFY(agentList);
        QMetaObject::invokeMethod(agentList, "startAgentDrag",
                                  Q_ARG(QVariant, rId), Q_ARG(QVariant, u"researcher"_s), Q_ARG(QVariant, u"Researcher"_s));
        // Position drop line between Ops group heading and Analyst (or after Analyst).
        QQuickItem *opsMember = nullptr;
        QMetaObject::invokeMethod(agentList, "itemAtIndex", Q_RETURN_ARG(QQuickItem *, opsMember), Q_ARG(int, 4));
        const qreal dropY = opsMember ? (opsMember->y() + opsMember->height() - 2) : 220.0;
        QMetaObject::invokeMethod(agentList, "updateDropAtY", Q_ARG(QVariant, dropY));
        QTest::mouseMove(m_win, QPoint(500, 340));
        QTest::qWait(300);
        m_win->grabWindow().save(outDir + u"/desktop-drag-drop-line-"_s + variant + u".png"_s);

        // 2. Desktop: after drop showing Undo bar at bottom of sidebar.
        QMetaObject::invokeMethod(agentList, "commitDrop");
        QVERIFY(waitFor([this] { return m_dir->undoAvailable(); }));
        QTest::mouseMove(m_win, QPoint(500, 340));
        QTest::qWait(500);
        m_win->grabWindow().save(outDir + u"/desktop-undo-bar-"_s + variant + u".png"_s);

        // 3. Phone (393x873): showing Undo bar after drop.
        startWindow(variant, 393, 873, {
            {u"view_groups"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"name"_s, u"Research"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}, {u"collapsed"_s, false}},
                QJsonObject{{u"id"_s, 2}, {u"name"_s, u"Ops"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 1}, {u"collapsed"_s, false}},
            }},
            {u"view_group_ids"_s, QJsonObject{{rId, 1}, {aId, 2}, {bId, 2}}},
            {u"view_positions"_s, QJsonObject{{rId, 0}, {aId, 1}, {bId, 2}}},
        });
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 2; }));
        m_dir->beginDrag();
        m_dir->dropAgentAt(rId, 2, 0);
        QVERIFY(waitFor([this] { return m_dir->undoAvailable(); }));
        QTest::mouseMove(m_win, QPoint(200, 400));
        QTest::qWait(500);
        m_win->grabWindow().save(outDir + u"/phone-undo-bar-"_s + variant + u".png"_s);
    }

    void capture_5c1_shots()
    {
        const QString outDir = qEnvironmentVariable("AGENTS_5C1_SHOTS_DIR");
        if (outDir.isEmpty())
            QSKIP("AGENTS_5C1_SHOTS_DIR not set");
        const QString variant = qEnvironmentVariable("TAOS_THEME_VARIANT", u"dark"_s);
        QDir().mkpath(outDir);

        const QString rId = u"researcher-20261101-100000"_s;
        const QString aId = u"analyst-20261101-100000"_s;
        const QString bId = u"builder-20261101-100000"_s;

        // 1. Desktop: 2 coloured groups + Not grouped + taOS Agent on top + Organise menu open.
        startWindow(variant, 1000, 680, {
            {u"view_groups"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"name"_s, u"Research"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}, {u"collapsed"_s, false}},
                QJsonObject{{u"id"_s, 2}, {u"name"_s, u"Ops"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 1}, {u"collapsed"_s, false}},
            }},
            {u"view_group_ids"_s, QJsonObject{{rId, 1}, {aId, 2}, {bId, 2}}},
            {u"view_positions"_s, QJsonObject{{rId, 0}, {aId, 1}, {bId, 2}}},
            {u"view_labels"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"text"_s, u"devices"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}},
            }},
            {u"view_agent_labels"_s, QJsonObject{{rId, QJsonArray{1}}}},
            {u"view_shown_names"_s, QJsonObject{}},
        });
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 2; }));
        m_dir->setAgentColour(rId, u"purple"_s);
        QVERIFY(waitFor([this] { return m_dir->agent(u"researcher"_s).value(u"colour"_s).toString() == u"purple"_s; }));
        m_win->setProperty("selected", u"researcher"_s);
        QQuickItem *orgBtn = nullptr;
        QVERIFY(waitFor([&] {
            orgBtn = findVisibleByName(m_win->contentItem(), u"organiseButton"_s);
            return orgBtn != nullptr && orgBtn->width() > 0;
        }));
        QTest::qWait(200);
        clickItem(m_win, orgBtn);
        QTest::mouseMove(m_win, QPoint(500, 340));
        QTest::qWait(300);
        m_win->grabWindow().save(outDir + u"/desktop-groups-organise-"_s + variant + u".png"_s);

        // 2. Desktop: GroupPickerSheet open.
        QQuickItem *groupChoice = findVisibleByName(m_win->contentItem(), u"organise_group"_s);
        if (groupChoice)
            clickItem(m_win, groupChoice);
        QTest::mouseMove(m_win, QPoint(500, 340));
        QTest::qWait(300);
        m_win->grabWindow().save(outDir + u"/desktop-group-picker-"_s + variant + u".png"_s);
        QQuickItem *gpCancel = findVisibleByName(m_win->contentItem(), u"groupPickerCancel"_s);
        if (gpCancel)
            clickItem(m_win, gpCancel);
        QTest::qWait(200);

        // 3. Desktop: ColourSheet open + coloured agent avatar.
        openOrganiseAndPick(u"organise_colour"_s);
        QTest::mouseMove(m_win, QPoint(500, 340));
        QTest::qWait(300);
        m_win->grabWindow().save(outDir + u"/desktop-colour-sheet-"_s + variant + u".png"_s);
        QQuickItem *colCancel = findVisibleByName(m_win->contentItem(), u"colourCancel"_s);
        if (colCancel)
            clickItem(m_win, colCancel);
        QTest::qWait(200);

        // 4. Desktop: 1 group collapsed + GroupMenu open.
        m_dir->setGroupCollapsed(1, true);
        QVERIFY(waitFor([this] { return m_dir->groups().first().toMap().value(u"collapsed"_s).toBool() == true; }));
        QQuickItem *gMore = findVisibleByName(m_win->contentItem(), u"customGroupMore_1"_s);
        if (gMore)
            clickItem(m_win, gMore);
        QTest::mouseMove(m_win, QPoint(500, 340));
        QTest::qWait(300);
        m_win->grabWindow().save(outDir + u"/desktop-group-collapsed-menu-"_s + variant + u".png"_s);

        // 5. Phone: sidebar with groups + Not grouped.
        startWindow(variant, 393, 873, {
            {u"view_groups"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"name"_s, u"Research"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}, {u"collapsed"_s, false}},
                QJsonObject{{u"id"_s, 2}, {u"name"_s, u"Ops"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 1}, {u"collapsed"_s, false}},
            }},
            {u"view_group_ids"_s, QJsonObject{{rId, 1}, {aId, 2}, {bId, 2}}},
            {u"view_positions"_s, QJsonObject{{rId, 0}, {aId, 1}, {bId, 2}}},
        });
        QVERIFY(waitFor([this] { return m_dir->groups().size() == 2; }));
        QTest::mouseMove(m_win, QPoint(200, 400));
        QTest::qWait(300);
        m_win->grabWindow().save(outDir + u"/phone-groups-"_s + variant + u".png"_s);

        // 6. Phone: Organise bottom sheet.
        m_win->setProperty("selected", u"researcher"_s);
        QTest::qWait(250);
        QQuickItem *pOrg = findVisibleByName(m_win->contentItem(), u"organiseButton"_s);
        if (pOrg)
            clickItem(m_win, pOrg);
        QTest::mouseMove(m_win, QPoint(200, 400));
        QTest::qWait(300);
        m_win->grabWindow().save(outDir + u"/phone-organise-"_s + variant + u".png"_s);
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
