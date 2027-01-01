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
    const QPointF pt = item->mapToScene(QPointF(item->width() / 2.0, item->height() / 2.0));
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
                             const QString &id = u"ext-helper-01"_s) const
    {
        return QJsonObject{
            {u"id"_s, id},
            {u"canonical_id"_s, id},
            {u"handle"_s, handle},
            {u"display_name"_s, u"Helper"_s},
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
            {u"hidden"_s, false},
        };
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
        QQuickItem *orgBtn = nullptr;
        QVERIFY(waitFor([&] {
            orgBtn = findVisibleByName(m_win->contentItem(), u"organiseButton"_s);
            return orgBtn != nullptr && orgBtn->width() > 0;
        }));
        QTest::qWait(150);
        clickItem(m_win, orgBtn);
        QQuickItem *renameChoice = nullptr;
        QVERIFY(waitFor([&] {
            renameChoice = findVisibleByName(m_win->contentItem(), u"organise_rename"_s);
            return renameChoice != nullptr;
        }));
        clickItem(m_win, renameChoice);

        QQuickItem *helper = nullptr;
        QQuickItem *field = nullptr;
        QQuickItem *save = nullptr;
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
        QVERIFY(!patches.isEmpty());
        const QJsonObject firstPatch = patches.first().toObject();
        QCOMPARE(firstPatch.value(u"method"_s).toString(), u"PATCH"_s);
        QCOMPARE(firstPatch.value(u"path"_s).toString(), u"/api/agents/view/agents/researcher-20261101-100000"_s);
        const QJsonObject body = firstPatch.value(u"body"_s).toObject();
        QCOMPARE(body.keys(), QStringList{u"shown_name"_s});
        QCOMPARE(body.value(u"shown_name"_s).toString(), u"Lead Researcher"_s);

        // Clearing via Reset returns to original name.
        m_dir->renameAgent(u"researcher-20261101-100000"_s, u""_s);
        QVERIFY(waitFor([this] {
            return m_dir->agent(u"researcher"_s).value(u"shown_name"_s).toString() == u"Researcher"_s;
        }));
    }

    void hide_moves_agent_to_hidden_footer_and_show_again_restores()
    {
        startWindow(u"dark"_s, 1000, 680);
        const QString cid = u"researcher-20261101-100000"_s;
        QVERIFY(waitFor([this] { return m_dir->agent(u"researcher"_s).contains(u"id"_s); }));
        m_win->setProperty("selected", u"researcher"_s);

        QQuickItem *orgBtn = nullptr;
        QVERIFY(waitFor([&] {
            orgBtn = findVisibleByName(m_win->contentItem(), u"organiseButton"_s);
            return orgBtn != nullptr && orgBtn->width() > 0;
        }));
        QTest::qWait(150);
        clickItem(m_win, orgBtn);
        QQuickItem *hideChoice = nullptr;
        QVERIFY(waitFor([&] {
            hideChoice = findVisibleByName(m_win->contentItem(), u"organise_hide"_s);
            return hideChoice != nullptr;
        }));
        clickItem(m_win, hideChoice);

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

        QQuickItem *showAgain = nullptr;
        QVERIFY(waitFor([&] {
            showAgain = findVisibleByName(m_win->contentItem(), u"showAgain_"_s + cid);
            return showAgain != nullptr;
        }));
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

    void create_attach_filter_and_delete_label()
    {
        startWindow(u"dark"_s, 1000, 680);
        const QString cid = u"researcher-20261101-100000"_s;
        m_dir->createLabel(u"devices"_s, u"teal"_s, cid);
        const bool okLabel = waitFor([this] {
            if (m_dir->allLabels().size() != 1)
                return false;
            const QVariantList ls = m_dir->agent(u"researcher"_s).value(u"labels"_s).toList();
            return ls.size() == 1 && ls.first().toMap().value(u"text"_s).toString() == u"devices"_s;
        });
        QVERIFY2(okLabel, qPrintable(u"err=%1 allLabels=%2 researcher.labels=%3"_s
            .arg(m_dir->viewActionError())
            .arg(QString::fromUtf8(QJsonDocument::fromVariant(m_dir->allLabels()).toJson(QJsonDocument::Compact)))
            .arg(QString::fromUtf8(QJsonDocument::fromVariant(m_dir->agent(u"researcher"_s).value(u"labels"_s)).toJson(QJsonDocument::Compact)))));
        const int lid = m_dir->allLabels().first().toMap().value(u"id"_s).toInt();
        QVERIFY(lid > 0);
        QCOMPARE(m_dir->allLabels().first().toMap().value(u"colour"_s).toString(), u"teal"_s);

        const int before = m_dir->shownCount();
        QVERIFY(before >= 2);
        m_dir->setLabelFilter(lid);
        QVERIFY(waitFor([this] { return m_dir->shownCount() == 1; }));

        m_dir->deleteLabel(lid);
        QVERIFY(waitFor([this, before] {
            return m_dir->allLabels().isEmpty() && m_dir->labelFilter() == 0 && m_dir->shownCount() == before;
        }));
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

        // 1. Desktop: labels visible on rows, Organise menu open, Hidden (1) expanded at bottom.
        startWindow(variant, 1000, 680, {
            {u"view_labels"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"text"_s, u"devices"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}},
                QJsonObject{{u"id"_s, 2}, {u"text"_s, u"ops"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 1}},
            }},
            {u"view_agent_labels"_s, QJsonObject{
                {u"researcher-20261101-100000"_s, QJsonArray{1}},
                {u"analyst-20261101-100000"_s, QJsonArray{2}},
            }},
            {u"directory_hidden_names"_s, QJsonArray{u"courier"_s}},
        });
        QVERIFY(waitFor([this] { return m_dir->hiddenCount() == 1 && m_dir->allLabels().size() == 2; }));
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

        // 2. Desktop: Rename sheet open with helper text.
        QQuickItem *renameChoice = findVisibleByName(m_win->contentItem(), u"organise_rename"_s);
        if (renameChoice)
            clickItem(m_win, renameChoice);
        QTest::mouseMove(m_win, QPoint(500, 340));
        QTest::qWait(300);
        m_win->grabWindow().save(outDir + u"/desktop-rename-sheet-"_s + variant + u".png"_s);

        // 3. Phone: list with labels and Hidden (1) footer.
        startWindow(variant, 393, 873, {
            {u"view_labels"_s, QJsonArray{
                QJsonObject{{u"id"_s, 1}, {u"text"_s, u"devices"_s}, {u"colour"_s, u"teal"_s}, {u"position"_s, 0}},
                QJsonObject{{u"id"_s, 2}, {u"text"_s, u"ops"_s}, {u"colour"_s, u"blue"_s}, {u"position"_s, 1}},
            }},
            {u"view_agent_labels"_s, QJsonObject{
                {u"researcher-20261101-100000"_s, QJsonArray{1}},
                {u"analyst-20261101-100000"_s, QJsonArray{2}},
            }},
            {u"directory_hidden_names"_s, QJsonArray{u"courier"_s}},
        });
        QVERIFY(waitFor([this] { return m_dir->hiddenCount() == 1 && m_dir->allLabels().size() == 2; }));
        QTest::mouseMove(m_win, QPoint(200, 400));
        QTest::qWait(300);
        m_win->grabWindow().save(outDir + u"/phone-labels-"_s + variant + u".png"_s);
    }
};

QTEST_MAIN(TstAgentsViewActions)
#include "tst_agents_view_actions.moc"
