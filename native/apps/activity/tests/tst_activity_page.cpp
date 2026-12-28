// SPDX-License-Identifier: AGPL-3.0-or-later
// The Activity window against the fake controller: the side rows, the meter lines, the pages and the phone layout.
// Loaded from the QML sources with the same context the app builds.
#include <QDir>
#include <QQmlApplicationEngine>
#include <QQuickItem>
#include <QQuickWindow>
#include <QtQml/qqml.h>
#include <QtTest>

#include "engine.h"
#include "fakeact.h"
#include "glass.h"
#include "taosqt/appcontext.h"
#include "taosqt/qmlregister.h"
#include "taosqt/session.h"
#include "theme.h"
#include "thememanager.h"
#include "types.h"

using namespace Qt::StringLiterals;
using Taos::Activity::ActivityEngine;

namespace {
Taos::AppContext *g_context = nullptr;
QStringList g_warnings;
QtMessageHandler g_previous = nullptr;

void collect(QtMsgType type, const QMessageLogContext &ctx, const QString &msg)
{
    // Warnings of the page itself: anything from QML or the Quick items. The fake server's own stream noise is not.
    if ((type == QtWarningMsg || type == QtCriticalMsg) && (msg.contains(u".qml"_s) || msg.startsWith(u"QML"_s)
        || msg.startsWith(u"qrc:"_s) || msg.startsWith(u"file:"_s) || msg.contains(u"Glyph:"_s)
        || msg.contains(u"RoundButton:"_s)))
        g_warnings << msg;
    g_previous(type, ctx, msg);
}

QQuickItem *find(QQuickItem *root, const QString &name)
{
    if (!root)
        return nullptr;
    if (root->objectName() == name && root->isVisible())
        return root;
    for (QQuickItem *c : root->childItems())
        if (QQuickItem *r = find(c, name))
            return r;
    return nullptr;
}
} // namespace

class TstActivityPage : public QObject
{
    Q_OBJECT
    std::unique_ptr<FakeAct> m_fake;
    std::unique_ptr<Taos::Session> m_session;
    std::unique_ptr<Taos::AppContext> m_context;
    std::unique_ptr<Theme> m_theme;
    std::unique_ptr<ThemeManager> m_themes;
    std::unique_ptr<Style> m_style;
    std::unique_ptr<QQmlApplicationEngine> m_engine;
    QQuickWindow *m_win = nullptr;
    ActivityEngine *m_activity = nullptr;

