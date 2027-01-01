// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QColor>
#include <QDir>
#include <QElapsedTimer>
#include <QJsonArray>
#include <QJsonObject>
#include <QQmlPropertyMap>
#include <QQuickItem>
#include <QQuickWindow>
#include <QTest>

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

class TstAgentsDirectory : public QObject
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
        m_win = nullptr;
        delete m_dir;
        m_dir = nullptr;
        delete m_host;
        m_host = nullptr;
    }

    void startEngine(const QJsonObject &extraConfig = {})
    {
        teardown();
        m_fake->config({{u"agents"_s, u"seed"_s}});
        QJsonObject cfg{{u"admin"_s, true},
                        {u"directory_404"_s, false},
                        {u"directory_status"_s, 0},
                        {u"directory_incomplete"_s, QJsonArray{}},
                        {u"directory_hidden_count"_s, 0},
                        {u"directory_other_owners_count"_s, 0},
                        {u"outside_agents"_s, QJsonArray{outsideAgent()}}};
        for (auto it = extraConfig.begin(); it != extraConfig.end(); ++it)
            cfg.insert(it.key(), it.value());
        m_fake->config(cfg);
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.agents"_s);
        if (qEnvironmentVariable("TAOS_THEME_VARIANT") == u"light"_s) {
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
        m_dir = new AgentDirectory;
        m_dir->setSession(&m_host->session());
        m_dir->setRunning(true);
    }

    void startWindow(const QString &variant, int w, int h, const QJsonObject &extraConfig = {})
    {
        qputenv("TAOS_THEME", "graphite");
        qputenv("TAOS_THEME_VARIANT", variant.toUtf8());
        startEngine(extraConfig);
        m_win = m_host->load(u"qrc:/my.taos.agents/Main.qml"_s);
        QVERIFY(m_win != nullptr);
        m_win->resize(w, h);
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

    void cleanup()
    {
        teardown();
    }

    void deployed_and_outside_listed_and_outside_has_no_lifecycle_buttons()
    {
        startWindow(u"dark"_s, 1000, 680, {
            {u"directory_hidden_count"_s, 2},
            {u"directory_other_owners_count"_s, 3},
        });
        QVERIFY(waitFor([this] { return m_dir->loaded() && m_dir->totalCount() == 6; }));
        QVERIFY(m_dir->agent(u"helper"_s).value(u"deployed"_s).toBool() == false);
        QCOMPARE(m_dir->hiddenCount(), 2);
        QCOMPARE(m_dir->otherOwnersCount(), 3);
        const QVariantMap ext = m_dir->agent(u"helper"_s);
        QVERIFY(!ext.isEmpty());
        QCOMPARE(ext.value(u"deployed"_s).toBool(), false);
        QVERIFY(ext.value(u"actions"_s).toList().isEmpty());

        // Outside agents get their own "@outside" device filter entry.
        bool foundOutside = false;
        for (const QVariant &dv : m_dir->devices()) {
            const QVariantMap dm = dv.toMap();
            if (dm.value(u"value"_s).toString() == u"@outside"_s) {
                foundOutside = true;
                QCOMPARE(dm.value(u"label"_s).toString(), u"Outside taOS"_s);
            }
        }
        QVERIFY(foundOutside);

        QQuickItem *extRow = nullptr;
        QVERIFY(waitFor([&] {
            extRow = findItem(m_win->contentItem(), [](QQuickItem *i) {
                return i->property("agentName").toString() == u"helper"_s && i->isVisible();
            });
            return extRow != nullptr;
        }));
        QCOMPARE(extRow->property("status").toString(), u"Idle"_s);
        QMetaObject::invokeMethod(extRow, "clicked");
        QVERIFY(waitFor([&] {
            auto *st = findByName(m_win->contentItem(), u"detailState"_s);
            return st && st->property("text").toString() == u"Idle"_s;
        }));
        QVERIFY(findByName(m_win->contentItem(), u"action_start"_s) == nullptr);
        QVERIFY(findByName(m_win->contentItem(), u"action_stop"_s) == nullptr);
        QVERIFY(findByName(m_win->contentItem(), u"action_restart"_s) == nullptr);
        auto *facts = findByName(m_win->contentItem(), u"facts"_s);
        QVERIFY(facts != nullptr);
        for (const QVariant &iv : facts->property("items").toList()) {
            const QString lbl = iv.toMap().value(u"label"_s).toString();
            QVERIFY2(lbl != u"Container"_s && lbl != u"Model"_s && lbl != u"Memory entries"_s && lbl != u"Address"_s,
                     qPrintable(lbl));
        }
    }

    void directory_404_falls_back_to_agents_list()
    {
        startEngine({{u"directory_404"_s, true}});
        QVERIFY(waitFor([this] { return m_dir->loaded() && m_dir->totalCount() == 5; }));
        QCOMPARE(m_dir->errorText(), QString());
        QCOMPARE(m_dir->errorKind(), QString());
    }

    void incomplete_keeps_last_loaded_list()
    {
        startEngine();
        QVERIFY(waitFor([this] { return m_dir->loaded() && m_dir->totalCount() == 6; }));
        m_fake->config({{u"directory_incomplete"_s, QJsonArray{u"registry"_s}}});
        m_dir->refresh();
        QVERIFY(waitFor([this] { return m_dir->errorKind() == u"incomplete"_s; }));
        QCOMPARE(m_dir->totalCount(), 6);
    }

    void status_401_and_503_do_not_fall_back()
    {
        for (int code : {401, 503}) {
            startEngine({{u"directory_status"_s, code}});
            QVERIFY(waitFor([this] { return !m_dir->errorKind().isEmpty(); }));
            QVERIFY(!m_dir->errorText().isEmpty());
            QCOMPARE(m_dir->totalCount(), 0);
            if (code == 401)
                QCOMPARE(m_dir->errorKind(), u"unauthenticated"_s);
            else
                QCOMPARE(m_dir->errorKind(), u"server"_s);
        }
    }

    void view_changed_event_refreshes_shown_name()
    {
        startEngine();
        QVERIFY(waitFor([this] { return m_dir->loaded() && m_dir->totalCount() == 6; }));
        m_fake->config({
            {u"outside_agents"_s, QJsonArray{outsideAgent(u"Renamed Helper"_s)}},
        });
        m_fake->config({{u"push"_s, QJsonObject{{u"kind"_s, u"agents.view.changed"_s}}}});
        QVERIFY(waitFor([this] {
            return m_dir->agent(u"helper"_s).value(u"shown_name"_s).toString() == u"Renamed Helper"_s;
        }));
    }

    void handle_collision_uses_canonical_id()
    {
        startEngine({{u"outside_agents"_s, QJsonArray{
            outsideAgent(u"Outside Researcher"_s, u"@researcher"_s, u"ext-res-99"_s),
            outsideAgent(u"Outside Taos"_s, u"@taos-agent"_s, u"ext-taos-77"_s),
        }}});
        QVERIFY(waitFor([this] { return m_dir->loaded() && m_dir->totalCount() == 7; }));
        QVERIFY(m_dir->agent(u"researcher"_s).value(u"deployed"_s).toBool());
        const QVariantMap ext = m_dir->agent(u"ext-res-99"_s);
        QVERIFY(!ext.isEmpty());
        QVERIFY(!ext.value(u"deployed"_s).toBool());
        const QVariantMap extTaos = m_dir->agent(u"ext-taos-77"_s);
        QVERIFY(!extTaos.isEmpty());
        QCOMPARE(extTaos.value(u"name"_s).toString(), u"ext-taos-77"_s);
    }

    void hidden_rows_excluded_and_all_hidden_empty_state()
    {
        QJsonObject hiddenExt = outsideAgent(u"Hidden Ext"_s, u"@hid-ext"_s, u"ext-hid-1"_s);
        hiddenExt.insert(u"hidden"_s, true);
        startEngine({
            {u"directory_hidden_names"_s, QJsonArray{u"researcher"_s}},
            {u"outside_agents"_s, QJsonArray{hiddenExt}},
            {u"directory_hidden_count"_s, 2},
        });
        QVERIFY(waitFor([this] { return m_dir->loaded() && m_dir->totalCount() == 4; }));
        QCOMPARE(m_dir->hiddenCount(), 2);
        QVERIFY(m_dir->agent(u"researcher"_s).isEmpty());
        QVERIFY(m_dir->agent(u"hid-ext"_s).isEmpty());

        // When all agents are hidden, emptyState says "All your agents are hidden".
        startWindow(u"dark"_s, 1000, 680, {
            {u"agents"_s, u"empty"_s},
            {u"outside_agents"_s, QJsonArray{hiddenExt}},
            {u"directory_hidden_count"_s, 1},
        });
        QVERIFY(waitFor([this] { return m_dir->loaded() && m_dir->totalCount() == 0; }));
        QVERIFY(waitFor([this] {
            auto *es = findByName(m_win->contentItem(), u"emptyState"_s);
            return es && es->isVisible();
        }));
        auto *title = findItem(findByName(m_win->contentItem(), u"emptyState"_s), [](QQuickItem *i) {
            return i->property("text").toString() == u"All your agents are hidden"_s;
        });
        QVERIFY(title != nullptr);
    }

    void incomplete_view_only_and_first_load()
    {
        // Two incomplete answers in a row, second with one more agent:
        // updates to include the new agent and does NOT say "last complete list".
        startEngine({
            {u"directory_incomplete"_s, QJsonArray{u"registry"_s}},
            {u"outside_agents"_s, QJsonArray{outsideAgent(u"One"_s, u"@one"_s, u"ext-1"_s)}},
        });
        QVERIFY(waitFor([this] { return m_dir->loaded() && m_dir->errorKind() == u"incomplete"_s; }));
        QCOMPARE(m_dir->totalCount(), 1);
        QVERIFY(!m_dir->errorText().contains(u"last complete list"_s));

        m_fake->config({
            {u"outside_agents"_s, QJsonArray{
                outsideAgent(u"One"_s, u"@one"_s, u"ext-1"_s),
                outsideAgent(u"Two"_s, u"@two"_s, u"ext-2"_s),
            }},
        });
        m_dir->refresh();
        QVERIFY(waitFor([this] { return m_dir->totalCount() == 2; }));
        QVERIFY(!m_dir->errorText().contains(u"last complete list"_s));
    }

    void capture_5a_shots()
    {
        const QString outDir = qEnvironmentVariable("AGENTS_5A_SHOTS_DIR");
        if (outDir.isEmpty())
            QSKIP("AGENTS_5A_SHOTS_DIR not set");
        QDir().mkpath(outDir);
        const QString variant = qEnvironmentVariable("TAOS_THEME_VARIANT", u"dark"_s);

        startWindow(variant, 1000, 680);
        QVERIFY(waitFor([this] { return m_dir->loaded() && m_dir->totalCount() == 6; }));
        QQuickItem *depRow = nullptr;
        QVERIFY(waitFor([&] {
            depRow = findItem(m_win->contentItem(), [](QQuickItem *i) {
                return i->property("agentName").toString() == u"researcher"_s && i->isVisible();
            });
            return depRow != nullptr;
        }));
        QMetaObject::invokeMethod(depRow, "clicked");
        QTest::qWait(250);
        QVERIFY(m_win->grabWindow().save(outDir + u"/desktop-deployed-%1.png"_s.arg(variant)));

        QQuickItem *extRow = nullptr;
        QVERIFY(waitFor([&] {
            extRow = findItem(m_win->contentItem(), [](QQuickItem *i) {
                return i->property("agentName").toString() == u"helper"_s && i->isVisible();
            });
            return extRow != nullptr;
        }));
        QMetaObject::invokeMethod(extRow, "clicked");
        QVERIFY(waitFor([&] {
            auto *st = findByName(m_win->contentItem(), u"detailState"_s);
            return st && st->property("text").toString() == u"Idle"_s;
        }));
        QTest::mouseMove(m_win, QPoint(500, 340));
        QTest::qWait(250);
        QVERIFY(m_win->grabWindow().save(outDir + u"/desktop-outside-%1.png"_s.arg(variant)));

        startWindow(variant, 393, 873);
        QVERIFY(waitFor([this] { return m_dir->loaded() && m_dir->totalCount() == 6; }));
        QVERIFY(waitFor([&] {
            return findItem(m_win->contentItem(), [](QQuickItem *i) {
                return i->property("agentName").toString() == u"helper"_s && i->isVisible();
            }) != nullptr;
        }));
        QTest::qWait(250);
        QVERIFY(m_win->grabWindow().save(outDir + u"/phone-list-%1.png"_s.arg(variant)));
    }
};

QTEST_MAIN(TstAgentsDirectory)
#include "tst_agents_directory.moc"