    QQuickItem *item(const QString &name) const { return find(m_win->contentItem(), name); }
    QString prop(const QString &name, const char *p) const
    {
        QQuickItem *i = item(name);
        return i ? i->property(p).toString() : u"<no "_s + name + u">"_s;
    }
    void press(const QString &name)
    {
        QQuickItem *i = item(name);
        QVERIFY2(i, qPrintable(u"nothing to press: "_s + name));
        QVERIFY(QMetaObject::invokeMethod(i, "clicked"));
    }
    void signIn()
    {
        m_engine.reset();
        m_session = std::make_unique<Taos::Session>(actOptions(m_fake->url()));
        Taos::setDefaultClient(m_session->client());
        m_context = std::make_unique<Taos::AppContext>(m_session.get(), u"my.taos.dashboard"_s);
        m_context->setStyle(m_style.get());
        g_context = m_context.get();
        m_session->signIn(u"alex"_s, u"hunter2-secret-pw"_s);
        QTRY_COMPARE_WITH_TIMEOUT(m_session->state(), Taos::Session::SignedIn, 15000);
    }
    void open(int width, int height)
    {
        m_engine.reset();
        m_engine = std::make_unique<QQmlApplicationEngine>();
        m_context->setEngine(m_engine.get());
        m_engine->addImportPath(u"qrc:/taos/qml"_s);
        m_engine->load(QUrl::fromLocalFile(QDir(u"" ACTIVITY_QML_DIR ""_s).filePath(u"Main.qml"_s)));
        QVERIFY(!m_engine->rootObjects().isEmpty());
        m_win = qobject_cast<QQuickWindow *>(m_engine->rootObjects().first());
        QVERIFY(m_win);
        m_win->resize(width, height);
        m_win->show();
        QVERIFY(QTest::qWaitForWindowExposed(m_win));
        m_activity = m_win->findChild<ActivityEngine *>(u"engine"_s);
        QVERIFY(m_activity);
        m_activity->setPollIntervalMs(100);
    }
    void loaded()
    {
        QTRY_COMPARE_WITH_TIMEOUT(int(m_activity->phase()), int(ActivityEngine::Ready), 15000);
        QTRY_VERIFY_WITH_TIMEOUT(!m_activity->workers().isEmpty(), 15000);
        QTest::qWait(500);
    }

private Q_SLOTS:
    void initTestCase()
    {
        g_previous = qInstallMessageHandler(collect);
        m_fake = std::make_unique<FakeAct>();
        QVERIFY(m_fake->ok());
        Taos::registerQmlTypes();
        Taos::Activity::registerTypes();
        qmlRegisterSingletonType<Taos::AppContext>("Taos", 1, 0, "Taos", [](QQmlEngine *, QJSEngine *) -> QObject * {
            QQmlEngine::setObjectOwnership(g_context, QQmlEngine::CppOwnership);
            return g_context;
        });
        m_theme = std::make_unique<Theme>();
        ThemeManager::Options options;
        options.pinnedTheme = u"graphite"_s;
        options.pinnedVariant = u"dark"_s;
        options.reduceMotion = true;
        m_themes = std::make_unique<ThemeManager>(m_theme.get(), options);
        QString err;
        m_themes->start(&err);
        m_style = std::make_unique<Style>(m_theme.get());
    }
    void init()
    {
        m_fake->reset();
        g_warnings.clear();
    }
    void cleanup() { m_engine.reset(); }
    void cleanupTestCase() { qInstallMessageHandler(g_previous); }

    void the_side_lines_come_from_the_engine()
    {
        m_fake->act({{u"activity_delay_ms"_s, 1500}, {u"active"_s, 3}});
        signIn();
        open(1240, 800);
        QTRY_VERIFY(item(u"side_models"_s));
        // not loaded yet: empty, never zero
        QCOMPARE(prop(u"side_models"_s, "status"), QString());
        QCOMPARE(prop(u"side_devices"_s, "status"), QString());
        QCOMPARE(prop(u"side_programs"_s, "status"), QString());
        m_fake->act({{u"activity_delay_ms"_s, 0}});
        loaded();
        QCOMPARE(prop(u"side_now"_s, "status"), u"Everything on Controller"_s);
        QTRY_VERIFY(prop(u"side_models"_s, "status").startsWith(u"%1 in memory"_s.arg(m_activity->loadedModels().size())));
        QTRY_COMPARE(prop(u"side_jobs"_s, "status"), u"3 running"_s);
        QCOMPARE(prop(u"side_devices"_s, "status"), u"1 online, 1 unknown"_s);
        QCOMPARE(prop(u"side_programs"_s, "status"), u"rkllama uses the most memory"_s);
        m_fake->act({{u"active"_s, 1}});
        QTRY_COMPARE(prop(u"side_jobs"_s, "status"), u"1 running"_s);
    }

    void a_part_that_is_not_reported_is_left_out()
    {
        m_fake->act({{u"omit"_s, QJsonArray{u"thermal"_s, u"network"_s, u"npu"_s, u"memory.swap"_s}}});
        m_fake->base({{u"fail"_s, QJsonObject{{u"path"_s, u"/api/scheduler/stats"_s}, {u"status"_s, 503}, {u"times"_s, 500}}}});
        signIn();
        open(1240, 800);
        loaded();
        QTRY_VERIFY(item(u"meter_cpu"_s));
        QVERIFY(item(u"meter_memory"_s));
        QVERIFY(!item(u"meter_network"_s));
        QVERIFY(!item(u"meter_npu"_s));
        QVERIFY(!item(u"meter_temperature"_s));
        QVERIFY(!item(u"side_jobs"_s));
        QVERIFY(!prop(u"meter_memory"_s, "sub").contains(u"swap"_s, Qt::CaseInsensitive));
        QVERIFY(!prop(u"meter_cpu"_s, "detail").contains(u"°C"_s));
    }

    void every_graphics_card_has_its_own_line()
    {
        m_fake->act({{u"gpus"_s, 3}});
        signIn();
        open(1240, 800);
        loaded();
        QTRY_VERIFY(item(u"meter_gpu2"_s));
        QVERIFY(prop(u"meter_gpu0"_s, "detail").contains(u"RTX 3090"_s));
        QCOMPARE(prop(u"meter_gpu0"_s, "value"), u"41 %"_s);
        QVERIFY(prop(u"meter_gpu1"_s, "detail").contains(u"RTX 3060"_s));
        QCOMPARE(prop(u"meter_gpu1"_s, "value"), u"7 %"_s);
        // a card with no readings says so and shows no number
        QVERIFY(prop(u"meter_gpu2"_s, "detail").contains(u"UHD"_s));
        QCOMPARE(prop(u"meter_gpu2"_s, "value"), QString());
        QVERIFY(!item(u"meter_gpu3"_s));
    }

    void two_lines_have_a_legend()
    {
        signIn();
        open(1240, 800);
        loaded();
        QTRY_VERIFY(item(u"meter_network"_s));
        const auto words = [this](const QString &meter) {
            QQuickItem *l = find(item(meter), u"legend"_s);
            return l ? l->property("words").toStringList().join(u","_s) : u"<no legend>"_s;
        };
        QCOMPARE(words(u"meter_network"_s), u"In,Out"_s);
        QCOMPARE(words(u"meter_drives"_s), u"Read,Written"_s);
        QCOMPARE(words(u"meter_gpu0"_s), u"Load,Memory"_s);
        QCOMPARE(words(u"meter_memory"_s), u"<no legend>"_s);
    }

    void restart_is_only_for_an_admin()
    {
        signIn();
        open(1240, 800);
        loaded();
        press(u"restartButton"_s);
        QCOMPARE(m_activity->restartPhase(), int(ActivityEngine::RestartConfirm));
        m_activity->dismissRestart();
        m_fake->act({{u"admin"_s, false}});
        signIn();
        open(1240, 800);
        loaded();
        QVERIFY(item(u"refreshButton"_s));
        QVERIFY(!item(u"restartButton"_s));
        // nor behind the phone's "More" button
        open(390, 844);
        loaded();
        QTRY_VERIFY(item(u"moreButton"_s));
        press(u"moreButton"_s);
        QTRY_VERIFY(item(u"menuRefresh"_s));
        QVERIFY(!item(u"menuRestart"_s));
    }

    void hidden_window_asks_nothing()
    {
        signIn();
        open(1240, 800);
        loaded();
        QTRY_VERIFY(item(u"meter_cpu"_s));
        QQuickItem *chart = find(item(u"meter_cpu"_s), u"chart"_s);
        QVERIFY(chart);
        m_win->hide();
        QTest::qWait(600);   // what was already on the wire has arrived
        const int calls = m_fake->stat("activity_calls");
        const int paints = chart->property("paints").toInt();
        QVERIFY(paints > 0);
        QTest::qWait(800);
        QCOMPARE(m_fake->stat("activity_calls"), calls);
        QCOMPARE(chart->property("paints").toInt(), paints);
        m_win->show();
        QTRY_VERIFY_WITH_TIMEOUT(m_fake->stat("activity_calls") > calls + 2, 8000);
        QTRY_VERIFY_WITH_TIMEOUT(chart->property("paints").toInt() > paints, 8000);
    }

    void phone_rows_open_and_go_back()
    {
        signIn();
        open(390, 844);
        loaded();
        for (const QString &page : {u"models"_s, u"jobs"_s, u"devices"_s, u"programs"_s}) {
            QTRY_VERIFY2(item(u"row_"_s + page), qPrintable(page));
            press(u"row_"_s + page);
            QTRY_VERIFY2(item(u"page_"_s + page), qPrintable(page));
            press(u"backButton"_s);
            QTRY_VERIFY2(!item(u"page_"_s + page), qPrintable(page));
            QVERIFY(item(u"row_"_s + page));
        }
        // Esc goes back too
        press(u"row_jobs"_s);
        QTRY_VERIFY(item(u"page_jobs"_s));
        QTest::keyClick(m_win, Qt::Key_Escape);
        QTRY_VERIFY(!item(u"page_jobs"_s));
    }

    void the_keyboard_reaches_opens_and_leaves()
    {
        signIn();
        open(1240, 800);
        loaded();
        QTRY_VERIFY(item(u"side_now"_s));
        // Tab goes through the sections, the header's buttons and the lines that open
        QStringList reached;
        for (int i = 0; i < 40; ++i) {
            QTest::keyClick(m_win, Qt::Key_Tab);
            if (QQuickItem *f = m_win->activeFocusItem())
                reached << f->objectName();
        }
        for (const QString &want : {u"side_now"_s, u"side_models"_s, u"side_programs"_s, u"restartButton"_s,
                                    u"refreshButton"_s, u"meter_cpu"_s, u"meter_memory"_s})
            QVERIFY2(reached.contains(want), qPrintable(want + u" not in "_s + reached.join(u',')));
        // arrows move in the list, Enter opens
        item(u"side_now"_s)->forceActiveFocus(Qt::TabFocusReason);
        QTest::keyClick(m_win, Qt::Key_Down);
        QCOMPARE(m_win->activeFocusItem()->objectName(), u"side_models"_s);
        QTest::keyClick(m_win, Qt::Key_Return);
        QTRY_VERIFY(item(u"page_models"_s));
        // on a phone: Enter on a row opens its page, Esc goes back
        open(390, 844);
        loaded();
        QTRY_VERIFY(item(u"row_jobs"_s));
        item(u"row_jobs"_s)->forceActiveFocus(Qt::TabFocusReason);
        QTest::keyClick(m_win, Qt::Key_Return);
        QTRY_VERIFY(item(u"page_jobs"_s));
        QTest::keyClick(m_win, Qt::Key_Escape);
        QTRY_VERIFY(!item(u"page_jobs"_s));
    }

    void no_qml_warnings_on_the_page()
    {
        m_fake->act({{u"gpus"_s, 3}});
        signIn();
        open(1240, 800);
        loaded();
        for (const QString &page : {u"models"_s, u"jobs"_s, u"devices"_s, u"programs"_s, u"now"_s}) {
            QTRY_VERIFY2(item(u"side_"_s + page), qPrintable(page));
            press(u"side_"_s + page);
            QTRY_VERIFY2(item(u"page_"_s + page), qPrintable(page));
            QTest::qWait(300);
        }
        m_win->resize(390, 844);
        QTest::qWait(500);
        m_activity->askRestart();
        QTest::qWait(300);
        m_activity->dismissRestart();
        m_session->signOut();
        QTest::qWait(400);
        QVERIFY2(g_warnings.isEmpty(), qPrintable(g_warnings.join(u'\n')));
    }

    // "this computer" is never the part that is cut off
    void a_long_computer_name_is_shown_whole_on_a_phone()
    {
        m_fake->base({{u"sitting"_s, QJsonObject{{u"controller"_s, u"hearth"_s}, {u"here"_s, u"longdeskname"_s}}}});
        m_fake->act({{u"extra_worker"_s, u"longdeskname"_s}});
        signIn();
        for (const int width : {360, 390}) {
            open(width, 844);
            loaded();
            QTRY_VERIFY(item(u"row_devices"_s));
            press(u"row_devices"_s);
            QTRY_VERIFY(item(u"deviceName_longdeskname"_s));
            QTRY_COMPARE(prop(u"deviceName_longdeskname"_s, "text"), u"longdeskname, this computer"_s);
            QTest::qWait(300);
            QVERIFY2(!item(u"deviceName_longdeskname"_s)->property("truncated").toBool(), qPrintable(QString::number(width)));
        }
    }
};

QTEST_MAIN(TstActivityPage)
#include "tst_activity_page.moc"
